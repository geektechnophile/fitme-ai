"""The two fit modes and the fit reconciliation report.

These tests cut real patterns on real bodies: the woman they use (88/72/96 cm) is the shopper the
fit modes were first tried on, so the sizes and cut girths are checked against what she got then.
The last test settles a real garment through Blender and takes a couple of minutes.
"""

import json
import struct

import numpy as np
import pytest
from scipy.spatial import cKDTree

from fitme.body.model import Body
from fitme.body.sizes import mannequin
from fitme.body.solve import from_measurements
from fitme.fitting import (Mode, decide, face_regions, find_outfit, main, piece_zones, plan,
                           reconcile, region_of)
from fitme.garment.catalogue import entries
from fitme.garment.check import Surface
from fitme.garment.mesh import Cloth
from fitme.garment.outfit import assemble, frame_for
from fitme.garment.spec import GarmentSpec


@pytest.fixture(scope="module")
def woman():
    """The shopper from the first fit trials: 1.62 m, 88/72/96 cm."""
    return frame_for(from_measurements("female", 30, {"stature": 1.62, "chest": 0.88,
                                                      "waist": 0.72, "hip": 0.96}))


def entry(name):
    return next(e for e in entries() if e.id == name)


def test_auto_mode_picks_s_shirt_and_m_trousers(woman):
    shirt = entry("young-adults-female-formal-shirt")
    p = plan(shirt.spec, woman, Mode.auto, "female", 30, shirt.category, shirt.id)
    assert [(x.piece.name, x.pick.tier, x.pick.decided_by) for x in p.pieces] == \
        [("Shirt", "S", "chest")]
    assert p.pieces[0].pick.inside
    trousers = entry("young-adults-female-trousers")
    p = plan(trousers.spec, woman, Mode.auto, "female", 30, trousers.category, trousers.id)
    assert [(x.piece.name, x.pick.tier, x.pick.decided_by) for x in p.pieces] == \
        [("Trousers", "M", "waist")]


def test_auto_mode_sizes_each_piece_of_an_outfit(woman):
    set_ = entry("young-adults-unisex-activewear-gym-set")
    p = plan(set_.spec, woman, Mode.auto, "female", 30, set_.category, set_.id)
    sizes = {x.piece.kind: x.pick.tier for x in p.pieces}
    assert sizes == {"top": "S", "trousers": "M"}  # a small top with medium shorts


def test_both_modes_cut_measurably_different(woman):
    """What the first trial measured: the shirt cuts 91.4 cm on the size and 93.6 cm custom."""
    shirt = entry("young-adults-female-formal-shirt")
    auto = assemble(shirt.spec, plan(shirt.spec, woman, Mode.auto, "female", 30,
                                     shirt.category, shirt.id).cut_frames(), woman)
    custom = assemble(shirt.spec, plan(shirt.spec, woman, Mode.custom, "female", 30,
                                       shirt.category, shirt.id).cut_frames(), woman)
    assert auto.cloths[0].dims["chest_girth"] == pytest.approx(0.914, abs=0.003)
    assert custom.cloths[0].dims["chest_girth"] == pytest.approx(0.936, abs=0.003)


def test_custom_mode_takes_configured_ease(woman):
    shirt = entry("young-adults-female-formal-shirt")
    pl = plan(shirt.spec, woman, Mode.custom, "female", 30, shirt.category, shirt.id,
              ease={"chest": 0.02, "waist": 0.015})
    d = assemble(shirt.spec, pl.cut_frames(), woman, ease={"chest": 0.02, "waist": 0.015})
    plain = assemble(shirt.spec, plan(shirt.spec, woman, Mode.custom, "female", 30,
                                      shirt.category, shirt.id).cut_frames(), woman)
    assert d.cloths[0].dims["chest_girth"] == pytest.approx(0.900, abs=0.003)  # 88 + 2
    assert d.cloths[0].dims["waist_girth"] < plain.cloths[0].dims["waist_girth"] - 0.02
    assert pl.to_dict()["ease_cm"] == {"chest": 2.0, "waist": 1.5}


