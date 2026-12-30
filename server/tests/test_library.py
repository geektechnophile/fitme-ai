"""The garment library: ids, name selection, fingerprints, the flat pattern and who shows skin."""

import numpy as np
import pytest

from fitme.body.sizes import mannequin
from fitme.garment.catalogue import entries
from fitme.garment.drawing import draw, outline
from fitme.garment.finish import Cover, bare_skin
from fitme.garment.mesh import vertex_normals
from fitme.garment.outfit import assemble, frame_for
from fitme.library import SIM, builds, fingerprint, main

TEES = ["young-adults-male-polo-shirt"]


def square(n: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """An n x n grid in the xy plane: points and counter-clockwise cells (normals +z)."""
    pts = np.array([[i / n, j / n, 0.0] for i in range(n) for j in range(n)])
    f = []
    for i in range(n - 1):
        for j in range(n - 1):
            a = i * n + j
            f.append([a, a + n, a + n + 1, a + 1])
    return pts, np.array(f)


def rim_of(v: np.ndarray) -> np.ndarray:
    """The border points of a flat grid: where the hem is."""
    lo, hi = v.min(0), v.max(0)
    on = (v[:, 0] == lo[0]) | (v[:, 0] == hi[0]) | (v[:, 1] == lo[1]) | (v[:, 1] == hi[1])
    return v[on]


def face_names(body) -> np.ndarray:
    """The bone name of each corner of each face: (faces, 4)."""
    v = body.vertices
    names = np.array(body.bones)[body.weight_idx[np.arange(len(v)), body.weight_val.argmax(1)]]
    return names[body.faces]


def test_every_build_has_its_own_id():
    bs = builds(None, (), ("M",))
    assert len({b.id for b in bs}) == len(bs), "two builds wrote the same folder"
    for b in bs:
        assert b.id.startswith(b.entry.id)
        assert b.id.endswith(b.tier.lower())
        assert b.title
        assert b.entry.wave in (1, 2, 3)


def test_a_name_selects_only_its_own_garments(capsys):
    picked = builds(None, TEES, ("M",))
    assert picked and all(b.id.startswith(TEES[0]) for b in picked)
    with pytest.raises(KeyError):
        builds(None, ["no-such-garment"], ("M",))


def test_main_says_no_for_an_unknown_name(capsys):
    assert main(["no-such-garment"]) == 2
    assert "no-such-garment" in capsys.readouterr().err


def test_list_shows_every_garment(capsys):
    assert main(["--list"]) == 0
    out = capsys.readouterr().out
    assert TEES[0] in out
    assert "242 garments" in out


def test_the_fingerprint_moves_when_the_settings_do():
    b = builds(None, TEES, ("M",))[0]
    here = fingerprint(b, SIM)
    assert here == fingerprint(b, SIM)
    assert here != fingerprint(b, {**SIM, "pixels": 7})


def test_outline_is_one_closed_edge():
    a = np.array([[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]])
    b = np.array([[[1.0, 0.0], [2.0, 0.0], [2.0, 1.0], [1.0, 1.0]]])
    loops = outline(np.concatenate([a, b]))  # two unit squares sharing an edge
    assert len(loops) == 1
    loop = loops[0]
    assert len(loop) == 7  # six corners plus the first one again
    assert np.allclose(loop[0], loop[-1])
    assert np.allclose(loop.min(0), 0.0) and np.allclose(loop.max(0), [2.0, 1.0])


def test_a_pattern_is_drawn_in_millimetres_and_names_the_panels():
    spec = next(e for e in entries() if e.id == TEES[0]).variants[0][1]
    body = frame_for(mannequin("young_adults", "male", "M"))
    dressed = assemble(spec, body, body)
    pieces = [spec.ordered()[i] for i in dressed.piece_of]
    svg = draw(dressed.cloths, pieces, spec.name)
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert 'mm"' in svg, "the sheet is sized in millimetres"
    assert "cm" in svg, "the sizes are printed on it"
    assert "Polo (cotton)" in svg
    assert "sleeve" in svg and "front" in svg
    assert svg.count("<path") >= 2 * len(dressed.cloths)


def test_cover_hides_points_straight_under_it_and_leaves_the_rest():
    v, f = square()
    cover = Cover(v, f, rim_of(v))
    p = np.array([[0.15, 0.15, 0.0], [5.0, 5.0, 0.0], [0.0, 0.15, 0.0]])
    n = np.tile([0.0, 0.0, 1.0], (3, 1))  # skin facing up at the layer
    under = cover.hides(p, n, 1.0, 0.008, 0.020)
    assert under.tolist() == [True, False, False]  # far away is not; under the rim edge is not


def test_a_vest_does_not_hide_a_sleeve_hanging_beside_it():
    v, f = square()
    cover = Cover(v, f, rim_of(v))
    p = np.array([[0.15, 0.15, 0.0]])
    side = np.array([[1.0, 0.0, 0.0]])  # the skin faces across, not up
    assert not cover.hides(p, side, 1.0, 0.012, 0.028).any()


def test_a_head_and_hands_stay_no_matter_what_is_worn():
    body = mannequin("young_adults", "female", "M")
    v, faces = body.vertices, body.faces
    n4 = face_names(body)
    head = (np.char.startswith(n4, "head") | np.char.startswith(n4, "eye")).all(1)
    wrist = (np.char.startswith(n4, "wrist") | np.char.startswith(n4, "finger")).all(1)
    assert head.any() and wrist.any()

    centres = v[faces].mean(1)
    corners = vertex_normals(v, faces)[faces]
    fn = corners / np.maximum(np.linalg.norm(corners, axis=2, keepdims=True), 1e-12)
    band = (centres[:, 2] > 1.0) & (centres[:, 2] < 1.3) & (fn.mean(1)[:, 1] < -0.3)
    patch = np.unique(faces[band])
    assert len(patch) > 20, "no chest to cover"
    local = np.searchsorted(patch, faces[band])
    cover = Cover(v[patch] + vertex_normals(v, faces)[patch] * 0.003, local, np.zeros((0, 3)))

    drawn = bare_skin(body, [cover])
    assert drawn[head].all() and drawn[wrist].all()
    assert not drawn[~(head | wrist)].all(), "somebody in a shirt still showed their chest"


def test_with_nothing_worn_everything_is_drawn():
    body = mannequin("young_adults", "female", "M")
    assert bare_skin(body, []).all()
