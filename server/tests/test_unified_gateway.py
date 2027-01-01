"""Unified /v1 gateway + graph orchestrator (docs/architecture/unified-architecture.md).

Covers the canonical event envelope and its adapters, bus fan-out/backpressure,
typed tool execution, the Planner->Validator->SelfRepair->MemoryCommit graph
(bounded repair, escalation, HITL pause/resume across a checkpoint reopen,
episodic writeback + retrieval), and the HTTP surface (`/v1/events` SSE,
`/v1/agent/runs` gated by FITME_V1_AGENT or an injected graph).
"""

import json
import sqlite3
import time

import pytest

from fitme.agent.graph import CheckpointStore, GraphOrchestrator, RunStatus
from fitme.agent.memory import SqliteEpisodicMemory
from fitme.contracts.events import (
    CanonicalEvent, EventType, conversation_event, pipeline_attempt_event,
    pipeline_job_event,
)
from fitme.contracts.tools import ToolRegistry, ToolResult, ToolSpec, ToolStatus, default_registry
from fitme.server.eventbus import EventBus


# ---------------------------------------------------------------- envelope

def test_envelope_defaults_and_sse_shape():
    ev = CanonicalEvent.new(EventType.PIPELINE_JOB, "fitme-agent", job_id="j1",
                            payload={"status": "DONE"})
    assert ev.schema_version == "1.0" and ev.id and ev.ts > 0
    raw = ev.to_sse().decode()
    assert raw.startswith("data: ") and raw.endswith("\n\n")
    assert json.loads(raw[6:])["type"] == "pipeline.job"


def test_envelope_matches_filters():
    ev = CanonicalEvent.new(EventType.PIPELINE_STAGE, "fitme-agent", job_id="j1",
                            session_id="s1", stage="fit_outfit")
    assert ev.matches()
    assert ev.matches(types={"pipeline.*"})
    assert ev.matches(types={"pipeline.stage", "hitl.decided"})
    assert not ev.matches(types={"conversation.*"})
    assert ev.matches(session_id="s1", job_id="j1")
    assert not ev.matches(job_id="other")


def test_conversation_adapter_maps_and_clips():
    ev = conversation_event("speech", {"text": "x" * 5000, "audioUrl": "/audio/a.mp3"},
                            "edna-1")
    assert ev.type is EventType.CONVERSATION_SPEECH
    assert ev.source == "edna-avatar" and ev.session_id == "edna-1"
    assert len(ev.payload["text"]) == 500
    assert conversation_event("somethingNew", {}, "s").type is EventType.CONVERSATION_STATE


def test_pipeline_adapters():
    assert pipeline_job_event("j", "RUNNING").type is EventType.PIPELINE_JOB
    staged = pipeline_job_event("j", "RUNNING", "sewing…", stage="sewing")
    assert staged.type is EventType.PIPELINE_STAGE and staged.stage == "sewing"
    attempt = pipeline_attempt_event({
        "job_id": "j9", "stage": "fit_outfit", "attempt": 2, "verdict": "pass",
        "qc_passed": True, "outcome": "fitted", "edna_verdict": "validated",
        "faults": [], "latency_ms": 42})
    assert attempt.type is EventType.PIPELINE_ATTEMPT
    assert attempt.payload["attempt"] == 2 and attempt.payload["qc_passed"] is True


# ---------------------------------------------------------------- bus

def _ev(type_, **kw):
    return CanonicalEvent.new(type_, "test", payload=kw)


def test_bus_fanout_filters_and_unsubscribe():
    bus = EventBus()
    hits, all_ = bus.subscribe(job_id="j1"), bus.subscribe(types={"pipeline.*"})
    bus.publish(_ev(EventType.PIPELINE_JOB, n=1, job_id=None) if False else
                CanonicalEvent.new(EventType.PIPELINE_JOB, "t", job_id="j1", payload={"n": 1}))
    bus.publish(CanonicalEvent.new(EventType.CONVERSATION_SPEECH, "t",
                                   session_id="s", payload={"n": 2}))
    assert hits.get(timeout=1).payload["n"] == 1
    assert all_.get(timeout=1).payload["n"] == 1
    assert hits.get(timeout=0.1) is None           # conversation filtered out
    assert bus.subscriber_count == 2
    hits.close()
    assert bus.subscriber_count == 1
    all_.close()


