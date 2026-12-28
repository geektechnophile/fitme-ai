"""
Node D2 — Standards-driven piece augmentation
=============================================

When the web/standards lookup says a master sheet must carry a piece the block
did not draft (a placket, a collar stand, a cuff, a yoke, a belt loop …), this
node drafts that piece from the same body chart — parametric, in millimetres,
with seam allowance, grainline and match notches — and hands it back to the
drafting node so the next validation attempt is judged on a complete sheet.

Nothing here invents a *garment*: it only completes the trim set the standards
require for the garment already selected. A piece that cannot be derived (an
unknown shape) is refused, and the run fails validation instead of faking it.
"""
from __future__ import annotations

from ..core import Piece, line, cubic
from .. import blocks

# which constructors can serve a piece name
STRIP_WORDS = ("PLACKET", "STAND", "CUFF", "BAND", "LOOP", "FACING", "TIE",
               "SASH", "STRAP", "WAISTBAND", "BELT")
BAG_WORDS = ("BAG", "POCKETING")


def _m(body, *keys, default=0.0):
    for k in keys:
        v = body.get(k)
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if v > 0:
            return v
    return default


def _finish(p):
    x0, y0, x1, y1 = p.bbox()
    w, h = x1 - x0, y1 - y0
    if w > 12 and h > 24:
        p.grain(x0 + w * 0.5, y0 + h * 0.18, y1 - h * 0.18, "STRAIGHT GRAIN")
    edges = [e.name for e in getattr(p, "edges", []) if e.name]
    for i, frac in enumerate((0.5, 0.15)):
        if edges:
            p.notch(edges[0] if i == 0 else edges[-1], frac,
                    "A" if i == 0 else "B")
    return p


# --------------------------------------------------------------------------
# constructors — all measurements in mm, derived from the size chart
# --------------------------------------------------------------------------
def strip(name, w, h, mat, cut=1, spec=None):
    p = blocks._strip(name, max(10.0, w), max(10.0, h),
                      spec or f"CUT {cut}", mat, sa=10.0)
    p.bbox_cut = True
    return _finish(p)


def yoke(name, half_chest, drop, mat, cut=1, spec=None):
    p = Piece(name, spec or f"CUT {cut}", mat, sa=10.0)
    w = max(120.0, half_chest)
    p.outline(
        cubic("top", (0, 0), (w * 0.32, -6), (w * 0.68, -6), (w, 0)),
        line("side", (w, 0), (w, drop)),
        cubic("yoke", (w, drop), (w * 0.66, drop + 8), (w * 0.3, drop + 8),
              (0, drop + 4)),
        line("cb", (0, drop + 4), (0, 0)),
    )
    return _finish(p)


def patch_pocket(name, w, h, mat, cut=1, spec=None, pointed=True):
    p = Piece(name, spec or f"CUT {cut}", mat, sa=10.0)
    if pointed:
        p.outline(
            line("top", (0, 0), (w, 0)),
            line("side_r", (w, 0), (w, h * 0.75)),
            line("pt_r", (w, h * 0.75), (w / 2, h)),
            line("pt_l", (w / 2, h), (0, h * 0.75)),
            line("side_l", (0, h * 0.75), (0, 0)),
        )
    else:
        p.outline(
            line("top", (0, 0), (w, 0)),
            line("side_r", (w, 0), (w, h)),
            line("bottom", (w, h), (0, h)),
            line("side_l", (0, h), (0, 0)),
        )
    return _finish(p)


def bag(name, w, h, mat, cut=2, spec=None):
    p = Piece(name, spec or f"CUT {cut}", mat, sa=10.0)
    p.outline(
        line("top", (0, 0), (w, 0)),
        line("side", (w, 0), (w, h * 0.82)),
        cubic("bottom", (w, h * 0.82), (w * 0.66, h), (w * 0.3, h), (0, h * 0.86)),
        line("open", (0, h * 0.86), (0, 0)),
    )
    return _finish(p)


def fly(name, w, h, mat, cut=1, spec=None, shield=False):
    p = Piece(name, spec or f"CUT {cut}", mat, sa=10.0)
    p.outline(
        line("top", (0, 0), (w, 0)),
        cubic("front", (w, 0), (w + 4, h * 0.36), (w - 8, h * 0.78),
              (w - 18, h)),
        line("bottom", (w - 18, h), (0, h)),
        line("cf", (0, h), (0, 0)),
    )
    return _finish(p)


