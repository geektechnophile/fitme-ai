from __future__ import annotations

import pytest
from pydantic import ValidationError

from pattern.contracts.spec import Design

from .conftest import make_spec


def test_defaults_are_retail_sane():
    spec = make_spec()
    assert spec.sa_mm == pytest.approx(10.0)
    assert spec.design.silhouette == "top"


def test_selector_fields_drive_the_design_block():
    spec = make_spec(neckline="v", sleeve="long", length="tunic")
    assert spec.design.neckline == "v"
    assert spec.design.sleeve == "long"
    assert spec.design.length == "tunic"


def test_unknown_avatar_rejected():
    with pytest.raises(ValidationError):
        make_spec(avatar="female-xl")


def test_avatar_gender_must_match():
    with pytest.raises(ValidationError):
        make_spec(gender="male", avatar="female-m")


def test_skirt_cannot_have_a_sleeve():
    with pytest.raises(ValidationError):
        make_spec(sleeve="short", design={"silhouette": "skirt"})


def test_dress_cannot_use_waist_darts():
    with pytest.raises(ValidationError):
        make_spec(design={"silhouette": "dress", "darts": True})


def test_ease_bounds_are_enforced():
    with pytest.raises(ValidationError):
        make_spec(ease_cm=99.0)


def test_compatibility_warnings_are_soft():
    spec = make_spec(stretch_pct=30.0, fabric_gsm=380)
    assert spec.compatibility_warnings()
    clean = make_spec(ease_cm=6.0, stretch_pct=0.0, fabric_gsm=180)
    assert clean.compatibility_warnings() == []


def test_seam_allowance_conversion():
    assert make_spec(seam_allowance_cm=1.5).sa_mm == pytest.approx(15.0)


def test_design_rejects_out_of_range_flare():
    with pytest.raises(ValidationError):
        Design(silhouette="skirt", flare_mm=5000)
