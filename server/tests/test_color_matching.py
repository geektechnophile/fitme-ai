"""Digital-to-physical colour matching: sRGB -> CIELAB (D65) conversions
against published reference values, CIEDE2000 self-match and the Sharma
test pair, the Delta E00 > 2.0 lab-dip gate, spectral reflectance, the
canonical contracts.color schema, and the look/manifest integration."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.color import (delta_e_2000, make_color_spec, match_color,  # noqa: E402
                         normalize_hex, srgb_to_lab, spectral_to_lab)
from fitme.color.matcher import LAB_DIP_THRESHOLD, nearest_match  # noqa: E402
from fitme.contracts import ColorSpec, normalize_color_spec  # noqa: E402
from fitme.contracts.manifests import (ArtifactManifest,  # noqa: E402
                                       load_manifest, write_manifest)
from fitme.garment.colourways import clean_look  # noqa: E402


def test_known_srgb_to_lab_conversions():
    # Published sRGB (D65) -> CIELAB reference values.
    cases = {
        "#ffffff": (100.0, 0.0, 0.0),
        "#000000": (0.0, 0.0, 0.0),
        "#ff0000": (53.24, 80.09, 67.20),
        "#00ff00": (87.73, -86.18, 83.18),
        "#0000ff": (32.30, 79.19, -107.86),
        "#808080": (53.59, 0.0, 0.0),
    }
    for hex_value, expected in cases.items():
        lab = srgb_to_lab(hex_value)
        assert lab == pytest.approx(expected, abs=0.02), hex_value


def test_self_match_delta_e_is_exactly_zero():
    lab = srgb_to_lab("#0f4c81")
    assert delta_e_2000(lab, lab) == 0.0
    assert delta_e_2000((50.0, 2.6772, -79.7751), (50.0, 2.6772, -79.7751)) == 0.0


def test_sharma_ciede2000_reference_pair():
    # Sharma, Wu & Dalal CIEDE2000 test data, pair 1.
    d = delta_e_2000((50.0000, 2.6772, -79.7751), (50.0000, 0.0000, -82.7485))
    assert d == pytest.approx(2.0425, abs=0.0001)


def test_exact_swatch_self_match_is_auto_matched():
    spec = make_color_spec({"srgb_hex": "#0f4c81"})  # 19-4052 TCX Classic Blue
    pm = spec["physical_match"]
    assert pm["system"] == "TCX" and pm["code"] == "19-4052 TCX"
    assert pm["delta_e"] == 0.0
    assert pm["approval_status"] == "auto_matched"
    assert spec["matches"]["TCX"]["delta_e"] == 0.0
    assert normalize_hex("#0F4C81") == "#0f4c81"


def test_threshold_gates_needs_lab_dip():
    assert LAB_DIP_THRESHOLD == 2.0
    far = make_color_spec({"srgb_hex": "#123456"})
    assert far["physical_match"]["delta_e"] > LAB_DIP_THRESHOLD
    assert far["physical_match"]["approval_status"] == "needs_lab_dip"
    near = make_color_spec({"srgb_hex": "#0e4b80"})  # a hair off Classic Blue
    assert near["physical_match"]["delta_e"] <= LAB_DIP_THRESHOLD
    assert near["physical_match"]["approval_status"] == "auto_matched"
    # Per-system records carry the same gate.
    lab = srgb_to_lab("#123456")
    assert nearest_match(lab, "Coloro")["approval_status"] == "needs_lab_dip"


def test_spectral_reflectance_flat_is_neutral_white():
    lab = spectral_to_lab([1.0] * 31)
    assert lab == pytest.approx((100.0, 0.0, 0.0), abs=0.01)
    grey = spectral_to_lab([50.0] * 31)  # percent-scale input: Y=50 -> L* 76.07
    assert grey[0] == pytest.approx(76.07, abs=0.05)
    assert grey[1] == pytest.approx(0.0, abs=0.01)
    assert grey[2] == pytest.approx(0.0, abs=0.01)


def test_canonical_schema_round_trip_and_validation():
    spec = normalize_color_spec({"cie_lab": [53.24, 80.09, 67.20]})
    assert spec["srgb_hex"] == "#ff0000"
    assert spec["cie_lab"] == [53.24, 80.09, 67.2]
    assert ColorSpec.model_validate(spec).physical_match.system in ("TCX", "Coloro")
    with pytest.raises(ValueError):
        normalize_color_spec({})
    with pytest.raises(ValueError):
        ColorSpec.model_validate({"srgb_hex": "red"})
    with pytest.raises(ValueError):
        make_color_spec({"srgb_hex": "not-a-colour"})


def test_match_color_entry_point():
    out = match_color({"srgb_hex": "#88b04b"})
    assert out["physical_match"]["code"] == "15-0343 TCX"
    assert out["physical_match"]["delta_e"] == 0.0


def test_clean_look_carries_canonical_color_spec():
    look = clean_look({"palette_id": "sage", "fabric": "satin"})
    assert look["colour"] == "#9caf88" and look["fabric"] == "satin"
    assert look["color_spec"]["srgb_hex"] == "#9caf88"
    assert look["color_spec"]["physical_match"]["delta_e"] > 2.0
    assert look["color_spec"]["physical_match"]["approval_status"] == "needs_lab_dip"
    # A canonical spec may be supplied directly instead of a palette id...
    spec_look = clean_look({"color_spec": {"srgb_hex": "#0F4C81"}})
    assert spec_look["colour"] == "#0f4c81"
    assert spec_look["color_spec"]["physical_match"]["code"] == "19-4052 TCX"
    # ...but never two colour sources at once.
    with pytest.raises(ValueError):
        clean_look({"color_spec": {"srgb_hex": "#0f4c81"}, "palette_id": "sage"})


def test_manifest_carries_physical_match(tmp_path):
    (tmp_path / "cloth-00.npz").write_bytes(b"cloth")
    spec = normalize_color_spec({"srgb_hex": "#0f4c81"})
    write_manifest(tmp_path, subject_type="outfit", subject_id=tmp_path.name,
                   producer="fitme.test", color_spec=spec)
    manifest = load_manifest(tmp_path)
    assert isinstance(manifest, ArtifactManifest)
    assert manifest.color_spec["physical_match"]["code"] == "19-4052 TCX"
    assert manifest.color_spec["physical_match"]["approval_status"] == "auto_matched"
