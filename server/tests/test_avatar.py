"""Output 1: from typed-in measurements to a rigged avatar file.

These tests build real avatars, about 15 seconds each. The finished .glb is read here with nothing
but numpy, so a mistake in Blender or in our own export can't hide itself.
"""

import json
import struct

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.spatial import cKDTree

from fitme import avatar
from fitme.avatar import Person, Report, build_avatar
from fitme.body import model
from fitme.body.gait import Gait
from fitme.body.model import Body, Shape
from fitme.body.pose import skin, transforms

FEW = Person(sex="female", age=28, height=160, chest=88, waist=72, hip=96)
MANY = Person(sex="male", age=35, height=172, weight=70, neck=38, shoulder_width=44, chest=96,
              underbust=89, waist=84, hip=96, thigh=55, calf=37, upper_arm=30, wrist=17,
              sleeve=58.5, back_length=43.5, inseam=80)
EXTREMES = {
    "baby": Person(sex="male", age=1, height=76, chest=47, waist=47, hip=47),
    "large": Person(sex="female", age=50, height=150, chest=145, waist=145, hip=155),
    "thin": Person(sex="male", age=70, height=165, weight=42),
}


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    return tmp_path_factory.mktemp("avatars")


@pytest.fixture(scope="module", params=["female", "male"])
def built(request, folder):
    """(person, report, folder) for one woman with few numbers and one man with all of them."""
    person = FEW if request.param == "female" else MANY
    return person, build_avatar(person, folder, request.param), folder / request.param


