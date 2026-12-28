"""Stage 1: the offline extractor is the pipeline's floor and must always work."""

from __future__ import annotations

import json

import pytest

from pipeline import stage1_spec
from pipeline.schema import GarmentSpec
from pipeline.workspace import Workspace


class TestHeuristic:
    @pytest.mark.parametrize(
        "prompt,expected",
        [
            ("a denim jacket with topstitching", "jacket"),
            ("silk slip dress, v-neck", "dress"),
            ("cropped hoodie", "hoodie"),
            ("linen trousers", "trousers"),
            ("A-line skirt in wool", "skirt"),
            ("oversized t-shirt", "tee"),
            ("something elegant", "shirt"),
            ("black cotton jersey tee, short sleeve, crew neck", "tee"),
            ("high waisted shorts", "shorts"),
        ],
    )
    def test_category_detection(self, prompt, expected):
        spec = GarmentSpec.from_mapping(stage1_spec.heuristic_spec(prompt))
        assert spec.category == expected

    def test_material_and_gsm(self):
        spec = GarmentSpec.from_mapping(stage1_spec.heuristic_spec("raw denim jeans, 400 gsm"))
        assert spec.material_type.value == "denim"
        assert spec.fabric_gsm == 400

    def test_cotton_jersey_is_knit(self):
        spec = GarmentSpec.from_mapping(stage1_spec.heuristic_spec("cotton jersey tee"))
        assert spec.material_type.value == "knit"

    def test_stretch_percentage(self):
        spec = GarmentSpec.from_mapping(stage1_spec.heuristic_spec("jersey tee with 30% stretch"))
        assert spec.stretch_pct == pytest.approx(30.0)

    def test_knit_defaults_to_overlock(self):
        spec = GarmentSpec.from_mapping(stage1_spec.heuristic_spec("knit hoodie"))
        assert spec.stitch_type.value == "overlock"

    def test_measurements_extracted_from_text(self):
        prompt = "shirt for chest 104, waist 88, hip 108, height 182, shoulder 46"
        spec = GarmentSpec.from_mapping(stage1_spec.heuristic_spec(prompt))
        assert spec.measurements_cm.chest == pytest.approx(104.0)
        assert spec.measurements_cm.height == pytest.approx(182.0)

    def test_size_and_length(self):
        spec = GarmentSpec.from_mapping(
            stage1_spec.heuristic_spec("dress size L, length 118cm, sleeveless, scoop neck")
        )
        assert spec.size == "L"
        assert spec.length == "118cm"
        assert spec.sleeve == "sleeveless"
        assert spec.neckline == "scoop"

    def test_always_valid_even_for_garbage(self):
        for prompt in ("", "?!", "make me something", "a garment"):
            spec = GarmentSpec.from_mapping(stage1_spec.heuristic_spec(prompt))
            assert spec.measurements_cm.chest > 0


class TestJsonExtraction:
    def test_plain_json(self):
        assert stage1_spec._extract_json('{"a": 1}') == {"a": 1}

    def test_fenced_json(self):
        assert stage1_spec._extract_json('```json\n{"a": 1}\n```') == {"a": 1}

    def test_json_with_prose(self):
        assert stage1_spec._extract_json('Sure! Here it is: {"a": {"b": 2}} done.') == {"a": {"b": 2}}

    def test_no_json_raises(self):
        with pytest.raises(ValueError):
            stage1_spec._extract_json("no json here")


class TestStage1Run:
    def test_offline_run_writes_spec(self, blank_workspace: Workspace):
        blank_workspace.path("prompt").write_text(
            "oversized cotton shirt, size M, chest 96, long sleeve", encoding="utf-8"
        )
        code = stage1_spec.main(
            ["--workspace", str(blank_workspace.root), "--backend", "offline", "--mode", "text"]
        )
        assert code == 0
        spec = GarmentSpec.from_json(blank_workspace.path("spec"))
        assert spec.category == "shirt"
        report = json.loads((blank_workspace.root / "qa" / "spec_report.json").read_text())
        assert report["backend"] == "offline"
        assert report["spec_hash"] == spec.spec_hash()

    def test_unknown_endpoint_falls_back_to_offline(self, blank_workspace: Workspace):
        blank_workspace.path("prompt").write_text("silk blouse", encoding="utf-8")
        code = stage1_spec.main(
            [
                "--workspace",
                str(blank_workspace.root),
                "--backend",
                "ollama",
                "--endpoint",
                "http://127.0.0.1:1",
                "--timeout",
                "1",
            ]
        )
        assert code == 0
        report = json.loads((blank_workspace.root / "qa" / "spec_report.json").read_text())
        assert report["backend"] == "offline"
        assert any("unavailable" in warning for warning in report["warnings"])

    def test_no_input_is_an_error(self, blank_workspace: Workspace):
        assert stage1_spec.main(["--workspace", str(blank_workspace.root)]) == 2
