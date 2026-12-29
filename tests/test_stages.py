"""The three-component contract: selector -> drafter -> cad, through files only.

These tests are about the *seams between components*, which is where a refactor like
this can quietly lie:

* stage 2 must run with no model and no network;
* stage 3 must run from ``panels.json`` alone, on a job drafted "yesterday";
* the round trip through JSON must not cost a micron;
* the CAD stage must own allowances/notches/grainlines (the drafter may not compute
  them), and must be able to *fail* a bad cut shape.
"""

from __future__ import annotations

import json

import pytest

from pattern import cad, pipeline
from pattern.catalog import find
from pattern.contracts import PanelsArtifact, read_json
from pattern.drafter import contracts_io
from pattern.drafter.blocks import draft as draft_blocks
from pattern.drafter.measure import body
from pattern.drafter.panel import Panel
from pattern.drafter.qa import run_qa


@pytest.fixture(scope="module")
def spec():
    return find("f-021")


@pytest.fixture(scope="module")
def job_dir(spec, tmp_path_factory):
    out = tmp_path_factory.mktemp("job")
    pipeline.run(spec, out, pdf=False)
    return out


# --------------------------------------------------------------------------- #
# what each stage owns
# --------------------------------------------------------------------------- #


def test_stage_map_names_three_components():
    info = pipeline.describe_stages()
    keys = [s["key"] for s in info["stages"]]
    assert keys == ["selector", "drafter", "cad"]
    modules = {s["key"]: s["module"] for s in info["stages"]}
    assert modules == {
        "selector": "pattern.selector",
        "drafter": "pattern.drafter",
        "cad": "pattern.cad",
    }
    for stage in info["stages"]:
        assert stage["in"] and stage["out"] and stage["skip_cost"]


def test_drafter_edits_no_allowances():
    """The cut line is the CAD stage's; the drafter's Panel only delegates."""
    spec = find("m-002")
    d = draft_blocks(spec, body(spec.avatar))
    panel = d.panels[0]
    assert panel.cut_boundary() == cad.allowances.cut_boundary(panel)
    assert panel.grain_line() == cad.allowances.grain_line(panel)
    assert panel.notch_lines() == cad.allowances.notch_lines(panel)
    # and the net panel alone knows nothing about a cut shape until asked
    assert "cut" not in {name for name in vars(panel)}


def test_stage2_runs_without_a_model(tmp_path, spec, monkeypatch):
    monkeypatch.setenv("FITME_VLM_BACKEND", "heuristic")
    draft, report = pipeline.draft_stage(spec, tmp_path)
    assert report.passed
    assert (tmp_path / "panels.json").exists()
    assert (tmp_path / "stitch_pairs.json").exists()
    assert (tmp_path / "qa_report.json").exists()
    assert not (tmp_path / "pattern_aama.dxf").exists(), "drafting must not export"


# --------------------------------------------------------------------------- #
# the file contract
# --------------------------------------------------------------------------- #


def test_panels_json_is_the_drafter_output(job_dir):
    payload = read_json(job_dir / "panels.json")
    assert payload["artifact"] == "panels"
    assert payload["version"] == PanelsArtifact(spec={}, avatar="", panels=[], pairs=[]).to_json()["version"]
    assert payload["avatar"] == "female-m"
    assert payload["panels"] and payload["pairs"]
    first = payload["panels"][0]
    for key in ("name", "edges", "tags", "sa", "notch_specs", "lengths"):
        assert key in first
    # geometry is analytic, not baked into polylines
    kinds = {edge["kind"] for panel in payload["panels"] for edge in panel["edges"]}
    assert kinds <= {"line", "cubic"}
    assert "cubic" in kinds, "a bodice always has curves"