def test_bus_drop_oldest_backpressure_and_snapshot():
    bus = EventBus(history=10, subscriber_queue=2)
    sub = bus.subscribe()
    for i in range(5):
        bus.publish(_ev(EventType.AGENT_RUN, n=i))
    got = [sub.get(timeout=1).payload["n"], sub.get(timeout=1).payload["n"]]
    assert got == [3, 4]                            # oldest dropped, never blocks
    snap = bus.snapshot(types={"agent.run"})
    assert [e.payload["n"] for e in snap] == [0, 1, 2, 3, 4]
    sub.close()


# ---------------------------------------------------------------- tools

def _spec(name, run, validate=None, repair=None, **kw):
    return ToolSpec(name, name, run=run, validate=validate, repair=repair, **kw)


def test_tool_execute_pass_fail_error_never_raises():
    reg = ToolRegistry()
    reg.register(_spec("t.ok", lambda c: {"outcome": "fitted", "metrics": {"m": 1}},
                       validate=lambda r: {"passed": True, "repairable": False, "faults": []}))
    reg.register(_spec("t.fail", lambda c: {"outcome": "needs_review", "faults": ["seam off"]},
                       validate=lambda r: {"passed": False, "repairable": True,
                                           "faults": r["faults"], "repair": {"x": 1}}))
    reg.register(_spec("t.boom", lambda c: (_ for _ in ()).throw(RuntimeError("GPU exploded"))))
    reg.register(_spec("t.none", None))
    ok = reg.execute(reg.get("t.ok"), {})
    assert ok.status is ToolStatus.PASSED and ok.metrics == {"m": 1}
    fail = reg.execute(reg.get("t.fail"), {})
    assert fail.status is ToolStatus.FAILED and fail.repairable
    assert fail.diagnostics == ["seam off"]
    boom = reg.execute(reg.get("t.boom"), {})
    assert boom.status is ToolStatus.ERROR and "GPU exploded" in boom.diagnostics[0]
    assert not boom.repairable
    assert reg.execute(reg.get("t.none"), {}).status is ToolStatus.ERROR
    with pytest.raises(KeyError):
        reg.get("t.missing")


def test_default_registry_contracts():
    reg = default_registry()
    for name in ("body.capture", "photo.ingest", "pattern.draft", "garment.fit",
                 "video.bake", "video.render", "blender.render"):
        assert reg.get(name).name == name
    assert reg.get("video.render").requires_approval is True
    assert reg.get("garment.fit").requires_approval is False
    # fail-closed: no block named -> honest ERROR, not an inferred pattern
    result = reg.execute(reg.get("pattern.draft"), {})
    assert result.status is ToolStatus.ERROR


# ---------------------------------------------------------------- graph

def _fake_registry(calls):
    reg = ToolRegistry()

    def ok_run(ctx):
        calls.append(("ok", dict(ctx)))
        return {"outcome": "fitted", "metrics": {"ease_cm": 4}}

    def qc(passed, repairable=True):
        return lambda r: {"passed": passed, "repairable": repairable,
                          "faults": [] if passed else ["swing tear risk"],
                          "repair": {"ease_boost_cm": 0.5}}

    reg.register(_spec("test.ok", ok_run, validate=qc(True, repairable=False)))

    def flaky(ctx):
        calls.append(("flaky", dict(ctx)))
        n = sum(1 for c in calls if c[0] == "flaky")
        return {"outcome": "fitted"} if n > 1 else {"outcome": "needs_review",
                                                    "faults": ["swing tear risk"]}

    reg.register(_spec(
        "test.flaky", flaky, validate=lambda r: qc(r.get("outcome") == "fitted")(r),
        repair=lambda ctx, v: {**ctx, "ease_boost_cm":
                               float(ctx.get("ease_boost_cm") or 0) + 0.5}))

    def always_fail(ctx):
        calls.append(("fail", dict(ctx)))
        return {"outcome": "needs_review", "faults": ["swing tear risk"]}

    reg.register(_spec(
        "test.fail", always_fail, validate=qc(False),
        repair=lambda ctx, v: {**ctx, "ease_boost_cm":
                               float(ctx.get("ease_boost_cm") or 0) + 0.5}))
    reg.register(_spec("test.gated", ok_run, validate=qc(True, repairable=False),
                       requires_approval=True))
    return reg


