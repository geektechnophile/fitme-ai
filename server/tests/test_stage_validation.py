"""The Edna fashion-designer stage gate (business rule, stages 1-12): every
autonomous outcome is validated; the call is appended to the stage logs
(job events, edna_validation_log.jsonl, agent_log.json) and a concerns/rejected
verdict blocks a deterministic pass without ever creating one."""

import json
from pathlib import Path

import pytest

from fitme.agent import machine, stage_validation as sv
from fitme.agent.machine import Orchestrator, Stage, Workflow


class FakeGate:
    def hold(self, *slots):
        gate = self

        class Ctx:
            def __enter__(self):
                pass

            def __exit__(self, *exc):
                return False
        return Ctx()


class FakeConnector:
    """The Edna connector surface the validator uses, with canned answers."""

    def __init__(self, answer=None, healthy=True, exc=None):
        self.answer = answer
        self.healthy = healthy
        self.exc = exc
        self.questions = []

    def available(self):
        return self.healthy

    def wait_healthy(self, timeout=3.0):
        return self.healthy

    def chat_sync(self, question, history=None, timeout=30.0):
        self.questions.append(question)
        if self.exc:
            raise self.exc
        return self.answer


def validator(answer=None, healthy=True, exc=None):
    return sv.EdnaStageValidator(connector=FakeConnector(answer, healthy, exc))


def passed_qc(report):
    return {"passed": True, "repairable": False, "faults": [], "repair": {}}


def fit_stage(name="fit_outfit", outcome="fitted", faults=None, check=None):
    def run(request):
        folder = Path(request["out"])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "output2.glb").write_bytes(b"glb")
        return {"outcome": outcome, "faults": faults or [],
                "check": {"faults": []} if check is None else check}
    return Stage(name, (3,), run, passed_qc)


def run_agent(stage, tmp_path, validator_obj, extra_stages=()):
    events = []
    agent = Orchestrator(llm=machine.Rules(), gate=FakeGate(),
                         sink=events.append, validator=validator_obj)
    report = agent.run(Workflow("C", [stage, *extra_stages]),
                       {"out": str(tmp_path), "job_id": "job-1"})
    return report, events


def test_pipeline_stage_attribution():
    assert sv.pipeline_stages_for("video_to_avatar") == (1,)
    assert sv.pipeline_stages_for("photo_to_asset") == (2, 3, 4, 5)
    assert sv.pipeline_stages_for("fit_outfit") == (6, 9, 10, 11)
    assert sv.pipeline_stages_for("walk_bake") == (6, 12)
    assert sv.pipeline_stages_for("walk_render") == (10, 12)
    assert sv.pipeline_stages_for("unknown_stage") == ()


def test_validated_outcome_passes_and_the_call_is_logged_everywhere(tmp_path):
    conn = FakeConnector('{"verdict": "validated", "summary": "meets enterprise standards"}')
    report, events = run_agent(fit_stage(), tmp_path, sv.EdnaStageValidator(connector=conn))
    assert report["outcome"] == "fitted"
    assert report["stages"][0]["passed"] is True
    # the Edna call itself is appended to the job's live log, then its verdict
    calls = [e for e in events if e.get("status") == "EDNA_VALIDATION"]
    assert "calling Edna fashion designer" in calls[0]["detail"]
    assert "pipeline stages 6, 9, 10, 11" in calls[0]["detail"]
    assert "validated" in calls[1]["detail"]
    # ... the append-only validation log in the job folder ...
    lines = (tmp_path / sv.LOG_NAME).read_text().strip().splitlines()
    record = json.loads(lines[-1])
    assert record["verdict"] == "validated"
    assert record["pipeline_stages"] == [6, 9, 10, 11]
    assert record["machine_stage"] == "fit_outfit"
    assert record["edna"]["called"] is True
    # ... and the attempt record in agent_log.json
    attempt = report["stages"][0]["attempts"][0]
    assert attempt["edna_validation"]["verdict"] == "validated"
    assert report["stages"][0]["edna_validations"][0]["verdict"] == "validated"
    assert conn.questions and "fit_outfit" in conn.questions[0]


