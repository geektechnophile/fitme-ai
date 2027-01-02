"""Agentic RAG layer for pattern-first drafting.

Per garment layer the agent (1) retrieves pattern-drafting knowledge from
the Edna corpus (local SQLite store seeded from the bundled knowledge docs,
or Supabase pgvector when configured), (2) chooses bounded drafting
parameters — extra ease and seam allowance — from the retrieved context
(Edna consults when reachable; deterministic fit/fabric tables otherwise),
(3) drafts the layer with the deterministic pattern-first blocks, and
(4) validates the result against both pattern-first geometry validation and
knowledge-base rules, retrying once with safe defaults on failure.

Coordinates are never produced by the LLM: Edna only selects values inside
closed option ranges, every choice is clamped, and the deterministic
validator still gates the output. Every step is recorded in the document
provenance under `rag_agent` (retrieved citations, decisions, validation).

Kill switches: FITME_PATTERN_RAG=0 disables the agent entirely (plain
deterministic drafting, previous behaviour); FITME_PATTERN_RAG_EDNA=0
disables only the Edna consult (retrieval + tables still apply).
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path

logger = logging.getLogger(__name__)

KNOWLEDGE_DIR = Path(__file__).parent / 'knowledge'

FABRIC_SEAM_ALLOWANCE_MM = {'cotton': 10, 'denim': 12, 'wool': 10, 'silk': 8,
                            'linen': 10, 'jersey': 8, 'fleece': 10,
                            'polyester': 10, 'leather': 8}
FABRIC_SEAM_RANGE_MM = {'cotton': (8, 12), 'denim': (10, 14), 'wool': (8, 12),
                        'silk': (6, 10), 'linen': (8, 12), 'jersey': (6, 10),
                        'fleece': (8, 12), 'polyester': (8, 12), 'leather': (6, 10)}
FIT_EASE_EXTRA_MM = {'skin': 0, 'slim': 0, 'regular': 10, 'relaxed': 20, 'oversized': 30}
EASE_RANGE = (0, 40)
SEAM_RANGE = (6, 15)
EDNA_TIMEOUT_S = 8.0

OUTERWEAR_WORDS = ('jacket', 'blazer', 'coat', 'varsity', 'bomber', 'windbreaker',
                   'parka', 'trench', 'overcoat', 'anorak')
KNITWEAR_WORDS = ('sweatshirt', 'sweater', 'jumper', 'pullover')


def rag_enabled() -> bool:
    return os.environ.get('FITME_PATTERN_RAG', '1').strip().lower() not in ('0', 'false', 'no', 'off')


def edna_enabled() -> bool:
    return os.environ.get('FITME_PATTERN_RAG_EDNA', '1').strip().lower() not in ('0', 'false', 'no', 'off')


def _clamp(value, bounds):
    return max(bounds[0], min(bounds[1], value))


def default_params(piece):
    """Deterministic parameter defaults from the fit/fabric tables."""
    fabric = str(piece.get('fabric') or 'cotton').lower()
    fit = str(piece.get('fit') or 'regular').lower()
    return {'ease_extra_mm': FIT_EASE_EXTRA_MM.get(fit, 10),
            'seam_allowance_mm': FABRIC_SEAM_ALLOWANCE_MM.get(fabric, 10)}


# ---------------------------------------------------------------- retrieval

_seeded = False


def _ensure_seeded():
    """Ingest the bundled pattern knowledge docs into the local corpus once
    (local store only, and only where a data root is configured — hermetic
    test/dev runs without FITME_DATA_ROOT simply have no corpus)."""
    global _seeded
    if _seeded:
        return
    _seeded = True
    try:
        if not os.environ.get('FITME_DATA_ROOT'):
            return
        from fitme.edna.rag_agent import rag_store
        if rag_store() != 'local':
            return
        from fitme.edna.local_corpus import LocalCorpusStore, local_corpus_path
        store = LocalCorpusStore(local_corpus_path())
        try:
            if store.count() == 0:
                for md in sorted(KNOWLEDGE_DIR.glob('*.md')):
                    store.ingest_document(f'pattern/{md.stem}', md.read_text(encoding='utf-8'),
                                          title=md.stem, source='fitme.pattern_first.knowledge')
        finally:
            store.close()
    except Exception as exc:
        logger.warning('Pattern knowledge auto-seed unavailable: %s', exc)


def retrieve(query, k=4, retrieve_fn=None):
    """Corpus retrieval → ([{slug, heading, content, similarity}], note).
    Never raises: an unavailable corpus yields ([], reason)."""
    if retrieve_fn is not None:
        try:
            rows = retrieve_fn(query) or []
            return [{'slug': r.get('slug'), 'heading': r.get('heading'),
                     'content': r.get('content'), 'similarity': r.get('similarity')}
                    for r in rows if isinstance(r, dict)], ''
        except Exception as exc:
            return [], f'{type(exc).__name__}: {exc}'
    try:
        from fitme.edna.rag_agent import rag_store, retrieve_rows
        if rag_store() == 'local':
            _ensure_seeded()
            from fitme.edna.local_corpus import local_corpus_path
            if not Path(local_corpus_path()).exists():
                return [], 'local corpus not ingested (run server/tools/ingest_corpus.py server/fitme/pattern_first/knowledge)'
        rows, _lang = retrieve_rows(query, k=k)
        return [{'slug': slug, 'heading': heading, 'content': content, 'similarity': sim}
                for slug, _lg, heading, content, sim in rows], ''
    except Exception as exc:
        return [], f'{type(exc).__name__}: {exc}'


# ------------------------------------------------------------------- Edna

_edna_cache = {'at': 0.0, 'ok': False, 'conn': None}
_decision_cache = {}


def _edna_connector(connector=None):
    if connector is not None:
        return connector
    now = time.time()
    if now - _edna_cache['at'] > 60:
        conn = None
        try:
            from fitme.agent.edna import get_connector
            candidate = get_connector()
            ok = bool(candidate.available())
            if not ok:
                try:
                    ok = bool(candidate.wait_healthy(timeout=2.0))
                except Exception:
                    ok = False
            conn = candidate if ok else None
        except Exception:
            conn = None
        _edna_cache.update(at=now, ok=conn is not None, conn=conn)
    return _edna_cache.get('conn')


def _parse_params(text):
    if not isinstance(text, str):
        return None
    match = re.search(r'\{.*\}', text, re.S)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    try:
        ease = float(data['ease_extra_mm'])
        seam = float(data['seam_allowance_mm'])
    except Exception:
        return None
    return {'ease_extra_mm': _clamp(ease, EASE_RANGE), 'seam_allowance_mm': _clamp(seam, SEAM_RANGE)}


def _edna_choose(piece, retrieved, connector=None):
    """Ask Edna to select bounded parameters from retrieved context only.
    Returns (params|None, record). Advisory: clamping + deterministic
    validation still gate whatever it picks."""
    record = {'called': False, 'verdict': 'unavailable', 'summary': ''}
    if connector is None and not edna_enabled():
        record['summary'] = 'FITME_PATTERN_RAG_EDNA disabled'
        return None, record
    conn = _edna_connector(connector)
    if conn is None:
        record['summary'] = 'Edna connector unavailable'
        return None, record
    context = '\n'.join(f"(doc {r['slug']} §{r['heading']}) {str(r['content'] or '')[:500]}"
                        for r in retrieved[:4])
    name = str(piece.get('name') or 'Garment')
    prompt = (
        'You are Edna, the pattern maker (pipeline stage 2, 2D pattern drafting). '
        f'For the garment layer "{name}" (fabric {piece.get("fabric") or "cotton"}, '
        f'fit {piece.get("fit") or "regular"}, sleeve {piece.get("sleeve") or "long"}), '
        'choose drafting parameters using ONLY the retrieved knowledge context below. '
        f'Allowed ranges: ease_extra_mm {_clamp(0, EASE_RANGE)}-{EASE_RANGE[1]}, '
        f'seam_allowance_mm {SEAM_RANGE[0]}-{SEAM_RANGE[1]}. '
        'Answer as JSON with exactly: "ease_extra_mm" (number), "seam_allowance_mm" '
        '(number), "summary" (one sentence, at most 30 words). Cite the doc slugs you used.\n'
        f'Knowledge context:\n{context}')
    try:
        record['called'] = True
        text = conn.chat_sync(prompt, [], timeout=EDNA_TIMEOUT_S)
    except Exception as exc:
        record['summary'] = f'{type(exc).__name__}: {exc}'
        return None, record
    params = _parse_params(text)
    if params is None:
        record['summary'] = 'Edna reply had no usable parameter JSON'
        return None, record
    record['verdict'] = 'consulted'
    record['summary'] = str(text)[:300]
    return params, record


# ------------------------------------------------------------------ drafting

def garment_type_of(piece):
    """Numbered-block garment type for a spec layer, or None (no block)."""
    name = str(piece.get('name') or '').strip()
    lowered = name.lower()
    if str(piece.get('kind') or '') != 'top':
        return None
    if lowered == 'shirt':
        return 'shirt'
    if any(word in lowered for word in OUTERWEAR_WORDS):
        return 'jacket'
    if any(word in lowered for word in KNITWEAR_WORDS):
        return 'sweatshirt'
    return None


_FABRIC_BY_TYPE = {'shirt': 'cotton', 'jacket': 'wool', 'sweatshirt': 'fleece'}


def build_layer(piece, observed, params):
    """Draft one spec layer with the deterministic numbered engine.

    ``params`` may be the legacy {ease_extra_mm, seam_allowance_mm} pair
    or the full bounded parameter set; unspecified scalars fall back to
    the (garment_type, fit, fabric_structure) table defaults and every
    value is clamped inside the engine. Raises ValueError when no block
    covers the layer or inputs are invalid."""
    from .draft_engine import draft
    from .params import PARAM_KEYS, table_defaults
    garment_type = garment_type_of(piece)
    if garment_type is None:
        raise ValueError(f"no pattern-first block covers layer {piece.get('name')!r}")
    name = str(piece.get('name') or '').strip()
    fabric = str(piece.get('fabric') or _FABRIC_BY_TYPE[garment_type])
    fit = str(piece.get('fit') or 'regular')
    merged, _structure = table_defaults(garment_type, fit, fabric)
    for key in PARAM_KEYS:
        if isinstance((params or {}).get(key), (int, float)) and not isinstance((params or {}).get(key), bool):
            merged[key] = float(params[key])
    if 'chest_ease_mm' not in (params or {}) and isinstance((params or {}).get('ease_extra_mm'), (int, float)):
        merged['chest_ease_mm'] = float(params['ease_extra_mm'])
    return draft(observed, merged, name or 'Shirt', garment_type=garment_type, fabric=fabric)


def _citation(retrieved, *words):
    for row in retrieved:
        blob = f"{row.get('heading') or ''} {row.get('content') or ''}".lower()
        if any(w in blob for w in words):
            return row.get('slug')
    return None


def validate_against_knowledge(doc, report, fabric, retrieved, params=None):
    """Knowledge-rule checks over a drafted document. Each check cites the
    retrieved chunk that supports the rule when one was found."""
    checks = []
    fabric = str(fabric or 'cotton').lower()
    low, high = FABRIC_SEAM_RANGE_MM.get(fabric, SEAM_RANGE)
    allowances = sorted({float(p.get('seam_allowance_mm') or 0) for p in doc.get('pieces') or []})
    ok = len(allowances) == 1 and low <= allowances[0] <= high
    checks.append({'rule': 'seam_allowance_within_fabric_range', 'ok': bool(ok),
                   'detail': f'{fabric} seam allowance {allowances} within {low}-{high} mm',
                   'citation': _citation(retrieved, 'seam allowance')})
    warped = []
    for piece in doc.get('pieces') or []:
        if piece.get('name') in ('Front', 'Back', 'Sleeve'):
            (ax, ay), (bx, by) = piece['grainline']
            warped.append(abs(bx - ax) <= 0.35 * max(abs(by - ay), 1e-9))
    checks.append({'rule': 'grainline_warp_on_main_pieces', 'ok': bool(warped and all(warped)),
                   'detail': f'{sum(warped)}/{len(warped)} main pieces on warp grain',
                   'citation': _citation(retrieved, 'grainline', 'grain')})
    ratios = [(s.get('id'), s.get('ratio_a_over_b')) for s in report.get('seams') or []
              if str(s.get('id')).startswith('sleeve')]
    ratio_lo, ratio_hi = ((params or {}).get('sleeve_cap_ease_range') or (0.99, 1.10))
    ok = bool(ratios) and all(r is not None and ratio_lo <= r <= ratio_hi for _i, r in ratios)
    checks.append({'rule': f'sleeve_cap_ease_ratio_{ratio_lo:.2f}_{ratio_hi:.2f}', 'ok': bool(ok),
                   'detail': f'sleeve seam ratios: {ratios}',
                   'citation': _citation(retrieved, 'sleeve cap', 'ease')})
    quantities = [int(p.get('cut_qty') or 0) for p in doc.get('pieces') or []]
    checks.append({'rule': 'cut_quantities_recorded', 'ok': bool(quantities and all(q >= 1 for q in quantities)),
                   'detail': f'cut quantities: {quantities}',
                   'citation': _citation(retrieved, 'cut quantity', 'cut quantities')})
    notched = [p.get('name') for p in doc.get('pieces') or []
               if p.get('name') in ('Front', 'Back', 'Sleeve') and p.get('notches')]
    checks.append({'rule': 'armhole_notches_present', 'ok': len(notched) >= 2,
                   'detail': f'notched main pieces: {notched}',
                   'citation': _citation(retrieved, 'notch')})
    checks.append({'rule': 'pattern_first_validation', 'ok': report.get('status') == 'PASS',
                   'detail': f"pattern-first validator status: {report.get('status')}",
                   'citation': _citation(retrieved, 'validation criteria', 'validation')})
    return {'status': 'PASS' if all(c['ok'] for c in checks) else 'FAIL', 'checks': checks}


def draft_layer(piece, observed, *, retrieve_fn=None, connector=None, enabled=None):
    """Draft one garment layer through the verified pattern-first loop:

    corpus retrieval -> bounded scalar parameters (Edna chooses within
    closed ranges when reachable, clamped) -> deterministic numbered
    draft engine -> deterministic ``qc_pattern`` -> Edna stage validation
    (post-check only; may hold for human review, never overrides QC).

    Returns the verified pattern_ir document with QC + stage validation
    recorded. Raises ValueError when no block covers the layer or QC /
    knowledge validation fails (after one retry with table defaults);
    callers fall back to flattened panels for such layers and must not
    present them as drafted."""
    from .params import retrieve_bounded_parameters, table_defaults
    from .qc_pattern import qc_pattern, edna_stage_validation
    from .validate import validate

    if enabled is None:
        enabled = rag_enabled()
    name = str(piece.get('name') or 'Garment')
    fabric = str(piece.get('fabric') or 'cotton')
    garment_type = garment_type_of(piece)
    if garment_type is None:
        raise ValueError(f'no pattern-first block covers layer {name!r}')
    defaults, _structure = table_defaults(garment_type, str(piece.get('fit') or 'regular'), fabric)
    citations_of = lambda rows: sorted({r.get('slug') for r in rows or [] if r.get('slug')})
    if not enabled:
        doc = build_layer(piece, observed, {'ease_extra_mm': 0, 'seam_allowance_mm': 10})
        qc = qc_pattern(doc)
        if qc['status'] != 'PASS':
            raise ValueError(f'pattern QC failed for {name}: '
                             + json.dumps([c for c in qc["checks"] if c["status"] == "FAIL"], ensure_ascii=False))
        doc['qc'] = qc
        doc['stage_validation'] = edna_stage_validation(qc, citations_of([]))
        try:
            from fitme.contracts.trace import emit as _trace_emit
            _trace_emit('pattern', 'draft_layer', step='pattern_drafting', status='skipped',
                        mode='rules_fallback',
                        metrics={'garment_type': garment_type, 'fabric': fabric,
                                 'pieces': len(doc.get('pieces') or []), 'qc_status': qc['status']},
                        inputs={'piece': {k: piece.get(k) for k in ('kind', 'name', 'fabric', 'fit', 'sleeve')}},
                        outputs={'pieces': [p.get('id') for p in doc.get('pieces') or []]})
        except Exception:
            pass
        return doc
    query = (f'{name} pattern block drafting ease seam allowance grainline notches '
             f'{fabric} fit {piece.get("fit") or "regular"} sleeve {piece.get("sleeve") or "long"} '
             f'validation sleeve cap ease')
    retrieved, note = retrieve(query, retrieve_fn=retrieve_fn)
    eff_connector = connector
    if eff_connector is None and retrieved and edna_enabled():
        eff_connector = _edna_connector(None)
    record = {'enabled': True,
              'retrieved': [{'slug': r.get('slug'), 'heading': r.get('heading'),
                             'similarity': r.get('similarity')} for r in retrieved],
              'retrieve_note': note,
              'decisions': {}, 'edna': {'called': False, 'verdict': 'unavailable', 'summary': ''},
              'validation': {}, 'attempts': 0}
    params = None
    cache_key = None
    if connector is None:
        try:
            cache_key = json.dumps({'piece': piece, 'observed': observed}, sort_keys=True, default=str)
            cached = _decision_cache.get(cache_key)
        except Exception:
            cached = None
        if cached:
            params = dict(cached['params'])
            record['decisions'] = dict(cached['decisions'])
            record['edna'] = dict(cached['edna'])
            record['retrieved'] = cached['retrieved']
            retrieved = cached.get('_rows') or retrieved
    if params is None:
        params, precord = retrieve_bounded_parameters(
            garment_type, str(piece.get('fit') or 'regular'), fabric,
            retrieved=retrieved, connector=eff_connector if retrieved else None)
        record['bounded_parameters'] = precord
        record['edna'] = {'called': 'edna' in (precord.get('source') or ''),
                          'verdict': 'consulted' if 'edna' in (precord.get('source') or '') else 'unavailable',
                          'summary': precord.get('edna_summary', '')}
        record['decisions'] = {**{k: params[k] for k in params if k in
                                  ('chest_ease_mm', 'scye_depth_extra_mm', 'sleeve_cap_ease_ratio',
                                   'seam_allowance_mm', 'hem_allowance_mm', 'collar_overlap_mm')},
                               'source': precord.get('source')}
        if cache_key is not None:
            _decision_cache[cache_key] = {'params': dict(params), 'decisions': dict(record['decisions']),
                                          'edna': dict(record['edna']), 'retrieved': record['retrieved'],
                                          '_rows': retrieved}
    attempts = [(params, record['decisions'].get('source'))]
    retry_params, _ = table_defaults(garment_type, str(piece.get('fit') or 'regular'), fabric)
    retry_params = {**retry_params, 'seam_allowance_mm': retry_params['seam_allowance_mm']}
    if retry_params != {k: params.get(k) for k in retry_params}:
        attempts.append((retry_params, 'retry defaults'))
    last_error = None
    for attempt_no, (use_params, source) in enumerate(attempts, 1):
        record['attempts'] = attempt_no
        try:
            doc = build_layer(piece, observed, use_params)
        except Exception as exc:
            last_error = exc
            continue
        report = validate(doc)
        qc = qc_pattern(doc)
        knowledge = validate_against_knowledge(doc, report, fabric, retrieved, params=use_params)
        record['validation'] = knowledge
        record['qc'] = {'status': qc['status'],
                        'checks': [{'id': c['id'], 'status': c['status']} for c in qc['checks']]}
        if report.get('status') == 'PASS' and qc['status'] == 'PASS' and knowledge['status'] == 'PASS':
            stage = edna_stage_validation(qc, citations_of(retrieved), connector=eff_connector)
            doc['qc'] = qc
            doc['stage_validation'] = stage
            record['stage_validation'] = stage
            record['parameters'] = doc.get('parameters') or {}
            record['decisions'] = {**{k: use_params[k] for k in use_params
                                       if k in ('chest_ease_mm', 'scye_depth_extra_mm', 'sleeve_cap_ease_ratio',
                                                'seam_allowance_mm', 'hem_allowance_mm', 'collar_overlap_mm')},
                                   'source': source}
            try:
                from fitme.contracts.trace import emit as _trace_emit
                _retry = source == 'retry defaults'
                _trace_emit('pattern', 'draft_layer', step='pattern_drafting',
                            status='fallback' if _retry else 'passed',
                            mode='rules_fallback' if _retry else 'drafted',
                            metrics={'garment_type': garment_type, 'fabric': fabric,
                                     'attempts': attempt_no, 'qc_status': qc['status'],
                                     'stage_validation_status': stage.get('status'),
                                     'pieces': len(doc.get('pieces') or [])},
                            citations=citations_of(retrieved),
                            inputs={'piece': {k: piece.get(k) for k in ('kind', 'name', 'fabric', 'fit', 'sleeve')},
                                    'params': record['decisions']},
                            outputs={'pieces': [p.get('id') for p in doc.get('pieces') or []]})
            except Exception:
                pass
            doc.setdefault('provenance', {})['rag_agent'] = record
            doc['provenance'].setdefault('assumptions', []).append(
                'Drafted through the verified pattern-first loop: corpus retrieval, bounded '
                'scalar parameters, deterministic numbered draft, qc_pattern, then Edna '
                'stage validation (post-check only) — recorded in provenance.rag_agent.')
            return doc
        last_error = ValueError(f"validation failed: pattern_first={report.get('status')} "
                                f"qc={qc['status']} rag={knowledge['status']}")
    raise ValueError(f'RAG-agent drafting failed for {name}: {last_error}')
