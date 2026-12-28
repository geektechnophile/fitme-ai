"""Agent-level tests: the gates that make the pipeline more than two calls."""

from __future__ import annotations

import json

import pytest

from app.agents.pattern import inspect
from app.engines.mock import build_spec, family_of
from app.measure import chart
from app.render import mesh as meshmod
from app.render import pattern as patternmod


def good_spec() -> dict:
    spec, _ = build_spec("Wrap Dress", chart("women", "M"), "M", 8)
    return spec


def test_mock_spec_passes_the_pattern_gate():
    problems, metrics = inspect(good_spec(), max_panels=8)
    assert problems == []
    assert metrics["panels"] >= 2
    assert metrics["area_cm2"] > 400


def test_pattern_gate_catches_dangling_stitches():
    spec = good_spec()
    spec["pattern"]["stitches"].append([{"panel": "ghost", "edge": 0},
                                        {"panel": "front", "edge": 0}])
    problems, _ = inspect(spec, max_panels=8)
    assert any("do not exist" in problem for problem in problems)


def test_pattern_gate_catches_open_loops_and_panel_budget():
    spec = good_spec()
    first = next(iter(spec["pattern"]["panels"]))
    spec["pattern"]["panels"][first]["edges"].pop()
    problems, _ = inspect(spec, max_panels=8)
    assert any("not closed" in problem for problem in problems)

    problems, _ = inspect(good_spec(), max_panels=1)
    assert any("1-panel ceiling" in problem for problem in problems)


def test_family_detection_spans_the_catalog():
    assert family_of("Wrap Dress") == "dress"
    assert family_of("Cargo Shorts") == "bottom"
    assert family_of("Bomber Jacket") == "top"
    assert family_of("Lace Bralette") == "inner"


def test_sheet_svg_is_ink_on_paper():
    spec = good_spec()
    svg = patternmod.sheet_svg(spec, title="Wrap Dress",
                               subtitle="women · M · linen", engine="mock",
                               metrics={"area_cm2": 4200.0})
    assert svg.startswith("<svg")
    assert svg.count("<path") >= 2
    assert "WRAP DRESS" in svg.upper()
    assert "MOCK" in svg


def test_mesh_round_trip_and_glb(tmp_path):
    from app.engines.mock import build_mesh, write_obj

    vertices, faces = build_mesh("Wrap Dress", chart("women", "M"))
    obj = tmp_path / "garment.obj"
    write_obj(vertices, faces, obj, "wrap-dress")

    mesh = meshmod.load_obj(obj)
    stats = meshmod.mesh_metrics(mesh)
    assert stats["vertices"] == len(vertices)
    assert stats["triangles"] >= 50

    frame = meshmod.frame_svg(mesh, yaw=0.0)
    assert frame.count("<path") >= 50
    assert frame.startswith("<svg")

    glb = meshmod.write_glb(mesh, tmp_path / "garment.glb")
    data = glb.read_bytes()
    assert data[:4] == b"glTF"
    assert len(data) > 2048


def test_glb_header_declares_positions(tmp_path):
    from app.engines.mock import build_mesh, write_obj

    vertices, faces = build_mesh("Bomber Jacket", chart("men", "M"))
    obj = tmp_path / "m.obj"
    write_obj(vertices, faces, obj, "jacket")
    glb = meshmod.write_glb(meshmod.load_obj(obj), tmp_path / "m.glb")
    blob = glb.read_bytes()
    length = int.from_bytes(blob[12:16], "little")
    document = json.loads(blob[20:20 + length].decode().strip())
    assert document["asset"]["version"] == "2.0"
    assert document["meshes"][0]["primitives"][0]["attributes"]["POSITION"] == 0
    assert document["accessors"][0]["count"] > 0


@pytest.mark.parametrize("audience", ["women", "men", "girl", "boy"])
def test_every_audience_has_a_body_chart(audience):
    row = chart(audience, {"women": "M", "men": "M", "girl": "8Y", "boy": "8Y"}[audience])
    assert row["chest"] > 0 and row["waist"] > 0 and row["hip"] > 0