@pytest.fixture()
def graph_env(tmp_path):
    path = tmp_path / "jobs.db"
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    checkpoints = CheckpointStore(conn)
    memory = SqliteEpisodicMemory(conn)
    bus = EventBus()
    calls: list = []
    graph = GraphOrchestrator(checkpoints=checkpoints, tools=_fake_registry(calls),
                              memory=memory, bus=bus, max_repairs=2)
    return graph, checkpoints, memory, bus, calls, path


def test_graph_happy_path_commits_episode(graph_env):
    graph, _, memory, bus, calls, _ = graph_env
    run = graph.start("test.ok", {"avatar": "av-1"}, session_id="s1", job_id="job-1")
    assert run.status is RunStatus.COMPLETED
    assert run.attempts == 1 and run.repairs == 0
    assert run.result["outcome"] == "passed"
    assert memory.count() == 1
    episodes = memory.retrieve(query="test.ok fitted", limit=1)
    assert episodes[0]["outcome"] == "passed" and episodes[0]["body_key"] == "av-1"
    assert episodes[0]["score"] > 0
    types = [e.type for e in bus.snapshot()]
    assert EventType.MEMORY_EPISODE in types and EventType.PIPELINE_ATTEMPT in types


def test_graph_bounded_self_repair_then_pass(graph_env):
    graph, _, memory, _, calls, _ = graph_env
    run = graph.start("test.flaky", {})
    assert run.status is RunStatus.COMPLETED
    assert run.attempts == 2 and run.repairs == 1
    contexts = [c for tag, c in calls if tag == "flaky"]
    assert contexts[1]["ease_boost_cm"] == 0.5       # repair reached the retry
    assert memory.retrieve(outcome="passed")[0]["tool"] == "test.flaky"


def test_graph_escalates_after_repair_budget(graph_env):
    graph, _, memory, _, _, _ = graph_env
    run = graph.start("test.fail", {})
    assert run.status is RunStatus.ESCALATED
    assert run.attempts == 3 and run.repairs == 2     # 1 try + 2 bounded repairs
    episodes = memory.retrieve(outcome="escalated")
    assert len(episodes) == 1 and episodes[0]["faults"] == ["swing tear risk"]


def test_graph_hitl_pause_resume_and_reject(graph_env):
    graph, _, memory, bus, calls, _ = graph_env
    run = graph.start("test.gated", {}, session_id="s9")
    assert run.status is RunStatus.AWAITING_HITL
    assert calls == []                               # nothing ran before approval
    assert any(e.type is EventType.HITL_REQUESTED for e in bus.snapshot())
    rejected = graph.resume(run.run_id, False, note="too expensive today")
    assert rejected.status is RunStatus.REJECTED
    assert calls == []
    assert memory.retrieve(outcome="rejected")[0]["run_id"] == run.run_id
    with pytest.raises(ValueError):
        graph.resume(run.run_id, True)               # no longer awaiting

    approved = graph.start("test.gated", {})
    done = graph.resume(approved.run_id, True)
    assert done.status is RunStatus.COMPLETED
    assert [c[0] for c in calls] == ["ok"]
    with pytest.raises(KeyError):
        graph.resume("no-such-run", True)


def test_graph_checkpoint_survives_reopen(graph_env):
    graph, checkpoints, memory, _, calls, path = graph_env
    paused = graph.start("test.gated", {"garment_type": "dress"})
    assert paused.status is RunStatus.AWAITING_HITL

    # simulate a process restart: fresh connections + objects, same file
    conn2 = sqlite3.connect(str(path), check_same_thread=False)
    conn2.execute("PRAGMA journal_mode=WAL")
    graph2 = GraphOrchestrator(checkpoints=CheckpointStore(conn2),
                               tools=_fake_registry(calls),
                               memory=SqliteEpisodicMemory(conn2), bus=EventBus())
    loaded = graph2.get(paused.run_id)
    assert loaded is not None and loaded.status is RunStatus.AWAITING_HITL
    done = graph2.resume(paused.run_id, True)
    assert done.status is RunStatus.COMPLETED
    assert done.context["garment_type"] == "dress"


def test_graph_planner_hints_are_advisory_only(graph_env):
    graph, _, memory, _, calls, _ = graph_env
    episode_id = memory.record(tool="test.ok", outcome="passed",
                               garment_type="dress", faults=[])
    run = graph.start("test.ok", {"garment_type": "dress"})
    assert episode_id in run.memory_hints            # planner consulted it…
    assert "_memory_hints" not in calls[0][1]        # …but never injected it


