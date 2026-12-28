"""Procedural block generator: geometry must be sane *before* it reaches CAD."""

from __future__ import annotations

import math

import pytest

from pipeline.cad import blocks, geom
from pipeline.cad.svg import Pattern
from tests.conftest import make_spec


@pytest.mark.parametrize(
    "overrides,expected_panels",
    [
        ({"category": "shirt", "sleeve": "long"}, {"front_bodice", "back_bodice", "sleeve_l", "sleeve_r"}),
        ({"category": "tee", "sleeve": "short"}, {"front_bodice", "back_bodice", "sleeve_l", "sleeve_r"}),
        ({"category": "dress", "sleeve": "sleeveless"}, {"front_bodice", "back_bodice"}),
        ({"category": "skirt"}, {"front_skirt", "back_skirt"}),
        ({"category": "trousers"}, {"front_leg", "back_leg"}),
    ],
)
def test_panel_sets(overrides, expected_panels):
    pattern, _seams = blocks.build_block(make_spec(**overrides))
    assert set(pattern.panels) == expected_panels


@pytest.mark.parametrize("category", ["shirt", "dress", "skirt", "trousers", "coat", "hoodie"])
def test_panels_are_closed_and_simple(category):
    pattern, _ = blocks.build_block(make_spec(category=category))
    for panel_id, panel in pattern.panels.items():
        points = panel.points()
        assert math.dist(points[0], points[-1]) < 1e-6, f"{panel_id} outline is not closed"
        assert not geom.self_intersects(points), f"{panel_id} outline self-intersects"
        assert abs(geom.polygon_area(points)) > 50, f"{panel_id} is implausibly small"
        for first, second in zip(panel.edges, panel.edges[1:]):
            assert math.dist(first.end, second.start) < 1e-9, f"{panel_id} edge chain has a gap"


def test_seams_match_declared_ease(spec):
    pattern, seams = blocks.build_block(spec)
    assert seams
    for seam in seams:
        panel_a, edge_a = seam.edge_a.split(":")
        panel_b, edge_b = seam.edge_b.split(":")
        length_a = geom.arc_length(pattern.panels[panel_a].points_of_edge(edge_a))
        length_b = geom.arc_length(pattern.panels[panel_b].points_of_edge(edge_b))
        delta_mm = abs(length_a - length_b) * 10
        assert delta_mm <= seam.ease_mm + 0.5, f"{seam.edge_a} vs {seam.edge_b}: {delta_mm:.2f} mm"


def test_sleeve_cap_ease_is_realistic(spec):
    _pattern, seams = blocks.build_block(spec)
    cap_seams = [s for s in seams if "sleeve" in s.edge_a or "sleeve" in s.edge_b]
    assert cap_seams
    for seam in cap_seams:
        if seam.note.startswith("front armhole") or seam.note.startswith("back armhole"):
            assert 2.0 <= seam.ease_mm <= 40.0, f"cap ease {seam.ease_mm} mm is out of range"


def test_shoulder_and_side_seams_have_no_ease(spec):
    _pattern, seams = blocks.build_block(spec)
    for seam in seams:
        if seam.note in {"shoulder", "side seam", "underarm", "outseam", "inseam"}:
            assert seam.ease_mm == 0.0


def test_svg_roundtrip_preserves_lengths(spec, tmp_path):
    pattern, seams = blocks.build_block(spec)
    path = pattern.write_svg(tmp_path / "panels.svg")
    parsed = Pattern.load(path)
    assert set(parsed.panels) == set(pattern.panels)
    for seam in seams:
        panel_a, edge_a = seam.edge_a.split(":")
        panel_b, edge_b = seam.edge_b.split(":")
        original = geom.arc_length(pattern.panels[panel_a].points_of_edge(edge_a))
        reloaded = parsed.edge(f"{panel_a}:{edge_a}").length()
        assert original == pytest.approx(reloaded, abs=0.01)
        assert parsed.panels[panel_b].closed


def test_length_spec_is_respected():
    pattern, _ = blocks.build_block(make_spec(category="shirt", length="80cm"))
    assert pattern.panels["front_bodice"].bbox()[3] == pytest.approx(80.0, abs=0.5)


def test_sleeveless_has_no_sleeves():
    pattern, seams = blocks.build_block(make_spec(sleeve="sleeveless"))
    assert not [pid for pid in pattern.panels if pid.startswith("sleeve")]
    assert all("sleeve" not in seam.edge_b for seam in seams)
    assert any("binding" in note for note in pattern.notes)


def test_short_sleeve_is_shorter_than_long_sleeve():
    short, _ = blocks.build_block(make_spec(sleeve="short"))
    long, _ = blocks.build_block(make_spec(sleeve="long"))
    short_height = short.panels["sleeve_l"].bbox()[3]
    long_height = long.panels["sleeve_l"].bbox()[3]
    assert short_height < long_height


def test_ease_changes_panel_width():
    slim, _ = blocks.build_block(make_spec(ease_cm={"chest": 2, "waist": 2, "hip": 2}))
    loose, _ = blocks.build_block(make_spec(ease_cm={"chest": 20, "waist": 20, "hip": 20}))
    assert loose.panels["front_bodice"].bbox()[2] > slim.panels["front_bodice"].bbox()[2]


def test_stitch_graph_matches_seams(spec):
    pattern, seams = blocks.build_block(spec)
    graph = pattern.stitch_graph([(s.edge_a, s.edge_b) for s in seams])
    assert len(graph.pairs) == len(seams)
    known = {f"{pid}:{eid}" for pid, panel in pattern.panels.items() for eid in panel.edge_ids()}
    assert graph.edges() <= known
