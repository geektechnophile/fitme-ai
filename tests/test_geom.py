from __future__ import annotations

import math

import pytest

from pattern.drafter.geom import (
    Cubic,
    Line,
    dist,
    is_ccw,
    offset_polyline,
    polyline_length,
    signed_area,
    solve_monotonic,
)


def test_line_length():
    assert Line((0, 0), (3, 4)).length() == pytest.approx(5.0)


def test_cubic_length_matches_dense_sampling():
    c = Cubic((0, 0), (0, 120), (140, 160), (160, 0))
    dense = polyline_length(c.flatten(1e-6))
    assert c.length() == pytest.approx(dense, abs=1e-3)


def test_flattening_converges_to_the_analytic_length():
    c = Cubic((0, 0), (0, 120), (140, 160), (160, 0))
    coarse_gap = abs(polyline_length(c.flatten(0.05)) - c.length())
    fine_gap = abs(polyline_length(c.flatten(0.001)) - c.length())
    assert fine_gap < coarse_gap


def test_cubic_length_is_stable_under_subdivision_count():
    c = Cubic((0, 0), (0, 120), (140, 160), (160, 0))
    assert c.length(8) == pytest.approx(c.length(48), abs=1e-6)


def test_point_at_fraction_is_arc_length_based():
    c = Cubic((0, 0), (0, 200), (200, 200), (200, 0))
    p, _ = c.point_at_fraction(0.5)
    # midpoint of arc length must be the geometric apex, not the parameter midpoint
    assert p[0] == pytest.approx(100.0, abs=0.5)
    assert p[1] == pytest.approx(150.0, abs=1.0)


def test_split_preserves_length():
    c = Cubic((0, 0), (10, 80), (90, 80), (100, 0))
    a, b = c.split(0.37)
    assert a.length() + b.length() == pytest.approx(c.length(), abs=1e-9)


def test_rectangle_offset_is_exact():
    pts = [(0, 0), (100, 0), (100, 50), (0, 50)]
    assert is_ccw(pts)
    cut = offset_polyline(pts, [10, 10, 10, 10], True)
    assert abs(signed_area(cut)) == pytest.approx(120 * 70, abs=1e-9)


def test_per_edge_allowance_changes_the_cut_line():
    pts = [(0, 0), (100, 0), (100, 50), (0, 50)]
    cut = offset_polyline(pts, [10, 30, 10, 30], True)
    # bottom 10, right 30, top 10, left 30
    xs = [p[0] for p in cut]
    ys = [p[1] for p in cut]
    assert min(xs) == pytest.approx(-30)
    assert max(xs) == pytest.approx(130)
    assert min(ys) == pytest.approx(-10)
    assert max(ys) == pytest.approx(60)


def test_reflex_corner_offset_keeps_the_material():
    """Regression: clamping a reflex miter used to cut inside the stitch line."""
    # an L shape with a sharp inward notch
    pts = [(0, 0), (100, 0), (100, 40), (40, 40), (40, 100), (0, 100)]
    cut = offset_polyline(pts, [10] * 6, True)
    # every original vertex must be inside the offset polygon
    from shapely.geometry import Point, Polygon

    poly = Polygon(cut)
    assert poly.is_valid
    for p in pts:
        assert poly.contains(Point(p)), f"vertex {p} fell outside the cut line"


def test_miter_spike_is_clamped():
    # very acute corner: a spike would be ~10/sin(5deg) = 114 mm long
    pts = [(0, 0), (200, 0), (0, 12)]
    cut = offset_polyline(pts, [10, 10, 10], True, miter_limit=4.0)
    tip = max(cut, key=lambda p: p[1])
    assert dist(tip, (0, 12)) <= 4.0 * 10.0 + 1e-6


def test_solve_monotonic_hits_target():
    f = lambda x: 100.0 + 3.0 * x  # noqa: E731
    root = solve_monotonic(f, 160.0, 0.0, 100.0)
    assert f(root) == pytest.approx(160.0, abs=1e-6)


def test_solve_monotonic_rejects_unbracketed_target():
    with pytest.raises(ValueError):
        solve_monotonic(lambda x: x, 500.0, 0.0, 10.0)


def test_cubic_tangent_direction():
    c = Cubic((0, 0), (10, 0), (20, 10), (20, 20))
    t0 = c.tangent(0.0)
    assert math.degrees(math.atan2(t0[1], t0[0])) == pytest.approx(0.0, abs=1e-6)
