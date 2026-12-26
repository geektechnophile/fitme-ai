import math

import pytest

from fitme.garment.pattern2d import Edge, EdgeRef, Panel, Pattern, Seam


def rectangle(name, width=100.0, height=200.0):
    points = ((0, 0), (width, 0), (width, height), (0, height))
    return Panel(name, tuple(Edge(str(i), points[i], points[(i+1) % 4]) for i in range(4)))


def pattern(height=200.0, ease=0.0):
    return Pattern((rectangle('front'), rectangle('back', height=height)),
                   (Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '1', True),), ease),))


def test_seam_measurement_and_intentional_ease():
    p = pattern(height=198.0)
    seam = p.check()['seams'][0]
    assert seam['first_mm'] == 200 and seam['second_mm'] == 198
    assert seam['residual_mm'] == 2 and not seam['within_tolerance']
    seam = pattern(height=198.0, ease=2.0).check()['seams'][0]
    assert seam['residual_mm'] == 0 and seam['within_tolerance']
    assert not Pattern((rectangle('front'),), ()).check()['all_seams_within_tolerance']


def test_multi_segment_seam_is_compared_as_a_whole():
    a = Panel('front', (Edge('a', (0, 0), (30, 0)), Edge('b', (30, 0), (100, 0)),
                        Edge('c', (100, 0), (100, 10)), Edge('d', (100, 10), (0, 10)),
                        Edge('e', (0, 10), (0, 0))))
    p = Pattern((a, rectangle('back')), (Seam('seam', (EdgeRef('front', 'a'), EdgeRef('front', 'b')),
                                               (EdgeRef('back', '0', True),)),))
    assert p.check()['seams'][0]['within_tolerance']


def test_edit_moves_linked_endpoint_and_recalculates_without_mutating_original():
    original = pattern()
    updated = original.move_vertex('back', '2', (100, 198))
    assert original.panels[1].edges[1].end == (100, 200)
    assert updated.panels[1].edges[1].end == updated.panels[1].edges[2].start == (100, 198)
    assert updated.check()['seams'][0]['residual_mm'] == 2
    with pytest.raises(ValueError):
        original.move_vertex('back', '2', (math.nan, 0))
    with pytest.raises(ValueError):
        original.move_vertex('back', '2', (100, 0))


def test_bad_topology_or_sewing_is_not_silently_accepted():
    with pytest.raises(ValueError, match='not closed'):
        Pattern((Panel('a', (Edge('1', (0, 0), (1, 0)), Edge('2', (1, 1), (0, 1)),
                             Edge('3', (0, 1), (0, 0)))),), ()).check()
    with pytest.raises(ValueError, match='unknown edge'):
        Pattern((rectangle('a'),), (Seam('x', (EdgeRef('a', '0'),), (EdgeRef('missing', '1'),)),)).check()
    with pytest.raises(ValueError, match='sewn more than once'):
        Pattern((rectangle('a'),), (Seam('x', (EdgeRef('a', '0'),), (EdgeRef('a', '0'),)),)).check()
    with pytest.raises(ValueError, match='self-intersects|zero area'):
        bad = Panel('a', (Edge('1', (0, 0), (2, 2)), Edge('2', (2, 2), (0, 2)),
                          Edge('3', (0, 2), (2, 0)), Edge('4', (2, 0), (0, 0))))
        Pattern((bad,), ()).check()
    with pytest.raises(ValueError):
        pattern().check(float('nan'))


def curved_panel(name):
    # x=100t, y=100t². Exact length is integral 100*sqrt(1+4t²) dt.
    return Panel(name, (
        Edge('curve', (0, 0), (100, 100), ((100/3, 0), (200/3, 100/3))),
        Edge('top', (100, 100), (0, 100)), Edge('side', (0, 100), (0, 0))))


def test_cubic_length_against_analytic_parabola_and_edit_keeps_tangents():
    p = Pattern((curved_panel('front'),), ())
    expected = 50*math.sqrt(5) + 25*math.asinh(2)
    assert p.panels[0].edges[0].length == pytest.approx(expected, abs=1e-6)
    p.check()
    edited = p.move_vertex('front', 'curve', (5, 3))
    assert edited.panels[0].edges[0].controls[0] == pytest.approx((100/3+5, 3))
    assert edited.panels[0].edges[-1].end == (5, 3)
    assert p.panels[0].edges[0].start == (0, 0)


def test_curve_seams_and_document_round_trip():
    p = Pattern((curved_panel('a'), curved_panel('b')),
                (Seam('curve-seam', (EdgeRef('a', 'curve'),),
                      (EdgeRef('b', 'curve', True),)),))
    result = Pattern.from_json(p.to_json())
    assert result == p
    assert result.check()['all_seams_within_tolerance']
    assert result.seams[0].second[0].reversed is True
    updated = result.move_vertex('b', 'top', (102, 100))
    assert updated.panels[1].edges[0].controls[1] == pytest.approx((200/3+2, 100/3))
    assert not updated.check(tolerance_mm=.001)['all_seams_within_tolerance']


