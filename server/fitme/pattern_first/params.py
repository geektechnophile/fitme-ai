"""Edna RAG — rules & bounded scalar parameters only.

Before any drafting, the drafting parameters for a garment layer are
retrieved for the exact key ``(garment_type, fit, fabric_structure)``:

1. corpus retrieval (the Edna store / injected retriever) over that key,
2. an optional Edna consult that may *choose* scalar values from the
   retrieved context, clamped per-key into closed bounds — Edna never
   returns coordinates, and unknown/non-numeric values are discarded,
3. deterministic per-key table defaults when Edna is unavailable.

The result is a flat dict of bounded scalars plus a provenance record
(citations, source, bounds). Geometry is never produced or altered here;
the deterministic draft engine consumes these numbers.
"""
from __future__ import annotations

import json
import logging
import re

logger = logging.getLogger(__name__)

# Fabric name -> structure class used as the RAG key. Anything unlisted is
# treated as a woven cloth (the conservative default for ease/allowance).
_FABRIC_STRUCTURE = {
    'cotton': 'woven', 'denim': 'woven', 'wool': 'woven', 'linen': 'woven',
    'polyester': 'woven', 'canvas': 'woven', 'tweed': 'woven', 'corduroy': 'woven',
    'satin': 'sheer', 'silk': 'sheer', 'chiffon': 'sheer', 'organza': 'sheer',
    'crepe': 'sheer', 'velvet': 'sheer',
    'jersey': 'knit', 'fleece': 'knit',
    'leather': 'leather',
}


def fabric_structure(fabric) -> str:
    return _FABRIC_STRUCTURE.get(str(fabric or 'cotton').lower(), 'woven')


# Per-structure bounds (closed intervals). Sleeve-cap ease is a length
# ratio (cap length / armhole length); the rest are millimetres.
STRUCTURE_BOUNDS = {
    'woven': {
        'chest_ease_mm': (0, 40),
        'scye_depth_extra_mm': (0, 25),
        'sleeve_cap_ease_ratio': (1.00, 1.10),
        'hem_allowance_mm': (20, 50),
        'collar_overlap_mm': (10, 30),
    },
    'sheer': {
        'chest_ease_mm': (0, 30),
        'scye_depth_extra_mm': (0, 20),
        'sleeve_cap_ease_ratio': (1.00, 1.06),
        'hem_allowance_mm': (15, 40),
        'collar_overlap_mm': (10, 25),
    },
    'knit': {
        'chest_ease_mm': (0, 45),
        'scye_depth_extra_mm': (0, 25),
        'sleeve_cap_ease_ratio': (0.98, 1.05),
        'hem_allowance_mm': (15, 40),
        'collar_overlap_mm': (10, 30),
    },
    'leather': {
        'chest_ease_mm': (0, 25),
        'scye_depth_extra_mm': (0, 15),
        'sleeve_cap_ease_ratio': (1.00, 1.03),
        'hem_allowance_mm': (10, 30),
        'collar_overlap_mm': (10, 25),
    },
}

FIT_CHEST_EASE_MM = {'skin': 0, 'slim': 0, 'regular': 10, 'relaxed': 20, 'oversized': 30}
STRUCTURE_DEFAULTS = {
    'woven': {'scye_depth_extra_mm': 0, 'sleeve_cap_ease_ratio': 1.05,
              'hem_allowance_mm': 35, 'collar_overlap_mm': 20},
    'sheer': {'scye_depth_extra_mm': 5, 'sleeve_cap_ease_ratio': 1.03,
              'hem_allowance_mm': 25, 'collar_overlap_mm': 15},
    'knit': {'scye_depth_extra_mm': 10, 'sleeve_cap_ease_ratio': 1.02,
             'hem_allowance_mm': 25, 'collar_overlap_mm': 20},
    'leather': {'scye_depth_extra_mm': 0, 'sleeve_cap_ease_ratio': 1.01,
                'hem_allowance_mm': 15, 'collar_overlap_mm': 15},
}

PARAM_KEYS = ('chest_ease_mm', 'scye_depth_extra_mm', 'sleeve_cap_ease_ratio',
              'seam_allowance_mm', 'hem_allowance_mm', 'collar_overlap_mm')


def _clamp(value, bounds):
    return max(bounds[0], min(bounds[1], value))


def bounds_for(structure, fabric):
    """Closed bounds for every scalar, seam allowance included (per fabric)."""
    from .rag_draft import FABRIC_SEAM_RANGE_MM, SEAM_RANGE
    bounds = dict(STRUCTURE_BOUNDS.get(structure, STRUCTURE_BOUNDS['woven']))
    bounds['seam_allowance_mm'] = FABRIC_SEAM_RANGE_MM.get(str(fabric or '').lower(), SEAM_RANGE)
    return bounds