def test_round_trip_through_json_is_exact(spec):
    original = draft_blocks(spec, body(spec.avatar))
    restored = contracts_io.draft_from_artifact(contracts_io.draft_to_artifact(original).to_json())
    assert [p.name for p in restored.panels] == [p.name for p in original.panels]
    for a, b in zip(original.panels, restored.panels, strict=True):
        for tag in set(a.tags):
            assert a.edge_length(tag) == b.edge_length(tag)
        assert a.notch_specs == b.notch_specs
        assert a.sa == b.sa
    worst_before = max(abs(s.net_mm) for s in run_qa(original).seams)
    worst_after = max(abs(s.net_mm) for s in run_qa(restored).seams)
    assert worst_after == worst_before <= 1e-6


def test_stitch_pairs_is_a_sewing_contract(job_dir):
    payload = read_json(job_dir / "stitch_pairs.json")
    assert payload["artifact"] == "stitch_pairs"
    assert payload["passed"] is True
    assert payload["worst_mm"] <= 1e-6
    for pair in payload["pairs"]:
        assert pair["a"] and pair["b"]
        a = sum(ref["length_mm"] * ref["count"] for ref in pair["a"])
        b = sum(ref["length_mm"] * ref["count"] for ref in pair["b"])
        assert (b - a) - pair["ease_mm"] == pytest.approx(pair["net_mm"], abs=1e-3)


# --------------------------------------------------------------------------- #
# stage 3 alone, from a job that was drafted earlier
# --------------------------------------------------------------------------- #


def test_cad_runs_from_panels_json_only(job_dir, tmp_path):
    out = tmp_path / "cad_only"
    files = pipeline.cad_from_panels(job_dir / "panels.json", out, pdf=False)
    for key in ("svg", "png", "dxf", "cut", "chart_json", "chart_csv"):
        assert key in files
    for name in ("panels_raw.svg", "preview.png", "pattern_aama.dxf", "cut_report.json"):
        assert (out / name).exists()
    # stage 3 did not re-draft: same geometry, same numbers
    before = read_json(job_dir / "panels.json")
    cut_before = read_json(job_dir / "cut_report.json")
    cut_after = read_json(out / "cut_report.json")
    assert cut_after["spec_id"] == before["spec"]["id"]
    assert cut_after["passed"] is True
    assert cut_before["passed"] is True
    assert [p["panel"] for p in cut_after["panels"]] == [p["panel"] for p in cut_before["panels"]]


def test_cad_reproduces_the_same_geometry(job_dir, tmp_path):
    """Same panels in, same geometry out: stage 3 is a pure function of panels.json.

    Byte equality is the wrong test - ezdxf stamps handles and a timestamp - so the
    DXF files are re-read and their polylines compared vertex by vertex.
    """
    import ezdxf

    out = tmp_path / "again"
    pipeline.cad_from_panels(job_dir / "panels.json", out, pdf=False)

    def polylines(path):
        doc = ezdxf.readfile(path)
        found = {}
        for block in doc.blocks:
            if block.name.startswith("*"):
                continue
            lines = [e for e in block if e.dxftype() == "POLYLINE"]
            if lines:
                found[block.name] = [
                    [(round(v.dxf.location.x, 4), round(v.dxf.location.y, 4)) for v in e.vertices]
                    for e in lines
                ]
        return found

    first = polylines(job_dir / "pattern_aama.dxf")
    second = polylines(out / "pattern_aama.dxf")
    assert first.keys() == second.keys()
    assert first == second


def test_cut_report_covers_every_panel(job_dir):
    payload = read_json(job_dir / "cut_report.json")
    panels = read_json(job_dir / "panels.json")["panels"]
    assert [c["panel"] for c in payload["panels"]] == [p["name"] for p in panels]
    for check in payload["panels"]:
        assert check["cut_valid"] is True
        assert check["holes"] == 0
        assert check["contains_stitch"] is True
        assert check["sa_error_max"] < 0.02
        assert check["verdict"] == "PASS"


