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


class SheetVisionEdna(FakeEdna):
    """FakeEdna + vision transport: answers analyze_image with a fixed
    sheet verdict, recording how often vision was consulted."""

    def __init__(self, sheet_verdict="approved",
                 sheet_summary="layout is clean; labels legible; legend present",
                 sheet_error=None, **kw):
        super().__init__(**kw)
        self.sheet_verdict, self.sheet_summary = sheet_verdict, sheet_summary
        self.sheet_error = sheet_error
        self.vision_calls = 0
        self.vision_questions = []

    def call_sync(self, tool, args, timeout=120.0):
        assert tool == "analyze_image"
        self.vision_calls += 1
        self.vision_questions.append(args.get("question", ""))
        assert args.get("image_base64")  # a raster was actually sent
        assert args.get("mime") == "image/png"
        if self.sheet_error:
            raise self.sheet_error
        return {"answer": (f"The sheet shows side-by-side pieces on a grid. "
                           f"VERDICT: {self.sheet_verdict} \u2014 {self.sheet_summary}"),
                "lang": "en"}


def _sheet_job_folder(tmp_path):
    folder = tmp_path / "job"
    folder.mkdir()
    (folder / "pattern.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<text font-weight="bold">00 shirt</text>'
        '<path d="M0 0 L120 0 L120 180 L0 180 Z"/><text>front</text>'
        '<text font-weight="bold">00 shirt</text>'
        '<path d="M200 0 L320 0 L320 180 L200 180 Z"/><text>back</text></svg>')
    return folder


@pytest.fixture()
def _fake_png(monkeypatch):
    monkeypatch.setattr(fd, "_rasterize_sheet_png",
                        lambda svg_text, width=1800: b"\x89PNG\r\n\x1a\nfake")


def test_sheet_presentation_approved_publishes(tmp_path, _fake_png):
    edna = SheetVisionEdna()
    allowed, report = fd.publish_gate(valid_doc(), _sheet_job_folder(tmp_path),
                                      edna_connector=edna)
    assert allowed is True and report["published"] is True
    pres = report["sheet_presentation"]
    assert pres["pipeline_stage"] == 2 and pres["called"] is True
    assert pres["verdict"] == "validated"
    assert edna.vision_calls == 1
    assert "VERDICT" in edna.vision_questions[0]


def test_sheet_presentation_rejected_holds_pattern(tmp_path, _fake_png):
    edna = SheetVisionEdna(sheet_verdict="rejected",
                           sheet_summary="labels overlap the pocket piece")
    allowed, report = fd.publish_gate(valid_doc(), _sheet_job_folder(tmp_path),
                                      edna_connector=edna)
    assert allowed is False and report["published"] is False
    assert report["outcome"] == "held"
    assert report["sheet_presentation"]["verdict"] == "rejected"
    fault = [f for f in report["faults"] if f["role"] == "sheet_presentation"][0]
    assert fault["check"] == "sheet_presentation_rejected"
    assert "overlap" in fault["message"]


def test_sheet_presentation_concerns_hold_pattern(tmp_path, _fake_png):
    edna = SheetVisionEdna(sheet_verdict="concerns",
                           sheet_summary="title block text is small")
    allowed, report = fd.publish_gate(valid_doc(), _sheet_job_folder(tmp_path),
                                      edna_connector=edna)
    assert allowed is False
    assert any(f["check"] == "sheet_presentation_concerns" for f in report["faults"])


def test_sheet_presentation_unavailable_never_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(fd, "_rasterize_sheet_png", lambda svg_text, width=1800: None)
    edna = SheetVisionEdna()
    allowed, report = fd.publish_gate(valid_doc(), _sheet_job_folder(tmp_path),
                                      edna_connector=edna)
    assert allowed is True and report["published"] is True
    pres = report["sheet_presentation"]
    assert pres["verdict"] == "unavailable" and pres["called"] is False
    assert edna.vision_calls == 0
    warnings = report["sections"]["pattern_2d"]["warnings"]
    assert any(w["role"] == "sheet_presentation" for w in warnings)


def test_sheet_presentation_vision_error_never_blocks(tmp_path, _fake_png):
    edna = SheetVisionEdna(sheet_error=RuntimeError("vision backend down"))
    allowed, report = fd.publish_gate(valid_doc(), _sheet_job_folder(tmp_path),
                                      edna_connector=edna)
    assert allowed is True and report["published"] is True
    assert report["sheet_presentation"]["verdict"] == "unavailable"
    assert "vision backend down" in report["sheet_presentation"]["summary"]


def test_sheet_presentation_kill_switch_skips(tmp_path, _fake_png, monkeypatch):
    monkeypatch.setenv("FITME_SHEET_PRESENTATION", "0")
    edna = SheetVisionEdna()
    allowed, report = fd.publish_gate(valid_doc(), _sheet_job_folder(tmp_path),
                                      edna_connector=edna)
    assert allowed is True
    assert report["sheet_presentation"]["verdict"] == "skipped"
    assert edna.vision_calls == 0


def test_sheet_verdict_parsing_is_strict():
    # incidental prose words never guess a verdict
    assert fd._parse_sheet_verdict("The approved layout looks valid and meets standards")[0] == "unavailable"
    verdict, summary = fd._parse_sheet_verdict("Description done.\nVERDICT: rejected \u2014 labels overlap")
    assert verdict == "rejected" and "overlap" in summary
    verdict, _ = fd._parse_sheet_verdict("first VERDICT: approved\nVERDICT: concerns \u2014 recheck")
    assert verdict == "concerns"  # the final line wins
