"""System rollback bundle (Pillar 3): one versioned manifest per run.

A run's behaviour is fully determined by the combination of: fitme
version, tool schemas (names/access/cost/approval/slots), governance
policy, model, and the RAG index state. `build_bundle_manifest`
hashes that combination (`bundle_hash`) and the graph records it on
every run, so a bad deploy is rolled back by restoring the previous
bundle's values together (model + policy env + corpus) — never by
flipping one knob and hoping the rest still matches.

`rag_index` is supplied by the caller (corpus stats: store, document
and chunk counts, corpus content hash) so this module stays pure.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Iterable

BUNDLE_SCHEMA_VERSION = "1.0"


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str).encode()


def tool_schema_hash(specs: Iterable[Any]) -> str:
    """SHA-256 over the canonical tool-schema list (order-stable)."""
    rows = []
    for spec in specs:
        rows.append({
            "name": spec.name,
            "access": getattr(spec, "access", "write"),
            "cost_class": getattr(spec, "cost_class", "gpu"),
            "requires_approval": bool(getattr(spec, "requires_approval", False)),
            "slots": list(getattr(spec, "slots", ()) or ()),
        })
    rows.sort(key=lambda r: r["name"])
    return hashlib.sha256(_canonical(rows)).hexdigest()


def build_bundle_manifest(*, specs: Iterable[Any] = (), policy: Any = None,
                          rag_index: dict[str, Any] | None = None,
                          model: str | None = None,
                          fitme_version: str | None = None) -> dict[str, Any]:
    """The versioned combination a run executed under (hash-addressed)."""
    if fitme_version is None:
        from fitme import __version__

        fitme_version = __version__
    manifest: dict[str, Any] = {
        "schema_version": BUNDLE_SCHEMA_VERSION,
        "fitme_version": fitme_version,
        "tool_schema_hash": tool_schema_hash(specs),
        "policy": policy.to_dict() if policy is not None and hasattr(policy, "to_dict") else policy,
        "rag_index": dict(rag_index or {}),
        "model": model,
        "created_at": round(time.time(), 3),
    }
    manifest["bundle_hash"] = hashlib.sha256(_canonical(manifest)).hexdigest()
    return manifest
