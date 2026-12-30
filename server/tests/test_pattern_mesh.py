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


def test_interior_refinement_is_conforming_and_preserves_seams():
    from collections import Counter
    from fitme.garment.pattern_mesh import refine_interior

    a = panel('front', [(0., 0.), (200., 0.), (200., 200.), (0., 200.)])
    b = replace(a, id='back')
    p = Pattern((a, b), (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '3', True),)),))
    original = mesh_pattern(p, spacing_mm=40)
    mesh = refine_interior(original, max_edge_mm=40)
    assert len(mesh.vertices) > len(original.vertices)
    assert np.array_equal(mesh.sewing_edges, original.sewing_edges)
    assert mesh.sewing_ids == original.sewing_ids
    counts = Counter(tuple(sorted((int(a), int(b)))) for face in mesh.triangles
                     for a, b in zip(face, np.roll(face, -1), strict=True))
    assert max(counts.values()) <= 2
    for (a, b), count in counts.items():
        if count == 2:
            assert np.linalg.norm(mesh.vertices[a]-mesh.vertices[b]) <= .040000001
    xy = mesh.vertices[mesh.triangles]
    cross = ((xy[:, 1, 0]-xy[:, 0, 0])*(xy[:, 2, 1]-xy[:, 0, 1]) -
             (xy[:, 1, 1]-xy[:, 0, 1])*(xy[:, 2, 0]-xy[:, 0, 0]))
    assert np.all(cross > 0)
    assert cross.sum()/2 == pytest.approx(.08)


def test_refinement_rejects_invalid_settings():
    from fitme.garment.pattern_mesh import refine_interior
    a = panel('a', [(0., 0.), (10., 0.), (10., 10.), (0., 10.)])
    b = replace(a, id='b')
    p = Pattern((a, b), (Seam('side', (EdgeRef('a', '0'),), (EdgeRef('b', '0'),)),))
    m = mesh_pattern(p)
    with pytest.raises(ValueError, match='max_edge'):
        refine_interior(m, max_edge_mm=0)
    with pytest.raises(ValueError, match='max_rounds'):
        refine_interior(m, max_rounds=0)


def test_rigid_panel_placement_preserves_dimensions_and_seam_ids():
    from fitme.garment.pattern_mesh import place_panels, refine_interior
    a = panel('front', [(0., 0.), (100., 0.), (100., 100.), (0., 100.)])
    b = replace(a, id='back')
    p = Pattern((a, b), (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '3', True),)),))
    m = refine_interior(mesh_pattern(p, 25), 25)
    positions = place_panels(m, {'front': ((0, 0, 1), (1, 0, 0), (0, 0, 1)),
                                 'back': ((0, .3, 1), (1, 0, 0), (0, 0, 1))})
    assert positions.shape == (len(m.vertices), 3)
    for face in m.triangles:
        a, b = face[:2]
        assert np.linalg.norm(positions[a]-positions[b]) == pytest.approx(
            np.linalg.norm(m.vertices[a]-m.vertices[b]))
    assert np.allclose(np.linalg.norm(positions[m.sewing_edges[:, 0]] - positions[m.sewing_edges[:, 1]], axis=1),
                       np.hypot(.1, .3))
    with pytest.raises(ValueError, match='placement'):
        place_panels(m, {'front': ((0, 0, 0), (1, 0, 0), (0, 1, 0))})
    with pytest.raises(ValueError, match='orthonormal'):
        place_panels(m, {'front': ((0, 0, 0), (2, 0, 0), (0, 1, 0)),
                         'back': ((0, 0, 0), (1, 0, 0), (0, 1, 0))})


