"""Experimental import of a restricted GarmentCode reference specification.

Geometry and stitch identities only; placement, easing and simulation are not
inferred. Do not use this reference importer as a production fitting pipeline.
"""
from math import isfinite

from fitme.garment.pattern2d import Edge, EdgeRef, Panel, Pattern, Seam


def import_reference(data: dict) -> Pattern:
    """Import explicit panel outlines and two-edge stitches, converting to mm.

    Reversed stitch direction and intended ease are not encoded by this adapter.
    Imported seam residuals are therefore *raw differences*, not correctness.
    """
    props = data['properties']
    units = props['units_in_meter']
    if not isinstance(units, (float, int)) or not isfinite(units) or units <= 0:
        raise ValueError('invalid units_in_meter')
    if props['curvature_coords'] != 'relative':
        raise ValueError('only relative control points supported')
    scale = 1000 / units
    panels = []
    for name, source in data['pattern']['panels'].items():
        vertices = [tuple(float(v) * scale for v in point) for point in source['vertices']]
        edges = []
        for i, raw in enumerate(source['edges']):
            start, end = (vertices[index] for index in raw['endpoints'])
            controls = None
            curvature = raw.get('curvature')
            if curvature is not None:
                if not isinstance(curvature, dict) or curvature.get('type') not in ('quadratic', 'cubic'):
                    raise ValueError('unsupported curve')
                count = 1 if curvature['type'] == 'quadratic' else 2
                if len(curvature['params']) != count:
                    raise ValueError('invalid curve controls')
                dx, dy = end[0]-start[0], end[1]-start[1]
                points = [(start[0]+u*dx-v*dy, start[1]+u*dy+v*dx)
                          for u, v in curvature['params']]
                if count == 1:
                    q = points[0]
                    controls = (tuple(start[j]+2*(q[j]-start[j])/3 for j in range(2)),
                                tuple(end[j]+2*(q[j]-end[j])/3 for j in range(2)))
                else:
                    controls = tuple(points)
            edges.append(Edge(str(i), start, end, controls))
        panels.append(Panel(name, tuple(edges)))
    seams = []
    for i, stitch in enumerate(data['pattern']['stitches']):
        if len(stitch) != 2 or any(set(ref) != {'panel', 'edge'} for ref in stitch):
            raise ValueError('unsupported stitch metadata')
        a, b = (EdgeRef(ref['panel'], str(ref['edge'])) for ref in stitch)
        seams.append(Seam(str(i), (a,), (b,)))
    return Pattern(tuple(panels), tuple(seams))