def table_defaults(garment_type, fit, fabric):
    """Deterministic bounded defaults for the (type, fit, fabric) key."""
    from .rag_draft import FABRIC_SEAM_ALLOWANCE_MM
    structure = fabric_structure(fabric)
    params = {'chest_ease_mm': FIT_CHEST_EASE_MM.get(str(fit or 'regular').lower(), 10),
              'seam_allowance_mm': FABRIC_SEAM_ALLOWANCE_MM.get(str(fabric or 'cotton').lower(), 10)}
    params.update(STRUCTURE_DEFAULTS.get(structure, STRUCTURE_DEFAULTS['woven']))
    bounds = bounds_for(structure, fabric)
    return {k: _clamp(float(params[k]), bounds[k]) for k in PARAM_KEYS}, structure


def _parse_scalars(text, bounds):
    """Extract clamped scalars from an Edna reply; anything else is dropped."""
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
    picked = {}
    for key in PARAM_KEYS:
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            continue
        picked[key] = _clamp(float(value), bounds[key])
    return picked or None


def retrieve_bounded_parameters(garment_type, fit, fabric, *, retrieved=None,
                                retrieve_fn=None, connector=None):
    """Returns ``(params, record)``.

    ``params`` maps exactly ``PARAM_KEYS`` to bounded scalars (plus the
    derived ``ease_extra_mm`` alias and ``sleeve_cap_ease_range`` used by
    the QC). ``record`` carries the RAG key, citations and source; it
    contains no geometry. ``retrieved`` rows may be supplied by the
    caller (the rag_draft loop) or fetched here via rag_draft.retrieve.
    """
    garment_type = str(garment_type or 'shirt')
    fit = str(fit or 'regular').lower()
    fabric = str(fabric or 'cotton').lower()
    structure = fabric_structure(fabric)
    bounds = bounds_for(structure, fabric)
    defaults, _ = table_defaults(garment_type, fit, fabric)
    record = {'garment_type': garment_type, 'fit': fit, 'fabric': fabric,
              'fabric_structure': structure,
              'key': [garment_type, fit, structure],
              'bounds': {k: list(bounds[k]) for k in PARAM_KEYS},
              'retrieved': [], 'retrieve_note': '', 'source': 'fit/fabric/structure table'}
    rows = retrieved
    if rows is None:
        from .rag_draft import retrieve
        query = (f'{garment_type} pattern drafting parameters chest ease scye depth '
                 f'sleeve cap ease seam allowance hem allowance {fabric} {structure} '
                 f'fit {fit} grainline notches validation')
        try:
            rows, note = retrieve(query, retrieve_fn=retrieve_fn)
            record['retrieve_note'] = note
        except Exception as exc:  # retrieve() never raises, belt and braces
            rows, record['retrieve_note'] = [], f'{type(exc).__name__}: {exc}'
    record['retrieved'] = [{'slug': r.get('slug'), 'heading': r.get('heading'),
                            'similarity': r.get('similarity')} for r in rows or []]
    params = dict(defaults)
    if rows and connector is not None:
        chosen, summary = _edna_choose(garment_type, fit, fabric, structure, bounds, rows, connector)
        record['edna_summary'] = summary
        if chosen:
            params.update(chosen)
            record['source'] = 'edna (RAG-selected scalars, clamped)'
    params['ease_extra_mm'] = params['chest_ease_mm']  # legacy alias (quarter-girth ease)
    params['sleeve_cap_ease_range'] = list(bounds['sleeve_cap_ease_ratio'])
    try:
        from fitme.contracts.trace import emit as _trace_emit
        _trace_emit('edna_rag', 'retrieve_bounded_parameters', step='rag_retrieval',
                    status='passed',
                    mode='semantic' if record['source'].startswith('edna') else 'rules_fallback',
                    metrics={'garment_type': garment_type, 'fit': fit, 'fabric': fabric,
                             'fabric_structure': structure, 'source': record['source'],
                             'retrieved_rows': len(record['retrieved']),
                             'params': {k: params[k] for k in PARAM_KEYS}},
                    citations=[r.get('slug') for r in record['retrieved'] if r.get('slug')],
                    inputs={'key': record['key']})
    except Exception:
        pass
    return params, record


def _edna_choose(garment_type, fit, fabric, structure, bounds, retrieved, connector):
    context = '\n'.join(f"(doc {r.get('slug')} §{r.get('heading')}) {str(r.get('content') or '')[:500]}"
                        for r in retrieved[:4])
    ranges = ', '.join(f'{k} {bounds[k][0]}..{bounds[k][1]}' for k in PARAM_KEYS)
    prompt = (
        'You are Edna, the pattern maker (2D pattern drafting, stage 2). '
        f'For garment_type={garment_type}, fit={fit}, fabric={fabric} '
        f'(fabric_structure={structure}), choose drafting parameters using ONLY the '
        f'retrieved knowledge context below. Allowed scalar ranges: {ranges}. '
        'Reply with JSON only, keys exactly: ' + ', '.join(PARAM_KEYS) +
        ', plus "summary" (one sentence). Never return coordinates or geometry.\n'
        f'Knowledge context:\n{context}')
    try:
        text = connector.chat_sync(prompt, [], timeout=8.0)
    except Exception as exc:
        return None, f'{type(exc).__name__}: {exc}'
    picked = _parse_scalars(text, bounds)
    if picked is None:
        return None, 'Edna reply had no usable scalar JSON'
    return picked, str(text)[:300]
