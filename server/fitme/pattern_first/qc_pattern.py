"""Deterministic QC over pattern_ir (``qc_pattern``) + Edna post-check.

``qc_pattern`` verifies the math directly on the pattern_ir document:
closed curves, straight-seam match ≤ 1.0 mm, sleeve-cap ease inside the
fabric-structure range, front/back neckline vs collar, notch bijection,
and grainline angle. It is pure and deterministic: same IR in, same
report out, no corpus, no LLM, no mesh.

``edna_stage_validation`` runs ONLY after the math passes. Edna reviews
the QC evidence and corpus citations and may *hold* the pattern for
human review (``needs_review``); it can never override a failed
geometric check — a QC failure returns ``blocked_by_qc`` without Edna
being consulted at all.
"""
from __future__ import annotations

import json
import math
import re

from .validate import validate as _validate_doc, edge_length, _point

STRAIGHT_SEAM_TOLERANCE_MM = 1.0
NOTCH_FRACTION_TOLERANCE = 0.02
GRAINLINE_MAX_DEVIATION_DEG = 2.0


def _check(cid, ok, detail, **extra):
    entry = {'id': cid, 'status': 'PASS' if ok else 'FAIL', 'detail': detail}
    entry.update(extra)
    return entry


def _edge_map(doc):
    edges = {}
    for piece in doc.get('pieces') or []:
        for edge in piece.get('seamline') or []:
            edges[(piece.get('id'), edge.get('id'))] = edge
    return edges


def _length_position(edge, t, steps=64):
    """Arc-length fraction at parameter t (notches store t, QC compares lengths)."""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    points = [_point(edge, t * i / steps) for i in range(steps + 1)]
    partial = sum(math.dist(points[i], points[i + 1]) for i in range(steps))
    total = edge_length(edge)
    return partial / total if total > 0 else 0.0


def is_verified(doc) -> bool:
    """True when the IR passed qc_pattern and Edna did not hold it."""
    if not isinstance(doc, dict):
        return False
    qc = doc.get('qc') or {}
    if qc.get('status') != 'PASS':
        return False
    stage = doc.get('stage_validation') or {}
    if stage.get('status') in ('hold', 'needs_review', 'blocked_by_qc'):
        return False
    return True


