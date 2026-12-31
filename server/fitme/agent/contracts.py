"""Shared contracts for the unified backend (duplication-consolidation P1/P2).

One schema source for everything the LLM-side brains exchange with the
deterministic core:

- `AdvisorDecision` — the advisor slot's answer (`decide()` output shape).
  Passed to Ollama as structured-output `format=` where the caller talks
  to the model directly; Edna answers arrive as persona text and are
  validated into the same shape by `decide()`'s shared clamp layer.
- `StageVerdict` — the Edna stage validator's answer.
- `extract_json_obj` — the ONE lenient text->JSON-object extractor both
  parsers share (was: two divergent copies).
- `GateVerdict` — the single hold/reject vocabulary for the stage gate
  and the fashion publish gate (values are the persisted stage-gate
  strings, so existing logs/diagnostics keep working).
- `AttemptEvent` — the canonical per-attempt record fanned out to the
  structured log, the job events and `edna_validation_log.jsonl`.
"""

from __future__ import annotations

import json
import re
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class GateVerdict(str, Enum):
    """One human-review gate vocabulary (stage validation + fashion gate)."""

    VALIDATED = "validated"      # deterministic + Edna agree: accept/publish
    CONCERNS = "concerns"        # hold for human review (needs_review / 409-held)
    REJECTED = "rejected"        # hold for human review_editorial-hard
    UNAVAILABLE = "unavailable"  # no verdict obtained; never blocks by itself

    PASS = "validated"           # alias: fashion gate's "published"

    @property
    def blocks(self) -> bool:
        return self in (GateVerdict.CONCERNS, GateVerdict.REJECTED)

    @classmethod
    def blocks_verdict(cls, value: Any) -> bool:
        """True when a persisted verdict string/enum means 'hold for review'."""
        try:
            return cls(str(value)).blocks if not isinstance(value, cls) \
                else value.blocks
        except Exception:
            return False


class AdvisorDecision(BaseModel):
    """The bounded advisor answer. Fix values are clamped by `clamp_fix`
    after validation — the schema bounds the shape, the clamp bounds physics."""

    decision: Literal["pass", "retry", "repair", "escalate"]
    fix: dict[str, Any] | None = None


class StageVerdict(BaseModel):
    """The Edna fashion-designer validator's structured answer."""

    verdict: Literal["validated", "concerns", "rejected"]
    summary: str = ""


_JSON_OBJ_RE = re.compile(r"\{.*\}", re.S)


def extract_json_obj(value: Any) -> dict | None:
    """Lenient text/dict -> JSON object extraction (the one shared parser).

    Accepts an already-parsed dict, a clean JSON string, or text wrapping a
    JSON object; anything else returns None (callers fall back honestly).
    """
    if isinstance(value, dict):
        return value
    if isinstance(value, BaseModel):
        return value.model_dump()
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        data = json.loads(value)
        return data if isinstance(data, dict) else None
    except Exception:
        match = _JSON_OBJ_RE.search(value)
        if match:
            try:
                data = json.loads(match.group(0))
                return data if isinstance(data, dict) else None
            except Exception:
                return None
    return None


class AttemptEvent(BaseModel):
    """Canonical per-attempt record (P2): one schema, three sinks.

    Emitted once per stage attempt by the orchestrator and fanned out to
    the structured stderr log (always), the job's EDNA_VALIDATION events
    (via the validation record) and `edna_validation_log.jsonl` (embedded
    as `attempt_event` on the validation record)."""

    v: int = 1
    ts: str
    request_id: str | None = None
    job_id: str | None = None
    stage: str
    pipeline_stages: list[int] = Field(default_factory=list)
    attempt: int
    outcome: str | None = None
    qc_passed: bool = False
    verdict: Literal["pass", "fail", "held"]  # held = gate blocked a QC pass
    edna_verdict: str | None = None           # validated/concerns/rejected/unavailable/skipped
    latency_ms: int = 0
    faults: list[str] = Field(default_factory=list)
