"""Compare explicit geometry against an independently generated dress reference."""
import json
from pathlib import Path

import pytest

from fitme.garment.pattern2d import Edge, EdgeRef, Panel, Pattern, Seam


REFERENCE = Path(__file__).parent / 'fixtures' / 'sophie-skirt-reference.json'


def test_freesewing_sophie_skirt_geometry_and_side_seam():
    data = json.loads(REFERENCE.read_text())
    assert data['units'] == 'mm'
    panels = []
    for name, source in data['panels'].items():
        edges = tuple(Edge(str(i), tuple(edge['start']), tuple(edge['end']),
                           tuple(map(tuple, edge['controls'])) if 'controls' in edge else None)
                      for i, edge in enumerate(source['edges']))
        panels.append(Panel(name, edges))
        # External library's own full seam path length, excluding the fold edge.
        assert sum(e.length for e in edges[:-1]) == pytest.approx(source['seamLengthMm'], abs=.05)
        assert edges[-1].length == pytest.approx(source['foldLengthMm'], abs=1e-8)
    # Operations 1..4 are the shared side, excluding hem, upper edge and fold.
    side = lambda name: tuple(EdgeRef(name, str(i)) for i in range(1, 5))
    pattern = Pattern(tuple(panels), (Seam('side', side('front'), side('back')),))
    assert pattern.check()['all_seams_within_tolerance']
    assert Pattern.from_json(pattern.to_json()) == pattern
    changed = pattern.move_vertex('back', '2', (280, 355))
    assert not changed.check(tolerance_mm=.01)['all_seams_within_tolerance']