# ---------------------------------------------------------------- HTTP /v1

@pytest.fixture()
def app(tmp_path):
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    checkpoints = CheckpointStore(conn)
    memory = SqliteEpisodicMemory(conn)
    bus = EventBus()
    calls: list = []
    graph = GraphOrchestrator(checkpoints=checkpoints, tools=_fake_registry(calls),
                              memory=memory, bus=bus)
    application = App(Database(tmp_path / "app.db"), DataRoot(tmp_path / "data"),
                      queue=None, agent=lambda *a: {}, bus=bus, graph=graph)
    return application, graph, bus, calls


def _body(resp) -> str:
    body = resp.body
    return body if isinstance(body, str) else body.decode("utf-8", "replace")


def test_v1_events_streams_canonical_envelope(app):
    application, _, bus, _ = app
    bus.publish(CanonicalEvent.new(EventType.PIPELINE_JOB, "fitme-agent",
                                   job_id="j7", payload={"status": "DONE"}))
    bus.publish(CanonicalEvent.new(EventType.CONVERSATION_SPEECH, "edna-avatar",
                                   session_id="s7", payload={"text": "hi"}))
    resp = application.dispatch("GET", "/v1/events", {"job_id": "j7"}, b"")
    assert resp.status == 200
    lines = []
    stream = iter(resp.body)
    try:
        for _ in range(20):
            chunk = next(stream).decode()
            if chunk.startswith(":"):
                continue
            lines.append(json.loads(chunk[6:]))
            break
    finally:
        close = getattr(resp.body, "close", None)
        if close:
            close()
    assert lines and lines[0]["type"] == "pipeline.job" and lines[0]["job_id"] == "j7"
    assert bus.subscriber_count == 0                 # generator close unsubscribed


def test_v1_agent_runs_hitl_lifecycle(app):
    application, _, _, calls = app
    created = application.dispatch(
        "POST", "/v1/agent/runs", {},
        json.dumps({"tool": "test.gated", "context": {"x": 1}}).encode())
    assert created.status == 202
    run = json.loads(_body(created))["run"]
    assert run["status"] == "awaiting_hitl" and calls == []

    got = application.dispatch("GET", f"/v1/agent/runs/{run['run_id']}", {}, b"")
    assert got.status == 200 and json.loads(_body(got))["status"] == "awaiting_hitl"

    early = application.dispatch(
        "POST", f"/v1/agent/runs/{run['run_id']}/decision", {},
        json.dumps({"approved": False}).encode())
    assert early.status == 200
    assert json.loads(_body(early))["status"] == "rejected"

    again = application.dispatch(
        "POST", f"/v1/agent/runs/{run['run_id']}/decision", {},
        json.dumps({"approved": True}).encode())
    assert again.status == 409                       # no longer awaiting

    missing = application.dispatch("GET", "/v1/agent/runs/nope", {}, b"")
    assert missing.status == 404


def test_v1_agent_runs_async_completion_and_bad_input(app):
    application, _, _, _ = app
    resp = application.dispatch(
        "POST", "/v1/agent/runs", {}, json.dumps({"tool": "test.ok"}).encode())
    assert resp.status == 202
    run_id = json.loads(_body(resp))["run_id"]
    deadline = time.time() + 10
    while time.time() < deadline:
        got = application.dispatch("GET", f"/v1/agent/runs/{run_id}", {}, b"")
        status = json.loads(_body(got)).get("status", "starting")
        if status in ("passed", "escalated", "rejected"):
            break
        time.sleep(0.05)
    assert status == "passed"

    assert application.dispatch(
        "POST", "/v1/agent/runs", {}, json.dumps({"tool": "nope"}).encode()).status == 400
    assert application.dispatch(
        "POST", "/v1/agent/runs", {}, b"not json").status == 400
    assert application.dispatch(
        "POST", "/v1/agent/runs", {}, json.dumps({}).encode()).status == 400


