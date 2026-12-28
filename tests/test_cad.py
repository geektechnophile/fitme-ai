"""Stage 3: seam gate, seam allowance, AAMA layers, 1:1 PDF, sim mesh."""

from __future__ import annotations

import json

import pytest

from pipeline.cad import geom
from pipeline.cad.dxf import LAYERS, read_back_summary
from pipeline.cad.mesh import build_garment_mesh, simplify_closed, triangulate
from pipeline.cad.panels import build_panel_geometry
from pipeline.cad.pdf import plan_tiles
from pipeline.cad.qa import check_pattern
from pipeline.cad.svg import Pattern
from pipeline.schema import StitchGraph, StitchPair
from pipeline.workspace import Workspace
from tests.conftest import make_spec

SQUARE_SVG = """<svg width="40cm" height="40cm" viewBox="0 0 40 40" data-units="cm"
  data-origin="bottom-left">
  <g id="front" data-panel="1" data-cut="2">
    <path id="edge_1" d="M 0,20 L 20,20"/>
    <path id="edge_2" d="M 20,20 L 20,0"/>
    <path id="edge_3" d="M 20,0 L 0,0"/>
    <path id="edge_4" d="M 0,0 L 0,20"/>
  </g>
  <g id="back" data-panel="1" data-cut="2">
    <path id="edge_1" d="M 0,20 L 20,20"/>
    <path id="edge_2" d="M 20,20 L 20,0"/>
    <path id="edge_3" d="M 20,0 L 0,0"/>
    <path id="edge_4" d="M 0,0 L 0,20"/>
  </g>
</svg>"""


class TestGeometry:
    def test_flatten_accuracy(self):
        from pipeline.cad.svg import Cubic

        curve = Cubic((0, 0), (0, 10), (10, 10), (10, 0))
        points = geom.flatten([curve], 0.001)
        assert points[0] == (0, 0)
        assert points[-1] == (10, 0)
        length = geom.arc_length(points)
        assert 17.0 < length < 20.0

    def test_offset_grows_area(self):
        square = [(0, 0), (20, 0), (20, 20), (0, 20)]
        result = geom.offset_polygon(square, 1.0)
        outline_area = abs(geom.polygon_area(square))
        assert result.area_cm2 > outline_area
        assert result.area_cm2 == pytest.approx(22 * 22, rel=0.02)
        assert not geom.self_intersects(result.points)

    def test_offset_zero_is_identity(self):
        square = [(0, 0), (20, 0), (20, 20), (0, 20)]
        result = geom.offset_polygon(square, 0.0)
        assert result.area_cm2 == pytest.approx(abs(geom.polygon_area(square)))

    def test_offset_fallback_without_shapely(self, monkeypatch):
        monkeypatch.setattr(geom, "HAVE_SHAPELY", False)
        square = [(0, 0), (10, 0), (10, 10), (0, 10)]
        result = geom.offset_polygon(square, 1.0)
        assert result.method == "bisector"
        assert result.area_cm2 > 100
        assert any("shapely" in warning for warning in result.warnings)

    def test_notch_ticks_cross_the_edge(self):
        line = [(0, 0), (10, 0)]
        ticks = geom.notch_ticks(line, fractions=(0.5,), inside_cm=0.3, outside_cm=1.0)
        assert len(ticks) == 1
        (a, b) = ticks[0]
        assert a[1] < 0 < b[1]
        assert a[0] == pytest.approx(5.0, abs=1e-6)

    def test_point_at_fraction(self):
        point, tangent = geom.point_at_fraction([(0, 0), (10, 0)], 0.25)
        assert point == pytest.approx((2.5, 0.0))
        assert tangent == pytest.approx((1.0, 0.0))

    def test_grainline_is_vertical_and_inside(self):
        lines, _label = geom.grainline((0, 0, 20, 40))
        shaft = lines[0]
        assert shaft[0][0] == pytest.approx(shaft[1][0])
        assert 0 <= shaft[0][1] < shaft[1][1] <= 40


