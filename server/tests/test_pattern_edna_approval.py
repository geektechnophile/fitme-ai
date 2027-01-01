"""Stage-2 Edna approval of the 2D pattern (owner, 2027-01-01).

A garment's 2D pattern may only publish/be fitted when Edna — the fashion
designer — approves it for that garment: accurate piece geometry, complete
metadata, and body measurements / points of measure matching the drafted
shapes. The deterministic fashion gate stays the floor (Edna is only asked
about a pattern it already passes and can only hold it further); an
unreachable Edna holds the pattern instead of approving it.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_fashion_designer import valid_doc

from fitme.agent import fashion_designer as fd


class FakeEdna:
    """Connector double: answers the approval prompt with a fixed verdict."""

    def __init__(self, verdict="approved", summary="pattern is accurate for this garment",
                 error=None, reachable=True):
        self.verdict, self.summary = verdict, summary
        self.error, self.reachable = error, reachable
        self.questions = []

    def available(self):
        return self.reachable and self.error is None

    def wait_healthy(self, timeout=3.0):
        return self.available()

    def chat_sync(self, question, history, timeout=120):
        self.questions.append(question)
        if self.error:
            raise self.error
        if self.verdict == "raw":
            return self.summary  # unparseable free text
        return json.dumps({"verdict": self.verdict, "summary": self.summary})


@pytest.fixture(autouse=True)
def _approval_on(monkeypatch):
    monkeypatch.setenv("FITME_PATTERN_EDNA_APPROVAL", "1")
    monkeypatch.delenv("FITME_EDNA_ADVISORY", raising=False)


def test_edna_approval_publishes_and_is_recorded():
    edna = FakeEdna()
    allowed, report = fd.publish_gate(valid_doc(), edna_connector=edna)
    assert allowed is True and report["published"] is True
    approval = report["edna_approval"]
    assert approval["pipeline_stage"] == 2
    assert approval["called"] is True and approval["verdict"] == "validated"
    assert "accurate" in approval["summary"]
    assert report["gate_verdict"] == "validated"
    assert len(edna.questions) == 1


def test_edna_concerns_hold_the_pattern():
    allowed, report = fd.publish_gate(
        valid_doc(), edna_connector=FakeEdna("concerns", "sleeve ease is at its upper edge"))
    assert allowed is False and report["outcome"] == "held"
    checks = [f["check"] for f in report["faults"]]
    assert "edna_approval_concerns" in checks
    assert report["gate_verdict"] == "concerns"


def test_edna_rejection_holds_the_pattern():
    allowed, report = fd.publish_gate(
        valid_doc(), edna_connector=FakeEdna("rejected", "front/back lengths disagree"))
    assert allowed is False
    assert "edna_approval_rejected" in [f["check"] for f in report["faults"]]


def test_unreachable_edna_does_not_approve():
    allowed, report = fd.publish_gate(valid_doc(), edna_connector=FakeEdna(reachable=False))
    assert allowed is False
    assert report["edna_approval"]["called"] is False
    assert "edna_approval_unavailable" in [f["check"] for f in report["faults"]]


def test_edna_errors_and_garbled_answers_do_not_approve():
    for fake in (FakeEdna(error=RuntimeError("llm down")), FakeEdna("raw", "looks fine lol")):
        allowed, report = fd.publish_gate(valid_doc(), edna_connector=fake)
        assert allowed is False
        assert report["edna_approval"]["verdict"] == "unavailable"


def test_deterministic_hold_never_reaches_edna():
    doc = valid_doc()
    doc["pieces"][0]["seam_allowance_mm"] = 2  # deterministic fault
    edna = FakeEdna()
    allowed, report = fd.publish_gate(doc, edna_connector=edna)
    assert allowed is False
    assert edna.questions == []
    assert report["edna_approval"]["verdict"] == "skipped"


def test_approval_can_be_disabled_by_env(monkeypatch):
    monkeypatch.setenv("FITME_PATTERN_EDNA_APPROVAL", "0")
    allowed, report = fd.publish_gate(valid_doc(), edna_connector=FakeEdna(reachable=False))
    assert allowed is True  # deterministic gate only
    assert report["edna_approval"]["verdict"] == "skipped"


def test_unavailable_approval_is_not_served_from_cache(tmp_path):
    down = FakeEdna(reachable=False)
    allowed, report = fd.publish_gate(valid_doc(), tmp_path, edna_connector=down)
    assert allowed is False and report["edna_approval"]["verdict"] == "unavailable"
    assert (tmp_path / "fashion_check.json").is_file()  # the hold is recorded...
    # ...but never served as a cached verdict: once Edna is back, the same
    # document is asked again and publishes.
    allowed, report = fd.publish_gate(valid_doc(), tmp_path, edna_connector=FakeEdna())
    assert allowed is True and report["edna_approval"]["verdict"] == "validated"


def test_approval_summary_carries_geometry_metadata_and_measurements():
    report = fd.validate_document(valid_doc())
    summary = fd.pattern_summary(valid_doc(), report)
    # per-garment metadata
    assert "fixture shirt" in summary and "category=shirt" in summary
    # body measurements + measurement table with ease verdicts
    assert "chest=960" in summary
    assert "chest: body 960" in summary and "verdict=pass" in summary
    # piece geometry: dimensions, areas, seam lengths, allowances, grain
    for name in ("Front", "Back", "Sleeve"):
        assert name in summary
    assert "cm2" in summary and "allowance 10" in summary and "grain" in summary
    # points of measure ride along
    assert "shirt_length=704" in summary


def test_cli_report_includes_edna_approval(tmp_path, monkeypatch):
    monkeypatch.setattr("fitme.agent.edna.get_connector", lambda: FakeEdna())
    path = tmp_path / "pattern-first.json"
    path.write_text(json.dumps(valid_doc()))
    assert fd.main([str(path)]) == 0
    report = json.loads((tmp_path / "fashion_check.json").read_text(encoding="utf-8"))
    assert report["edna_approval"]["verdict"] == "validated"