def test_improved_reference_dress_mesh_refines_without_losing_seams():
    import json
    from collections import Counter
    from pathlib import Path
    from fitme.garment.garmentcode_reference import import_reference
    from fitme.garment.pattern_mesh import improve_triangulation, refine_interior

    path = Path(__file__).parent / 'fixtures/garmentcode/dress_pencil_specification.json'
    original_pattern = import_reference(json.loads(path.read_text()))
    # Test-only ease assumptions; these do not establish actual sewing design.
    rows = original_pattern.check()['seams']
    assumed = replace(original_pattern, seams=tuple(
        replace(seam, intended_ease_mm=row['difference_mm'])
        for seam, row in zip(original_pattern.seams, rows, strict=True)))
    coarse = mesh_pattern(assumed, 30, .01)
    improved = improve_triangulation(coarse)
    refined = refine_interior(improved, 40)
    assert len(refined.triangles) > len(coarse.triangles)
    assert np.array_equal(refined.sewing_edges, coarse.sewing_edges)
    assert refined.sewing_ids == coarse.sewing_ids
    assert np.allclose(refined.vertices[:len(coarse.vertices)], coarse.vertices)
    def boundaries(m):
        edges = Counter(tuple(sorted((int(a), int(b)))) for f in m.triangles
                        for a, b in zip(f, np.roll(f, -1), strict=True))
        assert max(edges.values()) <= 2
        return {e for e, n in edges.items() if n == 1}
    assert boundaries(refined) == boundaries(coarse)
    def area_by_panel(m):
        result = {}
        for f, name in zip(m.triangles, m.triangle_panels, strict=True):
            a, b, c = m.vertices[f]
            signed = (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
            result[name] = result.get(name, 0) + abs(signed)/2
        return result
    assert area_by_panel(refined) == pytest.approx(area_by_panel(coarse), abs=1e-10)
    assert set(refined.triangle_panels) == {p.id for p in original_pattern.panels}


def test_improve_triangulation_rejects_invalid_limit():
    from fitme.garment.pattern_mesh import improve_triangulation
    a = panel('a', [(0., 0.), (10., 0.), (10., 10.), (0., 10.)])
    b = replace(a, id='b')
    p = Pattern((a, b), (Seam('side', (EdgeRef('a', '0'),), (EdgeRef('b', '0'),)),))
    with pytest.raises(ValueError, match='max_flips'):
        improve_triangulation(mesh_pattern(p), max_flips=0)


def test_pattern_mesh_converts_to_existing_cloth_and_roundtrips(tmp_path):
    from fitme.garment.mesh import Cloth
    from fitme.garment.pattern_mesh import to_cloth
    from fitme.garment.drawing import outline
    a = panel('front', [(0., 0.), (100., 0.), (100., 100.), (0., 100.)])
    b = replace(a, id='back')
    p = Pattern((a, b), (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '3', True),)),))
    mesh = mesh_pattern(p, 25)
    placed = {'front': ((0, 0, 1), (1, 0, 0), (0, 0, 1)),
              'back': ((0, .3, 1), (1, 0, 0), (0, 0, 1))}
    cloth = to_cloth(mesh, placed)
    assert len(cloth.faces) == 3*len(mesh.triangles)
    assert cloth.panels == ['front', 'back']
    assert np.array_equal(cloth.sewing_edges, mesh.sewing_edges)
    assert len(outline(cloth.flat[cloth.panel == 0])) == 1
    xy = cloth.flat
    signed = np.sum(xy[:, :, 0]*np.roll(xy[:, :, 1], -1, axis=1) -
                    xy[:, :, 1]*np.roll(xy[:, :, 0], -1, axis=1), axis=1)/2
    assert np.abs(signed).sum() == pytest.approx(.02)
    path = tmp_path/'pattern.npz'
    cloth.save(path)
    loaded = Cloth.load(path)
    assert np.array_equal(loaded.sewing_edges, cloth.sewing_edges)
    assert np.allclose(loaded.rest, cloth.rest)
    assert np.allclose(loaded.flat, cloth.flat)


def test_cloth_sewing_edges_are_validated_as_loose_constraints(tmp_path):
    from fitme.garment.mesh import Cloth, validate_sewing_edges
    from fitme.garment.pattern_mesh import to_cloth
    a = panel('front', [(0., 0.), (100., 0.), (100., 100.), (0., 100.)])
    b = replace(a, id='back')
    p = Pattern((a, b), (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '3', True),)),))
    mesh = mesh_pattern(p, 25)
    placements = {'front': ((0, 0, 1), (1, 0, 0), (0, 0, 1)),
                  'back': ((0, .3, 1), (1, 0, 0), (0, 0, 1))}
    cloth = to_cloth(mesh, placements)
    expected = np.unique(np.sort(mesh.sewing_edges, axis=1), axis=0)
    assert np.array_equal(validate_sewing_edges(cloth), expected)
    path = tmp_path / 'cloth.npz'
    cloth.save(path)
    assert np.array_equal(validate_sewing_edges(Cloth.load(path)), expected)
    cloth.sewing_edges = np.array([[0, 0]])
    with pytest.raises(ValueError, match='invalid vertex'):
        validate_sewing_edges(cloth)
    cloth.sewing_edges = cloth.edges[:1]
    with pytest.raises(ValueError, match='surface face'):
        validate_sewing_edges(cloth)
    cloth.sewing_edges = np.array([[0., 1.]])
    with pytest.raises(ValueError, match='integer array'):
        validate_sewing_edges(cloth)


def test_legacy_cloth_files_without_sewing_edges_still_load(tmp_path):
    from fitme.garment.mesh import Cloth, validate_sewing_edges
    a = panel('front', [(0., 0.), (100., 0.), (100., 100.), (0., 100.)])
    b = replace(a, id='back')
    p = Pattern((a, b), (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '3', True),)),))
    from fitme.garment.pattern_mesh import to_cloth
    m = mesh_pattern(p, 25)
    cloth = to_cloth(m, {'front': ((0, 0, 1), (1, 0, 0), (0, 0, 1)),
                         'back': ((0, .3, 1), (1, 0, 0), (0, 0, 1))})
    modern, legacy = tmp_path/'modern.npz', tmp_path/'legacy.npz'
    cloth.save(modern)
    with np.load(modern, allow_pickle=False) as data:
        np.savez(legacy, **{k: data[k] for k in data.files if k != 'sewing_edges'})
    loaded = Cloth.load(legacy)
    assert validate_sewing_edges(loaded).shape == (0, 2)
    assert np.array_equal(loaded.faces, cloth.faces)


def test_converted_pattern_mesh_runs_existing_surface_refinement():
    from fitme.garment.pattern_mesh import to_cloth
    from fitme.garment.surface import refine, frames
    a = panel('front', [(0., 0.), (100., 0.), (100., 100.), (0., 100.)])
    b = replace(a, id='back')
    p = Pattern((a, b), (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '3', True),)),))
    mesh = mesh_pattern(p, 25)
    cloth = to_cloth(mesh, {'front': ((0, 0, 1), (1, 0, 0), (0, 0, 1)),
                            'back': ((0, .3, 1), (1, 0, 0), (0, 0, 1))})
    fine, mix = refine(cloth)
    assert fine.faces.shape == (len(cloth.faces)*4, 4)
    assert np.isfinite(fine.rest).all()
    assert np.isfinite(frames(fine, fine.rest)).all()
    assert np.allclose(mix @ cloth.rest, fine.rest)
