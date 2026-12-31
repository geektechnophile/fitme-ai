"""Bounded, job-scoped support diagnostics; do not export arbitrary artifacts."""
from __future__ import annotations

import json
import platform
import re
from pathlib import Path

MAX_TAIL = 128 * 1024
SECRET_KEY = re.compile(r'(password|passwd|secret|token|authorization|cookie|api[_-]?key|private[_-]?key|measurements?|body_cm|email|phone)', re.I)
SECRET_TEXT = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/-]+|((?:password|passwd|secret|token|authorization|api[_-]?key)[\"']?\s*[:=]\s*[\"']?)[^\s,;\"'\]}]+")


def redact(value):
    if isinstance(value, dict):
        return {str(k): '[REDACTED]' if SECRET_KEY.search(str(k)) else redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return SECRET_TEXT.sub(lambda m: (m.group(1) or m.group(2) or '') + '[REDACTED]', value)
    return value


def tail(folder, name):
    try:
        base = Path(folder).resolve()
        path = (base / name).resolve()
        if base not in path.parents or not path.is_file():
            return {'available': False}
        size = path.stat().st_size
        with path.open('rb') as source:
            if size > MAX_TAIL:
                source.seek(-MAX_TAIL, 2)
            text = source.read(MAX_TAIL).decode('utf-8', errors='replace')
        # Parse whole JSON when possible to redact nested values; tail or JSONL is
        # handled line by line and text-redacted as a fallback.
        def clean(line):
            try:
                return json.dumps(redact(json.loads(line)), ensure_ascii=True)
            except (ValueError, TypeError, RecursionError):
                return redact(line)
        if size <= MAX_TAIL:
            try:
                return {'available': True, 'truncated': False, 'data': redact(json.loads(text))}
            except (ValueError, TypeError, RecursionError):
                pass
        return {'available': True, 'truncated': size > MAX_TAIL,
                'text': '\n'.join(clean(line) for line in text.splitlines())}
    except (OSError, ValueError):
        return {'available': False, 'error': 'Unable to read diagnostic file'}


def build_diagnostics(job, folder, events, pipeline=None):
    from .joblog import build_job_log
    from fitme.pipeline_docs.pipeline import build_pipeline
    log = build_job_log(job, folder, events)
    pipeline = pipeline if pipeline is not None else build_pipeline(job, folder, events)
    # Include every work-product slot, including dynamic API additions. Never copy
    # the form's entered body measurements, physical samples or review comments.
    stages = []
    for stage in pipeline['stages']:
        entry = {key: stage.get(key) for key in ('stage_number', 'name', 'status',
                 'activity_summary', 'input', 'intended_output', 'operations', 'warnings', 'metrics',
                 'edna_validation')}
        for audience in ('user', 'tailor'):
            entries = []
            for group in ('deliverables', 'options'):
                for item in stage.get(audience + '_' + group, []):
                    card = {key: item[key] for key in ('id', 'label', 'type', 'status', 'url',
                            'description', 'warning', 'warning_title', 'meta', 'upload_url', 'upload_note')
                            if key in item}
                    card['availability'] = 'available' if item.get('url') else 'not_available'
                    if not item.get('url'):
                        recorded = [str(error) for op in stage.get('operations', [])
                                    for error in (op.get('errors') or []) if error]
                        card['diagnostic'] = {
                            'level': 'warning', 'code': 'DELIVERABLE_UNAVAILABLE',
                            'detail': 'No file is recorded for this option. This does not by itself establish a failure or its cause.',
                            'stage_operation_errors': recorded,
                        }
                    entries.append(card)
            entry[audience + '_deliverables'] = entries
        for key in ('evidence_form', 'observation_forms'):
            value = stage.get(key)
            if isinstance(value, dict):
                entry[key] = {k: value.get(k) for k in ('slot', 'url', 'status')}
            elif isinstance(value, list):
                entry[key] = [{k: form.get(k) for k in ('slot', 'url', 'status')}
                              for form in value if isinstance(form, dict)]
        stages.append(entry)
    files = ('agent_log.json', 'pipeline_events.jsonl', 'check.json', 'telemetry.json',
             'fit_reconciliation_report.json', 'fit_plan/fit_plan.json', 'initial_placement.json',
             'walk_bake/check.json', 'walk_render/check.json', 'worker_diagnostics.log',
             'agent_diagnostics.log', 'fitting_diagnostics.log',
             'walk_bake/agent_diagnostics.log', 'walk_render/agent_diagnostics.log',
             'edna_validation_log.jsonl')
    report = {'schema_version': '1.0', 'job': {k: job.get(k) for k in
              ('job_id', 'template', 'status', 'exit_code', 'error', 'created_at', 'started_at', 'finished_at')},
              'runtime': {'python': platform.python_version(), 'platform': platform.platform()},
              'pipeline': {'overall_status': pipeline['overall_status'], 'active_stage': pipeline['active_stage'],
                           'stages': stages},
              'job_log': {k: log.get(k) for k in ('workflow', 'status', 'steps', 'errors', 'recommendations')},
              'events': (events or [])[-1000:], 'event_count': len(events or []), 'files': {name: tail(folder, name) for name in files},
              'limitations': ['Only recorded job-scoped backend logs and current-browser UI events are included.',
                              'Older jobs may not have captured subprocess output; each file tail is capped at 128 KiB and events at 1000.',
                              'Common sensitive keys are redacted; review before sharing.']}
    return redact(report)


def capture(folder, filename, stdout='', stderr=''):
    """Persist a bounded tail for future diagnostics without affecting job outcome."""
    if not folder:
        return
    try:
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        entry = {'stdout': redact(str(stdout)[-MAX_TAIL//2:]), 'stderr': redact(str(stderr)[-MAX_TAIL//2:])}
        path = folder / filename
        # A file of bounded size avoids accumulating unlimited process output.
        if path.exists() and path.stat().st_size > 512 * 1024:
            with path.open('rb') as stream:
                stream.seek(-MAX_TAIL, 2)
                retained = stream.read()
            with path.open('wb') as stream:
                stream.write(retained)
        with path.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(entry, ensure_ascii=True) + '\n')
    except (OSError, ValueError, TypeError):
        pass