class Glb:
    """The parts of a binary glTF file the tests look at."""

    def __init__(self, path):
        raw = path.read_bytes()
        magic, version, size = struct.unpack_from("<4sII", raw)
        assert (magic, version, size) == (b"glTF", 2, len(raw))
        n = struct.unpack_from("<I", raw, 12)[0]
        self.doc, self.blob = json.loads(raw[20:20 + n]), raw[28 + n:]
        self.skin = self.doc["skins"][0]
        (mesh,) = self.doc["meshes"]
        (part,) = mesh["primitives"]
        self.part = part["attributes"]

    def array(self, i: int) -> np.ndarray:
        a = self.doc["accessors"][i]
        view = self.doc["bufferViews"][a["bufferView"]]
        kind = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        assert "byteStride" not in view
        start = view.get("byteOffset", 0) + a.get("byteOffset", 0)
        flat = np.frombuffer(self.blob, kind, a["count"] * width, start)
        return flat.reshape(-1, width).astype(float)

    def joints(self) -> tuple[list[str], np.ndarray]:
        """Names and resting world matrices of the joints."""
        nodes = self.doc["nodes"]
        parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}

        def world(i):
            n = nodes[i]
            x, y, z, w = n.get("rotation", (0, 0, 0, 1))
            m = np.eye(4)
            m[:3, :3] = np.array([
                [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
            ]) * n.get("scale", (1, 1, 1))
            m[:3, 3] = n.get("translation", (0, 0, 0))
            return world(parent[i]) @ m if i in parent else m

        ids = self.skin["joints"]
        return [nodes[i]["name"] for i in ids], np.array([world(i) for i in ids])


def to_z_up(p: np.ndarray) -> np.ndarray:
    """glTF has Y up, everything else here has Z up."""
    return np.stack([p[:, 0], -p[:, 2], p[:, 1]], 1)


def test_typed_numbers_are_matched(built):
    person, report, _ = built
    assert report.match.ok and report.notes == []
    assert set(report.match.differences) == set(person.typed())
    assert report.match.largest_difference_cm <= 0.5


def test_file_is_life_size_and_stands_on_the_floor(built):
    person, report, out = built
    glb = Glb(out / "avatar.glb")
    p = to_z_up(glb.array(glb.part["POSITION"]))
    assert np.ptp(p[:, 2]) == pytest.approx(person.height / 100, abs=1e-3)
    assert p[:, 2].min() == pytest.approx(0, abs=1e-3)
    assert abs(p[:, 0].max() + p[:, 0].min()) < 0.01  # centred
    assert report.file_check.ok and report.file_check.closed_surface


def test_skeleton_rests_exactly_on_the_body(built):
    _, _, out = built
    glb, body = Glb(out / "avatar.glb"), Body.load(out / "body.npz")
    names, world = glb.joints()
    assert sorted(names) == sorted(body.bones)
    heads = np.array([body.bone(n) for n in names])
    assert np.abs(to_z_up(world[:, :3, 3]) - heads).max() < 1e-4
    # at rest every joint must cancel its bind matrix, or the avatar would open deformed
    bind = glb.array(glb.skin["inverseBindMatrices"]).reshape(-1, 4, 4).transpose(0, 2, 1)
    assert np.abs(world @ bind - np.eye(4)).max() < 1e-4


def test_avatar_walks_like_the_body(built):
    """The file keeps four bones per point, all that phone viewers support; the body has more.

    That moves a few points on the shoulder blades by about 1 cm in mid-step. Videos are made from
    the exact body, so this only has to look right in a preview.
    """
    _, _, out = built
    glb, body = Glb(out / "avatar.glb"), Body.load(out / "body.npz")
    v = to_z_up(glb.array(glb.part["POSITION"]))
    weight = glb.array(glb.part["WEIGHTS_0"])
    assert np.abs(weight.sum(1) - 1).max() < 1e-3
    names, _ = glb.joints()
    bone = np.array([body.bones.index(n) for n in names])[glb.array(glb.part["JOINTS_0"]).astype(int)]
    gap, same = cKDTree(body.vertices).query(v)
    assert gap.max() < 1e-4
    gait = Gait(body)
    for t in (0.0, 0.3, 0.6, 0.9):
        q, p = transforms(body, *gait.pose(t))
        moved = np.einsum("vk,vkij,vkj->vi", weight, q[bone], v[:, None] - body.heads[bone])
        moved += np.einsum("vk,vki->vi", weight, p[bone])
        off = np.linalg.norm(moved - skin(body, q, p)[same], axis=1)
        assert off.mean() < 0.0002
        assert np.mean(off > 0.003) < 0.01
        assert off.max() < 0.015


def test_measurements_file(built):
    person, report, out = built
    saved = Report.model_validate_json((out / "measurements.json").read_text())
    assert saved == report
    assert saved.typed == person.typed()
    assert sorted([*saved.typed, *saved.estimated]) == sorted(saved.measurements)
    assert all(np.isfinite(x) and x > 0 for x in saved.measurements.values())
    assert sorted(p.name for p in out.iterdir()) == ["avatar.glb", "body.npz", "measurements.json"]


def test_body_can_be_rebuilt_from_the_measurements_file(built):
    _, report, out = built
    again = model.build(Shape.from_dict(report.body_model["shape"]))
    assert np.abs(again.vertices - Body.load(out / "body.npz").vertices).max() < 1e-5


@pytest.mark.parametrize("name", EXTREMES)
def test_unusual_bodies(name, folder):
    report = build_avatar(EXTREMES[name], folder, name)
    assert report.match.ok and report.file_check.ok


def test_impossible_combination_is_reported(folder):
    """Heavy, but thin everywhere. The avatar is still made, and says what doesn't fit."""
    odd = Person(sex="female", age=30, height=165, weight=90, chest=88, waist=70, hip=96)
    report = build_avatar(odd, folder, "odd")
    assert not report.match.ok
    assert any("weight" in n for n in report.notes)


@pytest.mark.parametrize(("change", "word"), [
    ({"chest": 38}, "chest"),  # inches
    ({"height": 5.4}, "height"),  # feet
    ({"weight": 400}, "weight"),
    ({"weight": 140, "height": 120}, "weight"),
    ({"age": 95}, "age"),
    ({"waist": float("nan")}, "waist"),
    ({"hip": -96}, "hip"),
    ({"sex": "f"}, "sex"),
    ({"bust": 88}, "bust"),  # not a field: refuse it, so a misspelt name is never ignored
])
def test_wrong_input_is_refused(change, word):
    with pytest.raises(ValidationError, match=word):
        Person(**FEW.model_dump(exclude_none=True) | change)


def test_unlikely_pairs_are_pointed_out():
    def notes(**sizes):
        return Person(sex="female", age=30, height=158, **sizes).unlikely()

    assert notes(chest=88, waist=72, hip=96) == []
    assert "chest 110 cm and waist 60 cm" in notes(chest=110, waist=60, hip=80)[0]
    assert "waist 96 cm and hip 72 cm" in notes(waist=96, hip=72)[0]


@pytest.mark.parametrize(("sex", "age", "height", "expected"), [
    ("male", 5, 160, True),
    ("female", 0, 66, True),  # a baby typed as age 0
    ("female", 12, 140, False),
    ("male", 17, 186, False),
])
def test_height_that_does_not_suit_a_childs_age_is_pointed_out(sex, age, height, expected):
    notes = Person(sex=sex, age=age, height=height).unlikely()
    assert any("unusual at age" in n for n in notes) == expected


def test_nothing_is_left_behind_when_export_fails(tmp_path, monkeypatch):
    def broken(*_):
        raise RuntimeError("Blender stopped")

    monkeypatch.setattr(avatar, "export", broken)
    with pytest.raises(RuntimeError, match="Blender stopped"):
        build_avatar(Person(sex="male", age=30, height=170), tmp_path, "gone")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("bad", ["../up", "a/b", "", "x" * 65, "a b"])
def test_avatar_id_cannot_leave_the_folder(bad, tmp_path):
    with pytest.raises(ValueError, match="avatar_id"):
        build_avatar(FEW, tmp_path / "in", bad or " ")


def test_command_line(tmp_path, capsys):
    base = ["--sex", "male", "--age", "35", "--height", "172", "--out", str(tmp_path)]
    assert avatar.main([*base, "--chest", "38"]) == 2
    assert "chest 38 cm doesn't fit a height of 172 cm" in capsys.readouterr().err
    (tmp_path / "taken").mkdir()
    assert avatar.main([*base, "--id", "taken"]) == 2
    assert "already exists" in capsys.readouterr().err
