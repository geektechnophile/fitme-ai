"""panels_raw.svg parsing: units, orientation, edge chains, transforms."""

from __future__ import annotations

import math

import pytest

from pipeline.cad.svg import (
    Cubic,
    Pattern,
    SvgError,
    parse_path_data,
    parse_transform,
    split_ref,
)

SIMPLE = """<?xml version="1.0"?>
<svg xmlns="http://www.w3.org/2000/svg" width="40cm" height="30cm" viewBox="0 0 40 30"
     data-units="cm" data-origin="bottom-left">
  <g id="front" data-panel="1" data-cut="2">
    <path id="edge_1" d="M 0,20 L 10,20"/>
    <path id="edge_2" d="M 10,20 L 10,0"/>
    <path id="edge_3" d="M 10,0 L 0,0"/>
    <path id="edge_4" d="M 0,0 L 0,20"/>
  </g>
</svg>
"""


class TestPathParsing:
    def test_lines_and_curves(self):
        subpaths = parse_path_data("M 0,0 L 10,0 C 12,0 14,2 14,4 Z")
        assert len(subpaths) == 1
        curves = subpaths[0]
        assert len(curves) == 3  # line, cubic, closing line
        assert curves[0].p3 == (10.0, 0.0)
        assert curves[1].p3 == (14.0, 4.0)

    def test_relative_commands(self):
        curves = parse_path_data("m 0,0 l 10,0 l 0,10")[0]
        assert curves[-1].p3 == (10.0, 10.0)

    def test_horizontal_vertical(self):
        curves = parse_path_data("M 0,0 H 5 V 5")[0]
        assert curves[0].p3 == (5.0, 0.0)
        assert curves[1].p3 == (5.0, 5.0)

    def test_quadratic_becomes_cubic(self):
        curves = parse_path_data("M 0,0 Q 5,10 10,0")[0]
        assert isinstance(curves[0], Cubic)
        midpoint = curves[0].point(0.5)
        assert midpoint[1] > 4.0  # the curve arcs upward

    def test_smooth_cubic_reflection(self):
        curves = parse_path_data("M 0,0 C 0,5 5,10 10,10 S 20,5 20,0")[0]
        assert len(curves) == 2
        # reflected control point mirrors the previous one through the joint
        assert curves[1].p1 == pytest.approx((15.0, 10.0))

    def test_arc_is_approximated(self):
        curves = parse_path_data("M 0,0 A 5,5 0 0 1 10,0")[0]
        assert curves
        assert curves[-1].p3 == pytest.approx((10.0, 0.0))
        # a half circle of radius 5 has length ~pi*5
        from pipeline.cad.geom import arc_length, flatten

        length = arc_length(flatten(curves, 0.001))
        assert length == pytest.approx(math.pi * 5, rel=0.01)

    def test_empty_rejected(self):
        with pytest.raises(SvgError):
            parse_path_data("")

    def test_must_start_with_moveto(self):
        with pytest.raises(SvgError):
            parse_path_data("L 10,10")


class TestTransform:
    def test_translate_scale_square(self):
        matrix = parse_transform("translate(10,5) scale(2)")
        assert matrix[4] == pytest.approx(10.0)
        assert matrix[0] == pytest.approx(2.0)

    def test_rotate_about_point(self):
        matrix = parse_transform("rotate(90 5 5)")
        assert matrix[4] == pytest.approx(10.0)
        assert matrix[5] == pytest.approx(0.0)


class TestPattern:
    def test_panels_and_edges(self):
        pattern = Pattern.from_string(SIMPLE)
        assert list(pattern.panels) == ["front"]
        panel = pattern.panels["front"]
        assert panel.edge_ids() == ["edge_1", "edge_2", "edge_3", "edge_4"]
        assert panel.closed is True
        assert panel.cut_count == 2
        assert panel.area_cm2() == pytest.approx(200.0)

    def test_edge_lengths(self):
        pattern = Pattern.from_string(SIMPLE)
        assert pattern.edge_length("front:edge_1") == pytest.approx(10.0)
        assert pattern.edge_length("front:edge_2") == pytest.approx(20.0)

    def test_y_up_orientation(self):
        """data-origin=bottom-left keeps Y up; top-left flips it."""
        pattern = Pattern.from_string(SIMPLE)
        x_min, y_min, x_max, y_max = pattern.panels["front"].bbox()
        assert (x_min, y_min, x_max, y_max) == pytest.approx((0.0, 0.0, 10.0, 20.0))

        flipped = Pattern.from_string(SIMPLE.replace('data-origin="bottom-left"', ""))
        _, f_min, _, f_max = flipped.panels["front"].bbox()
        assert f_min == pytest.approx(-20.0)
        assert f_max == pytest.approx(0.0)

    def test_scale_from_width_and_viewbox(self):
        svg = SIMPLE.replace('width="40cm"', 'width="400mm"').replace('data-units="cm"', "")
        pattern = Pattern.from_string(svg)
        assert pattern.cm_per_unit == pytest.approx(1.0)

    def test_open_outline_flagged(self):
        svg = SIMPLE.replace('<path id="edge_4" d="M 0,0 L 0,20"/>', "")
        pattern = Pattern.from_string(svg)
        assert any("open" in warning for warning in pattern.warnings)

    def test_out_of_order_edges_are_rechained(self):
        # edge_3 is drawn back-to-front, so the chainer must reverse it
        svg = SIMPLE.replace('<path id="edge_3" d="M 10,0 L 0,0"/>', '<path id="edge_3" d="M 0,0 L 10,0"/>')
        pattern = Pattern.from_string(svg)
        assert pattern.panels["front"].closed is True
        assert any("reordered" in warning for warning in pattern.warnings)

    def test_single_closed_path_becomes_one_edge(self):
        svg = """<svg width="10cm" height="10cm" viewBox="0 0 10 10" data-units="cm">
          <path id="bodice" d="M0,0 L10,0 L10,10 L0,10 Z"/></svg>"""
        pattern = Pattern.from_string(svg)
        assert pattern.panels["bodice"].edge_ids() == ["edge_1"]

    def test_polygon_element(self):
        svg = """<svg width="10cm" height="10cm" viewBox="0 0 10 10" data-units="cm">
          <g id="p"><polygon id="edge_1" points="0,0 10,0 10,10 0,10"/></g></svg>"""
        pattern = Pattern.from_string(svg)
        assert pattern.panels["p"].area_cm2() == pytest.approx(100.0)

    def test_missing_geometry_raises(self):
        with pytest.raises(SvgError):
            Pattern.from_string('<svg width="1cm" height="1cm"><g id="empty"/></svg>')

    def test_split_ref_errors(self):
        with pytest.raises(SvgError):
            split_ref("no-separator")

    def test_summary_shape(self):
        summary = Pattern.from_string(SIMPLE).summary()
        assert summary["panels"]["front"]["closed"] is True
        assert summary["cm_per_unit"] == pytest.approx(1.0)
