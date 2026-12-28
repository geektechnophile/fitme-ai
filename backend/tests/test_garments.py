"""The draft has to be the garment that was asked for.

A nursing bra came back from SwiftTailor as `skirt_front` and `skirt_back` —
64 × 58 cm — and the studio sewed it, rendered it and graded it 100/100. These
tests are the reason that cannot happen quietly again: the class vocabulary is
read back as a garment family, and a draft whose families have nothing in common
with the request is refused with a sentence the user can act on.
"""

from __future__ import annotations

from app import garments


def _panels(**sizes: tuple[float, float]) -> dict[str, tuple[float, float]]:
    return dict(sizes)


# ------------------------------------------------------------------ families
def test_panel_classes_are_read_back_as_families():
    assert garments.family_of("skirt_front") == "skirt"
    assert garments.family_of("skirt_back_3") == "skirt"
    assert garments.family_of("ins_skirt_front_2") == "skirt"
    assert garments.family_of("left_ftorso") == "torso"
    assert garments.family_of("right_btorso") == "torso"
    assert garments.family_of("pant_f_l") == "pant"
    assert garments.family_of("left_sleeve_b") == "sleeve"
    assert garments.family_of("left_collar_front") == "collar"
    assert garments.family_of("right_hood") == "hood"
    assert garments.family_of("wb_back") == "waistband"
    # a cuff of a skirt is a skirt part, not a sleeve part
    assert garments.family_of("sl_left_cuff_skirt_f") == "skirt"


def test_the_mocks_own_panel_names_are_never_judged():
    """`front`/`back` are not in the model's vocabulary, so the family rule
    stays quiet — a draft is not refused for being named plainly."""
    for name in ("front", "back", "waistband", "band", "panel_0", "scrap"):
        assert garments.family_of(name) is None or isinstance(garments.family_of(name), str)
    assert garments.audit("Nursing Bra", {"front": (22, 18), "back": (22, 18)}) == []
    assert garments.audit("Polo T-Shirt", {"front": (40, 50), "back": (40, 50)}) == []


def test_a_request_maps_to_the_families_it_may_be_made_of():
    assert garments.expected_families("Nursing Bra") == frozenset({"torso", "sleeve"})
    assert garments.expected_families("Lace Bralette") == frozenset({"torso", "sleeve"})
    assert garments.expected_families("Pleated Skirt") == frozenset({"skirt"})
    assert garments.expected_families("Slim Jeans") == frozenset({"pant"})
    assert "torso" in garments.expected_families("Wrap Dress")
    assert "torso" in garments.expected_families("Polo T-Shirt")
    # nothing in the table: no opinion
    assert garments.expected_families("Baguette Bag") is None


# --------------------------------------------------------------------- audit
def test_a_skirt_drafted_for_a_bra_is_refused():
    problems = garments.audit("Nursing Bra", {"skirt_front": (64, 58), "skirt_back": (59, 49)})
    assert any("the draft is a skirt" in p for p in problems), problems
    assert any("a Nursing Bra" in p and "skirt_front" in p for p in problems), problems


def test_the_right_garment_passes():
    assert garments.audit("Pleated Skirt",
                          {"skirt_front": (60, 50), "skirt_back": (60, 50)}) == []
    assert garments.audit("Nursing Bra",
                          {"left_ftorso": (30, 22), "right_ftorso": (30, 22)}) == []
    assert garments.audit("Wrap Dress",
                          {"left_ftorso": (30, 50), "skirt_front": (60, 90)}) == []


def test_a_bra_is_a_small_thing():
    # unrecognised names, so the family rule stays quiet; the size rule speaks
    problems = garments.audit("Nursing Bra", {"panel_a": (64, 58), "panel_b": (59, 49)})
    assert any("64 cm across" in p for p in problems), problems

    problems = garments.audit("Nursing Bra", {"panel_a": (50, 50), "panel_b": (50, 50)})
    assert any("5000 cm²" in p for p in problems), problems

    # a coat is allowed to be big
    assert garments.audit("Trench Coat", {"panel_a": (64, 58), "panel_b": (59, 49)}) == []


def test_spans_survive_the_shapes_a_spec_actually_has():
    spec = {"pattern": {"panels": {
        "a": {"vertices": [[0, 0], [10, 0], [10, 4], [0, 4]]},
        "b": {"vertices": [[0, 0, 0], [5, 0, 1], [5, 3, 2]]},     # 3-element points
        "broken": {"vertices": [[0, 0], ["x", 2]]},
        "empty": {},
    }}}
    spans = garments.spans(spec)
    assert spans["a"] == (10, 4)
    assert spans["b"] == (5, 3)
    assert "broken" not in spans and "empty" not in spans


def test_describe_keeps_a_log_line_short():
    assert garments.describe([]) == "none"
    assert garments.describe(["a", "b"]) == "a, b"
    assert garments.describe(["a", "b", "c", "d"]) == "a, b, c (+1 more)"


# ------------------------------------------------------- the critic's opinion
def _bra_report(garment: str = "Nursing Bra"):
    from app.schemas import Brief, JobReport, JobRequest

    report = JobReport(id="t", engine="swifttailor",
                       request=JobRequest(audience="women", category="innerwear",
                                          garment=garment, size="S"))
    report.brief = Brief(prompt="a women nursing bra", negative="", garment=garment,
                         category="innerwear", audience="women", size="S",
                         fabric="Jersey 180 g/m²")
    return report