class TestSeamGate:
    def _graph(self):
        return StitchGraph(
            pairs=[
                StitchPair(edge_a="front:edge_1", edge_b="back:edge_1"),
                StitchPair(edge_a="front:edge_2", edge_b="back:edge_2", ease_mm=10.0),
            ]
        )

    def test_equal_seams_pass(self):
        pattern = Pattern.from_string(SQUARE_SVG)
        report = check_pattern(pattern, self._graph(), make_spec())
        assert report.passed
        assert report.counts["ok"] == 2
        assert report.headline().startswith("seam QA PASS")

    def test_mismatched_seam_fails_but_reports(self):
        # shorten the *front* panel's edge_2 only (first occurrence)
        svg = SQUARE_SVG.replace(
            '<path id="edge_2" d="M 20,20 L 20,0"/>', '<path id="edge_2" d="M 20,20 L 20,5"/>', 1
        ).replace('<path id="edge_3" d="M 20,0 L 0,0"/>', '<path id="edge_3" d="M 20,5 L 0,0"/>', 1)
        pattern = Pattern.from_string(svg)
        report = check_pattern(pattern, self._graph(), make_spec())
        assert not report.passed
        assert report.counts["fail"] >= 1
        failure = next(s for s in report.seams if s.status == "fail")
        assert failure.delta_mm > 20
        assert "Seamly2D" in failure.note

    def test_declared_ease_downgrades_to_warning(self):
        svg = SQUARE_SVG.replace(
            '<path id="edge_2" d="M 20,20 L 20,0"/>', '<path id="edge_2" d="M 20,20 L 20,0.6"/>', 1
        )
        pattern = Pattern.from_string(svg)
        graph = StitchGraph(
            pairs=[StitchPair(edge_a="front:edge_2", edge_b="back:edge_2", ease_mm=8.0)]
        )
        report = check_pattern(pattern, graph, make_spec())
        assert report.counts["warn"] == 1
        assert report.seams[0].eased
        assert report.passed

    def test_unknown_edge_reference_fails(self):
        pattern = Pattern.from_string(SQUARE_SVG)
        graph = StitchGraph(pairs=[StitchPair(edge_a="front:edge_9", edge_b="back:edge_1")])
        report = check_pattern(pattern, graph, make_spec())
        assert not report.passed
        assert any("does not exist" in failure for failure in report.failures)

    def test_unpaired_edges_are_listed(self):
        pattern = Pattern.from_string(SQUARE_SVG)
        report = check_pattern(pattern, self._graph(), make_spec())
        assert "front:edge_3" in report.unpaired_edges

    def test_report_is_json_serialisable(self, tmp_path):
        pattern = Pattern.from_string(SQUARE_SVG)
        report = check_pattern(pattern, self._graph(), make_spec())
        path = report.to_json(tmp_path / "seam_qa.json")
        payload = json.loads(path.read_text())
        assert payload["counts"]["ok"] == 2
        assert payload["passed"] is True


class TestPanelGeometry:
    def test_cut_line_includes_allowance(self):
        pattern = Pattern.from_string(SQUARE_SVG)
        spec = make_spec(seam_allowance_cm=1.5)
        geometries = build_panel_geometry(pattern, spec)
        front = geometries["front"]
        assert front.cut_area_cm2 > front.sew_area_cm2
        assert front.seam_allowance_cm == 1.5
        assert len(front.notches) >= 4
        assert len(front.grain) >= 5
        assert [label.text for label in front.labels][0] == "FRONT"

    def test_labels_carry_size_and_allowance(self):
        pattern = Pattern.from_string(SQUARE_SVG)
        geometries = build_panel_geometry(pattern, make_spec(size="L", seam_allowance_cm=1.0))
        text = " ".join(label.text for label in geometries["front"].labels)
        assert "CUT 2" in text
        assert "SIZE L" in text
        assert "SA1CM" in text.replace(" ", "").upper()