@pytest.mark.parametrize("verdict", ["concerns", "rejected"])
def test_concerns_or_rejected_blocks_the_pass_without_a_retry(tmp_path, verdict):
    answer = json.dumps({"verdict": verdict, "summary": "bicep ease below enterprise minimum"})
    report, events = run_agent(fit_stage(), tmp_path, validator(answer))
    stage_entry = report["stages"][0]
    assert report["outcome"] == "needs_review"
    assert stage_entry["passed"] is False
    assert len(stage_entry["attempts"]) == 1          # blocked, not retried
    assert any("Edna fashion designer" in f for f in stage_entry["faults"])
    assert any(e.get("status") == "EDNA_VALIDATION" and "not accepted as-is" in e["detail"]
               for e in events)
    # a blocked fit still withholds the downstream walk (existing rule)
    assert len(report["stages"]) == 1


def test_unreachable_edna_records_unavailable_and_never_blocks(tmp_path):
    report, events = run_agent(fit_stage(), tmp_path, validator(healthy=False))
    assert report["outcome"] == "fitted"
    assert report["stages"][0]["passed"] is True
    assert not [e for e in events if e.get("status") == "EDNA_VALIDATION"]  # no call was made
    record = json.loads((tmp_path / sv.LOG_NAME).read_text().strip().splitlines()[-1])
    assert record["verdict"] == "unavailable"
    assert record["edna"]["called"] is False


def test_garbled_answer_is_unavailable_and_never_blocks(tmp_path):
    report, _ = run_agent(fit_stage(), tmp_path, validator("sure, looks fine 👍"))
    assert report["stages"][0]["passed"] is True
    record = report["stages"][0]["edna_validations"][0]
    assert record["edna"]["called"] is True
    assert record["verdict"] == "unavailable"


def test_edna_exception_is_unavailable_and_never_blocks(tmp_path):
    report, _ = run_agent(fit_stage(), tmp_path,
                          validator(exc=RuntimeError("connection refused")))
    assert report["stages"][0]["passed"] is True
    assert report["stages"][0]["edna_validations"][0]["verdict"] == "unavailable"


def test_deterministic_incoherence_blocks_even_when_edna_is_down(tmp_path):
    # 'fitted' with recorded faults: the enterprise core catches what QC waved through
    stage = fit_stage(outcome="fitted", faults=["hidden: penetration"])
    report, _ = run_agent(stage, tmp_path, validator(healthy=False))
    assert report["stages"][0]["passed"] is False
    assert report["outcome"] == "needs_review"
    record = report["stages"][0]["edna_validations"][0]
    assert record["verdict"] == "concerns"
    assert any("enterprise check" in f for f in record["faults"])


def test_edna_never_turns_a_failing_qc_into_a_pass(tmp_path):
    def run(request):
        folder = Path(request["out"])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "output2.glb").write_bytes(b"glb")
        return {"outcome": "needs_review", "faults": ["still penetrating"], "check": {}}

    def qc(report):
        return {"passed": False, "repairable": True,
                "faults": report["faults"], "repair": {}}

    stage = Stage("fit_outfit", (3,), run, qc)
    answer = '{"verdict": "validated", "summary": "fine really"}'
    conn = FakeConnector(answer)
    report, _ = run_agent(stage, tmp_path, sv.EdnaStageValidator(connector=conn))
    entry = report["stages"][0]
    assert entry["passed"] is False
    assert report["outcome"] != "fitted"
    # P0 (consolidation): QC already failed, so the validator is never even
    # called — an Edna "validated" could not have passed this attempt anyway
    # (downgrade-only), and skipping saves the serial RAG+LLM round-trip per
    # attempt (the advisor is about to call Edna itself on repairable faults).
    # The skip is recorded honestly on every attempt.
    assert conn.questions == []
    assert all(a["edna_validation"]["verdict"] == "unavailable"
               and a["edna_validation"]["edna"]["verdict"] == "skipped"
               for a in entry["attempts"])
    records = sv.read_records(tmp_path)
    assert records and all(r["attempt_event"]["verdict"] == "fail"
                           and r["attempt_event"]["edna_verdict"] == "skipped"
                           for r in records)


