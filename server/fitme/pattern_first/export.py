"""Experimental 1:1 SVG/DXF exporters for validated explicit pattern documents.

Cut lines are outward polygon-buffer approximations of sampled seam curves.
Neither output is approved for physical cutting; source JSON remains canonical.
"""
from __future__ import annotations
import html
import math
from shapely.geometry import Polygon
from . import DRAFT_STATUS
from .validate import validate, _point


def _distance_to_line(point,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    den=dx*dx+dy*dy
    if den < 1e-24: return math.dist(point,a)
    t=max(0.0,min(1.0,((point[0]-a[0])*dx+(point[1]-a[1])*dy)/den))
    return math.dist(point,(a[0]+t*dx,a[1]+t*dy))


def _sample(edge, tolerance=0.1):
    if edge['kind']=='line': return [tuple(edge['start']),tuple(edge['end'])]
    a=tuple(edge['start']); b=tuple(edge['controls'][0]); c=tuple(edge['controls'][1]); d=tuple(edge['end'])
    def mid(p,q): return ((p[0]+q[0])/2,(p[1]+q[1])/2)
    def split(a,b,c,d,depth):
        if max(_distance_to_line(b,a,d),_distance_to_line(c,a,d)) <= tolerance:
            return [a,d]
        if depth == 0: raise ValueError('curve approximation did not converge')
        ab,bc,cd=mid(a,b),mid(b,c),mid(c,d); abc,bcd=mid(ab,bc),mid(bc,cd); m=mid(abc,bcd)
        return split(a,ab,abc,m,depth-1)[:-1]+split(m,bcd,cd,d,depth-1)
    return split(a,b,c,d,18)


def _layout(doc):
    report=validate(doc)
    if report['status'] != 'PASS': raise ValueError('pattern geometry and seam graph must pass before export')
    pieces=[]; page_width=1500.0; x,y,row=20.0,160.0,0.0
    for p in doc['pieces']:
        line=[]
        for edge in p['seamline']: line.extend(_sample(edge)[:-1])
        polygon=Polygon(line)
        if not polygon.is_valid or polygon.is_empty or polygon.area <= 0: raise ValueError(f"{p['id']}: invalid seamline polygon")
        cut=polygon.buffer(p['seam_allowance_mm'],join_style='mitre',mitre_limit=4) if p['seam_allowance_mm'] else polygon
        if cut.is_empty or cut.geom_type != 'Polygon' or not cut.is_valid or len(cut.interiors):
            raise ValueError(f"{p['id']}: cut offset cannot be represented safely")
        x0,y0,x1,y1=cut.bounds; width=x1-x0; height=y1-y0
        cell_w=max(width+40, 220.0); cell_h=height+60
        page_width=max(page_width,cell_w+40)
        if x>20 and x+cell_w>page_width-20: x,y,row=20.0,y+row+20,0.0
        dx,dy=x+10-x0,y+40-y0
        pieces.append((p,line,list(cut.exterior.coords),dx,dy))
        x+=cell_w; row=max(row,cell_h)
    return pieces,page_width,y+row+20


def svg(doc):
    pieces,width,height=_layout(doc); esc=lambda x:html.escape(str(x),quote=True)
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.2f}mm" height="{height:.2f}mm" viewBox="0 0 {width:.2f} {height:.2f}">',
      '<title>Draft pattern-first geometry — pending physical sample fit</title><rect width="100%" height="100%" fill="white"/>',
      f'<text x="10" y="13" font-family="sans-serif" font-size="7" fill="#a22">{DRAFT_STATUS}</text>',
      '<text x="10" y="23" font-family="sans-serif" font-size="4">Reference only. Cut offsets and curves are approximated; dots mark notch positions, not cut shapes. Validate a physical sample; print at 100%.</text>',
      '<rect x="10" y="35" width="100" height="100" fill="none" stroke="#222" stroke-width=".3"/><text x="15" y="87" font-family="sans-serif" font-size="5">100 × 100 mm</text>']
    for p,line,cut,dx,dy in pieces:
        def path(points): return 'M '+' L '.join(f'{a+dx:.3f} {b+dy:.3f}' for a,b in points)+' Z'
        x=min(pt[0] for pt in cut)+dx; y=min(pt[1] for pt in cut)+dy
        out.append(f'<text x="{x:.3f}" y="{y-18:.3f}" font-family="sans-serif" font-size="5">{esc(p["name"])} · Cut {p["cut_qty"]} · {esc(p["fabric_role"])} · Fold {"yes" if p["fold_flag"] else "no"} · Mirror {"yes" if p["mirror_flag"] else "no"}</text>')
        out.append(f'<path d="{path(cut)}" fill="none" stroke="#111" stroke-width=".4"/><path d="{path(line)}" fill="none" stroke="#285e89" stroke-dasharray="3 2" stroke-width=".35"/>')
        a,b=p['grainline'];out.append(f'<line x1="{a[0]+dx:.3f}" y1="{a[1]+dy:.3f}" x2="{b[0]+dx:.3f}" y2="{b[1]+dy:.3f}" stroke="#25814d" stroke-width=".4"/>')
        for edge in p['internal_lines']:
            points=_sample(edge)
            out.append('<polyline points="'+' '.join(f'{a+dx:.3f},{b+dy:.3f}' for a,b in points)+'" fill="none" stroke="#844a8d" stroke-width=".3"/>')
        edges={edge['id']:edge for edge in p['seamline']}
        for notch in p['notches']:
            a,b=_point(edges[notch['edge']],notch['fraction']);out.append(f'<circle cx="{a+dx:.3f}" cy="{b+dy:.3f}" r="1.5" fill="#b33"/>')
    out.append('</svg>');return ''.join(out)


