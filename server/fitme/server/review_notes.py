"""User-submitted fit and runway observations, never approvals."""
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
import json
import os
import tempfile
from .pipeline_evidence import _read

SLOTS = ('fit-pom', 'fit-feedback', 'runway-feedback')


def load(folder, slot):
    if slot not in SLOTS:
        return None
    return _read(folder, 'observation_' + slot + '.json')


def _text(value, limit=2000):
    if value is None:
        return ''
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError('Invalid text field')
    return value.strip()


def parse(slot, data):
    if slot not in SLOTS or not isinstance(data, dict):
        raise ValueError('Invalid observation')
    result = {'schema_version': '1.0', 'kind': slot, 'status': 'PENDING_VERIFICATION',
              'recorded_at': datetime.now(timezone.utc).isoformat(),
              'warning': 'User-entered observations, not verified or approved.'}
    if slot == 'fit-pom':
        if set(data) - {'sample_id', 'observer', 'notes', 'measurements'}:
            raise ValueError('Unknown fit sample field')
        measurements = data.get('measurements')
        if not isinstance(measurements, list) or not 1 <= len(measurements) <= 50:
            raise ValueError('Provide between 1 and 50 POM measurements')
        rows = []
        for item in measurements:
            if not isinstance(item, dict) or set(item) - {'point', 'method', 'target_cm', 'actual_cm', 'tolerance_cm'}:
                raise ValueError('Invalid POM row')
            point, method = _text(item.get('point'), 120), _text(item.get('method'), 500)
            if not point:
                raise ValueError('Each POM needs a name')
            row = {'point': point, 'method': method}
            for key in ('target_cm', 'actual_cm', 'tolerance_cm'):
                x = item.get(key)
                if x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x) or not 0 <= x <= 1000):
                    raise ValueError(f'{key} must be a number from 0 to 1000 cm')
                row[key] = x
            if row['actual_cm'] is None:
                raise ValueError('Each POM needs an actual physical measurement')
            rows.append(row)
        result.update(sample_id=_text(data.get('sample_id'), 120), observer=_text(data.get('observer'), 120),
                      notes=_text(data.get('notes')), units='cm', measurements=rows)
    else:
        if set(data) - {'observer', 'notes'}:
            raise ValueError('Unknown feedback field')
        notes = _text(data.get('notes'))
        if not notes:
            raise ValueError('Enter feedback before saving')
        result.update(observer=_text(data.get('observer'), 120), notes=notes)
    return result


def save(folder, slot, record):
    folder = Path(folder).resolve()
    target = folder / ('observation_' + slot + '.json')
    if target.is_symlink():
        raise ValueError('Invalid observation destination')
    fd, temp = tempfile.mkstemp(prefix='.observation-', dir=folder)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as file:
            json.dump(record, file, indent=2, ensure_ascii=True, allow_nan=False)
            file.write('\n')
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