def qc_pattern(doc):
    """Deterministic QC report over a pattern_ir document."""
    checks = []
    measured = {}
    base = _validate_doc(doc) if isinstance(doc, dict) else {'status': 'FAIL'}
    checks.append(_check('schema_and_seam_graph', base.get('status') == 'PASS',
                         f"pattern-first validator status: {base.get('status')}"))
    if not isinstance(doc, dict) or not doc.get('pieces'):
        checks.append(_check('closed_curves', False, 'pattern_ir has no pieces'))
        return {'status': 'FAIL', 'checks': checks, 'measured': measured}
    edges = _edge_map(doc)

    # Closed curves: consecutive edge joints must meet.
    max_gap = 0.0
    for piece in doc['pieces']:
        seamline = piece.get('seamline') or []
        for i, edge in enumerate(seamline):
            nxt = seamline[(i + 1) % len(seamline)]
            max_gap = max(max_gap, math.dist(edge['end'], nxt['start']))
    measured['max_joint_gap_mm'] = round(max_gap, 6)
    checks.append(_check('closed_curves', max_gap <= 1e-6,
                         f'maximum seamline joint gap {max_gap:.6f} mm', value_mm=round(max_gap, 6)))

    # Straight-seam match ≤ 1.0 mm (flat seams only).
    seam_rows = {s.get('id'): s for s in base.get('seams') or []}
    worst, worst_id = 0.0, None
    for seam in doc.get('seam_graph') or []:
        if seam.get('seam_type') != 'flat':
            continue
        row = seam_rows.get(seam.get('id')) or {}
        diff = abs((row.get('length_a_mm') or 0) - (row.get('length_b_mm') or 0))
        if diff > worst:
            worst, worst_id = diff, seam.get('id')
    measured['straight_seam_max_diff_mm'] = round(worst, 4)
    checks.append(_check('straight_seam_match', worst <= STRAIGHT_SEAM_TOLERANCE_MM,
                         f'worst straight-seam difference {worst:.4f} mm at {worst_id}',
                         value_mm=round(worst, 4)))

    # Sleeve-cap ease inside the fabric-structure range.
    params = doc.get('parameters') or {}
    ratio_range = params.get('sleeve_cap_ease_range') or [1.0, 1.10]
    ratios = {}
    ease_ok = True
    for seam in doc.get('seam_graph') or []:
        if seam.get('seam_type') != 'ease':
            continue
        ratio = (seam_rows.get(seam.get('id')) or {}).get('ratio_a_over_b')
        ratios[seam.get('id')] = None if ratio is None else round(ratio, 4)
        if ratio is None or not (ratio_range[0] <= ratio <= ratio_range[1]):
            ease_ok = False
    if not ratios:
        ease_ok = False
    measured['sleeve_cap_ease_ratios'] = ratios
    checks.append(_check('sleeve_cap_ease_in_fabric_range', ease_ok,
                         f'cap ease ratios {ratios} within {ratio_range} '
                         f"({params.get('fabric_structure', 'structure')} structure)",
                         ranges=dict(ratios)))

    # Front/back neckline vs collar stand + collar neck edge.
    def _len(piece_id, edge_id):
        edge = edges.get((piece_id, edge_id))
        return edge_length(edge) if edge else None

    front_neck = _len('front', 'front_neckline')
    back_neck = _len('back', 'back_neckline')
    stand_len = _len('collar_stand', 'top')
    collar_len = _len('collar', 'neck_edge')
    overlap = float(params.get('collar_overlap_mm') or 20)
    neck_ok = None not in (front_neck, back_neck, stand_len, collar_len) and (
        -1.0 <= stand_len - (front_neck + back_neck) <= overlap + 1.0
        and abs(collar_len - stand_len) <= 1.0)
    measured['neckline_vs_collar'] = {
        'front_neck_mm': None if front_neck is None else round(front_neck, 3),
        'back_neck_mm': None if back_neck is None else round(back_neck, 3),
        'collar_stand_mm': None if stand_len is None else round(stand_len, 3),
        'collar_neck_edge_mm': None if collar_len is None else round(collar_len, 3)}
    checks.append(_check('neckline_vs_collar', bool(neck_ok),
                         f"stand {stand_len} vs front+back neck "
                         f"{(front_neck or 0) + (back_neck or 0)} (overlap allowed {overlap} mm); "
                         f"collar neck edge {collar_len}"))

    # Notch bijection over seam-graph pairings (direct or complemented
    # length positions, since paired edges may run in opposite directions).
    notches = {}
    for piece in doc['pieces']:
        for notch in piece.get('notches') or []:
            key = (piece.get('id'), notch.get('edge'))
            edge = edges.get(key)
            if edge is None:
                continue
            notches.setdefault(key, []).append(_length_position(edge, float(notch.get('fraction', 0))))
    def _positions(refs):
        out = []
        for ref in refs:
            out.extend(notches.get((ref.get('piece'), ref.get('edge')), []))
        return sorted(out)

    def _match(a, b):
        if len(a) != len(b):
            return False
        if not a:
            return True
        direct = max(abs(x - y) for x, y in zip(a, b))
        complemented = sorted(1 - y for y in b)
        complement = max(abs(x - y) for x, y in zip(a, complemented))
        return min(direct, complement) <= NOTCH_FRACTION_TOLERANCE

    notch_problems = []
    for seam in doc.get('seam_graph') or []:
        a = _positions(seam.get('edge_a') or [])
        b = _positions(seam.get('edge_b') or [])
        if not _match(a, b):
            notch_problems.append(f"{seam.get('id')}: {a} vs {b}")
    # Collar stand top mates the collar neck edge (centre notch).
    if ('collar_stand', 'top') in notches and ('collar', 'neck_edge') in notches:
        if not _match(notches[('collar_stand', 'top')], notches[('collar', 'neck_edge')]):
            # Stand carries .25/.75 reference notches the collar does not;
            # bijection is judged on the mating centre notch only.
            if not any(abs(p - 0.5) <= NOTCH_FRACTION_TOLERANCE
                       for p in notches[('collar', 'neck_edge')]):
                notch_problems.append('collar centre notch missing')
    measured['notch_problems'] = notch_problems
    checks.append(_check('notch_bijection', not notch_problems,
                         '; '.join(notch_problems) or 'every seam-paired notch has exactly one mate'))

    # Grainline angle on the main pieces (deviation from vertical warp).
    angles = {}
    for piece in doc['pieces']:
        if piece.get('id') not in ('front', 'back', 'sleeve'):
            continue
        (ax, ay), (bx, by) = piece['grainline']
        angle = abs(math.degrees(math.atan2(abs(bx - ax), abs(by - ay) or 1e-12)))
        angles[piece.get('id')] = round(angle, 3)
    measured['grainline_deviation_deg'] = angles
    checks.append(_check('grainline_angle', bool(angles) and all(v <= GRAINLINE_MAX_DEVIATION_DEG for v in angles.values()),
                         f'grainline deviation from warp: {angles} (max {GRAINLINE_MAX_DEVIATION_DEG}°)'))

    status = 'PASS' if all(c['status'] == 'PASS' for c in checks) else 'FAIL'
    return {'status': status, 'checks': checks, 'measured': measured}