def dxf(doc):
    import io
    import ezdxf
    pieces,_,_=_layout(doc)
    drawing=ezdxf.new('R2010')
    drawing.units=4  # millimetres
    for name,color in [('CUT',7),('SEAM',5),('INTERNAL',6),('GRAINLINE',3),('NOTCH',1),('TEXT',7)]:
        drawing.layers.new(name,dxfattribs={'color':color})
    space=drawing.modelspace()
    def poly(points,layer,closed=False):
        space.add_lwpolyline([(float(a),float(-b)) for a,b in points],close=closed,dxfattribs={'layer':layer})
    def label(x,y,text):
        safe=''.join(ch if 32<=ord(ch)<127 else '?' for ch in text).replace('\\','/')[:200]
        space.add_text(safe,dxfattribs={'layer':'TEXT','height':5,'insert':(x,-y)})
    label(10,13,'DRAFT - PENDING PHYSICAL SAMPLE FIT - NOT FOR CUTTING')
    poly([(10,35),(110,35),(110,135),(10,135)],'INTERNAL',True);label(15,87,'100 x 100 mm calibration')
    for p,line,cut,dx,dy in pieces:
        move=lambda pts:[(a+dx,b+dy) for a,b in pts]
        poly(move(cut[:-1]),'CUT',True);poly(move(line),'SEAM',True)
        poly(move(p['grainline']),'GRAINLINE')
        for edge in p['internal_lines']: poly(move(_sample(edge)),'INTERNAL')
        edges={edge['id']:edge for edge in p['seamline']}
        for notch in p['notches']:
            a,b=_point(edges[notch['edge']],notch['fraction']);poly(move([(a-1.5,b),(a+1.5,b)]),'NOTCH')
        label(min(pt[0] for pt in cut)+dx,min(pt[1] for pt in cut)+dy-18,
              f'{p["name"]} CUT {p["cut_qty"]} {p["fabric_role"]} FOLD {p["fold_flag"]} MIRROR {p["mirror_flag"]}')
    output=io.StringIO();drawing.write(output);return output.getvalue()
