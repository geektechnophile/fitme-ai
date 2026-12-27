"""Structured physical evidence records. No submitted value is an approval."""
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
import json
import os
import tempfile

from .pipeline_evidence import _read

FIELDS = {
    'physical-tests': {'shrinkage_length_pct': (-100, 100), 'shrinkage_width_pct': (-100, 100),
                       'pilling_grade': (1, 5), 'colorfastness_grade': (1, 5),
                       'seam_strength_newtons': (0, 100000), 'measured_gsm': (0, 10000)},
    'lab-dip': {'delta_e': (0, 200)},
}
TEXT_FIELDS = {'method', 'sample_id', 'lab', 'notes', 'pantone_reference', 'observer'}


def get_record(folder, slot):
    return _read(folder, 'evidence_record_' + slot + '.json')


def parse_record(slot, data):
    if slot not in FIELDS or not isinstance(data, dict):
        raise ValueError('Invalid evidence record')
    allowed = set(FIELDS[slot]) | TEXT_FIELDS
    if set(data) - allowed:
        raise ValueError('Unknown evidence fields')
    values = {}
    for key, (low, high) in FIELDS[slot].items():
        value = data.get(key)
        if value is None or value == '':
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or not low <= value <= high:
            raise ValueError(f'{key} must be a finite number between {low} and {high}')
        values[key] = value
    for key in TEXT_FIELDS:
        value = data.get(key)
        if value is None or value == '':
            continue
        if not isinstance(value, str) or len(value) > 2000:
            raise ValueError(f'{key} must be text of at most 2000 characters')
        values[key] = value.strip()
    if not values:
        raise ValueError('Provide at least one recorded field')
    return {'schema_version': '1.0', 'kind': slot, 'status': 'PENDING_VERIFICATION',
            'recorded_at': datetime.now(timezone.utc).isoformat(), 'data': values,
            'warning': 'User-entered and unverified; not a laboratory result or an approval.',
            'units': {'shrinkage_length_pct': '%', 'shrinkage_width_pct': '%',
                      'pilling_grade': 'grade', 'colorfastness_grade': 'grade',
                      'seam_strength_newtons': 'N', 'measured_gsm': 'g/m2', 'delta_e': 'delta E'}}


def save_record(folder, slot, record):
    # A complete record replaces its prior draft atomically; it cannot represent verification.
    folder = Path(folder).resolve()
    target = folder / ('evidence_record_' + slot + '.json')
    if target.is_symlink():
        raise ValueError('Invalid evidence destination')
    fd, temp = tempfile.mkstemp(prefix='.evidence-record-', dir=folder)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(record, out, indent=2, ensure_ascii=True, allow_nan=False)
            out.write('\n')
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
