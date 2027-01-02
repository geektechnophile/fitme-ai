"""GraphOrchestrator: the single control plane (unified orchestration).

An explicit, deterministic state-machine graph — deliberately *not* a new
LLM-framework dependency (LangGraph et al. buy nothing here: the pipeline is
already a fixed stage graph with deterministic QC; what was missing is
supervision, checkpointing and a human gate, all of which belong in boring,
testable Python):

    Planner -> ToolRouter -> Validator -> SelfRepair (bounded) -> MemoryCommit

- **Planner** reads episodic memory (`fitme.agent.memory`) for advisory
  context (similar past outcomes) and records which episodes informed the
  run — it never fabricates parameters.
- **ToolRouter** resolves the requested `fitme.contracts.tools` ToolSpec.
- **Validator** is the tool's deterministic QC; its `{passed, repairable,
  faults, repair}` verdict is the only pass/fail authority.
- **SelfRepair** applies the tool's bounded repair hook and retries, up to
  `max_repairs` (default 2 — the same hard cap the legacy machine enforces);
  then it escalates instead of looping.
- **MemoryCommit** writes the episode (outcome + faults + metrics) back to
  the internal store on every terminal path — pass, escalate, reject.
- **HITL interrupt**: tools marked `requires_approval` pause before their
  first attempt. State is checkpointed (SQLite, jobs tier), a
  `hitl.decision_requested` canonical event goes to `/v1/events`, and
  `resume()` later continues the exact same run — in this process or after
  a restart, since the checkpoint is the state.

The legacy `machine.Orchestrator` keeps serving `/api/agent/run` unchanged;
this graph is the additive `/v1/agent/runs` path behind `FITME_V1_AGENT=1`.
Tool execution itself still runs in the machine's subprocess stages, so the
control plane never holds GPU work on its own event loop.
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from fitme.agent.memory import EpisodicMemory
from fitme.contracts.events import CanonicalEvent, EventType
from fitme.contracts.tools import ToolRegistry, ToolResult, ToolSpec
from fitme.contracts.quality import build_quality, downshift_fix, suggest_profile
from fitme.contracts.governance import Policy, kill_switch_active
from fitme.contracts.bundle import build_bundle_manifest

CHECKPOINTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS orchestrator_checkpoints (
    run_id TEXT PRIMARY KEY, session_id TEXT, job_id TEXT, tool TEXT NOT NULL,
    status TEXT NOT NULL, node TEXT NOT NULL, state TEXT NOT NULL,
    created_at REAL NOT NULL, updated_at REAL NOT NULL);
"""


class RunStatus(str, Enum):
    RUNNING = "running"
    AWAITING_HITL = "awaiting_hitl"
    COMPLETED = "passed"
    ESCALATED = "escalated"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


@dataclass
class GraphRun:
    run_id: str
    tool_name: str
    session_id: str | None = None
    job_id: str | None = None
    status: RunStatus = RunStatus.RUNNING
    node: str = "planner"
    context: dict[str, Any] = field(default_factory=dict)
    attempts: int = 0
    repairs: int = 0
    memory_hints: list[int] = field(default_factory=list)   # episode ids consulted
    agent_id: str | None = None       # scoped identity (policy.agent_id(tool))
    bundle: dict[str, Any] | None = None  # system rollback bundle manifest
    attempt_records: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    result: dict[str, Any] | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)

    def transition(self, node: str, detail: str = "") -> None:
        self.node = node
        self.updated_at = time.time()
        self.history.append({"node": node, "at": round(self.updated_at, 3),
                             "detail": detail[:300]})

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id, "tool": self.tool_name,
            "session_id": self.session_id, "job_id": self.job_id,
            "status": self.status.value, "node": self.node,
            "attempts": self.attempts, "repairs": self.repairs,
            "agent_id": self.agent_id, "bundle": self.bundle,
            "memory_hints": list(self.memory_hints),
            "attempt_records": list(self.attempt_records),
            "result": self.result, "history": list(self.history),
            "created_at": self.created_at, "updated_at": self.updated_at,
        }

    def to_state(self) -> dict[str, Any]:
        data = self.to_dict()
        data["context"] = self.context
        return data

    @classmethod
    def from_state(cls, data: dict[str, Any]) -> "GraphRun":
        return cls(
            run_id=data["run_id"], tool_name=data["tool"],
            session_id=data.get("session_id"), job_id=data.get("job_id"),
            status=RunStatus(data["status"]), node=data.get("node", "planner"),
            context=dict(data.get("context") or {}),
            attempts=int(data.get("attempts") or 0),
            repairs=int(data.get("repairs") or 0),
            memory_hints=list(data.get("memory_hints") or []),
            agent_id=data.get("agent_id"), bundle=data.get("bundle"),
            attempt_records=list(data.get("attempt_records") or []),
            history=list(data.get("history") or []),
            result=data.get("result"),
            created_at=float(data.get("created_at") or time.time()),
            updated_at=float(data.get("updated_at") or time.time()))


