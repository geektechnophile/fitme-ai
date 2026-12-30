"""Schema and seam-graph validation. Geometry checks are not sample approval."""
from __future__ import annotations
import json
import math
from pathlib import Path
from jsonschema import Draft202012Validator

from . import DRAFT_STATUS

SCHEMA = json.loads((Path(__file__).parent / 'schema.json').read_text(encoding='utf-8'))
_VALIDATOR = Draft202012Validator(SCHEMA)


def _finite(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return math.isfinite(value)
    if isinstance(value, list): return all(_finite(x) for x in value)
    if isinstance(value, dict): return all(_finite(x) for x in value.values())
    return True


def _speed(edge, t):
    p, q = edge['start'], edge['end']
    if edge['kind'] == 'line': return math.dist(p, q)
    a,b = edge['controls']
    return math.hypot(*(3*((1-t)**2*(a[i]-p[i]) + 2*(1-t)*t*(b[i]-a[i]) + t*t*(q[i]-b[i])) for i in range(2)))


def edge_length(edge):
    """Integrate cubic speed to 1e-6 mm estimated absolute error, or fail."""
    if edge['kind'] == 'line': return math.dist(edge['start'], edge['end'])
    f=lambda t: _speed(edge,t)
    def area(a,b,fa,fm,fb): return (b-a)*(fa+4*fm+fb)/6
    def solve(a,b,fa,fm,fb,whole,tol,depth):
        mid=(a+b)/2; l=(a+mid)/2; r=(mid+b)/2; fl=f(l); fr=f(r)
        left=area(a,mid,fa,fl,fm); right=area(mid,b,fm,fr,fb); delta=left+right-whole
        if abs(delta) <= 15*tol: return left+right+delta/15
        if depth <= 0: raise ValueError('cubic arc-length integration did not converge')
        return solve(a,mid,fa,fl,fm,left,tol/2,depth-1)+solve(mid,b,fm,fr,fb,right,tol/2,depth-1)
    fa,fm,fb=f(0),f(.5),f(1)
    return solve(0,1,fa,fm,fb,area(0,1,fa,fm,fb),1e-6,24)


def _point(edge,t):
    p,q=edge['start'],edge['end']
    if edge['kind']=='line': return tuple((1-t)*p[i]+t*q[i] for i in range(2))
    a,b=edge['controls']
    return tuple((1-t)**3*p[i]+3*(1-t)**2*t*a[i]+3*(1-t)*t*t*b[i]+t**3*q[i] for i in range(2))


def _cross(a,b,c): return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _intersect(a,b,c,d):
    def on(p,q,r): return (min(p[0],q[0])-1e-9 <= r[0] <= max(p[0],q[0])+1e-9 and min(p[1],q[1])-1e-9 <= r[1] <= max(p[1],q[1])+1e-9)
    u,v,w,z=_cross(a,b,c),_cross(a,b,d),_cross(c,d,a),_cross(c,d,b)
    return ((u>0>v or v>0>u) and (w>0>z or z>0>w) or
            abs(u)<1e-9 and on(a,b,c) or abs(v)<1e-9 and on(a,b,d) or
            abs(w)<1e-9 and on(c,d,a) or abs(z)<1e-9 and on(c,d,b))


def validate(document):
    """Report invalid schema, geometry and seam ratios; never imply cut readiness.

    Ratios are length(edge_a) / length(edge_b). Tolerance expands the allowed
    interval in absolute mm, rather than incorrectly using mm as a ratio.
    Curve intersections use sampled polylines, not an exact intersection proof.
    """
    result={'status':'FAIL', 'draft_status':DRAFT_STATUS, 'schema_errors':[], 'pieces':[], 'seams':[],
            'warnings':['No physical sample approval; grain, notches, fit and construction are not proven.',
                        'Self-intersection detection samples cubic curves; it is not an exact intersection proof.']}
    errors=sorted(_VALIDATOR.iter_errors(document), key=lambda e: tuple(map(str,e.absolute_path)))
    result['schema_errors']=[{'path':'/'.join(map(str,e.absolute_path)), 'message':e.message} for e in errors]
    if result['schema_errors']: return result
    if not _finite(document):
        result['schema_errors'].append({'path':'', 'message':'All numeric values must be finite.'}); return result
    edge_map={}; edge_geometry={}; ids=set(); bad=False
    for piece in document['pieces']:
        faults=[]; pid=piece['id']; boundaries=piece['seamline']; points=[]; edge_ids=set()
        if pid in ids: faults.append('duplicate piece ID')
        ids.add(pid)
        for i,edge in enumerate(boundaries):
            if edge['id'] in edge_ids: faults.append('duplicate edge ID: '+edge['id'])
            edge_ids.add(edge['id'])
            if math.dist(edge['end'],boundaries[(i+1)%len(boundaries)]['start']) > 1e-7: faults.append('seamline is open or disconnected')
            try:
                length=edge_length(edge)
                if not math.isfinite(length) or length <= 1e-7: faults.append('zero or invalid edge length: '+edge['id'])
                edge_map[(pid,edge['id'])]=length
                edge_geometry[(pid,edge['id'])]=edge
            except (ValueError, OverflowError): faults.append('failed to calculate length: '+edge['id'])
            count=32 if edge['kind']=='cubic' else 1
            points.extend(_point(edge,t/count) for t in range(count))
        if len(points)>2048:
            faults.append('too many points for geometry check')
        elif len(points)>=3:
            area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1]))
            if abs(area)<1e-7: faults.append('seamline has zero area')
            for i in range(len(points)):
                if any(_intersect(points[i],points[(i+1)%len(points)],points[j],points[(j+1)%len(points)])
                       for j in range(i+1,len(points)) if j != i+1 and not (i==0 and j==len(points)-1)):
                    faults.append('seamline self-intersects (sampled)'); break
        for notch in piece['notches']:
            if notch['edge'] not in edge_ids: faults.append('notch references unknown edge: '+notch['edge'])
        if math.dist(*piece['grainline']) <= 1e-7: faults.append('grainline has zero length')
        if document['metadata']['fabric_map'][piece['fabric_role']] is None: faults.append('fabric role has no assigned material')
        result['pieces'].append({'id':pid,'status':'FAIL' if faults else 'PASS','errors':faults})
        bad |= bool(faults)
    seam_ids=set(); used=set()
    for seam in document['seam_graph']:
        problems=[]; lengths=[]
        if seam['id'] in seam_ids: problems.append('duplicate seam ID')
        seam_ids.add(seam['id'])
        if seam['expected_ratio_min'] > seam['expected_ratio_max']: problems.append('ratio interval is inverted')
        for side in ('edge_a','edge_b'):
            total=0; previous_piece=None; previous_end=None
            for ref in seam[side]:
                key=(ref['piece'],ref['edge'])
                if key not in edge_map: problems.append(f'unknown edge {key}')
                elif key in used: problems.append(f'edge reused {key}')
                else:
                    total+=edge_map[key]; used.add(key)
                    edge=edge_geometry[key]
                    start,end=(edge['end'],edge['start']) if ref.get('reversed',False) else (edge['start'],edge['end'])
                    if previous_piece == ref['piece'] and math.dist(previous_end,start)>1e-7:
                        problems.append(f'disconnected seam chain at {key}')
                    previous_piece,previous_end=ref['piece'],end
            lengths.append(total)
        a,b=lengths
        if b <= 1e-7 or a <= 1e-7: problems.append('seam side has no measurable length')
        ratio=a/b if b > 1e-7 else None
        if ratio is not None and not (seam['expected_ratio_min']*b-seam['tolerance_mm'] <= a <= seam['expected_ratio_max']*b+seam['tolerance_mm']):
            problems.append('seam ratio outside allowed interval and tolerance')
        result['seams'].append({'id':seam['id'],'status':'FAIL' if problems else 'PASS', 'length_a_mm':a, 'length_b_mm':b,'ratio_a_over_b':ratio,'errors':problems})
        bad |= bool(problems)
    if not result['seams']: result['warnings'].append('No seam graph is recorded; sewing compatibility is not checked.')
    result['status']='FAIL' if bad else 'WARN' if not result['seams'] else 'PASS'
    return result
