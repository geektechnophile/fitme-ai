import json
from pathlib import Path
from copy import deepcopy

import pytest
from fitme.garment.garmentcode_reference import import_reference


FIXTURE = Path(__file__).parent / 'fixtures/garmentcode/dress_pencil_specification.json'


def test_dress_reference_geometry_and_explicit_stitches():
    data = json.loads(FIXTURE.read_text())
    pattern = import_reference(data)
    assert len(pattern.panels) == 6
    assert len(pattern.seams) == 23
    result = pattern.check()
    assert len(result['seams']) == 23
    panel = pattern.panels[0]
    upstream = data['pattern']['panels'][panel.id]
    assert panel.edges[0].start == pytest.approx([x * 10 for x in upstream['vertices'][0]])
    # Quadratic control converted to an equivalent cubic without changing shape.
    edge = panel.edges[0]
    u, v = upstream['edges'][0]['curvature']['params'][0]
    dx, dy = edge.end[0]-edge.start[0], edge.end[1]-edge.start[1]
    q = (edge.start[0] + u*dx - v*dy, edge.start[1] + u*dy + v*dx)
    assert edge.controls[0] == pytest.approx(tuple(edge.start[i]+2*(q[i]-edge.start[i])/3 for i in range(2)))
    first = data['pattern']['stitches'][0]
    assert (pattern.seams[0].first[0].panel, pattern.seams[0].first[0].edge) == (first[0]['panel'], str(first[0]['edge']))
    assert (pattern.seams[0].second[0].panel, pattern.seams[0].second[0].edge) == (first[1]['panel'], str(first[1]['edge']))


def test_import_rejects_unsupported_stitch_and_curve():
    data = json.loads(FIXTURE.read_text())
    bad = deepcopy(data)
    bad['pattern']['stitches'][0].append({'orientation': 'unknown'})
    with pytest.raises(ValueError, match='stitch'):
        import_reference(bad)
    bad = deepcopy(data)
    bad['pattern']['panels']['skirt_back']['edges'][0]['curvature']['type'] = 'circle'
    with pytest.raises(ValueError, match='curve'):
        import_reference(bad)


def test_all_reference_edges_and_stitches_round_trip():
    import numpy as np
    from fitme.garment.pattern2d import Pattern

    data = json.loads(FIXTURE.read_text())
    pattern = import_reference(data)
    assert Pattern.from_json(pattern.to_json()) == pattern
    panel_map = {p.id: p for p in pattern.panels}
    for name, source in data['pattern']['panels'].items():
        for i, original in enumerate(source['edges']):
            edge = panel_map[name].edges[i]
            start, end = (np.asarray(source['vertices'][j], dtype=float)*10 for j in original['endpoints'])
            curve = original.get('curvature')
            if curve is None:
                expected = np.linalg.norm(end-start)
            else:
                d = end-start
                cps = [start + u*d + v*np.array([-d[1], d[0]]) for u, v in curve['params']]
                t = np.linspace(0, 1, 10001)[:, None]
                if curve['type'] == 'quadratic':
                    points = (1-t)**2*start + 2*(1-t)*t*cps[0] + t**2*end
                else:
                    points = (1-t)**3*start + 3*(1-t)**2*t*cps[0] + 3*(1-t)*t**2*cps[1] + t**3*end
                expected = np.linalg.norm(np.diff(points, axis=0), axis=1).sum()
            assert edge.length == pytest.approx(expected, abs=0.0001)
    for seam, original in zip(pattern.seams, data['pattern']['stitches'], strict=True):
        for refs, ref in zip((seam.first, seam.second), original, strict=True):
            assert (refs[0].panel, refs[0].edge) == (ref['panel'], str(ref['edge']))