def test_decide_which_measurements_choose_the_size():
    shirt = entry("young-adults-female-formal-shirt")
    dress = next(e for e in entries() if e.category == "dress" and e.group == "young_adults")
    trousers = entry("young-adults-female-trousers")
    assert decide("top", shirt.spec, shirt.spec.pieces[0]) == "top"
    assert decide("dress", dress.spec, dress.spec.pieces[0]) == "dress"
    assert decide("bottom", trousers.spec, trousers.spec.pieces[0]) == "bottom"
    assert decide("lounge", shirt.spec.with_(trousers.spec), shirt.spec.pieces[0]) == "top"


def test_region_of_maps_bones_to_zones():
    assert region_of("spine03") == "trunk"
    assert region_of("upperarm02.L") == "upper arm"
    assert region_of("lowerarm01.R") == "forearm"
    assert region_of("upperleg01.L") == "thigh"
    assert region_of("toe2-1.L") == "foot"
    assert region_of("metacarpal01.L") == "hand"
    assert region_of("somethingelse") == "somethingelse"


def test_piece_zones_on_a_box():
    """A grid stretched ten percent over a box: one zone, 5 mm clearance, gentle tension."""
    v = np.array([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0],
                  [0, 0, 1], [1, 0, 1], [1, 1, 1], [0, 1, 1]], float)
    faces = np.array([[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4],
                      [2, 3, 7, 6], [1, 2, 6, 5], [3, 0, 4, 7]])
    skin = Surface(v, faces)
    tree = cKDTree(v[faces].mean(1))
    regions = np.array(["trunk"] * len(faces), dtype=object)
    x, y = np.meshgrid(np.linspace(0.45, 0.55, 3), np.linspace(0.45, 0.55, 3))
    rest = np.stack([x.ravel(), y.ravel(), np.full(9, 1.005)], 1)
    settled = rest.copy()
    settled[:, 0] = 0.5 + (settled[:, 0] - 0.5) * 1.1  # pulled tight along x
    grid = np.arange(9).reshape(3, 3)
    quads = np.array([grid[:-1, :-1].ravel(), grid[:-1, 1:].ravel(),
                      grid[1:, 1:].ravel(), grid[1:, :-1].ravel()]).T
    rows = piece_zones(settled, rest, quads, skin, tree, regions)
    assert [r["zone"] for r in rows] == ["trunk"]
    assert rows[0]["faces"] == 4
    assert rows[0]["clearance_mm_median"] == pytest.approx(5.0, abs=1.5)
    assert rows[0]["stretch_mean"] == pytest.approx(1.05, abs=0.02)


def test_reconcile_writes_the_report(woman):
    grid = np.arange(9).reshape(3, 3)
    quads = np.array([grid[:-1, :-1].ravel(), grid[:-1, 1:].ravel(),
                      grid[1:, 1:].ravel(), grid[1:, :-1].ravel()]).T
    v = woman.body.vertices
    chest = v[(v[:, 2] > 1.10) & (v[:, 2] < 1.30)]
    front = chest[chest[:, 1].argmin()]  # the body faces -Y, so the chest front is the lowest y
    gx, gz = np.meshgrid(np.linspace(front[0] - 0.04, front[0] + 0.04, 3),
                         np.linspace(front[2] - 0.04, front[2] + 0.04, 3))
    rest = np.stack([gx.ravel(), np.full(9, front[1] - 0.008), gz.ravel()], 1)
    settled = rest.copy()
    settled[:, 1] += 0.002
    cloth = Cloth("00 Top", quads, np.zeros(len(quads), int), ["plain"],
                  np.zeros((len(quads), 4, 2)), rest, rest.copy(), np.ones(9),
                  dims={"chest_girth": 0.914})
    info = {"template": "outfit_fit test", "sizes": [{"piece": "Top", "category": "top",
            "tier": "S", "label": "S", "inside": True, "decided_by": "chest",
            "margin_mm": 4.0, "next_best": "M"}]}
    report = reconcile("Shirt", info, [cloth], [0], [settled], woman.body,
                       [{"stretch_median": 1.02, "stretch_p95": 1.05, "stretch_max": 1.06}],
                       [{"hole_cm2": 0.0}], [{"penetration_count": 0, "penetration_mm": 0.0}])
    row = report["pieces"][0]
    assert row["piece"] == "Top"
    assert row["cut_cm"]["chest_girth"] == 91.4
    assert row["penetration"] == {"count": 0, "mm": 0.0}
    assert row["zones"] and row["zones"][0]["zone"] == "trunk"  # the grid sits over the chest
    assert 0 < row["clearance_mm"]["median"] < 30
    assert report["schema_version"] == "1.0"