class TestMeshBridge:
    def test_triangulate_square(self):
        faces = triangulate([(0, 0), (10, 0), (10, 10), (0, 10)])
        assert len(faces) == 2
        assert sum(
            abs(geom.polygon_area([(0, 0), (10, 0), (10, 10), (0, 10)]))
            for _ in [0]
        ) == pytest.approx(100.0)

    def test_triangulate_reflex_polygon(self):
        polygon = [(0, 0), (10, 0), (10, 10), (5, 3), (0, 10)]
        faces = triangulate(polygon)
        total = 0.0
        for a, b, c in faces:
            total += abs(geom.polygon_area([polygon[a], polygon[b], polygon[c]]))
        assert total == pytest.approx(abs(geom.polygon_area(polygon)), rel=0.01)

    def test_simplify_keeps_shape(self):
        ring = [(0, 0), (5, 0.01), (10, 0), (10, 10), (0, 10)]
        simplified = simplify_closed(ring, 0.1)
        assert len(simplified) <= len(ring)
        assert abs(geom.polygon_area(simplified)) == pytest.approx(
            abs(geom.polygon_area(ring)), rel=0.05
        )

    def test_garment_mesh_payload(self):
        pattern = Pattern.from_string(SQUARE_SVG)
        graph = StitchGraph(pairs=[StitchPair(edge_a="front:edge_1", edge_b="back:edge_1")])
        payload = build_garment_mesh(pattern, graph, make_spec())
        assert payload["unit"] == "cm"
        assert len(payload["panels"]) == 2
        front = payload["panels"][0]
        assert front["faces"]
        assert set(front["edges"]) == {"edge_1", "edge_2", "edge_3", "edge_4"}
        assert payload["sews"][0]["a"]["panel"] == "front"
        assert payload["sews"][0]["samples"] >= 2


class TestTiling:
    @pytest.mark.parametrize("width,height", [(5, 5), (17.6, 24.6), (60, 120), (21, 29.7)])
    def test_tiles_cover_the_panel(self, width, height):
        plans = plan_tiles((0, 0, width, height), 17.6, 24.6, 1.0)
        assert min(p.cover[0] for p in plans) <= 0.0
        assert max(p.cover[2] for p in plans) >= width - 1e-9
        assert min(p.cover[1] for p in plans) <= 0.0
        assert max(p.cover[3] for p in plans) >= height - 1e-9


class TestStage3EndToEnd:
    def test_full_cad_stage(self, built_job: Workspace):
        assert built_job.has("pattern_dxf")
        assert built_job.has("pattern_pdf")
        assert built_job.has("garment_mesh")
        assert built_job.has("fabric")
        assert built_job.has("seam_qa")

        dxf = read_back_summary(built_job.path("pattern_dxf"))
        assert dxf["insunits"] == 4  # centimetres
        for layer in LAYERS:
            assert layer in dxf["layers_declared"]
        assert dxf["entities_by_layer"]["1"] >= 4  # cut lines
        assert dxf["entities_by_layer"]["8"] >= 4  # sew lines
        assert dxf["entities_by_layer"]["4"] > 0  # notches
        assert dxf["entities_by_layer"]["7"] > 0  # grainlines
        assert dxf["entities_by_layer"]["11"] > 0  # annotations

        report = json.loads(built_job.path("cad_report").read_text())
        assert report["seam_qa"]["passed"] is True
        assert report["mesh"]["sews"] == 8
        assert report["pdf"]["pages"] > 1
        assert report["layout"]["sheet_cm"][0] > 0

        pdf_head = built_job.path("pattern_pdf").read_bytes()[:5]
        assert pdf_head == b"%PDF-"

    def test_sim_inputs_are_typed_files(self, built_job: Workspace):
        mesh = json.loads(built_job.path("garment_mesh").read_text())
        fabric = json.loads(built_job.path("fabric").read_text())
        assert mesh["schema"] == "fitme.garment_mesh/1"
        assert fabric["schema"] == "fitme.fabric/1"
        assert fabric["mass_kg_m2"] == pytest.approx(0.13)
        assert mesh["sews"][0]["stitch"] in {"lockstitch", "overlock", "topstitch"}

    def test_cad_stage_rerun_is_idempotent(self, built_job: Workspace):
        from pipeline.stage3_cad import main as cad_main

        first = json.loads(built_job.path("cad_report").read_text())
        assert cad_main(["--workspace", str(built_job.root), "--no-pdf"]) == 0
        second = json.loads(built_job.path("cad_report").read_text())
        assert first["panels"] == second["panels"]
