"""Serve a job's authored pattern only when its source and blueprint are valid,
and generate measurement-driven drafts from the outfit spec when the job has
no authored pattern-first.json.

Generation is per garment layer (piece): layers with a deterministic block
(shirt, jacket/outerwear) are drafted from the avatar measurements; layers
without a block are reported as undrafted so callers can fall back to the
recorded flattened panels for those pieces only — never silently substituted.
"""
from __future__ import annotations
import copy
import hashlib
import json
import logging
import re
from pathlib import Path

from . import DRAFT_STATUS

logger = logging.getLogger(__name__)

OUTERWEAR_WORDS = ('jacket', 'blazer', 'coat', 'varsity', 'bomber', 'windbreaker',
                   'parka', 'trench', 'overcoat', 'anorak')
KNITWEAR_WORDS = ('sweatshirt', 'sweater', 'jumper', 'pullover')


def load_blueprint(folder):
    source = Path(folder) / 'pattern-first.json'
    try:
        if source.is_symlink() or not source.is_file() or source.stat().st_size > 2 * 1024 * 1024:
            return None
        doc = json.loads(source.read_text(encoding='utf-8'))
        if not isinstance(doc, dict) or not isinstance(doc.get('pieces'), list) or len(doc['pieces']) > 40:
            return None
        if sum(len(p.get('seamline', [])) for p in doc['pieces'] if isinstance(p, dict)) > 200:
            return None
        from .export import svg
        return doc, svg(doc)
    except Exception as exc:
        logger.warning('Pattern-first blueprint unavailable: %s', exc)
        return None


def load_pattern_ir(folder):
    # The job folder's verified pattern_ir.json: schema PASS + qc PASS +
    # no Edna hold. Unverified or absent IR is never served as drafted.
    try:
        source = Path(folder) / 'pattern_ir.json'
        if source.is_symlink() or not source.is_file() or source.stat().st_size > 4 * 1024 * 1024:
            return None
        doc = json.loads(source.read_text(encoding='utf-8'))
        if not isinstance(doc, dict) or not isinstance(doc.get('pieces'), list):
            return None
        from .qc_pattern import is_verified
        from .validate import validate
        if not is_verified(doc) or validate(doc).get('status') != 'PASS':
            return None
        return doc
    except Exception as exc:
        logger.warning('pattern_ir.json unavailable: %s', exc)
        return None


def write_pattern_ir(folder, doc):
    # Persist a drafted document as the folder's pattern_ir.json.
    target = Path(folder) / 'pattern_ir.json'
    target.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return target


def _report_for(folder, avatar_folder=None):
    """Avatar/job measurement report: job folder first, then the avatar folder."""
    for location in (folder, Path(avatar_folder) if avatar_folder else None):
        if location is None:
            continue
        try:
            candidate = json.loads((Path(location) / 'measurements.json').read_text(encoding='utf-8'))
            if isinstance(candidate, dict) and isinstance(candidate.get('measurements'), dict):
                return candidate
        except (OSError, ValueError, UnicodeError):
            pass
    return {}


