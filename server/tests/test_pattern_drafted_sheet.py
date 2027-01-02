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
    # numbered engine: 6 pieces per drafted layer (front/back/sleeve/collar/
    # collar stand/cuff); yoke/placket/pocket are not drafted by it
    assert doc['drafted_pieces'] == 12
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


@pytest.fixture(autouse=True)
def _rag_off_by_default(monkeypatch):
    """Existing drafting tests stay hermetic/deterministic; RAG tests below
    opt in explicitly with injected retrieval + connector."""
    monkeypatch.setenv('FITME_PATTERN_RAG', '0')


class _FakeConnector:
    def __init__(self, reply=None, error=None):
        self.reply, self.error = reply, error

    def chat_sync(self, prompt, history=None, timeout=None):
        if self.error:
            raise self.error
        return self.reply


def _fake_retrieve(query):
    return [{'slug': 'pattern/fabric-allowances', 'heading': 'Seam allowances',
             'content': 'Cotton seam allowance 10 mm, acceptable 8-12 mm. '
                        'Sleeve cap ease ratio 1.00-1.10. Grainline vertical warp.',
             'similarity': 0.9}]


def test_rag_agent_edna_choice_recorded_and_validated():
    from fitme.pattern_first.job import draft_layers as _dl
    edna = _FakeConnector('{"chest_ease_mm": 20, "seam_allowance_mm": 12, '
                          '"summary": "relaxed cotton shirt (doc pattern/fabric-allowances)"}')
    layers, undrafted = _dl([SHIRT], {}, rag={'retrieve': _fake_retrieve, 'connector': edna, 'enabled': True})
    assert not undrafted
    doc = layers[0][1]
    assert validate(doc)['status'] == 'PASS'
    assert {p['seam_allowance_mm'] for p in doc['pieces']} == {12.0}
    record = doc['provenance']['rag_agent']
    assert record['decisions']['source'].startswith('edna')
    assert record['decisions']['chest_ease_mm'] == 20
    assert record['edna']['verdict'] == 'consulted'
    assert record['validation']['status'] == 'PASS'
    assert record['retrieved'][0]['slug'] == 'pattern/fabric-allowances'


def test_rag_agent_falls_back_when_edna_down():
    from fitme.pattern_first.job import draft_layers as _dl
    edna = _FakeConnector(error=RuntimeError('ollama down'))
    layers, undrafted = _dl([SHIRT], {}, rag={'retrieve': _fake_retrieve, 'connector': edna, 'enabled': True})
    assert not undrafted
    doc = layers[0][1]
    record = doc['provenance']['rag_agent']
    assert record['edna']['verdict'] == 'unavailable'
    # deterministic fit/fabric/structure table: regular fit chest ease 10, cotton seam 10
    assert record['decisions']['chest_ease_mm'] == 10
    assert record['decisions']['seam_allowance_mm'] == 10
    assert validate(doc)['status'] == 'PASS'


def test_rag_agent_retries_with_defaults_on_knowledge_failure():
    from fitme.pattern_first.job import draft_layers as _dl
    # sleeve-cap ratio 1.10 is inside the woven bound but the drafted back
    # cap half then breaks the validator's seam interval, so the first
    # attempt fails and the retry uses table defaults
    edna = _FakeConnector('{"chest_ease_mm": 10, "seam_allowance_mm": 10, '
                          '"sleeve_cap_ease_ratio": 1.10, "summary": "full cap"}')
    layers, undrafted = _dl([SHIRT], {}, rag={'retrieve': _fake_retrieve, 'connector': edna, 'enabled': True})
    assert not undrafted
    doc = layers[0][1]
    record = doc['provenance']['rag_agent']
    assert record['attempts'] == 2
    assert record['decisions']['source'] == 'retry defaults'
    assert {p['seam_allowance_mm'] for p in doc['pieces']} == {10.0}
    assert validate(doc)['status'] == 'PASS'


def test_measurements_carry_rag_chunks(tmp_path):
    from fitme.pattern_first.job import draft_layers as _dl
    edna = _FakeConnector('{"chest_ease_mm": 10, "seam_allowance_mm": 10, "summary": "house defaults"}')
    layers, _u = _dl([SHIRT], {}, rag={'retrieve': _fake_retrieve, 'connector': edna, 'enabled': True})
    _pattern_svg(tmp_path, [('SHIRT (COTTON)', ['FRONT'])])
    doc = dp.measurements(tmp_path, generated=layers)
    assert doc['rag_chunks'] == ['pattern/fabric-allowances']
    assert all('pattern/fabric-allowances' in r['rag_chunks'] for r in doc['panels'])
    assert any('RAG agent' in line for line in doc['limitations'])


