"""Deterministic numbered-construction draft engine.

Implements the reference block construction purely from
``avatar_measurements + bounded_parameters`` — no corpus text, no LLM,
no mesh geometry ever enters the math:

- Bodice points ``0–18`` (front 0–9, back 10–18; see ``construction``
  in the emitted document for the exact coordinates),
- Sleeve points ``0–9`` (cap height solved by bisection so the total
  cap length equals the armhole lengths × ``sleeve_cap_ease_ratio``).

Emits a pattern-first document (the ``pattern_ir`` shape) fresh on every
call. The same inputs always produce byte-identical geometry; the
document is validated with the pattern-first validator before return
and raises ``ValueError`` otherwise. Drafted pieces: front, back,
sleeve, collar stand, collar, cuffs. Yoke, placket and pocket are not
drafted by this engine and are declared as such in provenance.
"""
from __future__ import annotations

import hashlib
import json
import math

from . import SCHEMA_ID, DRAFT_STATUS
from .params import bounds_for, fabric_structure, table_defaults, PARAM_KEYS
from .shirt import BASELINE, BOUNDS, DEFAULTS, cubic, fraction_at_length, line, piece, rectangle, seam
from .validate import edge_length, validate, _point

ENGINE_ID = 'numbered_bodice_sleeve_v1'

# Per-garment-type block constants (house knowledge; see knowledge/*.md).
TYPE_BLOCK = {
    'shirt': {'baseline_ease_mm': 30, 'length_factor': 1.6, 'scye_base_mm': 0,
              'front_neck_depth_mm': 85, 'category': 'shirt'},
    'jacket': {'baseline_ease_mm': 55, 'length_factor': 1.75, 'scye_base_mm': 15,
               'front_neck_depth_mm': 85, 'category': 'jacket'},
    'sweatshirt': {'baseline_ease_mm': 45, 'length_factor': 1.55, 'scye_base_mm': 10,
                   'front_neck_depth_mm': 40, 'category': 'sweatshirt'},
}


def _clamp(value, bounds):
    return max(bounds[0], min(bounds[1], value))


def _measurements(measurements):
    values, provenance = {}, {}
    for key, default in DEFAULTS.items():
        raw = (measurements or {}).get(key, {})
        value = raw.get('value_mm') if isinstance(raw, dict) else None
        if value is None:
            value, src = default, BASELINE
        else:
            src = raw.get('source', 'recorded_unverified')
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or not BOUNDS[key][0] <= value <= BOUNDS[key][1]:
            raise ValueError(f'{key}: measurement is outside supported draft range')
        values[key] = float(value)
        provenance[key] = {'value_mm': float(value), 'source': str(src)}
    return values, provenance


def _params(params, garment_type, fabric):
    """Bounded parameters, clamped again here (defence in depth)."""
    structure = fabric_structure(fabric)
    defaults, _ = table_defaults(garment_type, 'regular', fabric)
    bounds = bounds_for(structure, fabric)
    merged = {}
    for key in PARAM_KEYS:
        value = (params or {}).get(key, defaults[key])
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            value = defaults[key]
        merged[key] = _clamp(float(value), bounds[key])
    merged['ease_extra_mm'] = merged['chest_ease_mm']
    merged['sleeve_cap_ease_range'] = list(bounds['sleeve_cap_ease_ratio'])
    merged['fabric_structure'] = structure
    return merged