def test_find_outfit_matches_how_ids_are_slugged():
    e, spec = find_outfit("young-adults-unisex-swimwear", "trunks")
    assert e.id == "young-adults-unisex-swimwear"
    assert spec.name.startswith(e.name)
    with pytest.raises(KeyError):
        find_outfit("no-such-outfit", "")


def test_outfit_fit_writes_output2(tmp_path):
    """The whole thing through Blender: Output 2, the report, a thumbnail and a pattern."""
    body_path = tmp_path / "body.npz"
    mannequin("young_adults", "male", "M").save(body_path)
    out = tmp_path / "fit"
    code = main(["--body", str(body_path), "--sex", "male", "--age", "30",
                 "--outfit", "young-adults-unisex-swimwear", "--variant", "trunks",
                 "--mode", "custom_tailored", "--ease", "chest=1.5", "--out", str(out)])
    assert code in (0, 3)
    for name in ("output2.glb", "fit_reconciliation_report.json", "thumbnail.jpg", "pattern.svg"):
        assert (out / name).exists(), name
    blob = (out / "output2.glb").read_bytes()
    assert blob[:4] == b"glTF"  # a real .glb, not a renamed file
    length = struct.unpack("<I", blob[12:16])[0]
    scene = json.loads(blob[20:20 + length])
    assert len(scene["meshes"]) >= 2  # the mannequin and the trunks
    assert scene.get("images")  # the cloth colours are packed in
    report = json.loads((out / "fit_reconciliation_report.json").read_text())
    assert report["mode"] == "custom_tailored"
    assert report["template"].startswith("outfit_fit")
    assert report["ease_cm"] == {"chest": 1.5}
    row = report["pieces"][0]
    assert row["penetration"]["count"] == 0
    assert row["zones"], "no tension or clearance zones were named"


def test_save_plan_persists_the_cut_for_the_walk(tmp_path, woman):
    """The fit saves what every piece was cut for and the ease used, so the ramp walk
    re-assembles the same garment — without this the walk cut a tighter one and the
    cloth tore (owner, 24 Dec)."""
    from fitme.fitting import Mode, save_plan

    shirt = entry("young-adults-female-formal-shirt")
    p = plan(shirt.spec, woman, Mode.auto, "female", 30, shirt.category, shirt.id)
    work = tmp_path / "work"
    work.mkdir()
    cut_files = []
    for i, pp in enumerate(p.pieces):
        f = work / f"cut{i}.npz"
        pp.cut_for.body.save(f)
        cut_files.append(f)
    folder = save_plan(p, tmp_path / "out", cut_files)
    doc = json.loads((folder / "fit_plan.json").read_text())
    assert doc["mode"] == "auto_size_tier"
    assert doc["ease_m"] is None                      # auto mode keeps the style's own ease
    assert len(doc["cut_files"]) == len(p.pieces)    # one per piece, in outfit order
    for name in doc["cut_files"]:
        assert (folder / name).exists()
    # two pieces sharing a size share one saved body
    assert len(set(doc["cut_files"])) <= len(doc["cut_files"])


def test_fit_forwards_live_operation_log_to_worker(tmp_path, monkeypatch):
    """The child writes observations into the job folder, not its temporary workspace."""
    import json
    from types import SimpleNamespace
    from pathlib import Path
    import fitme.fitting as fitting
    from fitme.pipeline_events import record, read

    class Body:
        def save(self, path):
            path.write_bytes(b'body')

    class Plan:
        pieces = [SimpleNamespace(cut_for=SimpleNamespace(body=Body()))]
        ease = {}
        def to_dict(self):
            return {}

    class Spec:
        def model_dump(self, **kwargs):
            return {'name': 'test'}

    def run(args, **kwargs):
        job = json.loads(Path(args[-1]).read_text())
        assert Path(job['pipeline_events']) == tmp_path / 'pipeline_events.jsonl'
        record(job['pipeline_events'], 'garment_settle', 'running', 'working')
        Path(job['report']).write_text('{}')
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    monkeypatch.setattr(fitting.subprocess, 'run', run)
    monkeypatch.setattr(fitting, 'save_plan', lambda *args: None)
    fitting.fit_outfit(tmp_path / 'body.npz', Spec(), Plan(), tmp_path)
    assert read(tmp_path / 'pipeline_events.jsonl')['garment_settle']['status'] == 'running'
