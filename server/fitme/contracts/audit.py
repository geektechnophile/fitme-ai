"""Tamper-evident agent audit log (Pillar 2, Gate 4).

Append-only JSONL where every entry carries `prev_hash` + `hash`
(SHA-256 over the previous hash and the canonical entry), forming a
hash chain: editing, deleting, or reordering any historical line
breaks `verify()`. Each entry records the governance quadruple —
`run_id`, `agent_id`, `tool`, `event` — plus `duration_ms`, `cost`,
`status`, the accountable owner, and a PII-redacted detail excerpt.

Append-only by construction (the class exposes no mutation API);
durability/retention is the filesystem's job. Disabled unless a path
is configured (`FITME_AUDIT_LOG` env or an explicit default from the
wiring), so light deployments pay nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from fitme.contracts.ingress import redact_pii

AUDIT_SCHEMA_VERSION = "1.0"
_GENESIS = "0" * 64


def _canonical(entry: dict[str, Any]) -> bytes:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return json.dumps(body, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str).encode()


class AuditLog:
    """Hash-chained append-only audit trail (one JSON object per line)."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._seq = 0
        self._prev = _GENESIS
        if self.path.is_file():
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines()
                entries = [json.loads(ln) for ln in lines if ln.strip()]
                if entries:
                    self._seq = len(entries)
                    self._prev = str(entries[-1].get("hash") or _GENESIS)
            except (OSError, ValueError):
                pass  # unreadable tail: chain continues from genesis; verify() reports it

    @classmethod
    def from_env(cls, default_path: str | Path | None = None) -> "AuditLog | None":
        raw = str(os.environ.get("FITME_AUDIT_LOG") or "").strip()
        path = raw or (str(default_path) if default_path else "")
        return cls(path) if path else None

    def emit(self, event: str, *, run_id: str | None = None,
             agent_id: str | None = None, tool: str | None = None,
             owner: str = "", status: str = "",
             duration_ms: float | int | None = None,
             cost: dict[str, Any] | None = None, detail: str = "") -> dict:
        with self._lock:
            entry: dict[str, Any] = {
                "schema_version": AUDIT_SCHEMA_VERSION,
                "seq": self._seq,
                "ts": round(time.time(), 3),
                "event": str(event),
                "run_id": run_id,
                "agent_id": agent_id,
                "tool": tool,
                "owner": owner or None,
                "status": str(status),
                "duration_ms": (round(float(duration_ms), 3)
                                if duration_ms is not None else None),
                "cost": cost or None,
                "detail": redact_pii(str(detail)[:300])[0],
                "prev_hash": self._prev,
            }
            entry["hash"] = hashlib.sha256(
                entry["prev_hash"].encode() + _canonical(entry)).hexdigest()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, sort_keys=True, ensure_ascii=False,
                                    default=str) + "\n")
            self._seq += 1
            self._prev = entry["hash"]
            return entry

    def entries(self, limit: int = 1000) -> list[dict]:
        if not self.path.is_file():
            return []
        out: list[dict] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
        return out[-max(1, int(limit)):]

    def verify(self) -> bool:
        """Recompute the whole chain; False if any link was tampered with."""
        prev = _GENESIS
        for entry in self.entries(limit=1_000_000):
            if entry.get("prev_hash") != prev:
                return False
            expect = hashlib.sha256(
                prev.encode() + _canonical(entry)).hexdigest()
            if entry.get("hash") != expect:
                return False
            prev = str(entry["hash"])
        return True
