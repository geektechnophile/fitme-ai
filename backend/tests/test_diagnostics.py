"""The run's police report: what executed, where, and what the model produced."""

from __future__ import annotations

import json

from app import diagnostics
from app.schemas import JobReport, JobRequest


def make_report(**overrides) -> JobReport:
    request = JobRequest(audience="women", category="innerwear",
                         garment="G-String", size="S", fabric="Denim 12 oz")
    return JobReport(id="dbg", request=request, **overrides)


class FakeSettings:
    swifttailor_root = "/models/garment-gen"
    device = "cuda:0"
    precision = "bf16"
    max_panels = 24
    stage_timeout = 1800
    var_dir = "/tmp/var"


class FakeEngine:
    name = "swifttailor"
    probe_details = {"torch": "2.6.0+cu124", "cuda": True, "garmentcode": "ok"}

    def interpreter_label(self) -> str:
        return "/envs/swifttailor/bin/python"


def test_spec_summary_names_every_panel():
    spec = {"pattern": {"panels": {
        "front": {"vertices": [[0, 0], [1, 0], [1, 1]], "edges": [{"endpoints": [0, 1]}],
                  "label": "front"},
        "back": {"vertices": [[0, 0], [2, 0], [2, 2], [0, 2]], "edges": []},
        "weird": 12,
    }, "stitches": [[{"panel": "front", "edge": 0}]], "panel_order": ["front"]}}
    summary = diagnostics.spec_summary(spec)
    assert summary["panels"] == 3 and summary["stitches"] == 1
    detail = {row["panel"]: row for row in summary["detail"]}
    assert detail["front"]["vertices"] == 3 and detail["front"]["label"] == "front"
    assert detail["weird"]["shape"] == "int"


def test_spec_summary_survives_junk():
    for junk in (None, {}, {"pattern": None}, {"pattern": {"panels": []}}):
        summary = diagnostics.spec_summary(junk)
        assert summary["panels"] == 0 and summary["detail"] == []


def test_the_report_carries_the_command_the_environment_and_the_error(tmp_path):
    report = make_report(status="failed",
                         error="PatternMaker could not produce a usable spec · 30 panels")
    report.debug = {"commands": [{
        "agent": "pattern", "attempt": 1, "exit": 1, "seconds": 12.5,
        "cwd": "/models/garment-gen",
        "pythonpath": "/models/garment-gen/src:/models/garment-gen/GarmentCode",
        "argv": ["/envs/swifttailor/bin/python", "scripts/run_patternmaker_generate.py",
                 "input_text='a women g-string, size S'"],
        "stderr_tail": "RuntimeError: out of memory",
        "spec": diagnostics.spec_summary({"pattern": {"panels": {"p": {
            "vertices": [[0, 0], [1, 0], [1, 1]],
            "edges": [{"endpoints": [0, 1]}], "label": "scrap"}}}}),
    }]}
    debug = diagnostics.build(report=report, engine=FakeEngine(), settings=FakeSettings())
    text = diagnostics.render(debug, report)

    assert "PatternMaker could not produce a usable spec" in text
    assert "/envs/swifttailor/bin/python scripts/run_patternmaker_generate.py" in text
    assert "input_text='a women g-string, size S'" in text      # the quoting survives
    assert "PYTHONPATH /models/garment-gen/src" in text
    assert "RuntimeError: out of memory" in text
    assert '"panel": "p"' in text
    assert "torch=2.6.0+cu124" in text
    assert "device cuda:0" in text


def test_write_produces_three_files_and_does_not_duplicate_stage_output(tmp_path):
    report = make_report(status="failed", error="boom")
    report.logs.append("--- stage 1 ---\nfull output here")
    report.debug = {}
    debug = diagnostics.build(report=report, engine=FakeEngine(), settings=FakeSettings())

    (tmp_path / "run.log").write_text("FITME STUDIO · garment run\n")
    paths = diagnostics.write(tmp_path, debug, report)
    assert set(paths) == {"run.log", "debug.txt", "debug.json"}

    log = (tmp_path / "run.log").read_text()
    assert log.startswith("FITME STUDIO · garment run")
    assert "DIAGNOSTICS" in log
    assert "full output here" not in log          # already in the publisher's log
    assert "full output here" in (tmp_path / "debug.txt").read_text()
    assert json.loads((tmp_path / "debug.json").read_text())["job"]["error"] == "boom"


def test_a_failed_run_fetches_its_own_log_file(tmp_path):
    report = make_report(status="failed", error="boom")
    report.debug = diagnostics.build(report=report, engine=FakeEngine(), settings=FakeSettings())
    paths = diagnostics.write(tmp_path, report.debug, report)
    log = (tmp_path / "run.log").read_text()
    assert log.startswith("\n" + "=" * 78)        # no publisher ran, so this is the log
    assert paths["run.log"].stat().st_size > 200


def test_files_of_a_failed_run_are_published(tmp_path):
    report = make_report(status="failed")
    work = tmp_path / "work" / "pattern"
    work.mkdir(parents=True)
    (work / "pattern.json").write_text("{}")
    artifact = diagnostics.attach_file(report, work / "pattern.json", tmp_path,
                                       name="pattern.json", kind="doc", label="spec")
    assert artifact is not None and artifact.url.endswith("/pattern.json")
    assert (tmp_path / "artifacts" / "pattern.json").exists()
    assert [a.name for a in report.artifacts] == ["pattern.json"]

    # attaching twice must not duplicate the manifest
    diagnostics.attach_file(report, work / "pattern.json", tmp_path,
                            name="pattern.json", kind="doc", label="spec")
    assert len(report.artifacts) == 1
