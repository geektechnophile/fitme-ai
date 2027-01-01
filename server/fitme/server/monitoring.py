"""Continuous agent monitoring (Pillar 4): aggregate the quality records
the pipeline already writes (`quality.jsonl` per job folder) into the
fleet-level signals operators watch: task accuracy proxy, refusal and
tool-failure rates, latency, cost per completed task, and drift.

Read-only and bounded: at most `limit_files` quality files under the
data root are read, oldest-to-newest by mtime so the drift delta is
meaningful. Aggregation itself is the pure `summarize_quality` in the
quality contract — this module only does file IO.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fitme.contracts.quality import summarize_quality


def read_quality_records(root: str | Path, limit_files: int = 200) -> list[dict[str, Any]]:
    """All quality records under `root/**/quality.jsonl` (mtime order)."""
    root = Path(root)
    if not root.is_dir():
        return []
    files = sorted(root.rglob("quality.jsonl"), key=lambda p: p.stat().st_mtime)
    if len(files) > limit_files:
        files = files[-limit_files:]
    records: list[dict[str, Any]] = []
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict):
                records.append(rec)
    return records


def agent_metrics(root: str | Path, limit_files: int = 200) -> dict[str, Any]:
    """The `/api/runtime` agent_metrics block (safe on an empty data root)."""
    records = read_quality_records(root, limit_files=limit_files)
    summary = summarize_quality(records)
    summary["source"] = "quality.jsonl under data root"
    return summary
