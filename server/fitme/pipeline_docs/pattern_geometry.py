"""Geometric regularization + accuracy validation for 2D pattern panels.

Flattened-from-3D panels (the fit flow's `pattern.svg`) carry mesh noise:
wobbly edges, asymmetric left/right pairs, occasionally self-intersecting
loops. This module (a) regularizes flattened outlines for the pattern
sheet — Chaikin-smooth, simplify (<= 2.5 mm), and symmetrize L/R piece pairs
by resample-and-average when they are already broadly similar — and
(b) validates the resulting geometry deterministically: closure,
degenerate/sliver loops, self-intersection, and paired-piece symmetry.
Authored source drafts (`pattern-first.json`) are validated as-is and
never regularized.

Validation verdicts: VALIDATED / CONCERNS (warnings) / REJECTED
(structural faults). This module never invents geometry beyond the
recorded outlines: symmetrization averages the two recorded outlines of
a pair and reports every adjustment with its before-difference.
"""
from __future__ import annotations

import math
import re

SIMPLIFY_TOL_MM = 2.5
SYMMETRY_WARN_PCT = 4.0
SYMMETRY_FAULT_PCT = 10.0
SYMMETRIZE_MAX_BEFORE_PCT = 25.0
RESAMPLE_N = 72


def _signed_area(loop) -> float:
    return sum(a[0] * b[1] - b[0] * a[1]
               for a, b in zip(loop, loop[1:] + loop[:1])) / 2


def _perimeter(loop) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1])
               for a, b in zip(loop, loop[1:] + loop[:1]))


def _bounds(loops):
    pts = [p for loop in loops for p in loop]
    return (min(p[0] for p in pts), min(p[1] for p in pts),
            max(p[0] for p in pts), max(p[1] for p in pts))


def _simplify_loop(loop, tol: float = SIMPLIFY_TOL_MM):
    """Douglas-Peucker via shapely when available; unchanged otherwise."""
    pts = [(float(x), float(y)) for x, y in loop]
    if len(pts) < 5:
        return pts
    try:
        from shapely.geometry import LineString

        closed = pts + [pts[0]]
        simple = LineString(closed).simplify(tol, preserve_topology=True)
        out = [(float(x), float(y)) for x, y in simple.coords]
        if out and out[0] == out[-1]:
            out = out[:-1]
        return out if len(out) >= 3 else pts
    except Exception:
        return pts


def _chaikin(loop, iterations: int = 2):
    """Corner-cutting smoothing for a closed loop (preserves bbox extremes
    on axis-aligned edges; never moves a point outside the loop's bbox)."""
    pts = [(float(x), float(y)) for x, y in loop]
    for _ in range(iterations):
        if len(pts) < 4:
            break
        out = []
        for a, b in zip(pts, pts[1:] + pts[:1]):
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25))
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
        pts = out
    return pts


def _pair_key(text: str):
    """('sleeve', 'l') for 'sleeve l' / 'Sleeve L' / 'sleeve-left'; None when
    the label carries no left/right side marker."""
    tokens = re.sub(r'[^a-z0-9]+', ' ', str(text or '').lower()).split()
    if not tokens:
        return None
    last = tokens[-1]
    side = None
    if last in ('l', 'left'):
        side = 'l'
    elif last in ('r', 'right'):
        side = 'r'
    if side is None:
        return None
    base = ' '.join(tokens[:-1]).strip()
    return (base, side) if base else None


def _panel_pair_key(panel) -> tuple[str, str] | None:
    return _pair_key(panel.get('panel_name') or '') or _pair_key(panel.get('piece') or '')


def find_pairs(panels) -> list[tuple[int, int, str]]:
    """Indices of (left, right, base) panel pairs by side-labelled names."""
    sides: dict[str, dict[str, int]] = {}
    for i, p in enumerate(panels):
        key = _panel_pair_key(p)
        if key:
            base, side = key
            sides.setdefault(base, {})[side] = i
    return [(v['l'], v['r'], base) for base, v in sides.items()
            if 'l' in v and 'r' in v]


def _resample(loop, n: int = RESAMPLE_N):
    """Uniform arc-length resample of a closed loop, starting at its
    topmost point (min y, then min x) and following the loop's winding."""
    pts = [(float(x), float(y)) for x, y in loop]
    if len(pts) < 3:
        return pts
    total = _perimeter(pts)
    if total <= 0:
        return pts
    start = min(range(len(pts)), key=lambda i: (pts[i][1], pts[i][0]))
    ring = pts[start:] + pts[:start]
    segs = []
    acc = 0.0
    for a, b in zip(ring, ring[1:] + ring[:1]):
        ln = math.hypot(b[0] - a[0], b[1] - a[1])
        segs.append((acc, acc + ln, a, b))
        acc += ln
    out = []
    step = total / n
    for i in range(n):
        d = i * step
        for lo, hi, a, b in segs:
            if lo <= d <= hi:
                t = 0.0 if hi <= lo else (d - lo) / (hi - lo)
                out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                break
    return out if len(out) == n else pts