def _job_folder(tmp_path, *, spec=None, labels=None, measurements=True):
    folder = tmp_path / 'job'
    folder.mkdir(parents=True, exist_ok=True)
    if spec is not None:
        (folder / 'spec.json').write_text(json.dumps(spec))
    if labels:
        _pattern_svg(folder, [(lab, ['FRONT']) for lab in labels])
    if measurements:
        (folder / 'measurements.json').write_text(json.dumps(
            {'measurements': MEASUREMENTS, 'units': {'length': 'mm'}, 'estimated': []}))
    return folder


def test_job_draft_discovers_folder_spec(tmp_path):
    folder = _job_folder(tmp_path, spec={'name': 'Suit', 'pieces': [SHIRT, JACKET]})
    drafted = job_draft({'folder': str(folder), 'payload': {}}, None)
    assert [label for label, _ in drafted['layers']] == ['Shirt (cotton)', 'Jacket (wool)']
    assert drafted['complete'] is True and drafted['spec_driven'] is True


def test_job_draft_discovers_db_outfit_spec(tmp_path):
    folder = _job_folder(tmp_path)

    class _Db:
        def outfit(self, outfit_id):
            assert outfit_id == 'gallery-suit-1'
            return {'spec': json.dumps({'name': 'Suit', 'pieces': [SHIRT, JACKET]})}

    drafted = job_draft({'folder': str(folder), 'payload': {'outfit': 'gallery-suit-1'}}, None, db=_Db())
    assert drafted['complete'] is True and drafted['spec_driven'] is True
    assert len(drafted['layers']) == 2


def test_job_draft_infers_layers_from_panel_labels(tmp_path):
    folder = _job_folder(tmp_path, labels=['SHIRT (COTTON)', 'JACKET (WOOL)', 'TROUSERS (WOOL)'])
    drafted = job_draft({'folder': str(folder), 'payload': {}}, None)
    assert drafted['inferred'] is True
    assert [label for label, _ in drafted['layers']] == ['Shirt (cotton)', 'Jacket (wool)']
    # trousers label exists but was not inferred -> not a complete outfit draft
    assert drafted['complete'] is False
    assert drafted['merged'] is None
    assert all(doc['provenance'].get('inferred_from_panel_labels') for _l, doc in drafted['layers'])


SWEATSHIRT = {'kind': 'top', 'name': 'Sweatshirt', 'fabric': 'fleece', 'sleeve': 'long', 'fit': 'relaxed'}


def test_sweatshirt_knitwear_block_validates():
    from fitme.pattern_first.knitwear import draft as sweatshirt_draft
    doc = sweatshirt_draft({}, 'Sweatshirt')
    assert validate(doc)['status'] == 'PASS'
    assert doc['metadata']['category'] == 'knitwear'
    assert [p['name'] for p in doc['pieces']] == ['Front', 'Back', 'Sleeve', 'Cuff rib band',
                                                   'Neck rib band', 'Hem rib band']
    rib = [p for p in doc['pieces'] if p['name'].endswith('rib band')]
    assert rib and all(p['fabric_role'] == 'rib' for p in rib)
    assert doc['metadata']['fabric_map']['rib'] == 'fleece rib'


def test_sweatshirt_drafted_by_rag_agent():
    """Regression: a catalogue sweatshirt job must be generated by the
    agentic drafting path, not left to the Blender-flattened panels."""
    from fitme.pattern_first.job import draft_layers as _dl
    edna = _FakeConnector('{"chest_ease_mm": 20, "seam_allowance_mm": 10, '
                          '"summary": "relaxed fleece sweatshirt (doc pattern/fabric-allowances)"}')
    layers, undrafted = _dl([SWEATSHIRT], {}, rag={'retrieve': _fake_retrieve, 'connector': edna, 'enabled': True})
    assert not undrafted
    label, doc = layers[0]
    assert label == 'Sweatshirt (fleece)'
    assert validate(doc)['status'] == 'PASS'
    record = doc['provenance']['rag_agent']
    assert record['decisions']['chest_ease_mm'] == 20
    assert record['decisions']['seam_allowance_mm'] == 10
    assert {p['seam_allowance_mm'] for p in doc['pieces']} == {10.0}


def test_job_draft_catalogue_sweatshirt_with_gender_size_suffix(tmp_path):
    """payload outfit ids carry a gender-size suffix
    ('young-adults-unisex-sweatshirt-male-m') on top of the catalogue entry
    id; spec discovery must still find the entry and draft it."""
    folder = _job_folder(tmp_path)
    drafted = job_draft({'folder': str(folder),
                         'payload': {'outfit': 'young-adults-unisex-sweatshirt-male-m'}}, None)
    assert [label for label, _ in drafted['layers']] == ['Sweatshirt (fleece)']
    assert drafted['complete'] is True and drafted['spec_driven'] is True
    assert validate(drafted['merged'])['status'] == 'PASS'


