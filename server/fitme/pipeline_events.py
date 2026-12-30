"""Append-only observations of operations within a fitting job.

An operation is not a claim that the corresponding production stage is complete.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

# Only operations actually emitted by the fitting implementation are recognized.
OPERATIONS = {
    'procedural_pattern_build': ('pattern_drafting', 'Procedural pattern generation'),
    'procedural_pattern_preview': ('pattern_drafting', 'Procedural pattern visualization'),
    'garment_placement': ('arrangement', 'Garment placement'),
    'sewing_topology_check': ('sewing', 'Sewing topology inspection'),
    'fabric_assignment': ('fabric_physics', 'Fabric selection'),
    'garment_settle': ('simulation', 'Garment settling'),
    'fit_report': ('fit_inspection', 'Fit reconciliation report'),
    'fitted_glb': ('packaging', 'Fitted GLB export'),
    'fit_thumbnail': ('rendering', 'Fit thumbnail rendering'),
}


def record(path: str | Path | None, operation: str, status: str, detail: str = '') -> None:
    if not path or operation not in OPERATIONS or status not in ('running', 'done', 'failed'):
        return
    entry = {'operation': operation, 'status': status, 'detail': str(detail)[:300], 'at': time.time()}
    # Observability must never make a fitting job fail.
    try:
        with Path(path).open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(entry, ensure_ascii=True) + '\n')
    except OSError:
        pass


def read(path: str | Path) -> dict[str, dict]:
    """Last valid observation per operation; tolerate incomplete lines during a write."""
    latest = {}
    try:
        with Path(path).open(encoding='utf-8') as stream:
            for line in stream:
                if len(line) > 2048:
                    continue
                try:
                    event = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if not isinstance(event, dict):
                    continue
                operation, status = event.get('operation'), event.get('status')
                if not isinstance(operation, str) or operation not in OPERATIONS or status not in ('running', 'done', 'failed'):
                    continue
                latest[operation] = {'status': status, 'detail': str(event.get('detail') or '')[:300]}
    except (OSError, UnicodeError):
        pass
    return latest
