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


def draft_layers(pieces, observed):
    """Draft every spec piece that has a deterministic block.

    Returns (layers, undrafted): layers is a list of (label, document) in
    spec order; undrafted lists the labels of pieces with no block (or whose
    draft failed validation), which callers must not present as drafted.
    """
    layers = []
    undrafted = []
    for piece in pieces if isinstance(pieces, list) else []:
        if not isinstance(piece, dict):
            continue
        label = _layer_label(piece)
        name = str(piece.get('name') or '').strip()
        kind = str(piece.get('kind') or '')
        lowered = name.lower()
        try:
            if kind == 'top' and lowered == 'shirt':
                from .shirt import draft
                layers.append((label, draft(observed, name)))
            elif kind == 'top' and any(word in lowered for word in OUTERWEAR_WORDS):
                from .outerwear import draft
                sleeve = piece.get('sleeve') if piece.get('sleeve') in ('long', 'none') else 'long'
                layers.append((label, draft(observed, name, sleeve=sleeve,
                                            fabric=str(piece.get('fabric') or 'wool'))))
            else:
                undrafted.append(label)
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
        layer_info.append({'label': label, 'fabric': (meta.get('fabric_map') or {}).get('main'),
                           'archetype_block': meta.get('archetype_block')})
    first_meta = layers[0][1].get('metadata') or {}
    merged = {'schema': layers[0][1].get('schema'), 'status': DRAFT_STATUS,
              'metadata': {'garment_id': str(garment_name)[:120] or 'Outfit',
                           'category': (first_meta.get('category') or 'pattern_first'),
                           'archetype_block': 'pattern_first_merged_layers',
                           'base_size': first_meta.get('base_size') or 'individual inputs / M baseline when missing',
                           'revision_id': 'merged',
                           'unit': 'mm',
                           'fabric_map': {'main': (first_meta.get('fabric_map') or {}).get('main') or 'cotton',
                                          'rib': None, 'lining': None, 'interfacing': None}},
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
    return merged


def _payload_pieces(payload):
    """(pieces, garment_name) from a job payload/spec, tolerating both shapes."""
    if not isinstance(payload, dict):
        return None, ''
    spec = payload.get('spec') if isinstance(payload.get('spec'), dict) else payload
    pieces = spec.get('pieces') if isinstance(spec, dict) else None
    name = str(spec.get('name') or payload.get('name') or '')
    return (pieces if isinstance(pieces, list) and pieces else None), name


def job_draft(row, avatar_folder=None):
    """Generated draft for a job with no authored pattern-first.json.

    Returns {'layers': [(label, doc)], 'merged': doc|None, 'complete': bool,
    'spec_driven': bool, 'undrafted': [label]}. 'complete' means every spec
    piece was drafted and the merged document validates; partial results are
    still returned in 'layers' for mixed drafted/flattened sheets. An
    authored pattern-first.json (valid or not) always wins upstream, so this
    returns empty layers whenever that file exists."""
    result = {'layers': [], 'merged': None, 'complete': False, 'spec_driven': False, 'undrafted': []}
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
        if pieces:
            layers, undrafted = draft_layers(pieces, observed)
            result.update(layers=layers, undrafted=undrafted, spec_driven=True)
            if layers and not undrafted:
                try:
                    result['merged'] = merge_docs(layers, garment_name or 'Outfit')
                    result['complete'] = True
                except Exception as exc:
                    logger.warning('Merged pattern-first draft unavailable: %s', exc)
            return result
        # Legacy path: only identified formal shirts draft without a spec.
        name = str(payload.get('name') or '')
        if re.fullmatch(r'(?:formal\s*(?:/\s*linen\s*)?|dress\s+)shirt', name.strip(), re.I):
            from .shirt import draft
            doc = draft(observed, name)
            result.update(layers=[(name, doc)], merged=doc, complete=True)
        return result
    except Exception as exc:
        logger.warning('Measurement-driven pattern-first draft unavailable: %s', exc)
        return result


def generated_layers(row, avatar_folder=None):
    """[(label, document)] to draw drafted pieces from, or None when an
    authored pattern-first.json is present (valid or not) or nothing drafts."""
    layers = job_draft(row, avatar_folder).get('layers') or []
    return layers or None


def backfill_pattern_first(row, avatar_folder=None):
    """Persist a complete spec-driven merged draft as the job's
    pattern-first.json so every folder-based consumer (sheet, blueprint,
    workbook) sees the same drafted pattern. Never overwrites an existing
    authored file. Returns True when written."""
    try:
        folder = Path(row['folder'])
        target = folder / 'pattern-first.json'
        if target.exists() or target.is_symlink():
            return False
        draft = job_draft(row, avatar_folder)
        if not (draft.get('complete') and draft.get('spec_driven') and draft.get('merged')):
            return False
        target.write_text(json.dumps(draft['merged'], ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        return True
    except Exception as exc:
        logger.warning('Pattern-first backfill unavailable: %s', exc)
        return False


def load_job_blueprint(row, avatar_folder=None):
    """Prefer an explicitly authored source; otherwise draft the job's spec
    layers (complete outfits only) or, legacy, only identified formal shirts."""
    folder = Path(row['folder'])
    existing = load_blueprint(folder)
    if existing:
        return existing
    # Never silently replace an invalid authored source or extrapolate to other garments.
    if (folder / 'pattern-first.json').exists():
        return None
    try:
        drafted = job_draft(row, avatar_folder)
        doc = drafted.get('merged')
        if not doc:
            return None
        from .export import svg
        return doc, svg(doc)
    except Exception as exc:
        logger.warning('Measurement-driven blueprint unavailable: %s', exc)
        return None
