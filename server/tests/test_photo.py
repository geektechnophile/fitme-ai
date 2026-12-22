"""Sprint 8: outfit photo in, gallery asset out — QC, reading, texture, topology, the build."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.garment.spec import GarmentSpec, Skirt, Top, Trousers  # noqa: E402
from fitme.photo import classify, pipeline, qc, texture, validate  # noqa: E402


def garment_photo(kind: str = "top", size: tuple[int, int] = (768, 1024),
                  colour=(40, 56, 96), stripes: bool = False) -> np.ndarray:
    """A garment on a plain wall — drawn, but with the edges and shading of a photo."""
    from PIL import Image, ImageDraw, ImageFilter

    w, h = size
    cx, top, bottom = w // 2, int(0.12 * h), int(0.88 * h)
    if kind == "top":
        shapes = [[(cx - 110, top + 90), (cx - 110, bottom), (cx + 110, bottom), (cx + 110, top + 90)],
                  [(cx - 110, top + 95), (cx - 250, top + 140), (cx - 235, top + 320), (cx - 110, top + 260)],
                  [(cx + 110, top + 95), (cx + 250, top + 140), (cx + 235, top + 320), (cx + 110, top + 260)]]
        hole = (cx - 70, top + 40, cx + 70, top + 150)  # the neck opening
    elif kind == "trousers":
        shapes = [[(cx - 150, top + 60), (cx + 150, top + 60), (cx + 160, bottom),
                   (cx + 40, bottom), (cx + 20, top + 400), (cx - 20, top + 400),
                   (cx - 40, bottom), (cx - 160, bottom)]]
        hole = None
    else:  # skirt
        shapes = [[(cx - 120, top + 80), (cx + 120, top + 80), (cx + 300, bottom), (cx - 300, bottom)]]
        hole = None

    cut = Image.new("L", (w, h), 0)  # where the cloth is
    for poly in shapes:
        ImageDraw.Draw(cut).polygon(poly, fill=255)
    if hole:
        ImageDraw.Draw(cut).ellipse(hole, fill=0)

    cloth = Image.new("RGB", (w, h), colour)
    if stripes:
        d = ImageDraw.Draw(cloth)
        for y in range(0, h, 26):
            d.line((0, y, w, y), fill=tuple(min(255, c + 90) for c in colour), width=8)
    wall = Image.new("RGB", (w, h), (230, 230, 228))
    im = Image.composite(cloth, wall, cut)
    a = np.asarray(im.filter(ImageFilter.GaussianBlur(0.6)), np.float32)
    rng = np.random.default_rng(7)
    return np.clip(a + rng.normal(0, 1.2, a.shape), 0, 255).astype(np.uint8)


def test_photo_qc_passes_a_good_shot():
    photo = garment_photo()
    report = qc.check(photo)
    assert report["passed"], report["faults"]
    assert report["garment"]["bbox"] is not None


def test_photo_qc_names_each_problem_and_what_to_do():
    tiny = garment_photo(size=(200, 260))
    r = qc.check(tiny)
    assert "LOW_RESOLUTION" in r["faults"]
    dark = np.clip(garment_photo().astype(np.float32) * 0.08, 0, 255).astype(np.uint8)
    r = qc.check(dark)
    assert "UNDEREXPOSED" in r["faults"]
    from PIL import Image, ImageFilter

    soft = np.asarray(Image.fromarray(garment_photo()).filter(ImageFilter.GaussianBlur(10)))
    r = qc.check(soft)
    assert "BLURRY" in r["faults"]
    empty = np.full((768, 1024, 3), 230, np.uint8)
    r = qc.check(empty)
    assert "NO_GARMENT" in r["faults"]
    guide = qc.recapture(r["faults"])
    assert guide and all(g["instruction"] for g in guide)


def test_photo_qc_sees_a_covered_garment():
    photo = garment_photo()
    w = photo.shape[1]
    photo[280:650, w // 2 - 70:w // 2 + 70] = (230, 230, 228)  # something laid on it
    r = qc.check(photo)
    assert "OCCLUDED" in r["faults"] or "GARMENT_UNCLEAR" in r["faults"], r["garment"]


def test_reader_builds_a_valid_spec_for_each_kind():
    for kind, cls in (("top", Top), ("trousers", Trousers), ("skirt", Skirt)):
        photo = garment_photo(kind)
        mask = qc.garment_mask(photo)
        spec, analysis = classify.read(photo, mask)
        assert isinstance(spec.pieces[0], cls), (kind, analysis)
        GarmentSpec.model_validate(spec.model_dump(mode="json"))  # the engine can build it
        assert analysis["view_coverage"] == "front_only"
    photo = garment_photo("top", colour=(30, 30, 30))
    spec, _ = classify.read(photo, qc.garment_mask(photo))
    assert "black" in spec.name.lower()


def test_reader_sees_colour_pattern_and_the_back():
    front = garment_photo(colour=(40, 56, 96))
    back = garment_photo(colour=(40, 56, 96), stripes=True)
    spec, analysis = classify.read(front, qc.garment_mask(front),
                                   back=back, back_mask=qc.garment_mask(back))
    assert analysis["view_coverage"] == "front_back"
    assert analysis["back"]["pattern"] == "stripe"
    striped = garment_photo(colour=(60, 70, 110), stripes=True)
    spec2, analysis2 = classify.read(striped, qc.garment_mask(striped))
    assert analysis2["pattern"] == "stripe"


def test_texture_projects_the_photo_but_keeps_the_seams():
    from PIL import Image

    from fitme.garment.paint import Layout

    photo = garment_photo()
    mask = qc.garment_mask(photo)
    layout = Layout.pack({"front": (0.0, 0.0, 0.3, 0.4), "back": (0.32, 0.0, 0.62, 0.4),
                          "trim": (0.64, 0.0, 0.7, 0.1)})
    painted = np.full((layout.size[1], layout.size[0], 3), 240, np.uint8)
    fl, ft, _, _, fw, fh = (int(round(x)) for x in layout.place["front"])
    bl, bt, _, _, bw, bh = (int(round(x)) for x in layout.place["back"])
    tl, tt, _, _, tw, th = (int(round(x)) for x in layout.place["trim"])
    seam = (ft + fh // 2, fl + fw // 2)
    painted[seam] = 60  # a seam stitch in the middle of the front panel
    out = np.asarray(texture.project(Image.fromarray(painted), layout, (photo, mask)))
    centre = out[ft + fh // 2, fl + fw // 2]
    near = out[ft + fh // 2, fl + fw // 2 + 4]
    assert out[ft + 4, fl + 4].mean() < 200       # the photo, not the painted white
    assert centre.mean() < near.mean() - 8        # the seam survives as shading
    assert out[tt + 2, tl + 2].mean() > 200       # trim panels keep the painted cloth
    assert abs(int(out[bt + 4, bl + 4].mean()) - int(out[ft + 4, fl + 4].mean())) < 15
    # with a real back photo, the back panel takes it instead of falling back
    back = garment_photo(colour=(150, 60, 60))
    out2 = np.asarray(texture.project(Image.fromarray(painted), layout,
                                      (photo, mask), (back, qc.garment_mask(back))))
    assert out2[bt + 4, bl + 4][0] > out2[bt + 4, bl + 4][2]  # the red back, not the navy front


def test_manifold_report_reads_topology():
    v = np.zeros((9, 3))
    quads = np.array([[0, 1, 4, 3], [1, 2, 5, 4], [3, 4, 7, 6], [4, 5, 8, 7]])
    r = validate.mesh_report(v, quads)
    assert r["manifold"] and r["boundary_edges"] == 8 and r["non_manifold_edges"] == 0
    bent = np.array([[0, 1, 4, 3], [1, 2, 5, 4], [3, 4, 7, 6], [4, 5, 8, 7], [1, 4, 5, 2]])
    r = validate.mesh_report(v, bent)
    assert not r["manifold"] and r["non_manifold_edges"] >= 1
    tri = np.array([[0, 1, 2, 2], [0, 0, 1, 1]])
    r = validate.mesh_report(v, tri)
    assert r["degenerate_faces"] == 1  # [0,0,1,1] has only two distinct points


def test_pipeline_rejects_a_bad_photo_with_guidance(tmp_path):
    from PIL import Image

    Image.fromarray(garment_photo(size=(240, 320))).save(tmp_path / "tiny.jpg")
    report = pipeline.run(tmp_path / "tiny.jpg", tmp_path / "gallery")
    assert report["outcome"] == "rejected"
    assert any(g["code"] == "LOW_RESOLUTION" for g in report["guidance"])
    assert not any((tmp_path / "gallery").glob("photo-*"))  # nothing half-made is left


def test_the_full_chain_makes_a_selectable_gallery_asset(tmp_path):
    from fitme.garment.outfit import assemble, frame_for
    from fitme.body.sizes import mannequin
    from fitme.server.db import Database
    from fitme.server.gallery import scan_built
    from fitme.server.storage import DataRoot
    from PIL import Image

    root = DataRoot(tmp_path / "data")
    gallery = root.root / "gallery"
    gallery.mkdir(parents=True, exist_ok=True)
    Image.fromarray(garment_photo()).save(tmp_path / "front.jpg")
    report = pipeline.run(tmp_path / "front.jpg", gallery, sex="female",
                          pixels=420, samples=4)
    assert report["outcome"] in ("fitted", "needs_review"), report.get("error")
    folder = Path(report["folder"])
    assert (folder / "outfit.glb").stat().st_size > 10_000      # Output 4
    assert (folder / "thumbnail.jpg").is_file()                 # inspectable
    assert (folder / "outfit.json").is_file() and (folder / "pattern.svg").is_file()
    o = json.loads((folder / "outfit.json").read_text())
    assert o["view_coverage"] == "front_only"
    assert o["spec"]["pieces"][0]["kind"] == "top"
    # selectable for fitting: the stored spec dresses a body again
    spec = GarmentSpec.model_validate(o["spec"])
    body = mannequin("young_adults", "female", "M")
    dressed = assemble(spec, frame_for(body), frame_for(body))
    assert dressed.cloths and all(len(c.faces) for c in dressed.cloths)
    # registered: the gallery database sees it as a built outfit
    db = Database(root.root / "app.db")
    assert scan_built(db, root) >= 1
    rows = db.gallery()
    mine = [r for r in rows if r["outfit_id"] == report["outfit_id"]]
    assert mine and mine[0]["built"] == 1 and mine[0]["preview"] == "outfit.glb"


def test_the_same_photo_rebuilds_the_same_asset(tmp_path):
    (tmp_path / "front.jpg").write_bytes(b"same photo")
    a = pipeline.photo_id("Navy Top", "female", '{"x": 1}', tmp_path / "front.jpg")
    b = pipeline.photo_id("Navy Top", "female", '{"x": 1}', tmp_path / "front.jpg")
    c = pipeline.photo_id("Navy Top", "female", '{"x": 2}', tmp_path / "front.jpg")
    assert a == b != c
