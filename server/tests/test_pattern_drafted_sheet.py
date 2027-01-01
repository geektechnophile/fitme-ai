"""Drafted 2D pattern sheets: pattern-first blocks (shirt + jacket) generated
from the outfit spec and body measurements replace Blender-flattened panels
piece by piece; layers without a block stay flattened and are tagged."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.pattern_first.job import draft_layers, job_draft, merge_docs  # noqa: E402
from fitme.pattern_first.outerwear import draft as jacket_draft  # noqa: E402
from fitme.pattern_first.shirt import draft as shirt_draft  # noqa: E402
from fitme.pattern_first.validate import validate  # noqa: E402
from fitme.pipeline_docs import dimensioned_pattern as dp  # noqa: E402
from fitme.server.api import App  # noqa: E402
from fitme.server.db import Database  # noqa: E402
from fitme.server.storage import DataRoot  # noqa: E402

SHIRT = {'kind': 'top', 'name': 'Shirt', 'fabric': 'cotton', 'sleeve': 'long'}
JACKET = {'kind': 'top', 'name': 'Jacket', 'fabric': 'wool', 'sleeve': 'long'}
TROUSERS = {'kind': 'trousers', 'name': 'Trousers', 'fabric': 'wool'}
MEASUREMENTS = {'chest': 960, 'waist': 840, 'hip': 980, 'shoulder_width': 440,
                'back_length': 440, 'armhole_depth': 235, 'sleeve': 610,
                'upper_arm': 320, 'wrist': 180, 'neck': 390}


def _pattern_svg(folder, layers):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg">']
    for comp, panels in layers:
        for pn in panels:
            parts.append(f'<text font-weight="bold">{comp}</text>')
            parts.append(f'<path d="M0 0 L200 3 L203 400 L2 397 Z"/><text>{pn}</text>')
    parts.append('</svg>')
    (folder / 'pattern.svg').write_text(''.join(parts))


def test_outerwear_block_validates():
    doc = jacket_draft({}, 'Jacket')
    assert validate(doc)['status'] == 'PASS'
    assert [p['name'] for p in doc['pieces']] == ['Front', 'Back', 'Sleeve', 'Collar band']
    vest = jacket_draft({}, 'Nehru jacket', sleeve='none')
    assert validate(vest)['status'] == 'PASS'
    assert [p['name'] for p in vest['pieces']] == ['Front', 'Back', 'Collar band']


def test_draft_layers_and_merge():
    layers, undrafted = draft_layers([SHIRT, JACKET, TROUSERS], {})
    assert [label for label, _ in layers] == ['Shirt (cotton)', 'Jacket (wool)']
    assert undrafted == ['Trousers (wool)']
    assert validate(shirt_draft({}, 'Shirt'))['status'] == 'PASS'
    merged = merge_docs(layers, 'Suit')
    assert validate(merged)['status'] == 'PASS'
    assert merged['pieces'][0]['name'] == 'Shirt (cotton) / Front'
    assert merged['provenance']['layers'][1]['fabric'] == 'wool'


def test_dimensioned_mixed_sources(tmp_path):
    layers, _undrafted = draft_layers([SHIRT, JACKET, TROUSERS], {})
    _pattern_svg(tmp_path, [('SHIRT (COTTON)', ['FRONT', 'BACK']),
                            ('JACKET (WOOL)', ['FRONT', 'BACK']),
                            ('TROUSERS (WOOL)', ['FRONT', 'BACK'])])
    doc = dp.measurements(tmp_path, generated=layers)
    assert doc['mixed_sources'] is True
    assert doc['drafted_pieces'] == 13
    assert doc['flattened_pieces'] == 2
    by_component = {}
    for row in doc['panels']:
        by_component.setdefault(row['component'], set()).add(row['source'])
    assert by_component['Shirt (cotton)'] == {'drafted'}
    assert by_component['Jacket (wool)'] == {'drafted'}
    assert by_component['TROUSERS (WOOL)'] == {'flattened'}
    svg = dp.svg(tmp_path, generated=layers)
    assert 'SHIRT (COTTON)' in svg and 'JACKET (WOOL)' in svg and 'TROUSERS (WOOL)' in svg
    assert '· drafted' in svg and '· flattened' in svg
    assert 'pattern-first-generated' in svg


def test_dimensioned_all_drafted_generated(tmp_path):
    layers, undrafted = draft_layers([SHIRT, JACKET], {})
    assert not undrafted
    _pattern_svg(tmp_path, [('SHIRT (COTTON)', ['FRONT']), ('JACKET (WOOL)', ['FRONT'])])
    doc = dp.measurements(tmp_path, generated=layers)
    assert doc['mixed_sources'] is False
    assert doc['flattened_pieces'] == 0
    assert doc['source_file'] == 'pattern-first-generated'


@pytest.fixture()
def root(tmp_path):
    return DataRoot(tmp_path / "data")


@pytest.fixture()
def db(root):
    d = Database(root.root / "app.db")
    yield d
    d.close()


def _draft_job(root, db, pieces, job_id='draftjob1'):
    folder = root.job(job_id)
    folder.mkdir(parents=True, exist_ok=True)
    _pattern_svg(folder, [('SHIRT (COTTON)', ['FRONT', 'BACK', 'SLEEVE.L', 'SLEEVE.R']),
                          ('JACKET (WOOL)', ['FRONT', 'BACK', 'SLEEVE.L', 'SLEEVE.R']),
                          ('TROUSERS (WOOL)', ['FRONT', 'BACK'])])
    (folder / 'measurements.json').write_text(json.dumps(
        {'measurements': MEASUREMENTS, 'units': {'length': 'mm'}, 'estimated': []}))
    payload = {'workflow': 'C', 'avatar': str(root.root / 'avatars' / 'ada-25'),
               'spec': {'name': 'Suit', 'pieces': pieces}, 'name': 'Suit'}
    db.submit_job(job_id, 'agent_workflow', payload, str(folder))
    db.mark_done(job_id, 0, "")
    return folder


def _body(app, job_id, name):
    r = app.dispatch("GET", f"/api/jobs/{job_id}/pipeline/stage2/{name}", {}, b"")
    return r.status, (r.body.decode() if isinstance(r.body, (bytes, bytearray)) else str(r.body))


def test_api_sheet_drafts_shirt_and_jacket_keeps_trousers_flat(root, db):
    folder = _draft_job(root, db, [SHIRT, JACKET, TROUSERS])
    app = App(db, root, preview_builder=lambda _i: None)
    status, body = _body(app, 'draftjob1', 'dimensioned.svg')
    assert status == 200
    assert '· drafted' in body and '· flattened' in body
    assert 'SHIRT (COTTON)' in body and 'TROUSERS (WOOL)' in body
    status, raw = _body(app, 'draftjob1', 'measurements.json')
    assert status == 200
    doc = json.loads(raw)
    assert doc['mixed_sources'] is True and doc['flattened_pieces'] == 2
    pipe = json.loads(app.dispatch("GET", "/api/jobs/draftjob1/pipeline", {}, b"").body)
    cards = {c['id']: c for c in pipe['stages'][1]['user_deliverables'] if 'id' in c}
    assert cards['pattern-2d.svg']['label'] == '2D pattern — drafted + flattened pieces'
    # partial draft: nothing silently backfilled over the flattened trousers
    assert not (folder / 'pattern-first.json').exists()


def test_api_complete_outfit_backfills_pattern_first(root, db):
    folder = _draft_job(root, db, [SHIRT, JACKET], job_id='draftjob2')
    app = App(db, root, preview_builder=lambda _i: None)
    status, body = _body(app, 'draftjob2', 'dimensioned.svg')
    assert status == 200 and '· drafted' in body and '· flattened' not in body
    # the complete merged draft is persisted for folder-based consumers
    written = json.loads((folder / 'pattern-first.json').read_text())
    assert validate(written)['status'] == 'PASS'
    # and the sheet stays drafted (with layer labels) from the file alone
    status, body = _body(app, 'draftjob2', 'dimensioned.svg')
    assert status == 200 and 'SHIRT (COTTON)' in body and 'pattern-first.json' in body