def test_blocked_bake_withholds_the_render(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    cache.mkdir()

    def bake_run(request):
        return {"outcome": "fitted", "faults": [],
                "check": {"baked": {"cache": str(cache)}},
                "inputs": {"cache": str(cache)}}

    bake = Stage("walk_bake", (5,), bake_run, passed_qc)
    render = Stage("walk_render", (6, 7), machine.run_walk_render_guarded, passed_qc)

    def explode(*a, **k):
        raise AssertionError("the render child must never run")

    monkeypatch.setattr(machine, "_child", explode)
    answer = '{"verdict": "rejected", "summary": "cloth stretch beyond enterprise limits"}'
    report, _ = run_agent(bake, tmp_path, validator(answer), extra_stages=(render,))
    assert report["stages"][0]["passed"] is False
    render_entry = report["stages"][1]
    assert render_entry["outcome"] == "needs_review"
    assert "Edna fashion-designer validation blocked the walk bake" in \
        " ".join(render_entry["faults"])


def test_disabled_gate_records_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("FITME_STAGE_VALIDATION", "0")
    events = []
    agent = Orchestrator(llm=machine.Rules(), gate=FakeGate(), sink=events.append)
    report = agent.run(Workflow("C", [fit_stage()]),
                       {"out": str(tmp_path), "job_id": "job-1"})
    assert report["stages"][0]["passed"] is True
    assert "edna_validations" not in report["stages"][0]
    assert not (tmp_path / sv.LOG_NAME).exists()


def test_summaries_take_the_latest_record_per_pipeline_stage(tmp_path):
    base = {"kind": "edna_stage_validation", "machine_stage": "fit_outfit", "attempt": 1,
            "at": "2026-12-31T00:00:00+00:00", "edna": {"called": True, "summary": "s"}}
    sv.append_record(tmp_path, {**base, "verdict": "concerns", "pipeline_stages": [6, 9],
                                "faults": []})
    sv.append_record(tmp_path, {**base, "verdict": "validated", "pipeline_stages": [6, 9],
                                "faults": []})
    sv.append_record(tmp_path, {**base, "machine_stage": "walk_render", "verdict": "validated",
                                "pipeline_stages": [10, 12], "faults": [],
                                "edna": {"called": True, "summary": "runway ok"}})
    summaries = sv.stage_summaries(tmp_path)
    assert summaries[6]["status"] == "VALIDATED"
    assert summaries[9]["status"] == "VALIDATED"
    assert summaries[12]["status"] == "VALIDATED"
    assert summaries[12]["machine_stage"] == "walk_render"
    assert 7 not in summaries and 8 not in summaries  # nothing produced there to validate


def test_pipeline_projection_surfaces_the_validation_per_stage(tmp_path):
    from fitme.server.db import Database
    from fitme.pipeline_docs.pipeline import build_pipeline

    report, _ = run_agent(fit_stage(), tmp_path,
                          validator('{"verdict": "validated", "summary": "enterprise ready"}'))
    assert report["outcome"] == "fitted"
    db = Database(tmp_path / "app.db")
    db.submit_job("agent-t1", "agent_C", {"avatar": "/data/avatars/avatar-1"}, str(tmp_path))
    db.mark_done("agent-t1", 0)
    row = db.job("agent-t1")
    pipeline = build_pipeline(row, tmp_path, [])
    by_number = {s["stage_number"]: s for s in pipeline["stages"]}
    assert by_number[6]["edna_validation"]["status"] == "VALIDATED"
    assert by_number[6]["edna_validation"]["machine_stage"] == "fit_outfit"
    assert by_number[11]["edna_validation"]["status"] == "VALIDATED"
    assert by_number[7]["edna_validation"]["status"] == "NOT RECORDED"
    assert by_number[12]["edna_validation"]["status"] == "NOT RECORDED"
    assert len(by_number) == 12


def test_p0_qc_failure_calls_edna_once_advisor_only(tmp_path):
    """P0 proof: on a deterministic QC failure the shared connector sees
    exactly ONE chat call — the advisor's. The validator (which could only
    downgrade a pass) is never invoked, so a failed stage costs one
    RAG+LLM round-trip, not two."""
    from fitme.agent.edna import EdnaAdvisor
    # Hermetic: earlier tests' real pick() probes may have tripped the
    # process-wide Ollama breaker (30s cooldown > suite segment);
    # EdnaAdvisor.available() would then short-circuit to Rules.
    from fitme.agent.llm_client import get_llm_client

    get_llm_client().breaker.reset()

    def run(request):
        folder = Path(request["out"])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "output2.glb").write_bytes(b"glb")
        return {"outcome": "needs_review", "faults": ["still penetrating"], "check": {}}

    def qc(report):
        return {"passed": False, "repairable": True,
                "faults": report["faults"], "repair": {}}

    conn = FakeConnector('{"decision": "repair", "fix": {"cloth_substeps": 12}}')
    events = []
    agent = Orchestrator(llm=EdnaAdvisor(connector=conn), gate=FakeGate(),
                         sink=events.append,
                         validator=sv.EdnaStageValidator(connector=conn))
    report = agent.run(Workflow("C", [Stage("fit_outfit", (3,), run, qc)]),
                       {"out": str(tmp_path), "job_id": "job-p0"})
    entry = report["stages"][0]
    assert len(conn.questions) == 1
    assert "garment-construction advisor" in conn.questions[0]
    assert "fashion designer validating" not in conn.questions[0]
    assert entry["passed"] is False
    assert entry["attempts"][0]["diagnosis"]["by"] == "edna"
    assert entry["attempts"][0]["edna_validation"]["edna"]["verdict"] == "skipped"