def test_document_rejects_bad_units_schema_unknown_fields_and_nonfinite_data():
    import json

    original = json.loads(Pattern((curved_panel('a'),), ()).to_json())
    for key, value in [('units', 'inches'), ('schema', 'unsupported'), ('extra', 5)]:
        doc = dict(original)
        doc[key] = value
        with pytest.raises(ValueError):
            Pattern.from_json(json.dumps(doc))
    original['panels'][0]['edges'][0]['controls'][0][0] = float('nan')
    with pytest.raises(ValueError):
        Pattern.from_json(json.dumps(original))


def test_extract_existing_flat_panels_without_guessing_seams():
    import numpy as np
    from types import SimpleNamespace
    from fitme.garment.pattern2d import from_flat_cloth

    cloth = SimpleNamespace(panels=['front'], panel=np.array([0]),
                            flat=np.array([[[0, 0], [0.1, 0], [0.1, 0.2], [0, 0.2]]]))
    p = from_flat_cloth(cloth)
    assert len(p.panels) == 1 and p.panels[0].id == 'front'
    assert sorted(e.length for e in p.panels[0].edges) == [100, 100, 200, 200]
    assert not p.seams and not p.check()['all_seams_within_tolerance']
    assert Pattern.from_json(p.to_json()) == p


def test_extraction_rejects_disconnected_outlines():
    import numpy as np
    from types import SimpleNamespace
    from fitme.garment.pattern2d import from_flat_cloth

    cloth = SimpleNamespace(panels=['front'], panel=np.array([0, 0]),
        flat=np.array([[[0, 0], [1, 0], [1, 1], [0, 1]], [[2, 0], [3, 0], [3, 1], [2, 1]]]))
    with pytest.raises(ValueError, match='one closed outline'):
        from_flat_cloth(cloth)


def test_seam_segment_order_and_direction_must_be_contiguous():
    a, b = rectangle('a'), rectangle('b')
    bad = Pattern((a, b), (Seam('bad', (EdgeRef('a', '0'), EdgeRef('a', '2')),
                                     (EdgeRef('b', '0'),)),))
    with pytest.raises(ValueError, match='not connected'):
        bad.check()
    bad = Pattern((a, b), (Seam('bad', (EdgeRef('a', '0'), EdgeRef('a', '1', True)),
                                     (EdgeRef('b', '0'),)),))
    with pytest.raises(ValueError, match='sewing direction'):
        bad.check()


def test_cli_exports_saved_cloth(tmp_path):
    import subprocess
    import sys
    import numpy as np
    from fitme.garment.mesh import Cloth

    flat = np.array([[[0, 0], [0.1, 0], [0.1, 0.2], [0, 0.2]]])
    cloth = Cloth('example', np.array([[0, 1, 2, 3]]), np.array([0]), ['front'], flat,
                  np.zeros((4, 3)), np.zeros((4, 3)), np.zeros(4))
    source, target = tmp_path / 'cloth.npz', tmp_path / 'pattern.json'
    cloth.save(source)
    run = subprocess.run([sys.executable, '-m', 'fitme.garment.pattern2d', str(source), str(target)],
                         capture_output=True, text=True, check=True)
    assert '0 inferred seams' in run.stdout
    loaded = Pattern.from_json(target.read_text())
    assert loaded.panels[0].id == 'front' and not loaded.seams


def test_edit_curve_handle_rechecks_lengths_and_preserves_original():
    original = Pattern((curved_panel('front'), curved_panel('back')),
                       (Seam('curve', (EdgeRef('front', 'curve'),),
                             (EdgeRef('back', 'curve'),)),))
    updated = original.move_control('back', 'curve', 0, (40, 10))
    assert original.panels[1].edges[0].controls[0] == pytest.approx((100/3, 0))
    assert updated.panels[1].edges[0].controls[0] == (40, 10)
    assert not updated.check(tolerance_mm=.01)['all_seams_within_tolerance']
    assert Pattern.from_json(updated.to_json()) == updated
    for args in [('back', 'curve', 2, (1, 1)), ('back', 'top', 0, (1, 1)),
                 ('back', 'curve', 0, (float('nan'), 1)), ('missing', 'curve', 0, (1, 1))]:
        with pytest.raises(ValueError):
            original.move_control(*args)


def test_seams_can_be_added_replaced_and_removed_without_mutating_original():
    base = Pattern((rectangle('front'), rectangle('back', height=198)), ())
    seam = Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '1', True),))
    added = base.set_seam(seam)
    assert not base.seams and not added.check()['all_seams_within_tolerance']
    adjusted = added.set_seam(Seam('side', seam.first, seam.second, 2))
    assert adjusted.check()['all_seams_within_tolerance']
    assert Pattern.from_json(adjusted.to_json()) == adjusted
    assert not adjusted.remove_seam('side').seams
    with pytest.raises(ValueError, match='unknown seam'):
        base.remove_seam('side')
    with pytest.raises(ValueError, match='unknown edge'):
        added.set_seam(Seam('bad', (EdgeRef('x', '1'),), seam.second))
    with pytest.raises(ValueError, match='sewn more than once'):
        added.set_seam(Seam('duplicate', seam.first, seam.second))
    assert added.seams == (seam,)