def edna_stage_validation(qc, citations, *, connector=None):
    """Post-check only: Edna may hold a QC-passing pattern, never pass a failing one."""
    record = {'called': False, 'status': 'blocked_by_qc', 'summary': '', 'citations': list(citations or [])}
    if not isinstance(qc, dict) or qc.get('status') != 'PASS':
        record['summary'] = 'deterministic QC did not pass; Edna stage validation not consulted'
        return record
    record['status'] = 'pass'
    if connector is None:
        record['summary'] = 'Edna unavailable; deterministic QC evidence stands'
        return record
    evidence = {'qc_status': qc.get('status'),
                'checks': [{'id': c.get('id'), 'status': c.get('status'), 'detail': c.get('detail')} for c in qc.get('checks') or []],
                'measured': qc.get('measured') or {}}
    prompt = (
        'You are Edna, reviewing a finished 2D pattern draft (stage validation, post-check only). '
        'The deterministic geometric QC below has PASSed. Review the evidence and the corpus '
        'citations; you may HOLD the pattern for human review if the evidence or citations look '
        'wrong, but you cannot change any geometry or parameters. '
        'Reply with JSON only: {"verdict": "release" or "hold", "summary": "..."}.\n'
        f'QC evidence: {json.dumps(evidence)[:2000]}\nCitations: {json.dumps(list(citations or []))[:500]}')
    try:
        record['called'] = True
        text = connector.chat_sync(prompt, [], timeout=8.0)
    except Exception as exc:
        record['summary'] = f'Edna unavailable ({type(exc).__name__}: {exc}); deterministic QC evidence stands'
        return record
    verdict = None
    match = re.search(r'\{.*\}', text if isinstance(text, str) else '', re.S)
    if match:
        try:
            data = json.loads(match.group(0))
            if isinstance(data, dict) and data.get('verdict') in ('release', 'hold'):
                verdict = data['verdict']
                record['summary'] = str(data.get('summary') or '')[:300]
        except Exception:
            verdict = None
    if verdict == 'hold':
        record['status'] = 'needs_review'
        record['summary'] = record['summary'] or 'Edna held the pattern for human review'
    elif verdict == 'release':
        record['status'] = 'pass'
    else:
        record['summary'] = 'Edna reply had no usable verdict; deterministic QC evidence stands'
    return record