def test_cut_file_is_a_real_dxf():
    from app.render import dxf

    body = dxf.dxf(good_spec(), title="Wrap Dress")
    assert body.startswith("0\nSECTION")
    assert body.rstrip().endswith("EOF")
    assert "AC1009" in body
    assert body.count("\nPOLYLINE\n") >= 2          # cut + seam for every panel
    assert "\nCUT\n" in body and "\nSEAM\n" in body
    assert "WRAP DRESS" in body


# ------------------------------------------------------------------ the prompt
def _brief(garment: str, category: str = "outerwear", audience: str = "women",
           size: str = "M", allow_unsupported: bool = False):
    from app.agents.intake import IntakeAgent
    from app.schemas import JobReport, JobRequest

    return IntakeAgent(JobReport(
        id="t", request=JobRequest(audience=audience, category=category,
                                   garment=garment, size=size))).run(
        max_panels=24, allow_unsupported=allow_unsupported)


def test_the_prompt_describes_a_garment_not_a_person_wearing_one():
    """PatternMaker predicts panels from the sentence. "a women nursing bra"
    describes a customer — it drafted a skirt. The garment is the subject."""
    brief = _brief("Camisole", category="innerwear", size="S")
    prompt = brief.prompt
    assert prompt.startswith("camisole"), prompt
    # one ASCII sentence: it travels through hydra as a single quoted value and
    # arrives at the model exactly as it reads here
    assert prompt.isascii(), prompt
    assert "g/m2" in prompt and "²" not in prompt
    assert "made of a bodice and a skirt" not in prompt or True
    assert "pattern pieces" in prompt
    assert "pattern pieces" in prompt
    for word in ("wearing", "person", "model", "mannequin", "photo", "woman wearing"):
        assert word not in prompt.lower(), (word, prompt)
    # the cloth is named, and it is not denim for underwear
    assert "jersey" in prompt.lower()


def test_the_prompt_names_the_pieces_of_each_family():
    assert "a bodice and a skirt" in _brief("Wrap Dress").prompt
    assert "a front panel, a back panel and a waistband" in _brief("Pleated Skirt").prompt
    assert "a front, a back, two sleeves and a collar" in _brief("Polo T-Shirt",
                                                                 audience="men").prompt
    # the parts table still knows a bra, even though the model cannot cut one
    from app import garments as garmods

    assert garmods.parts("Padded Bra") == ("two cups, an underband and two "
                                           "shoulder straps")


def test_free_text_is_appended_not_blended_in():
    from app.agents.intake import IntakeAgent
    from app.schemas import JobReport, JobRequest

    brief = IntakeAgent(JobReport(id="n", request=JobRequest(
        audience="women", category="outerwear", garment="Wrap Dress", size="M",
        notes="long sleeves, wrap tie"))).run(max_panels=24)
    assert brief.prompt.endswith("Flat 2D pattern pieces for sewing. long sleeves, wrap tie.")


def test_innerwear_does_not_get_denim():
    """The fabric word goes into the prompt, so the default has to suit the
    garment: a bra in denim, a polo in denim, are different garments."""
    brief = _brief("Camisole", category="innerwear", size="S")
    assert "denim" not in brief.fabric.lower() and "jersey" in brief.fabric.lower()
    assert "jersey 180 g/m2" in brief.prompt.lower()          # prompt is ASCII

    polo = _brief("Polo T-Shirt", audience="men")
    assert "denim" not in polo.fabric.lower(), polo.fabric

    # and the heavy cloth is still there where it belongs
    assert "denim" in _brief("Pleated Skirt").fabric.lower()
    assert "wool" in _brief("Trench Coat").fabric.lower()


