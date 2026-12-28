#!/usr/bin/env python3
"""Sewing-fit checks on a drafted set of pieces.

CLO-style drafting only works if the pieces *agree with each other*: the sleeve
cap must sew to the armhole, the collar to the neckline, the cuff to the sleeve
opening.  These are cheap, deterministic measurements of the emitted geometry —
``build_catalog.py --check`` reports the worst offender across the catalog.
"""
from .core import sub, vlen


def _edge_exists(pc, name):
    try:
        return len(pc.edge_points(name)) >= 2
    except Exception:                                   # noqa: BLE001
        return False


def _len(pc, name):
    return pc.edge_length(name) if _edge_exists(pc, name) else 0.0


def _pick(pieces, *needles):
    return [p for p in pieces
            if any(n in p.name.upper() for n in needles)]


def measure(pieces, body=None):
    """-> dict of the cross-piece measurements that must match up."""
    up = lambda pc: pc.name.upper()
    fronts = [p for p in pieces if "FRONT" in up(p)]
    backs = [p for p in pieces if "BACK" in up(p) and "FRONT" not in up(p)]
    sleeves = _pick(pieces, "SLEEVE")
    collars = _pick(pieces, "COLLAR", "NECK BAND")
    cuffs = _pick(pieces, "CUFF")

    armhole = sum(_len(p, "armhole") for p in fronts + backs)
    cap = 0.0
    for s in sleeves:
        cap = max(cap, _len(s, "cap_f") + _len(s, "cap_b"))
    neck = sum(_len(p, "neck") for p in fronts + backs)
    collar = 0.0
    for c in collars:
        for name in ("neck_edge", "top", "bottom"):
            if _edge_exists(c, name):
                collar = max(collar, c.edge_length(name))
    def _prefix(name):
        bits = name.split()
        return bits[0] if len(bits) > 1 else ""

    cuff_opens = [_len(s, "cuff") for s in sleeves if _len(s, "cuff")]
    cuff_bands = [_len(c, "top") for c in cuffs if _len(c, "top")]
    cuff_open = max(cuff_opens) if cuff_opens else 0.0
    cuff_band = max(cuff_bands) if cuff_bands else 0.0
    cuff_issues = []
    for c in cuffs:
        band = _len(c, "top")
        tok = _prefix(c.name)
        near = [_len(s, "cuff") for s in sleeves
                if _len(s, "cuff") and _prefix(s.name) == tok]
        if near and all(abs(band - o) > 30 for o in near):
            cuff_issues.append(
                f"cuff band {band:.0f} vs opening "
                f"{'/'.join(f'{o:.0f}' for o in near)}")

    return {
        "pieces": len(pieces),
        "armhole": round(armhole, 1),
        "cap": round(cap, 1),
        "cap_delta": (round(100.0 * (cap - armhole) / armhole, 2)
                      if armhole and cap else 0.0),
        "neck": round(neck, 1),
        "collar": round(collar, 1),
        "collar_delta": (round(100.0 * (collar - neck) / neck, 2)
                         if neck and collar else 0.0),
        "cuff_open": round(cuff_open, 1),
        "cuff_band": round(cuff_band, 1),
        "cuff_opens": [round(v, 1) for v in cuff_opens],
        "cuff_bands": [round(v, 1) for v in cuff_bands],
        "cuff_issues": cuff_issues,
    }


def problems(m, cap_tol=5.0, collar_tol=6.0):
    """Human-readable list of things a tailor would notice on the cutting table."""
    out = []
    if m["armhole"] and m["cap"] and abs(m["cap_delta"]) > cap_tol:
        out.append(f"sleeve cap vs armhole {m['cap_delta']:+.2f}%")
    if m["neck"] and m["collar"] and abs(m["collar_delta"]) > collar_tol:
        out.append(f"collar vs neckline {m['collar_delta']:+.2f}%")
    out.extend(m.get("cuff_issues") or [])
    return out


def tiny_pieces(pieces, min_mm=18.0):
    """Pieces smaller than a usable cut (usually a drafting slip)."""
    bad = []
    for pc in pieces:
        x0, y0, x1, y1 = pc.bbox()
        if (x1 - x0) < min_mm or (y1 - y0) < min_mm:
            bad.append(pc.name)
    return bad
