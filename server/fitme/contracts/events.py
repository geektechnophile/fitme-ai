"""Canonical /v1 event envelope: the single stream contract (unified gateway).

Both gateways — Edna's avatar WebSocket (`fitme.edna.avatar_server`) and the
FitMe pipeline (`fitme.agent.machine` job events, `AttemptEvent` records) —
adapter-map their native records into this one versioned envelope, which the
in-process event bus (`fitme.server.eventbus`) fans out to `/v1/events` (SSE)
and to the unified UI stream. Frontend code (avatar-ui `unifiedStream.ts`)
speaks only this shape.

The envelope is intentionally small and stable: `schema_version` gates
breaking changes; `type` is a namespaced string (`conversation.*`,
`pipeline.*`, `render.ready`, `hitl.*`, `agent.*`, `memory.*`); `source`
names the emitting component; `session_id`/`job_id`/`stage` correlate.
Payloads are clipped copies — the bus is observability, never a data path
back into a run (publishing must never break the publisher).
"""

from __future__ import annotations

import re
import time
import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"

_MAX_STR = 500
_MAX_PAYLOAD_KEYS = 40


class EventType(str, Enum):
    CONVERSATION_MESSAGE = "conversation.message"    # transcript / user text
    CONVERSATION_SPEECH = "conversation.speech"      # one TTS segment + timings
    CONVERSATION_STATE = "conversation.state"        # thinking/idle/replyEnd, session
    CONVERSATION_ERROR = "conversation.error"
    PIPELINE_JOB = "pipeline.job"                    # job status transition
    PIPELINE_STAGE = "pipeline.stage"                # stage progress line
    PIPELINE_ATTEMPT = "pipeline.attempt"            # AttemptEvent adapter
    RENDER_READY = "render.ready"                    # a render artifact landed
    HITL_REQUESTED = "hitl.decision_requested"       # graph paused for a human
    HITL_DECIDED = "hitl.decided"                    # human answered the card
    AGENT_RUN = "agent.run"                          # graph lifecycle transition
    MEMORY_EPISODE = "memory.episode"                # writeback committed


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _clip_value(value: Any) -> Any:
    if isinstance(value, str):
        return value[:_MAX_STR]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    if isinstance(value, list):
        return [_clip_value(v) for v in value[:20]]
    if isinstance(value, dict):
        return _clip(value)
    return str(value)[:_MAX_STR]


def _clip(payload: dict[str, Any] | None) -> dict[str, Any]:
    """Bounded shallow copy: capped keys/strings so a verbose producer can
    never turn the shared stream into a firehose or a leak of huge blobs."""
    if not payload:
        return {}
    return {str(k): _clip_value(v) for k, v in list(payload.items())[:_MAX_PAYLOAD_KEYS]}


class CanonicalEvent(Strict):
    schema_version: str = SCHEMA_VERSION
    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = Field(default_factory=time.time)
    type: EventType
    source: str  # edna-avatar | fitme-agent | fitme-server | orchestrator
    session_id: str | None = None
    job_id: str | None = None
    stage: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def new(cls, type_: EventType, source: str, *, session_id: str | None = None,
            job_id: str | None = None, stage: str | None = None,
            payload: dict[str, Any] | None = None) -> "CanonicalEvent":
        return cls(type=type_, source=source, session_id=session_id, job_id=job_id,
                   stage=stage, payload=_clip(payload))

    def to_sse(self) -> bytes:
        return f"data: {self.model_dump_json()}\n\n".encode("utf-8")

    def matches(self, *, types: set[str] | None = None, session_id: str | None = None,
                job_id: str | None = None) -> bool:
        """Filter predicate for bus subscriptions. `types` entries are exact
        type names or `prefix.*` wildcards (e.g. `pipeline.*`)."""
        if types:
            t = self.type.value
            if not any(p.endswith(".*") and t.startswith(p[:-1]) or p == t for p in types):
                return False
        if session_id is not None and self.session_id != session_id:
            return False
        if job_id is not None and self.job_id != job_id:
            return False
        return True


_AVATAR_TYPES = {
    "speech": EventType.CONVERSATION_SPEECH,
    "transcript": EventType.CONVERSATION_MESSAGE,
    "userText": EventType.CONVERSATION_MESSAGE,
    "conversation": EventType.CONVERSATION_STATE,
    "replyEnd": EventType.CONVERSATION_STATE,
    "session": EventType.CONVERSATION_STATE,
    "error": EventType.CONVERSATION_ERROR,
}


def conversation_event(avatar_type: str, payload: dict[str, Any] | None,
                       session_id: str | None) -> CanonicalEvent:
    """Adapter: one outbound avatar-WS message -> canonical conversation event."""
    return CanonicalEvent.new(
        _AVATAR_TYPES.get(avatar_type, EventType.CONVERSATION_STATE),
        "edna-avatar", session_id=session_id,
        payload={"avatar_type": avatar_type, **(payload or {})})


def pipeline_job_event(job_id: str, status: str, detail: str = "",
                       stage: str | None = None) -> CanonicalEvent:
    """Adapter: one job_events row (status transition / progress line)."""
    return CanonicalEvent.new(
        EventType.PIPELINE_STAGE if stage else EventType.PIPELINE_JOB,
        "fitme-agent", job_id=job_id, stage=stage,
        payload={"status": status, "detail": detail})


def pipeline_attempt_event(attempt: dict[str, Any]) -> CanonicalEvent:
    """Adapter: one canonical AttemptEvent record (fitme.agent.contracts)."""
    return CanonicalEvent.new(
        EventType.PIPELINE_ATTEMPT, "fitme-agent",
        job_id=attempt.get("job_id"), stage=attempt.get("stage"),
        payload={
            "attempt": attempt.get("attempt"),
            "verdict": attempt.get("verdict"),
            "qc_passed": attempt.get("qc_passed"),
            "outcome": attempt.get("outcome"),
            "edna_verdict": attempt.get("edna_verdict"),
            "faults": attempt.get("faults") or [],
            "latency_ms": attempt.get("latency_ms"),
        })


_TOKEN_PARAM_RE = re.compile(r"([?&](?:token|access_token|api_key)=)[^&\s'\"]+", re.IGNORECASE)


def redact_token_params(text: str) -> str:
    """Scrub credential query params (`?token=…`) from a log line.

    The gateway accepts `?token=` for SSE (EventSource cannot send headers),
    so raw request paths must never reach access logs unredacted.
    """
    return _TOKEN_PARAM_RE.sub(r"\1REDACTED", str(text))
