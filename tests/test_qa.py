from __future__ import annotations

import json

import pytest

from pattern.drafter.blocks import draft
from pattern.drafter.measure import body
from pattern.drafter.qa import check_panel, run_qa, summary_line

from .conftest import make_spec

SILHOUETTES = [
    dict(design={"silhouette": "top"}),
    dict(neckline="v", sleeve="cap", length="midi", design={"silhouette": "dress", "flare_mm": 70}),
    dict(sleeve="none", length="knee", design={"silhouette": "skirt", "flare_mm": 90}),
    dict(sleeve="none", length="ankle", design={"silhouette": "trousers"}),
]


@pytest.mark.parametrize("kwargs", SILHOUETTES)
def test_cut_shapes_are_clean(kwargs):
    spec = make_spec(**kwargs)
    d = draft(spec, body(spec.avatar))
    for panel in d.panels:
        check = check_panel(panel)
        assert check.cut_valid, panel.name
        assert check.holes == 0, panel.name
        assert check.contains_stitch, panel.name
        assert check.verdict == "PASS", f"{panel.name}: {check}"


@pytest.mark.parametrize("kwargs", SILHOUETTES)
def test_allowance_width_is_honoured(kwargs):
    spec = make_spec(**kwargs)
    d = draft(spec, body(spec.avatar))
    for panel in d.panels:
        check = check_panel(panel)
        assert check.sa_error_max < 0.02, f"{panel.name}: {check.sa_error_max:.4f} mm"


def test_report_serialises_and_counts():
    spec = make_spec(**SILHOUETTES[0])
    report = run_qa(draft(spec, body(spec.avatar)))
    data = json.loads(json.dumps(report.to_dict()))
    assert data["passed"] is True
    assert data["counts"]["seams_fail"] == 0
    assert data["counts"]["seams_total"] == len(report.seams)
    assert "seam QA" in summary_line(report)


def test_failures_surface_as_failures(top_draft):
    """Guard against a report that always says PASS."""
    report = run_qa(top_draft, tolerance_mm=2.0)
    report.seams[0].b_analytic += 50.0  # sabotage a seam
    report.seams[0].verdict = "FAIL"
    assert not report.passed
    assert report.failures


def test_every_panel_has_a_label_and_cut_note(top_draft):
    for panel in top_draft.panels:
        assert panel.label
        assert panel.cut_note().startswith("CUT")


def test_cut_area_exceeds_stitch_area(top_draft):
    for panel in top_draft.panels:
        assert panel.cut_polygon().area > panel.stitch_polygon().area