def draft(measurements, params, garment_name='Shirt', garment_type='shirt', fabric='cotton'):
    """Draft one garment layer as pattern_ir from measurements + bounded params."""
    garment_type = str(garment_type or 'shirt').lower()
    if garment_type not in TYPE_BLOCK:
        raise ValueError(f'no numbered block for garment_type {garment_type!r}')
    block = TYPE_BLOCK[garment_type]
    fabric = str(fabric or 'cotton').lower()
    pars = _params(params, garment_type, fabric)
    values, provenance = _measurements(measurements)
    chest, waist, hip = (values[k] for k in ('chest', 'waist', 'hip'))
    width = max(chest, waist, hip) / 4 + block['baseline_ease_mm'] + pars['chest_ease_mm']
    shoulder = values['shoulder_width'] / 2
    neck_w = min(90, max(65, values['neck'] / 5))
    front_neck_depth = float(block['front_neck_depth_mm'])
    back_neck_depth = 25.0
    drop = 25.0
    depth = values['armhole_depth'] + block['scye_base_mm'] + pars['scye_depth_extra_mm']
    length = values['back_length'] * block['length_factor']
    sleeve_length = values['sleeve_length']
    bicep = values['bicep'] + 70
    cuff_w = values['wrist'] + 45
    if not (shoulder > neck_w + 25 and width > shoulder + 10 and depth > 125
            and length > depth + 100 and bicep > cuff_w + 20):
        raise ValueError('measurements cannot produce the supported numbered block')
    waist_y = depth + (length - depth) * 0.42
    side_notch_y = depth + (length - depth) * 0.25
    back_ref_y = depth * 0.45

    # --- armholes (trued curves, same house shapes as the shirt block) ---
    front_arm = cubic('front_armhole', (width, depth), (width - 70, depth - 15),
                      (shoulder + 14, drop + 60), (shoulder, drop))
    back_arm_full = cubic('back_armhole', (width, depth), (width - 8, depth - 70),
                          (shoulder + 45, drop + 25), (shoulder, drop))
    back_arm = cubic('back_armhole', (shoulder, drop), (shoulder + 45, drop + 25),
                     (width - 8, depth - 70), (width, depth))
    front_neck = cubic('front_neckline', (neck_w, 0), (neck_w * .5, 0),
                       (0, front_neck_depth * .65), (0, front_neck_depth))
    back_neck = cubic('back_neckline', (0, back_neck_depth), (0, back_neck_depth * .8),
                      (neck_w * .45, 0), (neck_w, 0))
    arm_len = edge_length(front_arm)
    back_arm_len = edge_length(back_arm)

    # --- sleeve cap: solve height for the bounded ease ratio ---
    def cap(h):
        cap_back = cubic('sleeve_cap_back', (0, h), (.10 * bicep, h * .8),
                         (.36 * bicep, h * .2), (.5 * bicep, 0))
        cap_front = cubic('sleeve_cap_front', (.5 * bicep, 0), (.70 * bicep, h * .4),
                          (.92 * bicep, h * .88), (bicep, h))
        return cap_back, cap_front

    target = (arm_len + back_arm_len) * pars['sleeve_cap_ease_ratio']
    low, high = 1.0, min(350.0, sleeve_length - 100.0)
    if high <= low or not (edge_length(cap(low)[0]) + edge_length(cap(low)[1]) <= target
                           <= edge_length(cap(high)[0]) + edge_length(cap(high)[1])):
        raise ValueError('sleeve cap cannot match the armholes within supported dimensions')
    for _ in range(48):
        mid = (low + high) / 2
        if edge_length(cap(mid)[0]) + edge_length(cap(mid)[1]) < target:
            low = mid
        else:
            high = mid
    cap_height = (low + high) / 2
    cap_back, cap_front = cap(cap_height)
    cap_back_len, cap_front_len = edge_length(cap_back), edge_length(cap_front)
    x1 = (bicep - cuff_w) / 2
    x2 = x1 + cuff_w

    # --- numbered construction points (the emitted reference block) ---
    def at(edge, length_fraction):
        t = fraction_at_length(edge, edge_length(edge) * length_fraction)
        return t, [round(float(v), 3) for v in _point(edge, t)]

    t_front_half, p3 = at(front_arm, 0.5)
    t_back_half, p13 = at(back_arm, 0.5)
    t_back_38, p14 = at(back_arm, 0.38)
    t_back_62 = fraction_at_length(back_arm, back_arm_len * 0.62)
    t_capf_half, p5 = at(cap_front, 0.5)
    t_capb_half, p6 = at(cap_back, 0.5)
    _, p7 = at(cap_front, 0.38)
    _, p8 = at(cap_back, 0.62)
    bodice_points = {
        '0': [0, front_neck_depth], '1': [neck_w, 0], '2': [shoulder, drop],
        '3': p3, '4': [width, depth], '5': [width, waist_y], '6': [width, length],
        '7': [0, length], '8': [0, waist_y], '9': [width, side_notch_y],
        '10': [0, back_neck_depth], '11': [neck_w, 0], '12': [shoulder, drop],
        '13': p13, '14': p14, '15': [width, depth], '16': [0, back_ref_y],
        '17': [0, waist_y], '18': [0, length],
    }
    sleeve_points = {
        '0': [bicep / 2, 0], '1': [bicep, cap_height], '2': [x2, sleeve_length],
        '3': [x1, sleeve_length], '4': [0, cap_height], '5': p5, '6': p6,
        '7': p7, '8': p8, '9': [bicep / 2, sleeve_length],
    }

    # Button positions are front markings only (the placket piece itself is
    # not drafted by this engine): 85 mm spacing from below the neckline.
    _button_ticks = []
    _tick_y = front_neck_depth + 40.0
    while _tick_y < length - 30.0:
        _button_ticks.append(_tick_y)
        _tick_y += 85.0

    front = piece(
        'Front',
        [line('center_front', (0, front_neck_depth), (0, length)),
         line('hem_width', (0, length), (width, length)),
         line('side_seam', (width, length), (width, depth)),
         front_arm,
         line('shoulder_width', (shoulder, drop), (neck_w, 0)),
         front_neck],
        2, ((width * .45, depth), (width * .45, length - 20)), mirror=True,
        notches=[{'edge': 'front_armhole', 'fraction': 1.0},
                 {'edge': 'front_armhole', 'fraction': t_front_half},
                 {'edge': 'shoulder_width', 'fraction': .5},
                 {'edge': 'center_front', 'fraction': .03}],
        internal=[line(f'button_tick_{i}', (0, _ty), (45, _ty))
                  for i, _ty in enumerate(_button_ticks, 1)])
    back = piece(
        'Back',
        [line('center_fold', (0, length), (0, back_neck_depth)),
         back_neck,
         line('shoulder_width', (neck_w, 0), (shoulder, drop)),
         back_arm,
         line('side_seam', (width, depth), (width, length)),
         line('hem_width', (width, length), (0, length))],
        1, ((width * .45, depth), (width * .45, length - 20)), fold=True,
        notches=[{'edge': 'back_armhole', 'fraction': t_back_38},
                 {'edge': 'back_armhole', 'fraction': t_back_62},
                 {'edge': 'shoulder_width', 'fraction': .5},
                 {'edge': 'center_fold', 'fraction': (length - back_ref_y) / (length - back_neck_depth)}])
    sleeve = piece(
        'Sleeve',
        [cap_back, cap_front,
         line('sleeve_side_right', (bicep, cap_height), (x2, sleeve_length)),
         line('cuff_width', (x2, sleeve_length), (x1, sleeve_length)),
         line('sleeve_side_left', (x1, sleeve_length), (0, cap_height))],
        2, ((bicep / 2, 35), (bicep / 2, sleeve_length - 20)), mirror=True,
        notches=[{'edge': 'sleeve_cap_front', 'fraction': 0.0},
                 {'edge': 'sleeve_cap_front', 'fraction': t_capf_half},
                 {'edge': 'sleeve_cap_back', 'fraction': fraction_at_length(cap_back, cap_back_len * .38)},
                 {'edge': 'sleeve_cap_back', 'fraction': fraction_at_length(cap_back, cap_back_len * .62)}],
        internal=[line('cuff_placket_slash', (bicep / 2, sleeve_length - 95), (bicep / 2, sleeve_length))])
    stand_len = edge_length(front_neck) + edge_length(back_neck) + pars['collar_overlap_mm']
    stand = rectangle('Collar stand', stand_len, 38, 2)
    collar = piece('Collar', [line('neck_edge', (0, 0), (stand_len, 0)),
                              line('tip_right', (stand_len, 0), (stand_len + 20, 70)),
                              line('outer_edge', (stand_len + 20, 70), (-20, 70)),
                              line('tip_left', (-20, 70), (0, 0))],
                   2, ((stand_len / 2, 10), (stand_len / 2, 60)))
    cuffs = rectangle('Cuff', cuff_w + 30, 70, 2, mirror=True)
    stand['notches'] = [{'edge': 'top', 'fraction': .25}, {'edge': 'top', 'fraction': .5},
                        {'edge': 'top', 'fraction': .75}]
    collar['notches'] = [{'edge': 'neck_edge', 'fraction': .5}]
    cuffs['notches'] = [{'edge': 'top', 'fraction': .5}]

    ratio_lo, ratio_hi = pars['sleeve_cap_ease_range']
    seams = [
        seam('shoulder', [('front', 'shoulder_width')], [('back', 'shoulder_width')], 'flat', 1, 1, 1.0),
        seam('side', [('front', 'side_seam')], [('back', 'side_seam')], 'flat', 1, 1, 1.0),
        seam('sleeve_front', [('sleeve', 'sleeve_cap_front')], [('front', 'front_armhole')],
             'ease', ratio_lo, ratio_hi),
        seam('sleeve_back', [('sleeve', 'sleeve_cap_back')], [('back', 'back_armhole')],
             'ease', ratio_lo, ratio_hi),
    ]
    pieces = [front, back, sleeve, collar, stand, cuffs]
    for _p in pieces:
        _p['seam_allowance_mm'] = float(pars['seam_allowance_mm'])
    revision = 'ir-' + hashlib.sha256(json.dumps(
        {'values': values, 'pars': pars, 'type': garment_type}, sort_keys=True).encode()).hexdigest()[:12]
    doc = {
        'schema': SCHEMA_ID, 'status': DRAFT_STATUS,
        'metadata': {'garment_id': str(garment_name)[:120], 'category': block['category'],
                     'archetype_block': ENGINE_ID,
                     'base_size': 'individual inputs / M baseline when missing',
                     'revision_id': revision, 'unit': 'mm',
                     'fabric_map': {'main': fabric, 'rib': None, 'lining': None, 'interfacing': None}},
        'pieces': pieces, 'seam_graph': seams,
        'poms': [{'id': 'chest_body', 'base_mm': chest,
                  'method': 'Input body circumference; see provenance', 'tolerance_mm': 10},
                 {'id': 'garment_length', 'base_mm': length,
                  'method': f"Illustrative {block['length_factor']} × body back length; not a measured finished target",
                  'tolerance_mm': 10},
                 {'id': 'sleeve_length', 'base_mm': sleeve_length,
                  'method': 'Input sleeve length; not yet physically verified', 'tolerance_mm': 10},
                 {'id': 'armhole_depth', 'base_mm': depth,
                  'method': 'Body armhole depth + block scye base + bounded scye extra', 'tolerance_mm': 10}],
        'grade_rules': {},
        'provenance': {'measurements': provenance, 'baseline_source': BASELINE,
                       'engine': ENGINE_ID,
                       'draft_parameters': {k: pars[k] for k in PARAM_KEYS},
                       'allowance_table': {'seam_mm': pars['seam_allowance_mm'],
                                           'hem_mm': pars['hem_allowance_mm']},
                       'assumptions': [
                           'Numbered construction (bodice 0-18, sleeve 0-9) from avatar measurements + bounded parameters only.',
                           'Yoke, placket and pocket are not drafted by this engine; collar stand/collar/cuffs are preliminary. Button ticks are markings only (85 mm spacing, verify against the chosen button size).',
                           'No physical fit, production approval, grade rules or fabric shrinkage has been verified.']},
        'construction': {
            'method': 'numbered bodice 0-18 / sleeve 0-9, deterministic',
            'engine': ENGINE_ID,
            'bodice_points': {k: [round(float(x), 3) for x in v] for k, v in bodice_points.items()},
            'sleeve_points': {k: [round(float(x), 3) for x in v] for k, v in sleeve_points.items()},
        },
        'parameters': pars,
    }
    report = validate(doc)
    if report['status'] != 'PASS':
        raise ValueError('numbered draft failed geometric/seam validation: '
                         + json.dumps(report, ensure_ascii=False))
    return doc
