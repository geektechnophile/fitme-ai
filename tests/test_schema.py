"""The data contract: spec.json and stitch_pairs.json must reject junk."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from pipeline.schema import (
    EaseSpec,
    GarmentSpec,
    MaterialType,
    Measurements,
    StitchGraph,
    StitchPair,
    StitchType,
)


class TestGarmentSpec:
    def test_roundtrip_json(self, spec, tmp_path):
        path = spec.to_json(tmp_path / "spec.json")
        again = GarmentSpec.from_json(path)
        assert again == spec
        assert json.loads(path.read_text())["category"] == "shirt"

    def test_category_normalisation(self):
        spec = GarmentSpec.from_mapping(
            {"category": "T-Shirt", "size": "M", "measurements_cm": Measurements.from_size("M").model_dump()}
        )
        assert spec.category == "tee"

    def test_synonym_mapping(self):
        for raw, expected in (("Pants", "trousers"), ("jeans", "trousers"), ("Gown", "dress")):
            spec = GarmentSpec.from_mapping(
                {"category": raw, "measurements_cm": Measurements.from_size("M").model_dump()}
            )
            assert spec.category == expected

    def test_ease_from_scalar(self):
        spec = GarmentSpec.from_mapping(
            {
                "category": "tee",
                "ease_cm": 4,
                "measurements_cm": Measurements.from_size("M").model_dump(),
            }
        )
        assert spec.ease_cm.chest == pytest.approx(4.0)
        assert spec.ease_cm.hip == pytest.approx(4.0)

    def test_length_float_becomes_string_with_units(self):
        spec = GarmentSpec.from_mapping(
            {"category": "dress", "length": 104, "measurements_cm": Measurements.from_size("M").model_dump()}
        )
        assert spec.length == "104cm"
        assert spec.length_cm() == pytest.approx(104.0)

    def test_length_in_inches(self):
        spec = GarmentSpec.from_mapping(
            {"category": "dress", "length": "30in", "measurements_cm": Measurements.from_size("M").model_dump()}
        )
        assert spec.length_cm() == pytest.approx(76.2)

    def test_measurements_inferred_from_size(self):
        spec = GarmentSpec.from_mapping({"category": "shirt", "size": "L"})
        assert spec.measurements_cm.chest == pytest.approx(100.0)

    def test_unknown_key_rejected(self):
        with pytest.raises(ValidationError):
            GarmentSpec.from_mapping(
                {
                    "category": "shirt",
                    "measurements_cm": Measurements.from_size("M").model_dump(),
                    "colour": "blue",
                }
            )

    def test_absurd_measurement_rejected(self):
        with pytest.raises(ValidationError):
            Measurements(chest=5, waist=70, hip=95, height=170, shoulder=40)

    def test_waist_sanity_check(self):
        with pytest.raises(ValidationError):
            GarmentSpec.from_mapping(
                {
                    "category": "shirt",
                    "measurements_cm": {"chest": 90, "waist": 120, "hip": 100, "height": 170, "shoulder": 40},
                }
            )

    def test_spec_hash_is_stable_and_sensitive(self, spec):
        assert spec.spec_hash() == spec.model_copy().spec_hash()
        assert spec.spec_hash() != spec.model_copy(update={"size": "L"}).spec_hash()

    def test_knit_without_stretch_warns(self):
        spec = GarmentSpec.from_mapping(
            {
                "category": "tee",
                "material_type": "knit",
                "stretch_pct": 0,
                "measurements_cm": Measurements.from_size("M").model_dump(),
            }
        )
        assert any("stretch" in warning for warning in spec.warnings())

    def test_enums(self, spec):
        assert spec.material_type is MaterialType.cotton
        assert spec.stitch_type is StitchType.lockstitch


class TestEaseSpec:
    def test_negative_ease_allowed_for_knits(self):
        ease = EaseSpec(chest=-4, waist=-2, hip=-3)
        assert ease.chest == -4

    def test_out_of_range_rejected(self):
        with pytest.raises(ValidationError):
            EaseSpec(chest=100)


class TestStitchPair:
    def test_reference_normalised(self):
        pair = StitchPair(edge_a="front_bodice : edge_2", edge_b="back_bodice:edge_2")
        assert pair.edge_a == "front_bodice:edge_2"

    def test_bad_reference_rejected(self):
        with pytest.raises(ValidationError):
            StitchPair(edge_a="edge_2", edge_b="back:edge_2")

    def test_self_pair_rejected(self):
        with pytest.raises(ValidationError):
            StitchPair(edge_a="front:edge_1", edge_b="front:edge_1")

    def test_ease_extension(self):
        pair = StitchPair(edge_a="a:e1", edge_b="b:e2", ease_mm=12.5)
        assert pair.ease_mm == 12.5

    def test_split_ref(self):
        assert StitchPair.split_ref("front_bodice:edge_2") == ("front_bodice", "edge_2")


class TestStitchGraph:
    def test_edges_set(self):
        graph = StitchGraph(
            pairs=[
                StitchPair(edge_a="f:e1", edge_b="b:e1"),
                StitchPair(edge_a="f:e2", edge_b="b:e2"),
            ]
        )
        assert graph.edges() == {"f:e1", "b:e1", "f:e2", "b:e2"}

    def test_duplicate_seam_rejected(self):
        with pytest.raises(ValidationError):
            StitchGraph(
                pairs=[
                    StitchPair(edge_a="f:e1", edge_b="b:e1"),
                    StitchPair(edge_a="b:e1", edge_b="f:e1"),
                ]
            )

    def test_json_roundtrip(self, tmp_path):
        graph = StitchGraph(pairs=[StitchPair(edge_a="f:e1", edge_b="b:e1", flip=True)])
        path = graph.to_json(tmp_path / "stitch_pairs.json")
        assert StitchGraph.from_json(path).pairs[0].flip is True
