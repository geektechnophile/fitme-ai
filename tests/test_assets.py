"""The static asset export: avatars.json, garments.json and the real thumbnails."""

from __future__ import annotations

import json

import numpy as np
import pytest
from PIL import Image

from pattern.assets import AVATAR_MEASURES, SELECTOR_FIELDS, avatars_payload, write_assets
from pattern.catalog import build_catalog


@pytest.fixture(scope="module")
def assets(tmp_path_factory):
    out = tmp_path_factory.mktemp("assets")
    write_assets(out, thumbs=True)
    return out


def test_avatars_have_the_nine_measurements(assets):
    data = json.loads((assets / "avatars.json").read_text())
    assert data["count"] == 6
    assert data["units"] == "mm"
    assert len(data["measure_names"]) == 9
    for row in data["avatars"]:
        assert set(row["measurements"]) == {name for name, _, _ in AVATAR_MEASURES}
        assert all(m["value_mm"] > 0 for m in row["measurements"].values())
    keys = [r["key"] for r in data["avatars"]]
    assert keys == ["male-s", "male-m", "male-l", "female-s", "female-m", "female-l"]


def test_garments_cover_the_catalog_with_real_specs(assets):
    data = json.loads((assets / "garments.json").read_text())
    catalog = build_catalog()
    assert data["count"] == 100 == len(catalog)
    assert data["by_gender"] == {"male": 50, "female": 50}
    ids = [item["id"] for item in data["items"]]
    assert len(set(ids)) == 100
    for item in data["items"][:5]:
        for key in ("id", "name", "gender", "category", "thumbnail", "default_spec", "fabric_defaults"):
            assert item[key] is not None, key
        assert set(item["default_spec"]) == set(SELECTOR_FIELDS)
        assert item["fabric_defaults"]["fabric_gsm"] >= 40


def test_thumbnail_is_the_drafted_sheet(assets):
    png = assets / "thumbs" / "f-021.png"
    assert png.is_file()
    img = Image.open(png).convert("RGB")
    assert 300 <= img.width <= 700
    # the cut line must survive: a dilution to greyscale means the thumbnail is worthless
    px = np.asarray(img)
    red = int(((px[..., 0] > 140) & (px[..., 1] < 110) & (px[..., 2] < 110)).sum())
    assert red > 500, f"cut line faded out of the thumbnail ({red} red px)"
    thumbs = list((assets / "thumbs").glob("*.png"))
    assert len(thumbs) == 100


def test_thumbnail_optional(tmp_path):
    written = write_assets(tmp_path, thumbs=False)
    data = json.loads(written["garments"].read_text())
    assert all(item["thumbnail"] is None for item in data["items"])
    assert not (tmp_path / "thumbs").exists()


def test_avatar_payload_is_plain_json():
    json.dumps(avatars_payload())  # must not raise on numpy scalars etc.
