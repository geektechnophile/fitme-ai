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