def test_validator_stops_calling_when_connector_health_drops(tmp_path):
    """Gap 3a (validator half): after the first probe, if connector health
    drops (DB outage), validate() records `unavailable` WITHOUT another
    chat call instead of paying a chat timeout on every stage attempt."""
    conn = FakeConnector('{"verdict": "validated", "summary": "ok"}', healthy=True)
    v = sv.EdnaStageValidator(connector=conn)
    assert v.available() is True
    conn.healthy = False  # DB died after the probe
    assert v.available() is False
    stage = fit_stage()
    report = stage.run({"out": str(tmp_path)})
    record = v.validate("fit_outfit", 1, report, {"out": str(tmp_path)})
    assert conn.questions == []  # no chat call paid
    assert record["edna"]["verdict"] == "unavailable"
    assert record["edna"]["called"] is False

def test_edna_validator_breaker_stops_repeated_chat_timeouts():
    """One hung Edna chat (agent-7a4131224b paid a full 30s timeout) trips a
    60s circuit breaker: later validations in the run record unavailable
    WITHOUT calling chat again; the advisory timeout itself is capped at 10s
    (the pattern-approval gate keeps its own 30s in fashion_designer)."""
    class HangingConnector:
        def __init__(self):
            self.calls = 0

        def available(self):
            return True

        def wait_healthy(self, timeout=3.0):
            return True

        def chat_sync(self, question, history, timeout=None):
            self.calls += 1
            raise TimeoutError("timed out after 10s waiting for Edna")

    assert sv.CHAT_TIMEOUT_S == 10.0
    conn = HangingConnector()
    v = sv.EdnaStageValidator(connector=conn)
    r1 = v.validate('fit_outfit', 1, {'outcome': 'fitted', 'faults': []}, {})
    assert r1['edna']['called'] is True and r1['verdict'] == 'unavailable'
    r2 = v.validate('fit_outfit', 1, {'outcome': 'fitted', 'faults': []}, {})
    assert r2['edna']['called'] is False  # breaker: no second chat timeout paid
    assert conn.calls == 1