def collar(name, neck, mat, cut=2, spec=None, fall=70.0):
    """One-piece shirt collar: curved standing edge, straight fall edge."""
    w = max(160.0, neck * 0.95)
    p = Piece(name, spec or f"CUT {cut}", mat, sa=10.0)
    p.outline(
        cubic("neck", (0, 0), (w * 0.3, 14), (w * 0.7, 14), (w, 0)),
        line("end_r", (w, 0), (w + 6, fall)),
        cubic("fall", (w + 6, fall), (w * 0.7, fall + 12), (w * 0.3, fall + 12),
              (-6, fall)),
        line("end_l", (-6, fall), (0, 0)),
    )
    return _finish(p)


def coin(name, w, h, mat, cut=1, spec=None):
    p = Piece(name, spec or f"CUT {cut}", mat, sa=10.0)
    p.outline(
        line("top", (0, 0), (w, 0)),
        line("side", (w, 0), (w, h * 0.72)),
        line("pt_r", (w, h * 0.72), (w / 2, h)),
        line("pt_l", (w / 2, h), (0, h * 0.72)),
        line("side_l", (0, h * 0.72), (0, 0)),
    )
    return _finish(p)


# --------------------------------------------------------------------------
# name -> constructor
# --------------------------------------------------------------------------
def make(name, body, mat, cut=1, family="top"):
    """Draft one missing piece from its name and the body chart."""
    n = str(name).upper()
    chest = _m(body, "chest", default=1000.0)
    waist = _m(body, "waist", default=chest)
    neck = _m(body, "neck", default=400.0)
    sleeve = _m(body, "sleeve", default=620.0)
    half_chest = chest / 2.0

    if "COIN" in n:
        return coin(name, 80.0, 76.0, mat, cut)
    if "FLY" in n:
        shield = "SHIELD" in n
        return fly(name, 26.0 if shield else 44.0, 26.0 if shield else 196.0,
                   mat, cut, shield=shield)
    if "LOOP" in n:
        return strip(name, 25.0, 90.0, mat, cut)
    if "BAG" in n or any(w in n for w in BAG_WORDS):
        return bag(name, half_chest * 0.34, 208.0, mat, cut)
    if "COLLAR" in n and "STAND" not in n:
        return collar(name, neck, mat, cut)
    if "STAND" in n:
        return strip(name, neck * 0.55, 42.0, mat, cut)
    if "CUFF" in n:
        return strip(name, _m(body, "cuff", default=260.0), 68.0, mat, cut)
    if "PLACKET" in n:
        return strip(name, 70.0, _m(body, "back_length",
                                    default=sleeve * 0.9) * 0.42, mat, cut)
    if "WAISTBAND" in n or n.endswith("BAND"):
        return strip(name, waist / 2.0 + 30.0, 45.0, mat, cut)
    if "YOKE" in n:
        return yoke(name, half_chest, 95.0, mat, cut)
    if "FACING" in n:
        return strip(name, 45.0, 180.0, mat, cut)
    if any(w in n for w in STRIP_WORDS):
        return strip(name, 60.0, 180.0, mat, cut)
    if "POCKET" in n:
        return patch_pocket(name, 130.0, 145.0, mat, cut,
                            pointed=family == "pant")
    return None


def apply(draft, defects, standards=None):
    """Add every missing piece the validator asked for -> list of applied fixes."""
    spec = draft.get("spec") or {}
    body = spec.get("body") or {}
    mat = spec.get("fabric") or "SELF"
    family = str(spec.get("family") or (standards or {}).get("family") or "top")
    pieces = draft.setdefault("pieces", [])
    have = {p.name.upper() for p in pieces}
    applied = []
    for d in defects:
        fix = d.get("fix") or {}
        if fix.get("kind") != "add_piece":
            continue
        name = str(fix.get("name") or "").upper()
        if not name or name in have:
            continue
        # a requested piece is only "already there" if an existing piece
        # carries that whole name ("CHEST POCKET" satisfies "POCKET"); the
        # reverse must not block "FRONT PLACKET" just because "FRONT" exists
        toks = [t for t in name.replace("-", " ").split()
                if len(t) > 2 and t not in ("PIECE", "PANEL")]
        if any(all(t in h.split() for t in toks) for h in have):
            continue
        p = make(name, body, mat, int(fix.get("cut") or 1), family)
        if p is None:
            continue
        pieces.append(p)
        have.add(name)
        applied.append(f"drafted missing piece {name} (cut {fix.get('cut')})")
    return applied