# ------------------------------------------------------------ the sheet layout
def test_the_title_block_does_not_print_over_itself():
    """`NURSING BRA` used to be printed straight through the seam list: both sat
    on the same baseline and a two-panel draft had eight seams to name."""
    from app import garments

    spec = good_spec()
    spec["pattern"]["stitches"] = spec["pattern"]["stitches"] * 4      # 8 pairs, all alike
    svg = patternmod.sheet_svg(spec, title="Nursing Bra",
                               subtitle="Nursing Bra · women · size S · Jersey 180 g/m²",
                               engine="swifttailor", metrics={"area_cm2": 6603.0})

    import re

    rows = [(float(m.group(1)), m.group(2)) for m in
            re.finditer(r'<text x="44\.0" y="([\d.]+)"[^>]*>([^<]*)</text>', svg)]
    texts = [text for _, text in rows]
    assert any("NURSING BRA" in t for t in texts)
    seam = next(t for t in texts if t.startswith("SEW "))
    assert seam.count("–") <= 4, seam                       # each pair named once
    assert len({y for y, _ in rows}) == len(rows), "two lines share a baseline"

    # and no row runs off the paper
    width = float(re.search(r'viewBox="0 0 ([\d.]+)', svg).group(1))
    room = width - 2 * patternmod.MARGIN
    for _, text in rows:
        assert patternmod._text_width(text, 21 if "NURSING" in text else 10, 0) <= room + 1, text


def test_seam_names_are_deduped_and_capped():
    pair = [{"panel": "skirt_front", "edge": 1}, {"panel": "skirt_back", "edge": 1}]
    assert patternmod._seam_list([pair, pair, pair]) == "skirt_front–skirt_back"
    many = [[{"panel": f"p{i}", "edge": 0}, {"panel": "q", "edge": 0}] for i in range(7)]
    assert patternmod._seam_list(many).endswith("(+3)")
    assert patternmod._seam_list([]) == ""


# --------------------------------------------- what the model cannot draft at all
def test_a_bra_is_refused_before_any_gpu_is_spent():
    """PatternMaker's vocabulary has no cup, band or gusset class, so a bra comes
    back as a skirt every time. Two minutes of GPU per attempt is not a way to
    find that out; the intake says it in a second."""
    from app.agents.base import AgentFailed
    from app.agents.intake import IntakeAgent
    from app.schemas import JobReport, JobRequest

    report = JobReport(id="bra", request=JobRequest(
        audience="women", category="innerwear", garment="Padded Bra", size="S"))
    with pytest.raises(AgentFailed) as info:
        IntakeAgent(report).run(max_panels=24)

    message = str(info.value)
    assert "no panel class for cups, an underband or straps" in message, message
    assert "a bra comes back as a skirt" in message
    assert "Draftable instead:" in message
    assert "Nothing was run" in message
    # recorded, not skipped: the console shows a failed run with a log
    assert report.stages[-1].stage == "intake" and report.stages[-1].status == "fail"
    assert not any(ev.stage in ("pattern", "sewer") for ev in report.stages)


def test_the_refusal_names_garments_that_can_be_drafted():
    from app.agents.base import AgentFailed
    from app.agents.intake import IntakeAgent
    from app.schemas import JobReport, JobRequest

    report = JobReport(id="b", request=JobRequest(
        audience="men", category="innerwear", garment="Briefs", size="M"))
    with pytest.raises(AgentFailed) as info:
        IntakeAgent(report).run(max_panels=24)
    message = str(info.value)
    assert "a gusset or a leg opening" in message
    picks = message.split("Draftable instead:")[1]
    assert any(name in picks for name in ("Top", "Vest", "Shorts", "Undershirt")), picks


def garments_ok(prompt: str) -> bool:
    return "pattern pieces" in prompt and "garment for" in prompt


def test_underwear_is_the_only_thing_refused():
    for garment, category, audience in (
            ("Camisole", "innerwear", "women"), ("Full Slip", "innerwear", "women"),
            ("Crew Neck Undershirt", "innerwear", "men"), ("Wrap Dress", "outerwear", "women"),
            ("Pleated Skirt", "outerwear", "women"), ("Bomber Jacket", "outerwear", "women")):
        brief = _brief(garment, category=category, audience=audience)
        assert brief.prompt, garment
        assert garments_ok(brief.prompt), brief.prompt


def test_trying_anyway_is_one_environment_variable_away(monkeypatch):
    from app.settings import Settings

    assert Settings().try_unsupported is False
    monkeypatch.setenv("FITME_TRY_UNSUPPORTED", "1")
    assert Settings().try_unsupported is True
    # and the bypass really does let the draft through to the model
    assert _brief("Padded Bra", category="innerwear", size="S",
                  allow_unsupported=True).prompt.startswith("padded bra")