class CheckpointStore:
    """GraphRun persistence on a caller-owned sqlite connection (jobs tier)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._lock = threading.Lock()
        with self._lock:
            self._conn.executescript(CHECKPOINTS_SCHEMA)
            self._conn.commit()

    @classmethod
    def from_path(cls, path: str | Any) -> "CheckpointStore":
        from pathlib import Path

        conn = sqlite3.connect(str(Path(path)), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return cls(conn)

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    def save(self, run: GraphRun) -> None:
        run.updated_at = time.time()
        state = json.dumps(run.to_state(), default=str)
        with self._lock:
            self._conn.execute(
                "INSERT OR REPLACE INTO orchestrator_checkpoints"
                " (run_id, session_id, job_id, tool, status, node, state,"
                "  created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run.run_id, run.session_id, run.job_id, run.tool_name,
                 run.status.value, run.node, state, run.created_at, run.updated_at))
            self._conn.commit()

    def load(self, run_id: str) -> GraphRun | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT state FROM orchestrator_checkpoints WHERE run_id = ?",
                (run_id,)).fetchone()
        if row is None:
            return None
        return GraphRun.from_state(json.loads(row["state"] if isinstance(row, sqlite3.Row) else row[0]))

    def list(self, *, status: str | None = None, limit: int = 50) -> list[GraphRun]:
        sql = "SELECT state FROM orchestrator_checkpoints"
        params: list[Any] = []
        if status:
            sql += " WHERE status = ?"; params.append(status)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(max(1, min(500, limit)))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        runs = []
        for row in rows:
            state = row["state"] if isinstance(row, sqlite3.Row) else row[0]
            runs.append(GraphRun.from_state(json.loads(state)))
        return runs


class GraphOrchestrator:
    """Planner -> ToolRouter -> Validator -> SelfRepair -> MemoryCommit."""

    def __init__(self, *, checkpoints: CheckpointStore, tools: ToolRegistry,
                 memory: EpisodicMemory | None = None, bus: Any = None,
                 max_repairs: int | None = None, lease: Any = None,
                 cancelled: Any = None, sink: Any = None,
                 outcome_validator: Any = None,
                 policy: Policy | None = None, audit: Any = None,
                 rag_stats: Any = None) -> None:
        self.checkpoints = checkpoints
        self.tools = tools
        self.memory = memory
        self.bus = bus
        self.policy = policy or Policy.from_env()
        self.audit = audit
        self.rag_stats = rag_stats
        self.max_repairs = (self.policy.max_repairs if max_repairs is None
                            else max(0, int(max_repairs)))
        self.lease = lease                    # slot gate: .hold(*slots) ctx manager
        self.cancelled = cancelled            # callable -> bool (user stop)
        self.sink = sink                      # machine-style event dicts (legacy parity)
        self.outcome_validator = outcome_validator  # (tool, attempt, report, verdict, ctx, t0) -> record|None

    # ---- event plumbing (observability only; never breaks a run)
    def _publish(self, type_: EventType, run: GraphRun, payload: dict[str, Any]) -> None:
        if self.bus is None:
            return
        try:
            self.bus.publish(CanonicalEvent.new(
                type_, "orchestrator", session_id=run.session_id,
                job_id=run.job_id, stage=run.tool_name,
                payload={"run_id": run.run_id, **payload}))
        except Exception:
            pass

    def _sink(self, spec: ToolSpec, status: str, detail: str) -> None:
        if self.sink is None:
            return
        try:
            self.sink({"stage": spec.name, "status": status, "detail": str(detail)[:300]})
        except Exception:
            pass  # observability plumbing must never break a run

    def _is_cancelled(self) -> bool:
        try:
            return bool(self.cancelled and self.cancelled())
        except Exception:
            return False

    def _audit(self, event: str, run: GraphRun, *, spec: ToolSpec | None = None,
               status: str = "", duration_ms: float | None = None,
               cost: dict[str, Any] | None = None, detail: str = "") -> None:
        """Governance audit sink: hash-chained, fail-open (never breaks a run)."""
        if self.audit is None:
            return
        try:
            self.audit.emit(
                event, run_id=run.run_id,
                agent_id=run.agent_id or self.policy.agent_id(run.tool_name),
                tool=(spec.name if spec else run.tool_name),
                owner=self.policy.owner, status=status,
                duration_ms=duration_ms, cost=cost, detail=detail)
        except Exception:
            pass

    def _finish_escalated(self, spec: ToolSpec, run: GraphRun, outcome: str,
                          faults: list[str], *, emit_event: str) -> GraphRun:
        """Fail-closed terminal stop (kill switch / policy budget): escalate
        with the exact failure vector instead of improvising around it."""
        run.status = RunStatus.ESCALATED
        run.result = {"outcome": outcome, "faults": list(faults),
                      "attempts": run.attempts, "repairs": run.repairs,
                      "error": outcome}
        run.transition("memory_commit", f"{outcome}; committing episode")
        self._commit_memory(run, spec, outcome="escalated", faults=list(faults))
        self._sink(spec, "ESCALATED", "; ".join(faults))
        self._audit(emit_event, run, spec=spec, status=outcome,
                    detail="; ".join(faults))
        self.checkpoints.save(run)
        self._publish(EventType.AGENT_RUN, run, {"transition": emit_event,
                                                 "faults": list(faults)})
        return run

    def cancel_run(self, run_id: str) -> GraphRun:
        """Business rollback for a not-yet-finished run: cancel + checkpoint.

        Completed runs are terminal facts — cancelling them is a no-op
        that returns the run unchanged (reverse the underlying job via
        the jobs API instead). Running-in-thread cancellation still flows
        through the job-cancel callback (`_is_cancelled`)."""
        run = self.checkpoints.load(run_id)
        if run is None:
            raise KeyError(f"unknown run {run_id!r}")
        if run.status in (RunStatus.RUNNING, RunStatus.AWAITING_HITL):
            return self._finish_cancelled(self.tools.get(run.tool_name), run)
        return run

    # ---- entry points
    def prepare(self, tool_name: str, context: dict[str, Any] | None = None, *,
                session_id: str | None = None, job_id: str | None = None,
                run_id: str | None = None, pre_approved: bool = False) -> GraphRun:
        """Create + plan + persist a run without executing it. The HTTP layer
        uses this so the run is GET-able the instant POST returns 202, then
        executes it via `execute()` on a worker thread."""
        spec = self.tools.get(tool_name)  # KeyError -> caller maps to 400/404
        run = GraphRun(run_id=run_id or uuid.uuid4().hex[:16], tool_name=spec.name,
                       session_id=session_id, job_id=job_id,
                       context=dict(context or {}),
                       agent_id=self.policy.agent_id(spec.name))
        try:
            _rag = self.rag_stats() if callable(self.rag_stats) else None
        except Exception:
            _rag = None
        try:
            from fitme.agent.llm_client import resolve_model

            _model = resolve_model()
        except Exception:
            _model = None
        run.bundle = build_bundle_manifest(specs=self.tools.specs(),
                                           policy=self.policy, rag_index=_rag,
                                           model=_model)
        run.transition("planner", f"planning {spec.name}")
        self._plan(run, spec)
        self._publish(EventType.AGENT_RUN, run,
                      {"transition": "started", "node": run.node})
        self._audit("run_prepared", run, spec=spec, status="prepared",
                    detail=f"bundle={(run.bundle or {}).get('bundle_hash', '')[:16]} "
                           f"mode={self.policy.mode}")
        if kill_switch_active():
            return self._finish_escalated(
                spec, run, "killed",
                ["kill switch active (FITME_AGENT_KILL)"], emit_event="kill_switch")
        denial = self.policy.denial(spec)
        if denial:
            return self._finish_escalated(
                spec, run, "policy_denied", [denial], emit_event="policy_denied")
        if spec.requires_approval and not pre_approved:
            run.status = RunStatus.AWAITING_HITL
            run.transition("hitl", f"{spec.name} requires human approval")
            self.checkpoints.save(run)
            self._publish(EventType.HITL_REQUESTED, run, {
                "tool": spec.name,
                "prompt": f"Approve running {spec.name} ({spec.cost_class} work)?",
                "context_keys": sorted(str(k) for k in run.context)[:20]})
            self._audit("hitl_requested", run, spec=spec, status="awaiting_hitl",
                        detail=f"{spec.name} requires human approval")
            return run
        self.checkpoints.save(run)
        return run

    def execute(self, run_id: str) -> GraphRun:
        """Execute a prepared (persisted, not awaiting) run to a terminal state."""
        run = self.checkpoints.load(run_id)
        if run is None:
            raise KeyError(f"unknown run {run_id!r}")
        if run.status is RunStatus.AWAITING_HITL:
            raise ValueError(f"run {run_id} is awaiting_hitl; resume() it first")
        if run.status is not RunStatus.RUNNING:
            return run  # terminal (killed / policy_denied / completed): never re-execute
        return self._execute(self.tools.get(run.tool_name), run)

    def start(self, tool_name: str, context: dict[str, Any] | None = None, **kwargs: Any) -> GraphRun:
        run = self.prepare(tool_name, context, **kwargs)
        if run.status is not RunStatus.RUNNING:
            return run  # awaiting HITL, or terminal via kill/readonly gate
        return self.execute(run.run_id)

    def resume(self, run_id: str, approved: bool, *, note: str = "") -> GraphRun:
        run = self.checkpoints.load(run_id)
        if run is None:
            raise KeyError(f"unknown run {run_id!r}")
        if run.status is not RunStatus.AWAITING_HITL:
            raise ValueError(f"run {run_id} is {run.status.value}, not awaiting_hitl")
        spec = self.tools.get(run.tool_name)
        self._publish(EventType.HITL_DECIDED, run,
                      {"approved": bool(approved), "note": note[:300]})
        self._audit("hitl_decided", run, spec=spec,
                    status="approved" if approved else "rejected",
                    detail=str(note)[:300])
        if not approved:
            run.status = RunStatus.REJECTED
            run.result = {"outcome": "rejected",
                          "faults": ["rejected by human reviewer"], "note": note[:300]}
            run.transition("memory_commit", "human rejected; committing episode")
            self._commit_memory(run, spec, outcome="rejected", faults=run.result["faults"])
            self.checkpoints.save(run)
            self._publish(EventType.AGENT_RUN, run, {"transition": "rejected"})
            return run
        run.status = RunStatus.RUNNING
        run.transition("tool_router", "human approved; resuming")
        self.checkpoints.save(run)
        return self._execute(spec, run)

    def get(self, run_id: str) -> GraphRun | None:
        return self.checkpoints.load(run_id)

    # ---- graph nodes
    def _plan(self, run: GraphRun, spec: ToolSpec) -> None:
        """Advisory memory read: record which past episodes informed this run.
        Hints are metadata only — never injected into the tool context."""
        if self.memory is None:
            return
        try:
            query = " ".join([run.tool_name,
                              str(run.context.get("garment_type") or ""),
                              str(run.context.get("block") or "")]).strip()
            episodes = self.memory.retrieve(
                query=query, garment_type=run.context.get("garment_type"),
                limit=5, validated_only=True)
            run.memory_hints = [int(e["id"]) for e in episodes if e.get("id") is not None]
        except Exception:
            run.memory_hints = []  # memory is advisory; a broken store must not block work

    def _finish_shadow(self, spec: ToolSpec, run: GraphRun) -> GraphRun:
        """Shadow mode (rollout stage 2): log the proposal, execute nothing.
        No memory writeback — there is no real outcome to learn from."""
        proposal = {"tool": spec.name, "access": getattr(spec, "access", "write"),
                    "cost_class": spec.cost_class,
                    "context_keys": sorted(str(k) for k in run.context)[:20]}
        run.attempt_records.append({
            "attempt": run.attempts + 1, "outcome": "shadow", "seconds": 0.0,
            "faults": [], "repair": {}, "proposed_repair": {},
            "edna_verdict": None, "held": False, "proposal": proposal,
            "quality": build_quality(
                spec.name, verdict={"passed": True}, outcome="shadow", faults=[],
                wall_s=0.0, retries=run.repairs, run_id=run.run_id,
                agent_id=run.agent_id,
                cost={"seconds": 0.0, "peak_vram_mb": None}).to_dict()})
        run.status = RunStatus.COMPLETED
        run.result = {"outcome": "shadow", "proposal": proposal,
                      "attempts": run.attempts, "repairs": run.repairs}
        run.transition("shadow_proposal",
                       "shadow mode: proposal logged, nothing executed")
        self._audit("shadow_proposal", run, spec=spec, status="shadow",
                    detail=json.dumps(proposal, default=str)[:300])
        self.checkpoints.save(run)
        self._publish(EventType.AGENT_RUN, run,
                      {"transition": "shadow_proposal", "proposal": proposal})
        return run

    def _finish_cancelled(self, spec: ToolSpec, run: GraphRun) -> GraphRun:
        run.status = RunStatus.CANCELLED
        run.result = {"outcome": "cancelled", "faults": [], "attempts": run.attempts,
                      "repairs": run.repairs}
        run.transition("memory_commit", "cancelled by user; committing episode")
        self._commit_memory(run, spec, outcome="cancelled", faults=[])
        self._sink(spec, "CANCELLED", "stopped on request")
        self._audit("run_cancelled", run, spec=spec, status="cancelled",
                    detail="stopped on request")
        self.checkpoints.save(run)
        self._publish(EventType.AGENT_RUN, run, {"transition": "cancelled"})
        return run

    def _execute_tool(self, spec: ToolSpec, run: GraphRun) -> ToolResult:
        """One attempt with legacy-parity plumbing: GPU slot lease, machine
        progress streaming (subprocess EVENT lines reach the sink), and a
        heartbeat so long stages still look alive. Plumbing failures degrade
        to a plain execute — they never change the tool outcome."""
        lease_cm = (self.lease.hold(*spec.slots)
                    if (self.lease is not None and spec.slots) else contextlib.nullcontext())
        with lease_cm as lease_entry:
            try:
                run.last_slot_entry = lease_entry  # quality contract reads peaks here
            except Exception:
                pass
            t0 = time.time()
            machine_mod = None
            jid = run.job_id
            try:
                from fitme.agent import machine as machine_mod

                def _emit_hook(detail, _spec=spec):
                    self._sink(_spec, "PROGRESS", str(detail)[:200])

                machine_mod._LOCAL.emit = _emit_hook
                if jid is not None:
                    with machine_mod._EMIT_LOCK:
                        machine_mod._EMIT[jid] = _emit_hook
                        machine_mod._LAST_NOTE.pop(jid, None)
            except Exception:
                machine_mod = None
            beat_stop = threading.Event()

            def _beat():
                while not beat_stop.wait(30):
                    self._sink(spec, "PROGRESS",
                               f"attempt {run.attempts} still working — "
                               f"{round(time.time() - t0)}s")

            threading.Thread(target=_beat, daemon=True).start()
            try:
                return self.tools.execute(spec, run.context)
            finally:
                beat_stop.set()
                if machine_mod is not None:
                    machine_mod._LOCAL.emit = None
                    if jid is not None:
                        with machine_mod._EMIT_LOCK:
                            machine_mod._EMIT.pop(jid, None)

    def _execute(self, spec: ToolSpec, run: GraphRun) -> GraphRun:
        from fitme.agent import stage_validation

        while True:
            if self._is_cancelled():
                return self._finish_cancelled(spec, run)
            if kill_switch_active():
                return self._finish_escalated(
                    spec, run, "killed",
                    ["kill switch active (FITME_AGENT_KILL)"], emit_event="kill_switch")
            if run.attempts >= self.policy.max_tool_calls:
                return self._finish_escalated(
                    spec, run, "budget_exceeded",
                    [f"policy budget exceeded: tool calls {run.attempts} >= "
                     f"{self.policy.max_tool_calls} (FITME_AGENT_MAX_TOOL_CALLS)"],
                    emit_event="budget_exceeded")
            if (self.policy.max_run_seconds
                    and (time.time() - run.created_at) > self.policy.max_run_seconds):
                return self._finish_escalated(
                    spec, run, "budget_exceeded",
                    [f"policy budget exceeded: wall clock > "
                     f"{self.policy.max_run_seconds}s (FITME_AGENT_MAX_RUN_SECONDS)"],
                    emit_event="budget_exceeded")
            if self.policy.shadow:
                return self._finish_shadow(spec, run)
            run.transition("tool_router", f"attempt {run.attempts + 1} via {spec.name}")
            run.attempts += 1
            self._sink(spec, "RUNNING", f"attempt {run.attempts}")
            t0 = time.time()
            result: ToolResult = self._execute_tool(spec, run)
            seconds = round(time.time() - t0, 1)
            # Enterprise outcome validation (parity with the legacy machine):
            # deterministic passes may be held by the Edna fashion gate; the
            # hook also writes the skipped-validation record on QC failure.
            record = None
            if self.outcome_validator is not None:
                try:
                    record = self.outcome_validator(
                        spec.name, run.attempts, result.output,
                        result.verdict, run.context, t0)
                except Exception:
                    record = None  # a broken validator never breaks the run
            held = bool(record is not None and result.passed
                        and stage_validation.blocks_pass(record))
            if held:
                faults = list(result.diagnostics)
                faults += [f for f in (result.output.get("faults") or [])
                           if f not in faults]
                faults += list(record.get("faults") or [])
                verdict = {**(result.verdict or {}), "passed": False, "repairable": False}
                result = ToolResult(ToolStatus.FAILED, output=result.output,
                                    diagnostics=faults, metrics=result.metrics,
                                    artifacts=result.artifacts, verdict=verdict)
                if spec.name == "video.bake":
                    result.output.setdefault("inputs", {})["edna_stage_blocked"] = True
            run.attempt_records.append({
                "attempt": run.attempts,
                "outcome": result.output.get("outcome"),
                "seconds": seconds,
                "faults": list(result.diagnostics),
                "repair": {},
                "proposed_repair": dict((result.verdict or {}).get("repair") or {}),
                "edna_verdict": (record or {}).get("verdict") if isinstance(record, dict) else None,
                "held": held,
            })
            _lease = getattr(run, "last_slot_entry", None) or {}
            _peak = _lease.get("vram_peak_mb") or (result.metrics or {}).get("vram_peak_mb")
            run.attempt_records[-1]["quality"] = build_quality(
                spec.name, verdict=result.verdict, outcome=result.output.get("outcome"),
                faults=list(result.diagnostics), peak_vram_mb=_peak, wall_s=seconds,
                retries=run.repairs, run_id=run.run_id,
                has_evidence=bool(result.artifacts or result.output),
                agent_id=run.agent_id or self.policy.agent_id(spec.name),
                cost={"seconds": seconds, "peak_vram_mb": _peak}).to_dict()
            run.transition("validator",
                           "passed" if result.passed else f"failed: {'; '.join(result.diagnostics)}")
            self._sink(spec, "RESULT",
                       f"attempt {run.attempts} {result.output.get('outcome', '?')} "
                       f"in {seconds}s — {'; '.join(result.diagnostics) or 'clean'}")
            self._publish(EventType.PIPELINE_ATTEMPT, run, {
                "attempt": run.attempts, "verdict": "pass" if result.passed else "fail",
                "outcome": result.status.value, "faults": result.diagnostics,
                "metrics": result.metrics,
                "edna_verdict": (record or {}).get("verdict") if isinstance(record, dict) else None})
            self._audit("tool_attempt", run, spec=spec, status=result.status.value,
                        duration_ms=seconds * 1000,
                        cost={"seconds": seconds, "peak_vram_mb": _peak},
                        detail=f"attempt {run.attempts}: "
                               f"{'; '.join(result.diagnostics)[:200]}")
            if self._is_cancelled():
                return self._finish_cancelled(spec, run)
            if result.passed:
                run.status = RunStatus.COMPLETED
                run.result = {"outcome": "passed", "report": result.output,
                              "attempts": run.attempts, "repairs": run.repairs}
                run.transition("memory_commit", "validation passed; committing episode")
                self._commit_memory(run, spec, outcome="passed", result=result)
                self._audit("run_completed", run, spec=spec, status="passed",
                            cost={"attempts": run.attempts, "repairs": run.repairs})
                self.checkpoints.save(run)
                self._publish(EventType.AGENT_RUN, run, {"transition": "completed"})
                return run
            can_repair = (spec.repair is not None and result.repairable
                          and run.repairs < self.max_repairs)
            if can_repair:
                verdict = result.verdict or {"repairable": True, "faults": result.diagnostics}
                try:
                    repaired = spec.repair(dict(run.context), dict(verdict))
                except Exception as e:  # a broken repair hook escalates, never crashes
                    result.diagnostics.append(f"repair failed: {type(e).__name__}: {e}")
                else:
                    if isinstance(repaired, dict):
                        _peak = (getattr(run, "last_slot_entry", None) or {}).get("vram_peak_mb")
                        if suggest_profile(_peak) == "preview":
                            repaired = downshift_fix(repaired, _peak)
                            run.attempt_records[-1]["profile_downshift"] = "preview (VRAM)"
                        run.context = repaired
                        run.repairs += 1
                        run.attempt_records[-1]["repair"] = dict(
                            (verdict or {}).get("repair") or {})
                        run.transition("self_repair",
                                       f"repair {run.repairs}/{self.max_repairs} applied")
                        self._sink(spec, "REPAIR", json.dumps(
                            (verdict or {}).get("repair") or {}, default=str)[:300])
                        self._publish(EventType.AGENT_RUN, run, {
                            "transition": "repair_applied", "repair": run.repairs,
                            "faults": result.diagnostics})
                        self.checkpoints.save(run)
                        continue
            run.status = RunStatus.ESCALATED
            run.result = {"outcome": "escalated", "faults": result.diagnostics,
                          "attempts": run.attempts, "repairs": run.repairs,
                          "error": result.status.value}
            run.transition("memory_commit", "repair budget exhausted; escalating")
            self._commit_memory(run, spec, outcome="escalated", result=result)
            self._audit("run_escalated", run, spec=spec, status="escalated",
                        detail="; ".join(result.diagnostics)[:300])
            self._sink(spec, "ESCALATED", "; ".join(result.diagnostics))
            self.checkpoints.save(run)
            self._publish(EventType.AGENT_RUN, run, {"transition": "escalated",
                                                     "faults": result.diagnostics})
            return run

    def run_chain(self, tool_names: list[str], context: dict[str, Any] | None = None, *,
                  session_id: str | None = None, job_id: str | None = None,
                  pre_approved: bool = True) -> list[GraphRun]:
        """Run tools sequentially, threading each output's `inputs` into the
        next context (legacy machine parity). Stops at the first non-passed
        run (including awaiting_hitl when not pre-approved)."""
        runs: list[GraphRun] = []
        ctx = dict(context or {})
        for name in tool_names:
            run = self.start(name, ctx, session_id=session_id, job_id=job_id,
                             pre_approved=pre_approved)
            runs.append(run)
            if run.status is not RunStatus.COMPLETED:
                break
            inputs = ((run.result or {}).get("report") or {}).get("inputs") or {}
            ctx = {**ctx, **{k: v for k, v in inputs.items() if v is not None}}
        try:  # unified trace mirror (best-effort; orchestration bookkeeping only)
            from fitme.contracts.trace import emit as _trace_emit
            outcomes = [str(getattr(r.status, "value", r.status)) for r in runs]
            _trace_emit("agent", "run_chain",
                        status="passed" if runs and all(
                            getattr(r.status, "value", r.status) == "completed" for r in runs)
                        else "failed",
                        job_id=job_id, run_id=session_id,
                        metrics={"tools": list(tool_names), "outcomes": outcomes,
                                 "stopped_at": len(runs) if runs and runs[-1].status is not RunStatus.COMPLETED else None})
        except Exception:
            pass
        return runs

    def _commit_memory(self, run: GraphRun, spec: ToolSpec, *, outcome: str,
                       result: ToolResult | None = None,
                       faults: list[str] | None = None) -> None:
        """MemoryCommit node: writeback on every terminal path (fail-open:
        memory trouble must never fail a completed/escalated run, but the
        episode absence is visible in history)."""
        if self.memory is None:
            return
        try:
            episode_id = self.memory.record(
                run_id=run.run_id, session_id=run.session_id, stage=spec.name,
                tool=spec.name, outcome=outcome,
                garment_type=run.context.get("garment_type"),
                body_key=str(run.context.get("avatar") or run.context.get("body") or "") or None,
                faults=faults if faults is not None else (result.diagnostics if result else []),
                metrics=result.metrics if result else {},
                validated=(outcome == "passed"),
                context={"attempts": run.attempts, "repairs": run.repairs,
                         "memory_hints": run.memory_hints})
        except Exception as e:
            run.transition("memory_commit", f"episode writeback failed: {type(e).__name__}")
            return
        self._publish(EventType.MEMORY_EPISODE, run,
                      {"episode_id": episode_id, "outcome": outcome, "tool": spec.name})
