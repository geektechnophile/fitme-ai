"""Structured one-line logs for the unified backend (component-tagged).

Every line is a single JSON object on stderr:

    {"component": "edna", "event": "tool.call", "tool": "ask_edna",
     "ms": 12, "ok": true, "request_id": "ab12cd34ef56", "ts": "...Z"}

`component` is `edna` or `fitme-ai`. `request_id` comes from a contextvar
the HTTP handler sets per request (and echoes as X-Request-ID), so an
HTTP-triggered Edna call and its HTTP response share one id. Agent-thread
work happens off-request (job ids already live in the job events), so its
lines carry a null request_id until a run sets one explicitly.

Deliberately tiny and stdlib-only: the codebase's human-facing prints
(startup banners, job events) stay as they are — this stream is the
machine-correlation channel for the unified backend.
"""

from __future__ import annotations

import contextvars
import json
import sys
from datetime import datetime, timezone

_request_id: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "fitme_request_id", default=None)


def set_request_id(value: str | None) -> None:
    _request_id.set(value)


def get_request_id() -> str | None:
    return _request_id.get()


def log_event(component: str, event: str, **fields) -> None:
    """Emit one JSON log line: component + event + ts + request_id + fields."""
    record = {
        "component": component,
        "event": event,
        "ts": datetime.now(timezone.utc).isoformat(),
        "request_id": _request_id.get(),
    }
    record.update(fields)
    print(json.dumps(record, default=str), file=sys.stderr, flush=True)
