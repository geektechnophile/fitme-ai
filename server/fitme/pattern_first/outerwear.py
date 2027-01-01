"""Experimental measurement-driven jacket/outerwear block; independent of the 3D mesh.

A basic hip-length jacket block (front, back, set-in sleeve, collar band)
drafted from body measurements with jacket ease over a shirt. Lapels,
facings, the front opening, buttons/zipper, pockets and lining are NOT
drafted here — see the provenance assumptions in every generated document.
This is a planning draft, not a verified pattern or representation of a
simulated outfit. Construction, markings, offsets and measurements require
sample fitting.
"""
from __future__ import annotations
import hashlib
import json
import math
from . import SCHEMA_ID, DRAFT_STATUS
from .shirt import BASELINE, BOUNDS, DEFAULTS, cubic, fraction_at_length, line, piece, rectangle, seam
from .validate import edge_length, validate

# Jacket ease over a shirt layer (mm added to the quarter-girth width).
WIDTH_EASE_MM = 55.0
ARMHOLE_EXTRA_MM = 15.0
LENGTH_FACTOR = 1.75  # illustrative hip length from body back length


def draft(measurements, garment_name='Jacket', sleeve='long', fabric='wool', ease_extra_mm=0.0, seam_allowance_mm=10.0):
    """Measurements dict maps name to {value_mm, source}; missing inputs use M examples.

    ease_extra_mm (0-60) widens the jacket baseline; seam_allowance_mm (4-20)
    is stamped on every piece. Both are bounded agent-selectable parameters
    (see fitme.pattern_first.rag_draft); geometry is unchanged otherwise."""
    if not (0 <= ease_extra_mm <= 60):
        raise ValueError('ease_extra_mm outside supported draft range')
    if not (4 <= seam_allowance_mm <= 20):
        raise ValueError('seam_allowance_mm outside supported draft range')
    values = {}
    provenance = {}
    for key, default in DEFAULTS.items():
        raw = measurements.get(key, {})
        value = raw.get('value_mm') if isinstance(raw, dict) else None
        if value is None:
            value, src = default, BASELINE
        else:
            src = raw.get('source', 'recorded_unverified')
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not BOUNDS[key][0] <= value <= BOUNDS[key][1]:
            raise ValueError(f'{key}: measurement is outside supported draft range')
        values[key] = float(value)
        provenance[key] = {'value_mm': float(value), 'source': str(src)}
    chest, waist, hip = (values[k] for k in ('chest', 'waist', 'hip'))
    width = max(chest, waist, hip) / 4 + WIDTH_EASE_MM + float(ease_extra_mm)
    shoulder = values['shoulder_width'] / 2
    neck_w = min(90, max(65, values['neck'] / 5))
    neck_f, neck_b, drop = 115.0, 30.0, 25.0
    depth = values['armhole_depth'] + ARMHOLE_EXTRA_MM
    length = values['back_length'] * LENGTH_FACTOR
    sleeve_length = values['sleeve_length']
    bicep = values['bicep'] + 90
    cuff = values['wrist'] + 60
    if not (shoulder > neck_w + 25 and width > shoulder + 10 and depth > 140 and length > depth + 120 and (sleeve == 'none' or bicep > cuff + 20)):
        raise ValueError('measurements cannot produce the supported basic jacket block')

    def armhole(edge_id):
        return cubic(edge_id, (width, depth), (width - 30, depth - 45), (shoulder + 30, drop + 40), (shoulder, drop))

    front_arm = armhole('front_armhole')
    back_arm = armhole('back_armhole')
    arm_length = edge_length(front_arm)
    front_neck = cubic('front_neckline', (neck_w, 0), (neck_w * .5, 0), (0, neck_f * .65), (0, neck_f))
    back_neck = cubic('back_neckline', (neck_w, 0), (neck_w * .45, 0), (0, neck_b * .8), (0, neck_b))
    front = piece('Front', [line('center_front', (0, neck_f), (0, length)), line('hem_width', (0, length), (width, length)),
                            line('side_seam', (width, length), (width, depth)), front_arm,
                            line('shoulder_width', (shoulder, drop), (neck_w, 0)), front_neck],
                  2, ((width * .45, depth), (width * .45, length - 20)), mirror=True,
                  notches=[{'edge': 'front_armhole', 'fraction': fraction_at_length(front_arm, arm_length / 2)},
                           {'edge': 'shoulder_width', 'fraction': .5}])
    back = piece('Back', [line('center_fold', (0, neck_b), (0, length)), line('hem_width', (0, length), (width, length)),
                          line('side_seam', (width, length), (width, depth)), back_arm,
                          line('shoulder_width', (shoulder, drop), (neck_w, 0)), back_neck],
                 1, ((width * .45, depth), (width * .45, length - 20)), fold=True,
                 notches=[{'edge': 'back_armhole', 'fraction': fraction_at_length(back_arm, arm_length / 2)},
                          {'edge': 'shoulder_width', 'fraction': .5}])
    pieces = [front, back]
    seams = [seam('shoulder', [('front', 'shoulder_width')], [('back', 'shoulder_width')]),
             seam('side', [('front', 'side_seam')], [('back', 'side_seam')])]
    if sleeve != 'none':
        # Symmetric cap: solve for the cap rise from exact numerical Bezier lengths
        # (same construction as the shirt block, with jacket ease).
        def cap(h):
            left = cubic('sleeve_cap_back', (0, h), (.10 * bicep, h), (.25 * bicep, 0), (.5 * bicep, 0))
            right = cubic('sleeve_cap_front', (.5 * bicep, 0), (.75 * bicep, 0), (.90 * bicep, h), (bicep, h))
            return left, right

        target = 2 * arm_length + 20.
        low, high = 1., min(350., sleeve_length - 100.)
        if not (low < high and 2 * edge_length(cap(low)[0]) <= target <= 2 * edge_length(cap(high)[0])):
            raise ValueError('sleeve cap cannot match the armholes within supported dimensions')
        for _ in range(48):
            mid = (low + high) / 2
            if 2 * edge_length(cap(mid)[0]) < target:
                low = mid
            else:
                high = mid
        cap_height = (low + high) / 2
        cap_back, cap_front = cap(cap_height)
        x1 = (bicep - cuff) / 2
        x2 = x1 + cuff
        sleeve_piece = piece('Sleeve', [cap_front, line('sleeve_side_right', (bicep, cap_height), (x2, sleeve_length)),
                                        line('cuff_width', (x2, sleeve_length), (x1, sleeve_length)),
                                        line('sleeve_side_left', (x1, sleeve_length), (0, cap_height)), cap_back],
                             2, ((bicep / 2, 35), (bicep / 2, sleeve_length - 20)), mirror=True,
                             notches=[{'edge': 'sleeve_cap_front', 'fraction': fraction_at_length(cap_front, edge_length(cap_front) / 2)},
                                      {'edge': 'sleeve_cap_back', 'fraction': fraction_at_length(cap_back, edge_length(cap_back) / 2)}])
        pieces.append(sleeve_piece)
        seams += [seam('sleeve_front', [('sleeve', 'sleeve_cap_front')], [('front', 'front_armhole')], 'ease', 1, 1.10),
                  seam('sleeve_back', [('sleeve', 'sleeve_cap_back')], [('back', 'back_armhole')], 'ease', 1, 1.10)]
    collar_len = edge_length(front_neck) + edge_length(back_neck) + 40
    pieces.append(rectangle('Collar band', collar_len, 45, 1))
    data = {'schema': SCHEMA_ID, 'status': DRAFT_STATUS,
            'metadata': {'garment_id': str(garment_name)[:120], 'category': 'outerwear', 'archetype_block': 'experimental_outerwear',
                         'base_size': 'individual inputs / M baseline when missing', 'revision_id': 'experimental-outerwear-v1', 'unit': 'mm',
                         'fabric_map': {'main': str(fabric)[:60] or 'wool', 'rib': None, 'lining': None, 'interfacing': None}},
            'pieces': pieces, 'seam_graph': seams,
            'poms': [{'id': 'chest_body', 'base_mm': chest, 'method': 'Input body circumference; see provenance', 'tolerance_mm': 10},
                     {'id': 'jacket_length', 'base_mm': length, 'method': 'Illustrative 1.75 x body back length; not a measured finished target', 'tolerance_mm': 10},
                     {'id': 'sleeve_length', 'base_mm': sleeve_length, 'method': 'Input sleeve length; not yet physically verified', 'tolerance_mm': 10}],
            'grade_rules': {}, 'provenance': {'measurements': provenance, 'baseline_source': BASELINE,
            'assumptions': ['Independent experimental jacket block; the fitted 3D garment is not made from this pattern.',
              'M defaults are illustrative, not verified sizing; substitute observed body measurements.',
              'Lapels, facings, front opening, buttons/zipper, pockets, vents and lining are not drafted; the front is a half-front piece to be mirrored.',
              'The collar is a simple band preliminary draft; its construction and interfacing are not validated.',
              'No physical fit, production approval, grade rules, fabric shrinkage or seam allowance method has been verified.']}}
    data['metadata']['fabric_map']['main'] = str(fabric)[:60] or 'wool'
    for _p in data['pieces']:
        _p['seam_allowance_mm'] = float(seam_allowance_mm)
    data['provenance']['draft_parameters'] = {'ease_extra_mm': float(ease_extra_mm), 'seam_allowance_mm': float(seam_allowance_mm)}
    report = validate(data)
    if report['status'] != 'PASS':
        raise ValueError('jacket draft failed geometric/seam validation: ' + json.dumps(report, ensure_ascii=False))
    data['metadata']['revision_id'] = 'outerwear-' + hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:12]
    return data