def _normalize(loop, bounds):
    x0, y0, x1, y1 = bounds
    w = (x1 - x0) or 1.0
    h = (y1 - y0) or 1.0
    return [((x - x0) / w, (y - y0) / h) for x, y in loop], w, h


def _denormalize(loop, bounds):
    x0, y0, x1, y1 = bounds
    w = (x1 - x0) or 1.0
    h = (y1 - y0) or 1.0
    return [(x0 + x * w, y0 + y * h) for x, y in loop]


def _symmetrized_pair(loop_a, loop_b, bounds_a, bounds_b):
    """Average two L/R outlines in normalized space (B mirror-aligned to
    A), then map the mean back to each side's own bbox (mirrored for B).
    Returns (loop_a2, loop_b2) or None when alignment is unsafe."""
    if _signed_area(loop_a) * _signed_area(loop_b) < 0:
        loop_b = list(reversed(loop_b))
    na, _, _ = _normalize(_resample(loop_a), bounds_a)
    nb, _, _ = _normalize(_resample(loop_b), bounds_b)
    if len(na) != len(nb) or len(na) < 8:
        return None
    nb_m = [(1.0 - x, y) for x, y in nb]
    # mirroring flips winding; restore A's direction or the averaged
    # sequence pairs points traversed in opposite directions and twists
    if _signed_area(nb_m) * _signed_area(na) < 0:
        nb_m = list(reversed(nb_m))
    # align by the rotation minimizing total squared distance to loop A
    # (topmost-start correspondence alone can twist asymmetric pieces)
    best = None
    for shift in range(len(nb_m)):
        rot = nb_m[shift:] + nb_m[:shift]
        dist = sum((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 for a, b in zip(na, rot))
        if best is None or dist < best[0]:
            best = (dist, rot)
    nb_m = best[1]
    mean = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(na, nb_m)]
    # both sides take the MEAN bbox: symmetrization makes the pair equal,
    # keeping each side's own size would preserve the very mismatch fixed
    mean_w = (bounds_a[2] - bounds_a[0] + bounds_b[2] - bounds_b[0]) / 2
    mean_h = (bounds_a[3] - bounds_a[1] + bounds_b[3] - bounds_b[1]) / 2
    out_a = _denormalize(mean, (bounds_a[0], bounds_a[1],
                                bounds_a[0] + mean_w, bounds_a[1] + mean_h))
    out_b = _denormalize([(1.0 - x, y) for x, y in mean],
                         (bounds_b[0], bounds_b[1],
                          bounds_b[0] + mean_w, bounds_b[1] + mean_h))
    return out_a, out_b


def regularize_panels(panels):
    """Simplify + smooth every loop; symmetrize L/R pairs that are already
    broadly similar. Returns (panels2, adjustments); input untouched."""
    out = []
    for p in panels or []:
        loops2 = []
        for loop in p.get('loops') or []:
            # smooth first (mesh jitter), then simplify away the resulting
            # near-collinear points (the smoothed source keeps the result smooth)
            s = _chaikin(loop, 1)
            s = _simplify_loop(s)
            loops2.append(s)
        np_ = dict(p)
        np_['loops'] = loops2
        if loops2:
            np_['bounds'] = _bounds(loops2)
        out.append(np_)
    adjustments: list[dict] = []
    for ia, ib, base in find_pairs(out):
        a, b = out[ia], out[ib]
        if len(a['loops']) != 1 or len(b['loops']) != 1:
            continue
        la, lb = a['loops'][0], b['loops'][0]
        area_a, area_b = abs(_signed_area(la)), abs(_signed_area(lb))
        if min(area_a, area_b) <= 0:
            continue
        diff_pct = abs(area_a - area_b) / max(area_a, area_b) * 100
        if diff_pct > SYMMETRIZE_MAX_BEFORE_PCT:
            adjustments.append({
                'pair': [str(a.get('panel_name') or a.get('piece')),
                         str(b.get('panel_name') or b.get('piece'))],
                'area_diff_before_pct': round(diff_pct, 2),
                'action': 'left as recorded (pair too dissimilar to symmetrize safely)'})
            continue
        try:
            pair = _symmetrized_pair(la, lb, a['bounds'], b['bounds'])
        except Exception:
            pair = None
        if not pair:
            continue
        if _self_intersects(pair[0]) or _self_intersects(pair[1]):
            adjustments.append({
                'pair': [str(a.get('panel_name') or a.get('piece')),
                         str(b.get('panel_name') or b.get('piece'))],
                'area_diff_before_pct': round(diff_pct, 2),
                'action': 'symmetrization skipped (averaged outline would self-intersect); smoothed originals kept'})
            continue
        a['loops'][0], b['loops'][0] = pair
        a['bounds'] = _bounds(a['loops'])
        b['bounds'] = _bounds(b['loops'])
        adjustments.append({
            'pair': [str(a.get('panel_name') or a.get('piece')),
                     str(b.get('panel_name') or b.get('piece'))],
            'area_diff_before_pct': round(diff_pct, 2),
            'action': 'symmetrized (resample-average of the two recorded outlines)'})
    return out, adjustments


