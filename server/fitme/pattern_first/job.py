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