def _skirt_spec():
    """Two skirt panels with a real, closed edge loop — structurally valid."""
    def panel(w, h):
        return {"vertices": [[0, 0], [w, 0], [w, h], [0, h]],
                "edges": [{"endpoints": [0, 1]}, {"endpoints": [1, 2]},
                          {"endpoints": [2, 3]}, {"endpoints": [3, 0]}],
                "label": ""}

    return {"pattern": {"panels": {"skirt_front": panel(64, 58),
                                   "skirt_back": panel(59, 49)},
                        "stitches": [[{"panel": "skirt_front", "edge": 1},
                                      {"panel": "skirt_back", "edge": 1}]]}}


def test_the_pattern_gate_refuses_the_bra_that_came_back_a_skirt():
    from app.agents.pattern import inspect

    problems, metrics = inspect(_skirt_spec(), max_panels=24, garment="Nursing Bra")
    assert any("the draft is a skirt" in p for p in problems), problems
    assert metrics["families"] == ["skirt"]
    assert metrics["largest_panel_cm"] == 64

    # the same draft is perfectly fine when a skirt is what was asked for
    problems, _ = inspect(_skirt_spec(), max_panels=24, garment="Pleated Skirt")
    assert problems == []


def test_the_upstream_shirt_spec_is_still_a_shirt():
    """The same file, judged as a skirt: the family rule is what catches it."""
    import json
    from pathlib import Path

    from app.agents.pattern import inspect

    spec = json.loads((Path(__file__).parent / "data"
                       / "upstream_shirt_specification.json").read_text())
    assert inspect(spec, max_panels=12, garment="Men's Shirt")[0] == []
    problems, _ = inspect(spec, max_panels=12, garment="Pleated Skirt")
    assert any("the draft is" in p and "Pleated Skirt" in p for p in problems), problems


def test_the_critic_will_not_grade_a_skirt_100_as_a_bra(tmp_path):
    from app.agents.critic import CriticAgent
    from app.engines.mock import build_mesh, write_obj
    from app.measure import chart
    from app.render import mesh as meshmod

    vertices, faces = build_mesh("Pleated Skirt", chart("women", "S"))
    obj = tmp_path / "g.obj"
    write_obj(vertices, faces, obj, "skirt")
    mesh = meshmod.load_obj(obj)
    stats = meshmod.mesh_metrics(mesh)

    def grade(garment: str) -> dict:
        critic = CriticAgent(_bra_report(garment), frames=4)
        return critic.run(spec=_skirt_spec(), spec_path=tmp_path / "p.json", mesh=mesh,
                          pattern_metrics={"panels": 2, "stitches": 1, "area_cm2": 6603.0},
                          mesh_metrics=stats, render_dir=tmp_path / ("r-" + garment.replace(" ", "-")),
                          gim_path=None)

    wrong = grade("Nursing Bra")
    assert wrong["verdict"] == "fail", wrong
    assert any("the draft is a skirt" in issue for issue in wrong["issues"]), wrong["issues"]

    right = grade("Pleated Skirt")
    assert right["verdict"] != "fail", right
    assert right["score"] > wrong["score"]


# ------------------------------------------------------- the file, not the rules
def test_the_garment_list_is_a_file_that_is_loaded_at_import():
    """The rules are the knowledge; data/garments.json is every garment in the
    catalog expanded over them, read once when the app loads."""
    assert garments.INDEX, garments.LOAD_ERROR
    assert garments.LOAD_ERROR is None
    assert len(garments.INDEX) >= 1600
    info = garments.info()
    assert info["count"] == len(garments.INDEX)
    assert info["source"] == "garments.json"
    assert info["undraftable"] == 200

    row = garments.INDEX["Padded Bra"]
    assert row["families"] == ["sleeve", "torso"]
    assert row["draftable"] is False and "cups" in row["missing"]
    assert row["parts"] == "two cups, an underband and two shoulder straps"
    assert row["size_limited"] is True
    assert "innerwear" in row["categories"] and "women" in row["audiences"]


def test_the_file_covers_every_garment_in_the_catalog():
    from app import catalog

    rows = [name for audience in catalog.catalog()["audiences"]
            for group in audience["categories"] for name in group["garments"]]
    assert set(rows) <= set(garments.INDEX), sorted(set(rows) - set(garments.INDEX))[:5]


def test_the_file_is_not_stale():
    """`python -m app.garments --check`, from inside the test suite."""
    fresh = {row["name"]: row for row in garments.build_entries()}
    assert set(fresh) == set(garments.INDEX)
    for name, row in fresh.items():
        loaded = garments.INDEX[name]
        for key in ("families", "parts", "draftable", "missing", "size_limited"):
            assert row[key] == loaded[key], (name, key, row[key], loaded[key])


def test_a_garment_the_file_has_never_seen_falls_back_to_the_rules():
    assert garments.expected_families("Imaginary Maxi Dress") == frozenset(
        {"torso", "skirt", "sleeve"})
    assert garments.parts("Imaginary Maxi Dress").startswith("a bodice and a skirt")
    assert garments.no_class_for("Imaginary Underwire Bra") == "cups, an underband or straps"
    assert garments.parts("Completely Unknown Garment") == garments.DEFAULT_PARTS


def test_the_file_can_be_regenerated_from_the_catalog(tmp_path):
    target = garments.write(tmp_path / "garments.json")
    reloaded = garments.load(target)
    try:
        assert len(reloaded) == len(garments.INDEX)
        assert reloaded["Padded Bra"]["draftable"] is False
    finally:
        garments.load()                      # put the real index back
    assert garments.INDEX, "the real index has to survive a round trip"
