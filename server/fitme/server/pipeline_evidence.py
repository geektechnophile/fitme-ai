"""Generate read-only, source-backed summaries; never infer production approval."""
from pathlib import Path
import json

MAX_SOURCE_BYTES = 2 * 1024 * 1024


def _read(folder, name):
    try:
        base = Path(folder).resolve()
        path = (base / name).resolve()
        if base not in path.parents or not path.is_file() or path.stat().st_size > MAX_SOURCE_BYTES:
            return None
        obj = json.loads(path.read_text(encoding='utf-8'))
        return obj if isinstance(obj, dict) and obj else None
    except (OSError, ValueError, UnicodeError, RecursionError):
        return None


def evidence(kind, folder, avatar_folder=None):
    """Return a generated document only when its underlying records exist and parse."""
    if kind == 'body-measurements':
        report = _read(folder, 'measurements.json')
        source = 'job/measurements.json'
        if not report and avatar_folder:
            report = _read(avatar_folder, 'measurements.json')
            source = 'cached avatar/measurements.json'
        if not report or not isinstance(report.get('measurements'), dict) or not report['measurements']:
            return None
        fields = ('avatar_id', 'created_at', 'source', 'units', 'measurements', 'typed', 'estimated', 'match', 'notes')
        return {'title': 'Body measurement summary', 'source': source,
                'limitations': ['Measurements include model estimates where indicated. No size recommendation or consent record is inferred.'],
                'record': {k: report[k] for k in fields if k in report}}
    if kind == 'placement-observations':
        from fitme.pipeline_events import read
        operations = read(Path(folder) / 'pipeline_events.jsonl')
        placement = operations.get('garment_placement')
        if not placement:
            return None
        record = _read(folder, 'initial_placement.json')
        return {'title': 'Recorded procedural garment placement',
                'sources': ['job/pipeline_events.jsonl'] + (['job/initial_placement.json'] if record else []),
                'operation': placement, 'initial_mesh_placement': record,
                'limitations': ['Recorded activity is not a cutting marker, unsewn placement map, seam plan or approval.',
                                'For older jobs mesh positions were not recorded and cannot be reconstructed from the event.']}
    if kind == 'simulation-diagnostics':
        # check.json is a generic worker filename: require a genuine fit report
        # and a fit-specific attempts record before interpreting it as such.
        fit = _read(folder, 'fit_reconciliation_report.json')
        check = _read(folder, 'check.json')
        if not fit or not check or not isinstance(check.get('attempts'), list):
            return None
        return {'title': 'Recorded fit simulation diagnostics',
                'sources': ['job/check.json', 'job/fit_reconciliation_report.json'],
                'limitations': ['Recorded simulation only; not physical testing or production approval.'],
                'fit_check': check, 'fit_report': fit}
    if kind == 'runway-diagnostics':
        records = {}
        for name in ('walk_bake/check.json', 'walk_render/check.json'):
            value = _read(folder, name)
            if value is not None:
                records[name] = value
        if not records:
            return None
        return {'title': 'Recorded runway diagnostics', 'sources': list(records),
                'limitations': ['These are recorded checks only, not proof of no clipping, physical testing or approval.'],
                'checks': records}
    return None
