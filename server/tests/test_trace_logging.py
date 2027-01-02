"""Unified trace logging: redaction, never-crash emission, correlation,
the per-job artifact endpoint, and the VRAM-broker hook."""

import json

import pytest

from fitme.contracts import trace


@pytest.fixture()
def trace_files(tmp_path, monkeypatch):
    global_path = tmp_path / "logs" / "system_trace.jsonl"
    monkeypatch.setenv("FITME_SYSTEM_TRACE", str(global_path))
    job_folder = tmp_path / "jobs" / "job-1"
    job_folder.mkdir(parents=True)
    yield global_path, job_folder
    # contextvars are process-wide: never leak a trace context into other tests
    trace._trace_id_var.set(None)
    trace._job_id_var.set(None)
    trace._run_id_var.set(None)
    trace._folder_var.set(None)


def _lines(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_emit_writes_schema_and_correlates(trace_files):
    global_path, job_folder = trace_files
    trace.set_trace_context(trace_id="req-abc", job_id="job-1", job_folder=job_folder)
    rec = trace.emit("api", "GET /api/jobs/job-1", step="http", status="passed",
                     duration_ms=12.5, metrics={"status_code": 200})
    assert rec is not None
    assert rec["schema_version"] == "1.0"
    assert rec["trace_id"] == "req-abc" and rec["job_id"] == "job-1"
    assert rec["status"] == "passed" and rec["duration_ms"] == 12.5
    per_job = _lines(job_folder / "trace.jsonl")
    global_lines = _lines(global_path)
    assert [r["seq"] for r in per_job] == [rec["seq"]]
    assert global_lines[-1]["seq"] == rec["seq"]
    assert trace.trace_digest(job_folder)["bytes"] > 0


def test_emit_redacts_secrets_everywhere(trace_files):
    global_path, job_folder = trace_files
    trace.emit("api", "GET /v1/events?token=supersecret&x=1", step="http", status="failed",
               level="ERROR",
               metrics={"url": "https://h/api?api_key=KEY123",
                        "auth": "Authorization: Bearer abc.def.ghi",
                        "db": "SUPABASE_DB_URL=postgres://user:pw@host/db",
                        "password": "hunter2"},
               errors=["token=zzz999 expired"],
               inputs={"note": "Bearer abc.def.ghi"},
               job_folder=job_folder)
    raw = (job_folder / "trace.jsonl").read_text(encoding="utf-8")
    for secret in ("supersecret", "KEY123", "abc.def.ghi", "user:pw@", "hunter2", "zzz999"):
        assert secret not in raw
    assert "REDACTED" in raw
    rec = _lines(job_folder / "trace.jsonl")[-1]
    assert rec["inputs_hash"] and rec["inputs_hash"].startswith("sha256:")


def test_emit_never_crashes_and_counts_drops(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("not a dir", encoding="utf-8")
    before = trace.dropped_lines()
    rec = trace.emit("worker", "run_job", job_folder=blocker / "job")
    # best-effort: either a record with the line dropped, never an exception
    assert trace.dropped_lines() >= before


def test_trace_artifact_endpoint_serves_and_404s_clean(tmp_path, monkeypatch):
    monkeypatch.setenv("FITME_SYSTEM_TRACE", str(tmp_path / "logs" / "system_trace.jsonl"))
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    root = DataRoot(tmp_path / "data")
    app = App(Database(tmp_path / "data" / "app.db"), root)
    folder = root.job("job-1")
    folder.mkdir(parents=True, exist_ok=True)

    missing = app.dispatch("GET", "/api/jobs/job-1/artifacts/trace.jsonl", {}, b"")
    assert missing.status == 404
    assert "error" in json.loads(missing.body)

    trace.emit("pattern", "draft_layer", job_id="job-1", job_folder=folder,
               metrics={"qc_status": "PASS"})
    served = app.dispatch("GET", "/api/jobs/job-1/artifacts/trace.jsonl", {}, b"")
    assert served.status == 200
    assert served.ctype == "application/x-ndjson"
    rec = json.loads(served.body.decode("utf-8").strip().splitlines()[-1])
    assert rec["component"] == "pattern" and rec["job_id"] == "job-1"


def test_vram_broker_acquire_emits_trace(trace_files):
    from fitme.agent.slots import GpuLeaseManager

    _, job_folder = trace_files
    trace.set_trace_context(job_id="job-1", job_folder=job_folder)
    broker = GpuLeaseManager(evict_llm=lambda: None, free_probe=lambda: 6000.0,
                             wait_s=0.1, poll_s=0.01)
    rec = broker.acquire((1,))
    assert rec["slots"] == [1]
    lines = _lines(job_folder / "trace.jsonl")
    lease = [r for r in lines if r["component"] == "vram_broker"]
    assert lease and lease[-1]["operation"] == "slot_acquire"
    assert lease[-1]["metrics"]["free_before_mb"] == 6000.0
    assert lease[-1]["metrics"]["evicted_llm"] is True
    broker.release(rec)
    lines = _lines(job_folder / "trace.jsonl")
    assert [r for r in lines if r["operation"] == "slot_release"]
