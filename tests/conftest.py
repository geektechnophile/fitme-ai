from __future__ import annotations

import pytest

from pattern.catalog import find
from pattern.contracts.spec import Design, GarmentSpec
from pattern.drafter.blocks import draft
from pattern.drafter.measure import body


def make_spec(**kwargs) -> GarmentSpec:
    base = dict(
        id="t-001",
        name="Test Garment",
        gender="female",
        avatar="female-m",
        ease_cm=6.0,
        fabric_gsm=170,
        stretch_pct=0.0,
        neckline="crew",
        sleeve="short",
        length="hip",
        seam_allowance_cm=1.0,
    )
    design_kwargs = kwargs.pop("design", {})
    base.update(kwargs)
    base.setdefault("design", Design(**design_kwargs))
    return GarmentSpec(**base)


@pytest.fixture
def top_spec() -> GarmentSpec:
    return make_spec(design={"silhouette": "top"})


@pytest.fixture
def dress_spec() -> GarmentSpec:
    return make_spec(
        id="t-002",
        name="Test Dress",
        neckline="v",
        sleeve="cap",
        length="midi",
        design=Design(silhouette="dress", hem_sag_mm=20, flare_mm=80),
    )


@pytest.fixture
def skirt_spec() -> GarmentSpec:
    return make_spec(
        id="t-003",
        name="Test Skirt",
        sleeve="none",
        length="knee",
        design=Design(silhouette="skirt", flare_mm=100, hem_sag_mm=15),
    )


@pytest.fixture
def trouser_spec() -> GarmentSpec:
    return make_spec(
        id="t-004",
        name="Test Trousers",
        sleeve="none",
        length="ankle",
        design=Design(silhouette="trousers", trouser_hem_mm=200),
    )


@pytest.fixture
def top_draft(top_spec):
    return draft(top_spec, body(top_spec.avatar))


@pytest.fixture
def catalog_draft():
    spec = find("f-021")  # A-Line Dress
    return draft(spec, body(spec.avatar))
