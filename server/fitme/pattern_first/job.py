"""Serve a job's authored pattern only when its source and blueprint are valid."""
from __future__ import annotations
import json
import logging
from pathlib import Path


def load_blueprint(folder):
    source=Path(folder)/'pattern-first.json'
    try:
        if source.is_symlink() or not source.is_file() or source.stat().st_size > 2*1024*1024:
            return None
        doc=json.loads(source.read_text(encoding='utf-8'))
        if not isinstance(doc,dict) or not isinstance(doc.get('pieces'),list) or len(doc['pieces'])>40:
            return None
        if sum(len(p.get('seamline',[])) for p in doc['pieces'] if isinstance(p,dict))>200:
            return None
        from .export import svg
        return doc, svg(doc)
    except Exception as exc:
        logging.getLogger(__name__).warning('Pattern-first blueprint unavailable: %s', exc)
        return None


def load_job_blueprint(row, avatar_folder=None):
    """Prefer an explicitly authored source; otherwise draft only identified formal shirts."""
    folder = Path(row['folder'])
    existing = load_blueprint(folder)
    if existing:
        return existing
    # Never silently replace an invalid authored source or extrapolate to other garments.
    if (folder / 'pattern-first.json').exists():
        return None
    try:
        payload = row.get('payload') or {}
        if isinstance(payload, str):
            payload = json.loads(payload)
        if not isinstance(payload, dict):
            return None
        name = str(payload.get('name') or '')
        import re
        if not re.fullmatch(r'(?:formal\s*(?:/\s*linen\s*)?|dress\s+)shirt', name.strip(), re.I):
            return None
        report = {}
        for location in (folder, Path(avatar_folder) if avatar_folder else None):
            if location is None:
                continue
            try:
                candidate = json.loads((location / 'measurements.json').read_text(encoding='utf-8'))
                if isinstance(candidate, dict) and isinstance(candidate.get('measurements'), dict):
                    report = candidate
                    break
            except (OSError, ValueError, UnicodeError):
                pass
        observed = {}
        unit = (report.get('units') or {}).get('length') if isinstance(report.get('units'), dict) else None
        factor = {'mm': 1, 'cm': 10, 'm': 1000}.get(unit)
        if factor:
            from .shirt import DEFAULTS
            estimates = report.get('estimated') or []
            for key in DEFAULTS:
                source_key = {'sleeve_length': 'sleeve', 'bicep': 'upper_arm'}.get(key, key)
                value = report.get('measurements', {}).get(source_key)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    observed[key] = {'value_mm': value * factor,
                                     'source': 'avatar_estimate' if source_key in estimates else 'avatar_measurement_unverified'}
        from .shirt import draft
        from .export import svg
        doc = draft(observed, name)
        return doc, svg(doc)
    except Exception as exc:
        logging.getLogger(__name__).warning('Measurement-driven shirt blueprint unavailable: %s', exc)
        return None
