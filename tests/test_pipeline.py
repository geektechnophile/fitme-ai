from __future__ import annotations

import json

import pytest

from pattern.drafter.qa import run_qa
from pattern.pipeline import run, stitch_pairs


def test_run_writes_the_full_artifact_set(tmp_path, top_spec):
    result = run(top_spec, tmp_path / "job")
    expected = {
        "spec.json",
        "panels_raw.svg",
        "pattern_aama.dxf",
        "pattern_1to1.pdf",
        "measurements_chart.json",
        "measurements_chart.csv",
        "qa_report.json",
        "stitch_pairs.json",
        "preview.png",
    }
    written = {p.name for p in (tmp_path / "job").iterdir()}
    assert expected <= written
    assert result.report.passed
    assert "seam QA PASS" in result.summary


def test_spec_file_matches_input(tmp_path, top_spec):
    run(top_spec, tmp_path / "job")
    spec = json.loads((tmp_path / "job" / "spec.json").read_text())
    assert spec["id"] == top_spec.id
    assert spec["seam_allowance_cm"] == top_spec.seam_allowance_cm


def test_stitch_pairs_carry_lengths_and_verdicts(tmp_path, top_spec):
    run(top_spec, tmp_path / "job", pdf=False)
    data = json.loads((tmp_path / "job" / "stitch_pairs.json").read_text())
    assert data["pairs"]
    for pair in data["pairs"]:
        assert pair["verdict"] in {"PASS", "WARN", "FAIL"}
        assert abs(pair["net_mm"]) < 1e-6
        assert pair["a"] and pair["b"]
        assert all("length_mm" in ref for ref in pair["a"])


def test_qa_report_is_self_consistent(tmp_path, top_spec):
    run(top_spec, tmp_path / "job", pdf=False)
    report = json.loads((tmp_path / "job" / "qa_report.json").read_text())
    assert report["passed"] is True
    assert report["counts"]["seams_total"] == len(report["seams"])
    assert all(p["sa_error_max_mm"] < 0.02 for p in report["panels"])


def test_svg_is_valid_and_layered(tmp_path, top_spec):
    run(top_spec, tmp_path / "job", pdf=False)
    svg = (tmp_path / "job" / "panels_raw.svg").read_text()
    assert svg.startswith("<?xml")
    assert svg.count("<g ") >= len(top_spec.design.silhouette)
    assert 'width="' in svg and "mm" in svg


def test_pairs_helper_matches_panel_geometry(tmp_path, top_spec):
    from pattern.drafter.blocks import draft
    from pattern.drafter.measure import body

    d = draft(top_spec, body(top_spec.avatar))
    pairs = stitch_pairs(d, run_qa(d))
    for pair, contract in zip(pairs, d.pairs, strict=True):
        a = sum(ref["length_mm"] * ref["count"] for ref in pair["a"])
        b = sum(ref["length_mm"] * ref["count"] for ref in pair["b"])
        assert (b - a) - contract.ease == pytest.approx(0.0, abs=1e-4)