def test_the_cut_check_can_fail():
    """A check that never fails proves nothing.

    A 4 mm-deep V with a 10 mm allowance is a mitre that folds back through the panel:
    the cut line ends up 4 mm from the stitch line where 10 mm was asked for, and the
    CAD stage says so instead of shipping it.
    """
    notch = [(0, 0), (50, 0), (50, 50), (25, 4), (0, 50)]
    panel = Panel.from_points(
        "v-notch",
        notch,
        ["lower", "right", "upper", "upper", "left"],
        sa={t: 10.0 for t in ["lower", "right", "upper", "left"]},
    )
    check = cad.verify_panel(panel)
    assert check.verdict == "FAIL"
    assert check.sa_error_max > 0.5


def test_notches_land_on_the_cut_line(job_dir):
    """A notch the cutter cannot see is not a notch: it has to start on the cut line."""
    from shapely.geometry import Point

    draft = contracts_io.draft_from_artifact(read_json(job_dir / "panels.json"))
    checked = 0
    for panel in draft.panels:
        if not panel.notch_specs:
            continue
        boundary = cad.allowances.cut_polygon(panel, 0.02).boundary
        for start, end in panel.notch_lines():
            assert boundary.distance(Point(start)) < 0.05, f"{panel.name}: notch off the cut line"
            depth = ((start[0] - end[0]) ** 2 + (start[1] - end[1]) ** 2) ** 0.5
            assert 4.0 <= depth <= 12.0, f"{panel.name}: notch depth {depth:.2f} mm"
            checked += 1
    assert checked >= 10


# --------------------------------------------------------------------------- #
# all three, and the manifest that records them
# --------------------------------------------------------------------------- #


def test_manifest_records_every_stage(job_dir):
    manifest = json.loads((job_dir / "manifest.json").read_text())
    keys = [s["key"] for s in manifest["stages"]]
    assert keys == ["selector", "drafter", "cad"]
    assert all(s["artifacts"] for s in manifest["stages"])
    for name in ("spec.json", "panels.json", "stitch_pairs.json", "pattern_aama.dxf"):
        assert name in manifest["artifacts"]
        assert len(manifest["artifacts"][name]) == 12  # short sha256, a fingerprint


def test_ops_are_tagged_with_their_stage(job_dir):
    ops = json.loads((job_dir / "ops.json").read_text())["ops"]
    stages = {op["stage"] for op in ops}
    assert {"selector", "drafter", "cad"} <= stages
    by_stage = {s: [o["name"] for o in ops if o["stage"] == s] for s in stages}
    assert by_stage["selector"][0] == "validate spec"
    assert "draft blocks" in by_stage["drafter"]
    assert "export AAMA DXF" in by_stage["cad"]


def test_all_three_from_a_sentence(tmp_path):
    result = pipeline.run_brief("a relaxed crew neck tee in cotton jersey, short sleeves", tmp_path)
    assert result.report.passed
    assert [s.key for s in result.stages] == ["selector", "drafter", "cad"]
    provenance = read_json(tmp_path / "spec.provenance.json")
    assert provenance["artifact"] == "spec"
    assert provenance["provenance"]["source"] in {"heuristic", "vlm", "fallback"}
    assert result.spec_first_ok if hasattr(result, "spec_first_ok") else True


def test_cli_runs_each_stage_separately(tmp_path, capsys):
    from pattern.cli import main

    assert main(["select", "women's a line midi skirt in linen", "--out", str(tmp_path / "a")]) == 0
    assert (tmp_path / "a" / "spec.json").exists()
    assert main(["drafter", "--spec", str(tmp_path / "a" / "spec.json"), "--out", str(tmp_path / "a")]) == 0
    assert (tmp_path / "a" / "panels.json").exists()
    assert (
        main(
            [
                "cad",
                "--panels",
                str(tmp_path / "a" / "panels.json"),
                "--out",
                str(tmp_path / "b"),
                "--no-pdf",
            ]
        )
        == 0
    )
    assert (tmp_path / "b" / "pattern_aama.dxf").exists()
    out = capsys.readouterr().out
    assert "stage   : 1 · selector" in out and "stage   : 2 · drafter" in out
