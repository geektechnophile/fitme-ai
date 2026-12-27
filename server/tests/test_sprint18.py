"""Sprint 18 (owner, 24 Dec 2026): the colour palette and fabric chart, the look applied to
a garment, the outfit gallery page (paged, glass, 2D / 3D popups, embedded for Assets),
the outfit's 2D sheet facts, and the reference ramp walk's held ending."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.garment.colourways import (  # noqa: E402
    FABRIC_CHART, PALETTE, apply_look, catalogue, clean_look)
from fitme.garment.spec import Fabric, GarmentSpec  # noqa: E402
from fitme.server.api import App  # noqa: E402
from fitme.server.db import Database  # noqa: E402
from fitme.server.gallery import PAGE_SIZE, render_page  # noqa: E402
from fitme.server.storage import DataRoot  # noqa: E402


def _spec() -> dict:
    return {"name": "Test shirt", "pieces": [
        {"name": "Shirt", "kind": "top", "fabric": "cotton", "look": {"colour": "#112233"}},
        {"name": "Trousers", "kind": "trousers", "fabric": "denim", "look": {"colour": "#445566"}},
    ]}


def test_palette_and_chart_cover_every_catalogue_fabric():
    charted = {r["fabric"] for r in FABRIC_CHART}
    assert charted == {f.value for f in Fabric}          # every fabric is charted
    assert len({c["id"] for c in PALETTE}) == len(PALETTE) >= 10
    assert all(c["hex"].startswith("#") and len(c["hex"]) == 7 for c in PALETTE)
    assert set(catalogue()) == {"palette", "fabrics"}


def test_a_look_recolours_and_refabrics_every_piece():
    out = apply_look(_spec(), {"palette_id": "sage", "fabric": "linen"})
    assert isinstance(out, GarmentSpec)
    assert all(p.look.colour == "#9caf88" and p.fabric == Fabric.linen for p in out.pieces)
    # the input is untouched (a copy, never an edit in place)
    assert _spec()["pieces"][0]["look"]["colour"] == "#112233"


def test_an_empty_look_keeps_the_garments_own_values():
    out = apply_look(_spec(), None)
    assert out.pieces[0].look.colour == "#112233" and out.pieces[1].fabric == Fabric.denim


@pytest.mark.parametrize("bad", [
    {"colour": "red"}, {"palette_id": "nope"}, {"fabric": "plastic"},
    {"palette_id": "sage", "colour": "#000000"},
])
def test_bad_looks_are_refused_plainly(bad):
    with pytest.raises(ValueError):
        clean_look(bad)


@pytest.fixture()
def app(tmp_path):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    from fitme.server.gallery import seed_catalogue
    seed_catalogue(db)
    return App(db, root, queue=None, builder=lambda *a, **k: {"ok": True}, agent=lambda *a: None), db


def test_palette_route_serves_the_catalogue(app):
    a, _ = app
    r = a.dispatch("GET", "/api/palette", {}, b"")
    assert r.status == 200 and json.loads(r.body)["palette"][0]["hex"].startswith("#")


def test_gallery_page_is_paged_glassy_and_has_the_preview_popup(app):
    a, db = app
    page = a.dispatch("GET", "/page", {}, b"")
    assert page.status == 200
    body = page.body
    assert "FitMe AI — outfit gallery" in body and "backdrop-filter" in body
    assert "-apple-system" in body                       # the iOS / iPadOS system font
    assert "2D Sewing Pattern Marker (100% Scale)" in body
    assert "Cut Piece Layouts" in body and "Seam Allowances" in body
    assert "Measurement Specs for Cutting" in body and "Measurement Specs for Stitching" in body
    # 12 cards on the first page, and a next link when there are more
    cards = body.count('<article class="card">')
    assert cards == min(PAGE_SIZE, len(db.gallery())) and "Next ›" in body
    second = a.dispatch("GET", "/page", {"page": ["2"]}, b"").body
    assert "page 2 of" in second and second.count('<article class="card">') == PAGE_SIZE


def test_pattern_preview_fits_embedded_and_main_gallery(app):
    a, _ = app
    for query in ({}, {"embed": ["1"]}):
        body = a.dispatch("GET", "/page", query, b"").body
        assert ".marker img { display: block; width: auto; max-width: 100%; height: auto;" in body
        assert "preview is scaled to fit" in body
        assert "Download original pattern" in body
        assert 'alt="2D sewing pattern marker, scaled to fit the preview"' in body


def test_embed_mode_drops_the_bar_for_the_assets_tab(app):
    a, db = app
    embedded = a.dispatch("GET", "/page", {"embed": ["1"]}, b"").body
    assert '<header class="glass-bar">' not in embedded and "<article" in embedded
    assert "outfit gallery" in embedded                  # the page title stays in the tab


def test_a_page_outside_the_range_shows_the_last_page(app):
    _, db = app
    html = render_page(db, {"page": ["9999"]})
    assert "page " in html and '<article class="card">' in html


def test_outfit_record_carries_its_sheet_facts(app, tmp_path):
    a, db = app
    row = db.gallery()[0]
    folder = Path(a.root.root) / "gallery" / row["outfit_id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "outfit.json").write_text(json.dumps({
        "name": "Sheet test", "size": {"tier": "M", "label": "M", "height_cm": 170.0,
                                        "chest_cm": [90.0, 98.0]},
        "cloths": [{"piece": "Shirt", "fabric": "cotton", "points": 10,
                    "finished_cm": {"chest_girth": 104.0, "length": 56.7}}]}))
    rec = json.loads(a.dispatch("GET", f"/api/gallery/{row['outfit_id']}", {}, b"").body)
    assert rec["sheet"]["cloths"][0]["finished_cm"]["chest_girth"] == 104.0
    assert rec["sheet"]["size"]["chest_cm"] == [90.0, 98.0]


def test_reference_walk_holds_its_last_pose_after_the_measured_walk():
    import numpy as np

    from fitme.body.reference import ReferenceWalk
    from fitme.body.sizes import mannequin

    body = mannequin("young_adults", "female", "M")
    walk = ReferenceWalk(body, "ref_adult_female", 24)
    assert abs(walk.duration - 10.42) < 0.05             # the measured Dress.abc walk
    _, end = walk.pose(walk.duration - 1 / 24)
    _, later = walk.pose(walk.duration + 3.0)           # a 15 s video runs past the walk
    _, later2 = walk.pose(walk.duration + 4.5)
    assert np.allclose(later, later2) and np.allclose(later[:2], end[:2], atol=0.05)


def test_reference_walk_is_whole_fps_and_takes_the_route_and_ramp():
    """Regression for the real end-to-end run: the reference walk must keep a whole fps
    (the renderer rejects a float), take the measured route, and scale stepping by the ramp."""
    import numpy as np
    from fitme.body.reference import ReferenceWalk
    from fitme.body.sizes import mannequin
    walk = ReferenceWalk(mannequin("young_adults", "male", "M"), "ref_adult_male", 24)
    assert isinstance(walk.fps, int)
    assert walk.measured is True and walk.frames == 250
    _, rest = walk.pose(0.0, 0.0)
    _, moving = walk.pose(3.0, 1.0)
    assert np.allclose(rest[:2], [0.0, 0.0], atol=0.05)     # starts at the route's start
    assert np.linalg.norm(moving[:2] - rest[:2]) > 0.2       # the route really moves the body
    assert np.allclose(walk.pose(3.0)[1], moving)            # default ramp = full walk


def test_embedded_catalogue_keeps_its_mode_for_filters_and_pagination(app):
    a, _ = app
    body = a.dispatch('GET', '/page', {'embed': ['1'], 'per': ['2'], 'built': ['all']}, b'').body
    assert 'name="embed" value="1"' in body
    assert 'embed=1' in body and 'Next ›' in body
    assert 'repeat(2,minmax(0,1fr))' in body
    assert 'aria-label="Outfit catalogue"' in body
    assert 'aria-hidden="true"' in body
