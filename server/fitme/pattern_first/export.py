"""Experimental 1:1 SVG/DXF exporters for validated explicit pattern documents.

Cut lines are outward polygon-buffer approximations of sampled seam curves.
Neither output is approved for physical cutting; source JSON remains canonical.
"""
from __future__ import annotations
import html
import math
import re
from shapely.geometry import Polygon, box
from . import DRAFT_STATUS
from .validate import validate, _point, edge_length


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
        if p['fold_flag']:
            fold = [e for e in p['seamline'] if e['id'] == 'center_fold' and e['kind'] == 'line']
            if len(fold) != 1 or abs(fold[0]['start'][0]-fold[0]['end'][0]) > 1e-7:
                raise ValueError(f"{p['id']}: fold edge must be an explicit vertical center_fold")
            fold_x = fold[0]['start'][0]
            if abs(polygon.bounds[0]-fold_x) > 1e-7:
                raise ValueError(f"{p['id']}: fold must be the leftmost boundary")
            minx,miny,maxx,maxy=cut.bounds
            cut=cut.intersection(box(fold_x,miny-1,maxx+1,maxy+1))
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
    """Render authored pattern curves at a common 1:1 scale, never inferred mesh geometry."""
    pieces, width, height = _layout(doc)
    width = max(width + 230.0, height + 130.0)
    height = max(height + 70.0, 390.0)
    esc = lambda value: html.escape(str(value), quote=True)
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.2f}mm" height="{height:.2f}mm" viewBox="0 0 {width:.2f} {height:.2f}" role="img">',
      '<title>Pattern-first sewing layout — pending physical sample fit</title>',
      '<defs><marker id="arrow" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="4" markerHeight="4" orient="auto-start-reverse"><path d="M0 0 L8 4 L0 8 Z" fill="#256b96"/></marker></defs>',
      '<rect width="100%" height="100%" fill="#fff"/>',
      f'<text x="{width/2:.2f}" y="17" text-anchor="middle" font-family="sans-serif" font-size="9" font-weight="bold" fill="#1f2937">{esc(doc["metadata"]["garment_id"])}</text>',
      f'<text x="{width/2:.2f}" y="27" text-anchor="middle" font-family="sans-serif" font-size="5" fill="#344b5b">SEWING PATTERN LAYOUT PREVIEW</text>',
      f'<text x="{width/2:.2f}" y="37" text-anchor="middle" font-family="sans-serif" font-size="5.5" font-weight="bold" fill="#a22222">{DRAFT_STATUS} — VERIFY BEFORE CUTTING</text>',
      '<text x="16" y="55" font-family="sans-serif" font-size="6" font-weight="bold" fill="#1f2937">DRAFTING LEGEND</text>',
      '<path d="M 18 65 H 55" stroke="#1f2937" stroke-width=".6"/><text x="61" y="67" font-family="sans-serif" font-size="4">CUT OFFSET (APPROX.)</text>',
      '<path d="M 18 77 H 55" stroke="#256b96" stroke-width=".5" stroke-dasharray="4 3"/><text x="61" y="79" font-family="sans-serif" font-size="4">AUTHORED SEAM LINE</text>',
      '<path d="M 18 89 H 55" stroke="#256b96" stroke-width=".5" marker-start="url(#arrow)" marker-end="url(#arrow)"/><text x="61" y="91" font-family="sans-serif" font-size="4">GRAINLINE / DIMENSION</text>',
      '<path d="M 18 101 H 55" stroke="#85427e" stroke-width=".5" stroke-dasharray="2 2"/><text x="61" y="103" font-family="sans-serif" font-size="4">RECORDED INTERNAL LINE</text>',
      '<path d="M 35 109 V 117" stroke="#a33" stroke-width=".6"/><text x="61" y="115" font-family="sans-serif" font-size="4">NOTCH POSITION</text>',
      '<rect x="18" y="130" width="100" height="100" fill="none" stroke="#1f2937" stroke-width=".4"/><text x="25" y="182" font-family="sans-serif" font-size="5">100 × 100 mm</text>',
      '<text x="18" y="240" font-family="sans-serif" font-size="4">PRINT AT 100% — VERIFY SQUARE</text>',
      f'<rect x="12" y="{height-112:.2f}" width="200" height="99" fill="#f8fafc" stroke="#bccbd4" stroke-width=".3"/>',
      f'<text x="18" y="{height-102:.2f}" font-family="sans-serif" font-size="5" font-weight="bold">TECHNICAL NOTES</text>',
      f'<text x="18" y="{height-92:.2f}" font-family="sans-serif" font-size="4">All pieces share one scale; layout is not a nesting marker.</text>',
      f'<text x="18" y="{height-82:.2f}" font-family="sans-serif" font-size="4">Cut offsets are sampled approximations; verify per fabric.</text>',
      f'<text x="18" y="{height-72:.2f}" font-family="sans-serif" font-size="4">Grainlines and notch positions are supplied by the source.</text>',
      f'<text x="18" y="{height-62:.2f}" font-family="sans-serif" font-size="4">Fold marks require an explicit center-fold boundary.</text>',
      f'<text x="18" y="{height-52:.2f}" font-family="sans-serif" font-size="4">Confirm notch pairings, sewing and a physical sample.</text>',
      f'<text x="18" y="{height-42:.2f}" font-family="sans-serif" font-size="4">Only named source edges carry dimensions; fit is unverified.</text>']
    for piece, line, cut, dx, dy in pieces:
        dx += 230.0
        dy += 40.0
        def path(points):
            return 'M ' + ' L '.join(f'{a+dx:.3f} {b+dy:.3f}' for a,b in points) + ' Z'
        def edge_path(edges, close=False):
            first=edges[0]['start']
            commands=[f'M {first[0]+dx:.3f} {first[1]+dy:.3f}']
            for edge in edges:
                end=edge['end']
                if edge['kind']=='cubic':
                    a,b=edge['controls']
                    commands.append(f'C {a[0]+dx:.3f} {a[1]+dy:.3f} {b[0]+dx:.3f} {b[1]+dy:.3f} {end[0]+dx:.3f} {end[1]+dy:.3f}')
                else:
                    commands.append(f'L {end[0]+dx:.3f} {end[1]+dy:.3f}')
            return ' '.join(commands) + (' Z' if close else '')
        x=min(pt[0] for pt in cut)+dx; y=min(pt[1] for pt in cut)+dy
        out.append(f'<g><title>{esc(piece["name"])}</title>')
        out.append(f'<text x="{x:.3f}" y="{y-19:.3f}" font-family="sans-serif" font-size="5" font-weight="bold" fill="#1f2937">{esc(piece["name"].upper())} / CUT {piece["cut_qty"]} / {esc(piece["fabric_role"].upper())}</text>')
        out.append(f'<text x="{x:.3f}" y="{y-11:.3f}" font-family="sans-serif" font-size="4" fill="#435867">Allowance: {piece["seam_allowance_mm"]:.2f} mm · Fold: {"yes" if piece["fold_flag"] else "no"} · Mirror: {"yes" if piece["mirror_flag"] else "no"}</text>')
        out.append(f'<path d="{path(cut)}" fill="none" stroke="#1f2937" stroke-width=".5"/><path d="{edge_path(piece["seamline"], True)}" fill="none" stroke="#256b96" stroke-dasharray="4 3" stroke-width=".4"/>')
        a,b=piece['grainline']
        out.append(f'<line x1="{a[0]+dx:.3f}" y1="{a[1]+dy:.3f}" x2="{b[0]+dx:.3f}" y2="{b[1]+dy:.3f}" stroke="#256b96" stroke-width=".4" marker-start="url(#arrow)" marker-end="url(#arrow)"/>')
        if piece['fold_flag']:
            fold=next(edge for edge in piece['seamline'] if edge['id']=='center_fold')
            fa,fb=fold['start'],fold['end']
            out.append(f'<line x1="{fa[0]+dx:.3f}" y1="{fa[1]+dy:.3f}" x2="{fb[0]+dx:.3f}" y2="{fb[1]+dy:.3f}" stroke="#85427e" stroke-width=".35" stroke-dasharray="2 2" marker-start="url(#arrow)" marker-end="url(#arrow)"/>')
        for edge in piece['internal_lines']:
            out.append(f'<path d="{edge_path([edge])}" fill="none" stroke="#85427e" stroke-width=".35" stroke-dasharray="2 2"/>')
        edges={edge['id']:edge for edge in piece['seamline']}
        for notch in piece['notches']:
            edge=edges[notch['edge']]; t=notch['fraction']; a,b=_point(edge,t)
            lo=_point(edge,max(0.0,t-0.0001)); hi=_point(edge,min(1.0,t+0.0001))
            length=math.dist(lo,hi)
            if length <= 1e-12: raise ValueError('notch tangent is undefined')
            nx,ny=-(hi[1]-lo[1])/length,(hi[0]-lo[0])/length
            out.append(f'<line x1="{a+dx-2*nx:.3f}" y1="{b+dy-2*ny:.3f}" x2="{a+dx+2*nx:.3f}" y2="{b+dy+2*ny:.3f}" stroke="#a33" stroke-width=".6"/>')
        # Measurements are only attached to explicitly named source edges.
        for edge in piece['seamline']:
            if not re.search(r'(shoulder|armhole|neck|hem|bicep|sleeve|cuff|collar|centre|center)',edge['id'], re.I):
                continue
            px,py=_point(edge,.5)
            label=edge['id'].replace('_',' ').replace('-',' ')[:28]
            out.append(f'<text x="{px+dx:.3f}" y="{py+dy-3:.3f}" text-anchor="middle" font-family="sans-serif" font-size="3.5" fill="#145783" style="paint-order:stroke;stroke:white;stroke-width:1.2">{esc(label)}: {edge_length(edge):.1f} mm (edge)</text>')
        out.append('</g>')
    out.append('</svg>')
    return ''.join(out)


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
        dx += 230.0
        dy += 40.0
        move=lambda pts:[(a+dx,b+dy) for a,b in pts]
        poly(move(cut[:-1]),'CUT',True);poly(move(line),'SEAM',True)
        poly(move(p['grainline']),'GRAINLINE')
        if p['fold_flag']:
            fold=next(edge for edge in p['seamline'] if edge['id']=='center_fold')
            poly(move([fold['start'],fold['end']]),'INTERNAL')
        for edge in p['internal_lines']: poly(move(_sample(edge)),'INTERNAL')
        edges={edge['id']:edge for edge in p['seamline']}
        for notch in p['notches']:
            a,b=_point(edges[notch['edge']],notch['fraction']);poly(move([(a-1.5,b),(a+1.5,b)]),'NOTCH')
        label(min(pt[0] for pt in cut)+dx,min(pt[1] for pt in cut)+dy-18,
              f'{p["name"]} CUT {p["cut_qty"]} {p["fabric_role"]} FOLD {p["fold_flag"]} MIRROR {p["mirror_flag"]}')
    output=io.StringIO();drawing.write(output);return output.getvalue()
