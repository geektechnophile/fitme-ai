"""Unified end-to-end trace logging (`trace.jsonl`).

One append-only JSONL schema for every feature: HTTP gateway, workers,
Blender subprocesses, pattern drafting, VRAM leases, Edna RAG and the
agent orchestrator write correlated events that the UI's "Copy Logs"
button can merge with its client ring buffer.

Hard rules (mirroring pipeline_events): logging must NEVER crash or block
a caller — every emit is best-effort, failures only bump a dropped-line
counter. Secrets are redacted before anything touches disk (`?token=`,
Authorization headers, api keys, database URLs, passwords), reusing the
gateway's token scrubber.

Correlation: the HTTP handler echoes/generates `X-Request-ID` and sets it
as the trace id (see fitme.edna.log); job runs set job/run ids so a
request, its job.json, the worker subprocess and the SSE stream share
one trace. Per-job events land in `<job folder>/trace.jsonl` (hashed into
manifest.json by the existing manifest writer); every event also lands
in the global rotated `<data>/logs/system_trace.jsonl`.
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import os
import re
import threading
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR")
STATUSES = ("started", "passed", "failed", "fallback", "held",
            "awaiting_hitl", "skipped", "cancelled")
COMPONENTS = ("api", "ws", "sse", "graph", "legacy_machine", "worker",
              "blender", "video", "photo", "pattern", "edna_rag",
              "vram_broker", "queue", "avatar", "catalogue", "fit")

_MAX_FILE_BYTES = 5 * 1024 * 1024  # rotate the global summary past ~5 MB

_trace_id_var: ContextVar[str | None] = ContextVar("fitme_trace_id", default=None)
_job_id_var: ContextVar[str | None] = ContextVar("fitme_trace_job_id", default=None)
_run_id_var: ContextVar[str | None] = ContextVar("fitme_trace_run_id", default=None)
_folder_var: ContextVar[str | None] = ContextVar("fitme_trace_job_folder", default=None)

_lock = threading.Lock()
_seq = 0
_dropped = 0

_SECRET_PATTERNS = (
    re.compile(r"(Authorization\s*[:=]\s*(?:Bearer|Basic)\s+)[^\s'\"]+", re.IGNORECASE),
    re.compile(r"((?:api_key|apikey|password|passwd|secret|token)\s*[:=]\s*)[^\s'\"]+", re.IGNORECASE),
    re.compile(r"(postgres(?:ql)?://)[^/\s'\"]+", re.IGNORECASE),
    re.compile(r"((?:SUPABASE_DB_URL|DATABASE_URL)\s*=\s*)[^\s'\"]+"),
)


def _redact_text(text: str) -> str:
    try:
        from .events import redact_token_params
        text = redact_token_params(text)
    except Exception:  # contracts.events is pydantic-light; never fatal either way
        pass
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(r"\1REDACTED", text)
    return text


_SECRET_KEY_MARKERS = ("password", "passwd", "secret", "token", "api_key", "apikey",
                       "authorization", "credential")


def _redact(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "<truncated>"
    if isinstance(value, str):
        return _redact_text(value)[:2000]
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in list(value.items())[:40]:
            key = str(k)[:80]
            # A value stored under a secret-ish key ("password": "hunter2") is
            # redacted wholesale — key=value patterns never see it.
            if any(marker in key.lower() for marker in _SECRET_KEY_MARKERS) and isinstance(v, str):
                out[key] = "REDACTED"
            else:
                out[key] = _redact(v, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(v, depth + 1) for v in list(value)[:40]]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return _redact_text(str(value))[:2000]


def set_trace_context(trace_id: str | None = None, job_id: str | None = None,
                      run_id: str | None = None, job_folder: str | Path | None = None) -> None:
    if trace_id is not None:
        _trace_id_var.set(trace_id)
    if job_id is not None:
        _job_id_var.set(job_id)
    if run_id is not None:
        _run_id_var.set(run_id)
    if job_folder is not None:
        _folder_var.set(str(job_folder))


def current_trace_id() -> str | None:
    tid = _trace_id_var.get()
    if tid:
        return tid
    tid = os.environ.get("FITME_TRACE_ID")  # worker -> Blender subprocesses
    if tid:
        return tid
    try:  # the HTTP handler already maintains the request-id contextvar
        from fitme.edna.log import get_request_id
        return get_request_id()
    except Exception:
        return None


def dropped_lines() -> int:
    with _lock:
        return _dropped


def hash_value(value: Any) -> str | None:
    """`sha256:<hex>` of a canonical rendering, or None for None."""
    if value is None:
        return None
    try:
        blob = value if isinstance(value, (bytes, bytearray)) else json.dumps(
            value, sort_keys=True, ensure_ascii=True, default=str).encode("utf-8")
        return "sha256:" + hashlib.sha256(bytes(blob)).hexdigest()
    except Exception:
        return None


_global_override: Path | None = None


def set_global_trace_path(path: str | Path | None) -> None:
    """Point the global rotated summary at `<data root>/logs/system_trace.jsonl`
    (the server entrypoint does this from its --root argument)."""
    global _global_override
    _global_override = Path(path) if path else None


def _global_trace_path() -> Path | None:
    configured = os.environ.get("FITME_SYSTEM_TRACE")
    if configured:
        return Path(configured)
    root = os.environ.get("FITME_DATA_ROOT")
    if root:
        return Path(root) / "logs" / "system_trace.jsonl"
    return _global_override  # global summary only where a data root is configured


def _append(path: Path, line: str) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.name == "system_trace.jsonl" and path.is_file() \
                and path.stat().st_size > _MAX_FILE_BYTES:
            path.replace(path.with_suffix(".jsonl.1"))
        with path.open("a", encoding="utf-8") as stream:
            stream.write(line + "\n")
            stream.flush()
        return True
    except Exception:
        return False


def emit(component: str, operation: str, *, step: str = "", status: str = "passed",
         level: str = "INFO", mode: str | None = None, job_id: str | None = None,
         run_id: str | None = None, trace_id: str | None = None, duration_ms: float | None = None,
         metrics: dict | None = None, citations: list | None = None,
         errors: list | None = None, inputs: Any = None, outputs: Any = None,
         job_folder: str | Path | None = None) -> dict | None:
    """Append one trace event. Returns the record, or None when dropped.

    Never raises: observability must not break the operation it observes.
    """
    global _seq, _dropped
    try:
        with _lock:
            _seq += 1
            seq = _seq
        record = {
            "schema_version": SCHEMA_VERSION,
            "seq": seq,
            "ts": datetime.now(timezone.utc).isoformat(),
            "trace_id": trace_id or current_trace_id(),
            "job_id": job_id or _job_id_var.get(),
            "run_id": run_id or _run_id_var.get(),
            "level": level if level in LEVELS else "INFO",
            "component": component if component in COMPONENTS else "api",
            "operation": _redact_text(str(operation))[:200],
            "step": _redact_text(str(step))[:120],
            "status": status if status in STATUSES else "passed",
            "mode": mode,
            "inputs_hash": hash_value(_redact(inputs)) if inputs is not None else None,
            "outputs_hash": hash_value(_redact(outputs)) if outputs is not None else None,
            "duration_ms": round(float(duration_ms), 3) if duration_ms is not None else 0,
            "metrics": _redact(metrics or {}),
            "citations": _redact(citations or []),
            "errors": _redact(errors or []),
        }
        line = json.dumps(record, ensure_ascii=True, default=str)
        written = False
        folder = job_folder or _folder_var.get()
        if folder:
            written = _append(Path(folder) / "trace.jsonl", line) or written
        global_path = _global_trace_path()
        if global_path is not None:
            written = _append(global_path, line) or written
        if not written and (folder or global_path is not None):
            with _lock:
                _dropped += 1
        return record
    except Exception:
        with _lock:
            _dropped += 1
        return None


def trace_digest(folder: str | Path) -> dict | None:
    """Size + sha256 of a job folder's trace.jsonl (manifest bookkeeping)."""
    try:
        path = Path(folder) / "trace.jsonl"
        if not path.is_file():
            return None
        data = path.read_bytes()
        return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    except Exception:
        return None
