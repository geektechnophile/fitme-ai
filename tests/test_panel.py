from __future__ import annotations

import pytest
from shapely.geometry import Point

from pattern.geom import Cubic, Line, dist
from pattern.panel import EdgeContinuityError, Panel


def square_panel(sa: float = 10.0) -> Panel:
    pts = [(0, 0), (100, 0), (100, 60), (0, 60)]
    return Panel.from_points(
        "test", pts, ["a", "b", "c", "d"], sa={"a": sa, "b": sa, "c": sa, "d": sa}, default_sa=sa
    )


def test_continuity_error_is_loud():
    with pytest.raises(EdgeContinuityError):
        Panel(
            name="broken",
            edges=[Line((0, 0), (10, 0)), Line((20, 0), (20, 10)), Line((20, 10), (0, 0))],
            tags=["a", "b", "c"],
            sa={},
        )


def test_tag_count_must_match_edges():
    with pytest.raises(ValueError):
        Panel(name="x", edges=[Line((0, 0), (1, 0))], tags=["a", "b"], sa={})


def test_cut_line_contains_stitch_line():
    panel = square_panel(12.0)
    assert panel.cut_polygon().buffer(1e-6).contains(panel.stitch_polygon())


def test_sa_width_measured_per_edge():
    panel = Panel.from_points(
        "test",
        [(0, 0), (100, 0), (100, 60), (0, 60)],
        ["seam", "hem", "seam", "hem"],
        sa={"seam": 10.0, "hem": 30.0},
        default_sa=10.0,
    )
    cut = panel.cut_polygon().exterior
    p, _ = panel.point_at_arc_fraction("hem", 0.5)
    assert cut.distance(Point(p)) == pytest.approx(30.0, abs=1e-6)
    q, _ = panel.point_at_arc_fraction("seam", 0.5)
    assert cut.distance(Point(q)) == pytest.approx(10.0, abs=1e-6)


def test_zero_allowance_edge_sits_on_the_cut_line():
    panel = Panel.from_points(
        "fold",
        [(0, 0), (80, 0), (80, 50), (0, 50)],
        ["fold", "hem", "seam", "hem"],
        sa={"fold": 0.0, "hem": 20.0, "seam": 10.0},
        default_sa=10.0,
        on_fold=True,
    )
    p, _ = panel.point_at_arc_fraction("fold", 0.5)
    assert panel.cut_polygon().exterior.distance(Point(p)) == pytest.approx(0.0, abs=0.02)


def test_notch_sits_on_the_cut_line():
    panel = square_panel(10.0)
    panel.notch_specs = [("a", 0.5)]
    (start, end) = panel.notch_lines()[0]
    cut = panel.cut_polygon().exterior
    assert cut.distance(Point(start)) < 0.02
    assert dist(start, end) > 3.0


def test_grain_line_stays_inside_the_piece():
    panel = square_panel(10.0)
    a, b = panel.grain_line()
    poly = panel.cut_polygon()
    assert poly.contains(Point(a))
    assert poly.contains(Point(b))
    assert a[0] == pytest.approx(b[0])  # vertical grain


def test_duplicate_tags_are_summed():
    panel = Panel(
        name="dup",
        edges=[
            Line((0, 0), (40, 0)),
            Line((40, 0), (40, 30)),
            Line((40, 30), (0, 30)),
            Line((0, 30), (0, 0)),
        ],
        tags=["waist", "side", "waist", "side"],
        sa={},
    )
    assert panel.edge_length("waist") == pytest.approx(80.0)
    assert panel.edge_length("side") == pytest.approx(60.0)


def test_cubic_boundary_flattens_within_tolerance():
    panel = Panel(
        name="curved",
        edges=[
            Cubic((0, 0), (0, 80), (60, 120), (60, 0)),
            Line((60, 0), (0, 0)),
        ],
        tags=["curve", "chord"],
        sa={},
    )
    coarse = len(panel.boundary(0.5))
    fine = len(panel.boundary(0.01))
    assert fine > coarse
    assert panel.edge_length("curve") > panel.edge_length("chord")