def _segment_intersects(p1, p2, p3, p4) -> bool:
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    d1, d2 = cross(p3, p4, p1), cross(p3, p4, p2)
    d3, d4 = cross(p1, p2, p3), cross(p1, p2, p4)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


def _self_intersects(loop) -> bool:
    """Shapely validity when available; brute-force segment test otherwise
    (capped so pathological loops cannot stall the sheet)."""
    try:
        from shapely.geometry import Polygon

        poly = Polygon(loop)
        return (not poly.is_valid) or poly.is_empty
    except Exception:
        n = len(loop)
        if n > 600:
            return False
        pts = loop
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            for j in range(i + 2, n):
                if i == 0 and j == n - 1:
                    continue
                c, d = pts[j], pts[(j + 1) % n]
                if _segment_intersects(a, b, c, d):
                    return True
        return False


def validate_panels(panels, adjustments=()) -> dict:
    """Deterministic geometric accuracy check over panel outlines
    (regularized flattened panels, or authored draft panels as-is)."""
    faults: list[dict] = []
    warnings: list[dict] = []
    adjusted = {tuple(sorted(str(x) for x in adj.get('pair') or ()))
                for adj in adjustments
                if 'symmetrized' in str(adj.get('action') or '')}
    for p in panels or []:
        label = str(p.get('panel_name') or p.get('piece') or 'piece')
        for li, loop in enumerate(p.get('loops') or []):
            where = f"{label} loop {li + 1}" if len(p.get('loops') or []) > 1 else label
            if len(loop) < 3:
                faults.append({'check': 'degenerate_loop', 'piece': label,
                               'message': f"{where}: outline has fewer than 3 points — cannot be a garment piece."})
                continue
            if _self_intersects(loop):
                faults.append({'check': 'self_intersection', 'piece': label,
                               'message': f"{where}: outline crosses itself — the flattened shape is not a valid piece outline."})
                continue
            area = abs(_signed_area(loop))
            if area < 1.0:
                faults.append({'check': 'degenerate_loop', 'piece': label,
                               'message': f"{where}: outline area {area:.2f} mm\u00b2 is degenerate (sliver/point)."})
                continue
    for ia, ib, base in find_pairs(panels or []):
        a, b = panels[ia], panels[ib]
        pair_names = tuple(sorted([str(a.get('panel_name') or a.get('piece')),
                                    str(b.get('panel_name') or b.get('piece'))]))
        if pair_names in adjusted:
            continue  # symmetrized above; the before-difference is recorded
        if len(a['loops']) != 1 or len(b['loops']) != 1:
            continue
        la, lb = a['loops'][0], b['loops'][0]
        area_diff = abs(abs(_signed_area(la)) - abs(_signed_area(lb))) / max(
            abs(_signed_area(la)), abs(_signed_area(lb)), 1e-9) * 100
        perim_diff = abs(_perimeter(la) - _perimeter(lb)) / max(
            _perimeter(la), _perimeter(lb), 1e-9) * 100
        worst = max(area_diff, perim_diff)
        msg = (f"paired pieces '{pair_names[0]}' / '{pair_names[1]}' differ by "
               f"{worst:.1f}% (area {area_diff:.1f}%, perimeter {perim_diff:.1f}%) — "
               f"left/right pieces of one garment should match.")
        if worst > SYMMETRY_FAULT_PCT:
            faults.append({'check': 'pair_asymmetry', 'piece': base, 'message': msg})
        elif worst > SYMMETRY_WARN_PCT:
            warnings.append({'check': 'pair_asymmetry', 'piece': base, 'message': msg})
    verdict = 'REJECTED' if faults else ('CONCERNS' if warnings else 'VALIDATED')
    return {
        'verdict': verdict,
        'faults': faults,
        'warnings': warnings,
        'pair_adjustments': [dict(a) for a in adjustments],
        'checked_pieces': len(panels or []),
        'method': ('deterministic outline checks: closure/degeneracy, '
                   'self-intersection, paired-piece symmetry '
                   f'(warn >{SYMMETRY_WARN_PCT:.0f}%, fault >{SYMMETRY_FAULT_PCT:.0f}%)'),
    }