def test_v1_agent_gateway_disabled_by_default(tmp_path, monkeypatch):
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    monkeypatch.delenv("FITME_V1_AGENT", raising=False)
    application = App(Database(tmp_path / "app.db"), DataRoot(tmp_path / "data"),
                      queue=None, agent=lambda *a: {})
    resp = application.dispatch(
        "POST", "/v1/agent/runs", {}, json.dumps({"tool": "garment.fit"}).encode())
    assert resp.status == 503
    # …while the read-only stream stays available regardless
    events = application.dispatch("GET", "/v1/events", {}, b"")
    assert events.status == 200


def test_avatar_server_publishes_conversation_events():
    avatar_server = pytest.importorskip("fitme.edna.avatar_server")
    bus = EventBus()
    avatar_server._CONVERSATION_BUS = (bus, __import__(
        "fitme.contracts.events", fromlist=["conversation_event"]).conversation_event)
    try:
        avatar_server._publish_conversation("edna-9", "speech", {"text": "hello"})
    finally:
        avatar_server._CONVERSATION_BUS = None
    events = bus.snapshot(types={"conversation.*"})
    assert len(events) == 1
    assert events[0].session_id == "edna-9"
    assert events[0].type is EventType.CONVERSATION_SPEECH


# ---------------------------------------------------------------- gateway auth

def test_v1_gateway_token_auth(app, monkeypatch):
    application, graph, bus, _ = app
    monkeypatch.setenv("FITME_GATEWAY_TOKEN", "s3cret")

    assert application.dispatch("GET", "/v1/events", {}, b"").status == 401
    assert application.dispatch("GET", "/v1/events", {"token": "wrong"}, b"").status == 401
    ok_events = application.dispatch("GET", "/v1/events", {"token": "s3cret"}, b"")
    assert ok_events.status == 200
    ok_events.body.close()

    created = application.dispatch(
        "POST", "/v1/agent/runs", {}, json.dumps({"tool": "test.gated"}).encode())
    assert created.status == 401                     # writes need the token too
    created = application.dispatch(
        "POST", "/v1/agent/runs", {}, json.dumps({"tool": "test.gated"}).encode(),
        headers={"Authorization": "Bearer s3cret"})
    assert created.status == 202
    run_id = json.loads(_body(created))["run"]["run_id"]

    got = application.dispatch("GET", f"/v1/agent/runs/{run_id}", {}, b"",
                               headers={"x-fitme-token": "s3cret"})
    assert got.status == 200
    decided = application.dispatch(
        "POST", f"/v1/agent/runs/{run_id}/decision", {},
        json.dumps({"approved": False}).encode(),
        headers={"Authorization": "Bearer wrong"})
    assert decided.status == 401
    # non-/v1 surface is untouched by the gateway token
    assert application.dispatch("GET", "/api/health", {}, b"").status == 200


def test_v1_open_when_no_token_configured(app, monkeypatch):
    application, _, _, _ = app
    monkeypatch.delenv("FITME_GATEWAY_TOKEN", raising=False)
    events = application.dispatch("GET", "/v1/events", {}, b"")
    assert events.status == 200
    events.body.close()


# ---------------------------------------------------------------- jobs.db bridge

def test_jobsdb_bridge_tails_new_events_only(tmp_path):
    from fitme.server.db import Database
    from fitme.server.eventbridge import JobsDbBridge

    db = Database(tmp_path / "app.db")
    db.submit_job("bj1", "agent_C", {}, str(tmp_path / "bj1"))
    db.add_event("bj1", "RUNNING", "stage fit_outfit attempt 1")

    bus2 = EventBus()
    bridge = JobsDbBridge(db.jobs_path, bus2)
    assert bridge.tick() == 0                        # starts at max seq: no replay storm
    db.add_event("bj1", "RESULT", "stage fit_outfit attempt 1 fitted — clean")
    db.add_event("bj1", "DONE", "")
    assert bridge.tick() == 2
    events = bus2.snapshot(types={"pipeline.*"})
    assert [e.payload["status"] for e in events] == ["RESULT", "DONE"]
    assert events[0].stage == "fit_outfit" and events[0].job_id == "bj1"
    assert events[0].type is EventType.PIPELINE_STAGE
    bridge.stop()


def test_token_params_redacted_from_log_text():
    from fitme.contracts.events import redact_token_params

    assert redact_token_params("GET /v1/events?token=abc123&since=4") == \
        "GET /v1/events?token=REDACTED&since=4"
    assert redact_token_params("x /v1/events?access_token=zzz y") == "x /v1/events?access_token=REDACTED y"
    assert redact_token_params("clean line") == "clean line"
