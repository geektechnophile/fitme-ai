"""Bridge validated documents to the existing experimental PatternMesh input.

No avatar placement, material assignment, integration in fitting or sewing
simulation is provided. Preserve the original JSON for its full metadata.
"""
from .validate import validate


def to_pattern2d(document):
    report=validate(document)
    if report['status'] != 'PASS':
        raise ValueError('pattern-first geometry and seam graph must pass validation')
    from fitme.garment.pattern2d import Edge, Panel, EdgeRef, Seam, Pattern
    panels=[]
    for piece in document['pieces']:
        edges=[]
        for edge in piece['seamline']:
            controls=tuple(tuple(p) for p in edge['controls']) if edge['kind']=='cubic' else None
            edges.append(Edge(edge['id'], tuple(edge['start']), tuple(edge['end']), controls))
        panels.append(Panel(piece['id'], tuple(edges)))
    by_id={s['id']:s for s in report['seams']}
    def refs(items): return tuple(EdgeRef(r['piece'],r['edge'],r.get('reversed',False)) for r in items)
    seams=[]
    for seam in document['seam_graph']:
        row=by_id[seam['id']]
        # Preserve the observed first-minus-second length as the initial ease.
        # This does not establish that the selected ease is appropriate.
        seams.append(Seam(seam['id'],refs(seam['edge_a']),refs(seam['edge_b']),
                          row['length_a_mm']-row['length_b_mm']))
    pattern=Pattern(tuple(panels),tuple(seams))
    pattern.check()
    return pattern
