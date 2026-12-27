from dataclasses import replace
import pytest

from fitme.garment.pattern2d import Edge, EdgeRef, Panel, Pattern, Seam
from fitme.garment.stitch_plan import make_stitch_plan


def rectangle(name, w, h):
    p = [(0., 0.), (w, 0.), (w, h), (0., h)]
    return Panel(name, tuple(Edge(str(i), p[i], p[(i+1)%4]) for i in range(4)))


def pair_pattern(length=100., reverse=True, ease=0.):
    a, b = rectangle('front', 50., 100.), rectangle('back', 50., length)
    seam = Seam('side', (EdgeRef('front', '1'),), (EdgeRef('back', '1', reverse),), ease)
    return Pattern((a, b), (seam,))


def test_explicit_seam_drives_paired_points_and_direction():
    plan = make_stitch_plan(pair_pattern(), spacing_mm=25)
    assert len(plan) == 5
    assert [p.first.xy_mm[1] for p in plan] == pytest.approx([0, 25, 50, 75, 100])
    assert [p.second.xy_mm[1] for p in plan] == pytest.approx([100, 75, 50, 25, 0])
    forward = make_stitch_plan(pair_pattern(reverse=False), spacing_mm=25)
    assert [p.second.xy_mm[1] for p in forward] == pytest.approx([0, 25, 50, 75, 100])


def test_ease_must_be_explicit_and_edits_change_constraints():
    with pytest.raises(ValueError, match='mismatch'):
        make_stitch_plan(pair_pattern(length=110))
    plan = make_stitch_plan(pair_pattern(length=110, ease=-10), spacing_mm=25)
    assert plan[0].second.xy_mm[1] == pytest.approx(110)
    assert plan[-1].second.xy_mm[1] == pytest.approx(0)
    with pytest.raises(ValueError, match='no explicit seams'):
        make_stitch_plan(replace(pair_pattern(), seams=()))


def test_curve_samples_follow_arc_length_not_parameter():
    front = rectangle('front', 100., 100.)
    edge = Edge('0', (0., 0.), (100., 0.), ((0., 0.), (0., 0.)))
    front = replace(front, edges=(edge, *front.edges[1:]))
    back = rectangle('back', 100., 100.)
    pattern = Pattern((front, back), (Seam('hem', (EdgeRef('front', '0'),), (EdgeRef('back', '0'),)),))
    result = make_stitch_plan(pattern, spacing_mm=25)
    assert [p.first.xy_mm[0] for p in result] == pytest.approx([0, 25, 50, 75, 100], abs=0.0001)
    assert result[2].first.t != pytest.approx(.5)