def observed_measurements(report):
    """Map an avatar measurement report to pattern-first {value_mm, source} inputs."""
    observed = {}
    unit = (report.get('units') or {}).get('length') if isinstance(report.get('units'), dict) else None
    factor = {'mm': 1, 'cm': 10, 'm': 1000}.get(unit)
    if not factor:
        # Infer from magnitude (chest preferred): >300 mm, 30-300 cm, <30 m.
        values = report.get('measurements') or {}
        probe = values.get('chest')
        if not isinstance(probe, (int, float)) or isinstance(probe, bool):
            numbers = [v for v in values.values() if isinstance(v, (int, float)) and not isinstance(v, bool)]
            probe = max(numbers) if numbers else None
        if isinstance(probe, (int, float)) and not isinstance(probe, bool) and probe > 0:
            factor = 1 if probe > 300 else 10 if probe > 30 else 1000
    if not factor:
        return observed
    from .shirt import DEFAULTS
    estimates = report.get('estimated') or []
    for key in DEFAULTS:
        source_key = {'sleeve_length': 'sleeve', 'bicep': 'upper_arm'}.get(key, key)
        value = report.get('measurements', {}).get(source_key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            observed[key] = {'value_mm': value * factor,
                             'source': 'avatar_estimate' if source_key in estimates else 'avatar_measurement_unverified'}
    return observed


def _layer_label(piece):
    name = str(piece.get('name') or 'Garment')
    fabric = str(piece.get('fabric') or 'cotton')
    return f'{name} ({fabric})'


def draft_layers(pieces, observed, rag=None):
    """Draft every spec piece that has a deterministic block, through the
    pattern-first RAG agent (retrieval -> bounded parameter selection ->
    deterministic draft -> knowledge validation; see rag_draft.py).

    `rag` may inject {'retrieve': fn, 'connector': obj, 'enabled': bool}
    for tests; production uses FITME_PATTERN_RAG / FITME_PATTERN_RAG_EDNA.
    Returns (layers, undrafted): layers is a list of (label, document) in
    spec order; undrafted lists the labels of pieces with no block (or whose
    draft/validation failed), which callers must not present as drafted.
    """
    from .rag_draft import draft_layer

    rag = rag or {}
    layers = []
    undrafted = []
    for piece in pieces if isinstance(pieces, list) else []:
        if not isinstance(piece, dict):
            continue
        label = _layer_label(piece)
        try:
            doc = draft_layer(piece, observed,
                              retrieve_fn=rag.get('retrieve'),
                              connector=rag.get('connector'),
                              enabled=rag.get('enabled'))
            layers.append((label, doc))
        except Exception as exc:
            logger.warning('Pattern-first draft unavailable for %s: %s', label, exc)
            undrafted.append(label)
    return layers, undrafted


def merge_docs(layers, garment_name):
    """Merge per-layer draft documents into one validated pattern-first document.

    Piece and seam ids are prefixed per layer ('g1_front', ...); every merged
    document must still pass pattern-first validation as a whole."""
    from .validate import validate
    pieces, seams, poms = [], [], []
    layer_info = []
    for i, (label, doc) in enumerate(layers, 1):
        slug = f'g{i}'
        idmap = {}
        for piece in doc.get('pieces') or []:
            new_piece = copy.deepcopy(piece)
            idmap[piece['id']] = f"{slug}_{piece['id']}"
            new_piece['id'] = idmap[piece['id']]
            new_piece['name'] = f"{label} / {piece.get('name') or piece['id']}"
            pieces.append(new_piece)
        for seam_doc in doc.get('seam_graph') or []:
            new_seam = copy.deepcopy(seam_doc)
            new_seam['id'] = f"{slug}_{seam_doc['id']}"
            for side in ('edge_a', 'edge_b'):
                for ref in new_seam.get(side) or []:
                    if ref.get('piece') in idmap:
                        ref['piece'] = idmap[ref['piece']]
            seams.append(new_seam)
        for pom in doc.get('poms') or []:
            new_pom = copy.deepcopy(pom)
            new_pom['id'] = f"{slug}_{pom.get('id', 'pom')}"
            poms.append(new_pom)
        meta = doc.get('metadata') or {}
        rag_record = (doc.get('provenance') or {}).get('rag_agent') or {}
        layer_info.append({'label': label, 'fabric': (meta.get('fabric_map') or {}).get('main'),
                           'parameters': {k: (doc.get('parameters') or {}).get(k) for k in
                                          ('chest_ease_mm', 'scye_depth_extra_mm', 'sleeve_cap_ease_ratio',
                                           'seam_allowance_mm', 'hem_allowance_mm', 'collar_overlap_mm',
                                           'fabric_structure')},
                           'qc_status': (doc.get('qc') or {}).get('status'),
                           'stage_validation_status': (doc.get('stage_validation') or {}).get('status'),
                           'archetype_block': meta.get('archetype_block'),
                           'rag_validation': (rag_record.get('validation') or {}).get('status'),
                           'rag_chunks': [r.get('slug') for r in rag_record.get('retrieved') or []]})
    first_meta = layers[0][1].get('metadata') or {}
    merged = {'schema': layers[0][1].get('schema'), 'status': DRAFT_STATUS,
              'metadata': {'garment_id': str(garment_name)[:120] or 'Outfit',
                           'category': (first_meta.get('category') or 'pattern_first'),
                           'archetype_block': 'pattern_first_merged_layers',
                           'base_size': first_meta.get('base_size') or 'individual inputs / M baseline when missing',
                           'revision_id': 'merged',
                           'unit': 'mm',
                           'fabric_map': {'main': (first_meta.get('fabric_map') or {}).get('main') or 'cotton',
                                          'rib': next((((d.get('metadata') or {}).get('fabric_map') or {}).get('rib')
                                                       for _l, d in layers
                                                       if ((d.get('metadata') or {}).get('fabric_map') or {}).get('rib')), None),
                                          'lining': None, 'interfacing': None}},
              'pieces': pieces, 'seam_graph': seams, 'poms': poms, 'grade_rules': {},
              'provenance': {'layers': layer_info,
                             'measurements': (layers[0][1].get('provenance') or {}).get('measurements') or {},
                             'assumptions': ['Merged from deterministic per-layer pattern-first blocks drafted from the garment spec and avatar measurements.',
                                             'Layer fabrics are recorded per layer in provenance.layers; fabric_map.main names the first layer.',
                                             'Undrafted construction details (openings, fastenings, pockets, facings) remain as declared in each layer document.']}}
    report = validate(merged)
    if report['status'] != 'PASS':
        raise ValueError('merged pattern-first draft failed validation: ' + json.dumps(report, ensure_ascii=False))
    digest = hashlib.sha256(json.dumps([d.get('metadata', {}).get('revision_id') for _, d in layers]).encode()).hexdigest()[:12]
    merged['metadata']['revision_id'] = f'merged-{digest}'
    if len(layers) == 1:
        only = layers[0][1]
        for key in ('construction', 'parameters', 'qc', 'stage_validation'):
            if isinstance(only.get(key), dict):
                merged[key] = only[key]
    return merged


def _payload_pieces(payload):
    """(pieces, garment_name) from a job payload/spec, tolerating both shapes."""
    if not isinstance(payload, dict):
        return None, ''
    spec = payload.get('spec') if isinstance(payload.get('spec'), dict) else payload
    pieces = spec.get('pieces') if isinstance(spec, dict) else None
    name = str(spec.get('name') or payload.get('name') or '')
    return (pieces if isinstance(pieces, list) and pieces else None), name


def _folder_spec(folder):
    """(pieces, name) from the spec.json the fitting stage writes into
    spec-path job folders."""
    try:
        doc = json.loads((Path(folder) / 'spec.json').read_text(encoding='utf-8'))
        if isinstance(doc, dict) and isinstance(doc.get('pieces'), list) and doc['pieces']:
            return doc['pieces'], str(doc.get('name') or '')
    except Exception:
        pass
    return None, ''


def _outfit_id_candidates(outfit_id):
    """Lookup candidates for a gallery outfit id: built outfits append a
    gender-size suffix ('...-male-m') to the catalogue/seed id, so try the
    id as-is, then with the trailing size, then gender+size, stripped."""
    oid = str(outfit_id or '')
    candidates = [oid]
    if '-' in oid:
        candidates.append(oid.rsplit('-', 1)[0])
    if oid.count('-') >= 2:
        candidates.append(oid.rsplit('-', 2)[0])
    seen, out = set(), []
    for cand in candidates:
        if cand and cand not in seen:
            seen.add(cand)
            out.append(cand)
    return out


def _db_outfit_pieces(db, outfit_id):
    """(pieces, name) from a gallery outfit row's stored spec."""
    if not db:
        return None, ''
    for candidate in _outfit_id_candidates(outfit_id):
        try:
            row = db.outfit(candidate)
            if not row:
                continue
            spec = dict(row).get('spec')
            if isinstance(spec, str):
                spec = json.loads(spec)
            if isinstance(spec, dict) and isinstance(spec.get('pieces'), list) and spec['pieces']:
                return spec['pieces'], str(spec.get('name') or '')
        except Exception:
            continue
    return None, ''


def _catalogue_pieces(outfit_id, variant=''):
    """(pieces, name) from a catalogue entry spec (direct --outfit jobs)."""
    try:
        from fitme.garment.catalogue import entries
        oid = str(outfit_id)
        all_entries = entries()
        # Exact id, or a built id carrying a gender-size suffix on top of the
        # catalogue id ('young-adults-unisex-sweatshirt-male-m' -> entry
        # 'young-adults-unisex-sweatshirt'); only then a unique prefix.
        found = [e for e in all_entries if e.id == oid or oid.startswith(e.id + '-')]
        if not found:
            found = [e for e in all_entries if e.id.startswith(oid)]
        if len(found) != 1:
            return None, ''
        entry = found[0]
        spec = entry.spec
        for variant_name, variant_spec in entry.variants:
            if variant_name.lower() == str(variant or '').lower():
                spec = variant_spec
                break
        dumped = spec.model_dump()
        pieces = dumped.get('pieces')
        return (pieces if isinstance(pieces, list) and pieces else None), str(dumped.get('name') or '')
    except Exception:
        return None, ''


def _inferred_pieces(folder):
    """Last-resort layer discovery from the recorded flattened panel labels
    in pattern.svg ('SHIRT (COTTON)', '00 jacket', ...). Returns
    (draftable pseudo-pieces, all_labels); inference is recorded in each
    drafted document's provenance by the caller."""
    path = Path(folder) / 'pattern.svg'
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4_000_000:
            return [], []
        text = path.read_text(encoding='utf-8', errors='ignore')[:2_000_000]
    except OSError:
        return [], []
    labels = []
    for match in re.finditer(r'<text[^>]*font-weight="bold"[^>]*>([^<]+)</text>', text):
        label = match.group(1).strip()
        if label and label not in labels:
            labels.append(label)
    pieces = []
    seen = set()
    for label in labels:
        match = re.match(r'^\s*\d*\s*(.+?)\s*(?:\(([^)]+)\))?\s*$', label)
        if not match:
            continue
        name = match.group(1).strip()
        fabric = (match.group(2) or 'cotton').strip().lower()
        lowered = name.lower()
        if lowered == 'shirt' or any(word in lowered for word in OUTERWEAR_WORDS + KNITWEAR_WORDS):
            key = (lowered, fabric)
            if key not in seen:
                seen.add(key)
                pieces.append({'kind': 'top', 'name': name.title(), 'fabric': fabric, 'sleeve': 'long'})
    return pieces, labels


def job_draft(row, avatar_folder=None, db=None, rag=None):
    """Generated draft for a job with no authored pattern-first.json.

    Spec discovery order: job payload spec → folder spec.json → gallery
    outfit row (db) → catalogue entry → layers inferred from the recorded
    flattened panel labels. Returns {'layers': [(label, doc)],
    'merged': doc|None, 'complete': bool, 'spec_driven': bool,
    'inferred': bool, 'undrafted': [label]}. 'complete' means every
    discovered layer was drafted and the merged document validates; partial
    results are still returned in 'layers' for mixed drafted/flattened
    sheets. An authored pattern-first.json (valid or not) always wins
    upstream, so this returns empty layers whenever that file exists."""
    result = {'layers': [], 'merged': None, 'complete': False, 'spec_driven': False,
              'inferred': False, 'undrafted': []}
    try:
        folder = Path(row['folder'])
        if (folder / 'pattern-first.json').exists():
            return result
        payload = row.get('payload') or {}
        if isinstance(payload, str):
            payload = json.loads(payload)
        if not isinstance(payload, dict):
            return result
        observed = observed_measurements(_report_for(folder, avatar_folder))
        pieces, garment_name = _payload_pieces(payload)
        spec_driven = bool(pieces)
        if not pieces:
            pieces, garment_name = _folder_spec(folder)
            spec_driven = bool(pieces)
        if not pieces and payload.get('outfit'):
            pieces, garment_name = _db_outfit_pieces(db, payload['outfit'])
            spec_driven = bool(pieces)
        if not pieces and payload.get('outfit'):
            pieces, garment_name = _catalogue_pieces(payload['outfit'], payload.get('variant', ''))
            spec_driven = bool(pieces)
        inferred = False
        all_labels = []
        if not pieces:
            pieces, all_labels = _inferred_pieces(folder)
            inferred = bool(pieces)
        if pieces:
            layers, undrafted = draft_layers(pieces, observed, rag=rag)
            if inferred:
                for _label, doc in layers:
                    doc.setdefault('provenance', {})['inferred_from_panel_labels'] = True
            result.update(layers=layers, undrafted=undrafted, spec_driven=spec_driven, inferred=inferred)
            result['complete'] = bool(layers) and not undrafted and (
                not inferred or len(pieces) == len(all_labels))
            if result['complete']:
                try:
                    result['merged'] = merge_docs(layers, garment_name or str(payload.get('name') or 'Outfit'))
                except Exception as exc:
                    logger.warning('Merged pattern-first draft unavailable: %s', exc)
                    result['complete'] = False
            return result
        # Legacy path: only identified formal shirts draft without a spec.
        name = str(payload.get('name') or '')
        if re.fullmatch(r'(?:formal\s*(?:/\s*linen\s*)?|dress\s+)shirt', name.strip(), re.I):
            from .rag_draft import draft_layer
            doc = draft_layer({'kind': 'top', 'name': name, 'fabric': 'cotton', 'sleeve': 'long'},
                              observed,
                              retrieve_fn=(rag or {}).get('retrieve'),
                              connector=(rag or {}).get('connector'),
                              enabled=(rag or {}).get('enabled'))
            result.update(layers=[(name, doc)], merged=doc, complete=True)
        return result
    except Exception as exc:
        logger.warning('Measurement-driven pattern-first draft unavailable: %s', exc)
        return result


def generated_layers(row, avatar_folder=None, db=None, rag=None):
    """[(label, document)] to draw drafted pieces from, or None when an
    authored pattern-first.json is present (valid or not) or nothing drafts."""
    layers = job_draft(row, avatar_folder, db=db, rag=rag).get('layers') or []
    return layers or None


def backfill_pattern_first(row, avatar_folder=None, db=None, rag=None):
    """Persist a complete spec-driven merged draft as the job's
    pattern-first.json so every folder-based consumer (sheet, blueprint,
    workbook) sees the same drafted pattern. Never overwrites an existing
    authored file. Returns True when written."""
    try:
        folder = Path(row['folder'])
        target = folder / 'pattern-first.json'
        if target.exists() or target.is_symlink():
            return False
        draft = job_draft(row, avatar_folder, db=db, rag=rag)
        if not (draft.get('complete') and draft.get('spec_driven') and draft.get('merged')):
            return False
        target.write_text(json.dumps(draft['merged'], ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        # The same verified document is the job's pattern_ir.json: every
        # renderer (pattern.svg sheet, dimensioned, marker, DXF, PDF)
        # reads the pattern from this single verified IR.
        try:
            (folder / 'pattern_ir.json').write_text(
                json.dumps(draft['merged'], ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        except OSError as exc:
            logger.warning('pattern_ir.json backfill unavailable: %s', exc)
        return True
    except Exception as exc:
        logger.warning('Pattern-first backfill unavailable: %s', exc)
        return False


def load_job_blueprint(row, avatar_folder=None, db=None, rag=None):
    """Prefer an explicitly authored source; otherwise draft the job's spec
    layers (complete outfits only) or, legacy, only identified formal shirts."""
    folder = Path(row['folder'])
    existing = load_blueprint(folder)
    if existing:
        return existing
    ir = load_pattern_ir(folder)
    if ir is not None:
        from .export import svg
        return ir, svg(ir)
    # Never silently replace an invalid authored source or extrapolate to other garments.
    if (folder / 'pattern-first.json').exists():
        return None
    try:
        drafted = job_draft(row, avatar_folder, db=db, rag=rag)
        doc = drafted.get('merged')
        if not doc:
            return None
        from .export import svg
        return doc, svg(doc)
    except Exception as exc:
        logger.warning('Measurement-driven blueprint unavailable: %s', exc)
        return None
