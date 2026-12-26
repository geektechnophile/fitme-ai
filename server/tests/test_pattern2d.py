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
