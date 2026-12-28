"""Blender modules, tested for everything that does not need Blender.

The bpy-dependent functions are only exercised inside a real Blender run; what
can be verified here is the pure python either side of bpy: BVH generation,
stitch path maths, seam loop pairing, the tension colour ramp, flats composition
and the ``--stage validate`` contract check.
"""

from __future__ import annotations

import json
import re

import pytest

from pipeline.blender import flats, motion, render, stitch_gn
from pipeline.blender.common import Report, cm
from pipeline.workspace import Workspace


class TestCommon:
    def test_centimetre_conversion(self):
        assert cm(174.0) == pytest.approx(1.74)
        assert cm(0.3) == pytest.approx(0.003)

    def test_report_deduplicates_and_writes(self, tmp_path):
        report = Report(stage="sim")
        report.warn("duplicate")
        report.warn("duplicate")
        path = report.write(tmp_path)
        payload = json.loads(path.read_text())
        assert payload["warnings"] == ["duplicate"]
        assert payload["stage"] == "sim"


class TestMotion:
    def test_procedural_bvh_is_valid(self, tmp_path):
        from pipeline.blender.common import Report

        path = motion._procedural_walk(tmp_path, Report(stage="motion"))
        text = path.read_text()
        assert text.startswith("HIERARCHY")
        assert "MOTION" in text
        frames = int(re.search(r"Frames: (\d+)", text).group(1))
        assert frames == 24
        frame_time = float(re.search(r"Frame Time: ([\d.]+)", text).group(1))
        assert frame_time == pytest.approx(1 / 24, rel=1e-4)

        payload = text.split("MOTION")[1].strip().splitlines()[2:]
        assert len(payload) == frames
        for line in payload:
            assert len(line.split()) == 21  # 6 root channels + 5 joints x 3

    def test_bvh_braces_are_balanced(self, tmp_path):
        path = motion._procedural_walk(tmp_path, Report(stage="motion"))
        hierarchy = path.read_text().split("MOTION")[0]
        assert hierarchy.count("{") == hierarchy.count("}")

    def test_bone_alias_mapping(self):
        class FakeBone:
            def __init__(self, name):
                self.name = name

        class FakeRig:
            class data:
                bones = [FakeBone("hips"), FakeBone("spine"), FakeBone("thigh.L")]

        mapping = motion._map_bones(["Hips", "Spine1", "LeftLeg"], FakeRig())
        assert mapping["hips"] == "Hips"
        assert "thigh.L" in mapping


class TestStitches:
    def test_dash_creates_gaps(self):
        points = [(0.0, 0.0, 0.0), (0.02, 0.0, 0.0)]
        dashed = stitch_gn._dash(points, dash=cm(0.35), gap=cm(0.25))
        assert len(dashed) >= 4
        assert dashed[0] == pytest.approx((0.0, 0.0, 0.0))

    def test_serpentine_amplitude(self):
        points = [(0.0, 0.0, 0.0), (0.04, 0.0, 0.0)]
        zigzag = stitch_gn._serpentine(points, amplitude=0.0018, period=0.004)
        zs = [p[2] for p in zigzag]
        assert max(zs) > 0 > min(zs)
        assert max(abs(z) for z in zs) <= 0.0018 + 1e-9

    def test_topstitch_offset_is_perpendicular(self):
        points = [(0.0, 0.0, 0.0), (0.10, 0.0, 0.0)]
        offset = stitch_gn._offset_polyline(points, 0.006)
        assert offset[0] == pytest.approx((0.0, 0.006, 0.0))
        assert offset[1] == pytest.approx((0.10, 0.006, 0.0))

    def test_thread_radius_is_03mm(self):
        assert stitch_gn.THREAD_RADIUS_MM == pytest.approx(0.15)


class TestClothHelpers:
    def test_pair_loops_handles_uneven_counts(self):
        from pipeline.blender.cloth import _pair_loops

        pairs = _pair_loops(3, 7)
        assert len(pairs) == 7
        assert pairs[0][0] == 0 and pairs[-1][0] == 2
        assert all(0 <= a < 3 and 0 <= b < 7 for a, b in pairs)

    def test_pair_loops_rejects_empty(self):
        from pipeline.blender.cloth import _pair_loops

        pairs = _pair_loops(0, 4)
        assert all(a is None for a, _ in pairs)

    def test_panel_placements_cover_front_and_back(self):
        from pipeline.blender.cloth import PANEL_PLACEMENTS

        assert PANEL_PLACEMENTS["front"][2] == -1.0
        assert PANEL_PLACEMENTS["back"][2] == 1.0


class TestTensionRamp:
    def test_relaxed_is_blue_strained_is_red(self):
        relaxed = render._ramp(0.9)
        strained = render._ramp(1.2)
        assert relaxed[2] > relaxed[0]
        assert strained[0] > strained[2]

    def test_clamped_bounds(self):
        assert render._ramp(-5) == render._ramp(0.0)
        assert render._ramp(99) == render._ramp(5.0)


class TestFlats:
    def test_extract_svg_body_strips_header(self, tmp_path):
        svg = '<svg width="10" height="10"><g id="a"><path d="M 0,0 L 1,1"/></g></svg>'
        path = tmp_path / "part.svg"
        path.write_text(svg, encoding="utf-8")
        body = flats._extract_svg_body(path)
        assert "<svg" not in body
        assert "<path" in body

    def test_compose_contains_spec_table(self, built_job: Workspace):
        spec = json.loads(built_job.path("spec").read_text())
        svg = flats._compose([], spec, built_job.root, Report(stage="flats"))
        assert svg.startswith("<?xml")
        assert "SPECIFICATION" in svg
        assert "FRONT" in svg and "BACK" in svg
        assert spec["category"] in svg
        assert "topstitched" in svg  # seam annotation note
        assert svg.count("<svg") == 1


class TestValidateStage:
    def test_validate_without_blender(self, built_job: Workspace, capsys):
        from pipeline.blender import blender_pipeline

        code = blender_pipeline.main(["--workspace", str(built_job.root), "--stage", "validate"])
        assert code == 0
        out = capsys.readouterr().out
        assert "mesh" in out
        assert "blender  not available" in out

    def test_validate_reports_missing_spec(self, blank_workspace: Workspace, capsys):
        from pipeline.blender import blender_pipeline

        code = blender_pipeline.main(["--workspace", str(blank_workspace.root), "--stage", "validate"])
        assert code == 1
        captured = capsys.readouterr()
        assert "missing spec.json" in captured.out + captured.err

    def test_unknown_workspace(self, tmp_path):
        from pipeline.blender import blender_pipeline

        assert blender_pipeline.main(["--workspace", str(tmp_path / "nope"), "--stage", "validate"]) == 2