def test_sweatshirt_sheet_drafted_not_flattened(tmp_path):
    folder = _job_folder(tmp_path, labels=['SWEATSHIRT (FLEECE)'])
    drafted = job_draft({'folder': str(folder), 'payload': {}}, None)
    # Panel-label inference must recognize the sweatshirt layer too.
    assert drafted['inferred'] is True
    assert [label for label, _ in drafted['layers']] == ['Sweatshirt (fleece)']
    doc = dp.measurements(folder, generated=drafted['layers'])
    assert doc['drafted_pieces'] > 0 and doc['flattened_pieces'] == 0
    svg = dp.svg(folder, generated=drafted['layers'])
    assert 'SWEATSHIRT (FLEECE)' in svg and '· drafted' in svg


def test_shirt_asymmetric_cap_notches_ticks_and_grain():
    """Review fixes: trued asymmetric armholes/cap, single-front/double-back
    balance notches, CB/shoulder/placket mating notches, lengthwise grain
    on long strips, placket button ticks and the cuff-placket slash."""
    import math as _math
    from fitme.pattern_first.shirt import draft as _shirt_draft
    doc = _shirt_draft({}, 'Shirt')
    by_name = {p['name']: p for p in doc['pieces']}

    def edges(piece):
        return {e['id']: e for e in piece['seamline']}

    def notch_fractions(piece, edge_id):
        return sorted(n['fraction'] for n in piece['notches'] if n['edge'] == edge_id)

    # Single front / double back balance notches (+ sleeve apex at fraction 0).
    assert len(notch_fractions(by_name['Front'], 'front_armhole')) == 1
    assert len(notch_fractions(by_name['Back'], 'back_armhole_lower')) == 2
    assert len(notch_fractions(by_name['Sleeve'], 'sleeve_cap_back')) == 2
    front_cap = notch_fractions(by_name['Sleeve'], 'sleeve_cap_front')
    assert 0.0 in front_cap and any(0.3 < f < 0.7 for f in front_cap)
    # Mating cues: CB + yoke join on back/yoke, placket stop on front,
    # CB/shoulder balance notches on the collar stand.
    assert notch_fractions(by_name['Back'], 'center_fold') == [0.0]
    assert notch_fractions(by_name['Yoke'], 'yoke_join') == [0.5]
    assert notch_fractions(by_name['Front'], 'center_front') == [0.03]
    assert len(notch_fractions(by_name['Collar stand'], 'top')) == 3

    # Lengthwise grain on long strips; warp-vertical on body pieces.
    for strip in ('Collar stand', 'Cuff', 'Front placket', 'Yoke'):
        (ax, ay), (bx, by) = by_name[strip]['grainline']
        assert abs(by - ay) < 1e-9 and bx > ax, strip
    (ax, ay), (bx, by) = by_name['Front']['grainline']
    assert abs(bx - ax) < 1e-9 and by > ay

    # Trued shoulder corner: armhole end tangent ~perpendicular to shoulder seam.
    front_edges = edges(by_name['Front'])
    arm = front_edges['front_armhole']
    shoulder_edge = front_edges['shoulder_width']
    tangent = (arm['end'][0] - arm['controls'][1][0], arm['end'][1] - arm['controls'][1][1])
    sdir = (shoulder_edge['end'][0] - shoulder_edge['start'][0],
            shoulder_edge['end'][1] - shoulder_edge['start'][1])
    dot = abs(tangent[0] * sdir[0] + tangent[1] * sdir[1]) / (
        _math.hypot(*tangent) * _math.hypot(*sdir))
    assert dot < 0.4, dot

    # Placket button ticks every 85 mm; sleeve cuff-placket slash marked.
    ticks = by_name['Front placket']['internal_lines']
    assert len(ticks) >= 3
    ys = [t['start'][1] for t in ticks]
    assert all(round(b - a, 6) == 85.0 for a, b in zip(ys, ys[1:]))
    assert any(e['id'] == 'cuff_placket_slash' for e in by_name['Sleeve']['internal_lines'])


def test_sheet_marks_scale_bar_and_readable_annotations(tmp_path):
    """The 1:1 sheet must carry its legend/title-block text readably, a
    numeric scale bar, per-piece seam allowances, and the drafted pieces'
    internal marks (button ticks / cuff slash)."""
    layers, undrafted = draft_layers([SHIRT], {})
    assert not undrafted
    _pattern_svg(tmp_path, [('SHIRT (COTTON)', ['FRONT'])])
    svg = dp.svg(tmp_path, generated=layers)
    assert 'class="internal"' in svg
    assert 'SCALE BAR' in svg and '100 mm' in svg
    assert 'font-size:6.2px' in svg and 'font-size:6.8px' in svg
    assert 'NO GRADE RULES' in svg
    assert 'seam allow.' in svg
    overview = dp.overview(tmp_path, generated=layers)
    assert overview.count('#8f1d1d') >= 7  # 6 placket ticks + cuff slash
