from dataclasses import replace
import numpy as np
import pytest

from fitme.garment.pattern2d import Edge, EdgeRef, Panel, Pattern, Seam
from fitme.garment.pattern_mesh import mesh_pattern


def panel(name, coords):
    return Panel(name, tuple(Edge(str(i), coords[i], coords[(i+1)%len(coords)]) for i in range(len(coords))))


def test_panel_geometry_and_seams_generate_mesh_topology():
    a = panel('front', [(0., 0.), (100., 0.), (100., 100.), (0., 100.)])
    b = replace(a, id='back')
    p = Pattern((a, b), (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '3', True),)),))
    mesh = mesh_pattern(p, spacing_mm=25)
    assert set(mesh.triangle_panels) == {'front', 'back'}
    assert len(mesh.sewing_edges) == 5
    assert mesh.vertices[mesh.sewing_edges[:, 0], 0] == pytest.approx([.1]*5)
    assert mesh.vertices[mesh.sewing_edges[:, 1], 0] == pytest.approx([0]*5)
    assert mesh.vertices[mesh.sewing_edges[:, 0], 1] == pytest.approx([0, .025, .05, .075, .1])
    assert mesh.vertices[mesh.sewing_edges[:, 1], 1] == pytest.approx([0, .025, .05, .075, .1])
    xy = mesh.vertices[mesh.triangles]
    areas = np.abs(np.cross(xy[:, 1]-xy[:, 0], xy[:, 2]-xy[:, 0])) / 2
    assert areas.sum() == pytest.approx(.02)
    changed = p.move_vertex('front', '1', (120., 0.))
    # Changed side no longer matches: reject rather than silently sew.
    with pytest.raises(ValueError, match='mismatch'):
        mesh_pattern(changed, spacing_mm=25, tolerance_mm=.01)
    changed_seam = replace(p.seams[0], second=(EdgeRef('back', '3'),))
    changed_mesh = mesh_pattern(replace(p, seams=(changed_seam,)), spacing_mm=25)
    assert changed_mesh.vertices[changed_mesh.sewing_edges[0, 1], 1] == pytest.approx(.1)


def test_rejects_invalid_or_missing_seam():
    a = panel('front', [(0., 0.), (10., 0.), (10., 10.), (0., 10.)])
    with pytest.raises(ValueError, match='no explicit seams'):
        mesh_pattern(Pattern((a,), ()))
    with pytest.raises(ValueError, match='spacing'):
        mesh_pattern(Pattern((a,), ()), spacing_mm=0)


def test_public_dress_reference_meshes_with_explicit_test_only_assumptions():
    import json
    from pathlib import Path
    from fitme.garment.garmentcode_reference import import_reference

    path = Path(__file__).parent / 'fixtures/garmentcode/dress_pencil_specification.json'
    pattern = import_reference(json.loads(path.read_text()))
    report = pattern.check()
    # Synthetic test assumptions only: observed differences are NOT verified
    # intended ease and source sewing directions remain unknown.
    assumed = tuple(replace(seam, intended_ease_mm=result['difference_mm'])
                    for seam, result in zip(pattern.seams, report['seams'], strict=True))
    mesh = mesh_pattern(replace(pattern, seams=assumed), spacing_mm=30, tolerance_mm=.01)
    assert len(set(mesh.triangle_panels)) == 6
    assert set(mesh.sewing_ids) == {str(i) for i in range(23)}
    assert np.isfinite(mesh.vertices).all()
    assert np.all(mesh.sewing_edges[:, 0] != mesh.sewing_edges[:, 1])
    assert mesh.triangles.min() >= 0 and mesh.triangles.max() < len(mesh.vertices)
