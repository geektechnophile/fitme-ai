#!/usr/bin/env python3
"""Parametric block library.

Each ``build_*`` function turns a body measurement chart plus an option dict
into a list of annotated :class:`patterncad.core.Piece` objects in millimetres.
Geometry is deliberately simple and parametric so any size in any audience can
be drafted without hand-authoring a new sheet.
"""
from .core import (Piece, line, cubic, poly, INK, SA, GRAIN, FOLD, NOTCH,
                   STITCH, DIM, MUTED, LIGHT, MONO, bez, sub, vlen, f)

RIB = "RIB 2×2"


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def _pn(prefix, base):
    """'JACKET' + 'BACK' -> 'JACKET BACK' (and plain 'BACK' with no prefix)."""
    return (str(prefix or "").strip() + " " + base).strip()


def _p(name, spec, mat, sa=10.0):
    return Piece(name, spec, mat, sa=sa)


def _strip(name, w, h, spec, mat, sa=10.0):
    p = _p(name, spec, mat, sa)
    p.outline(
        line("top", (0, 0), (w, 0)),
        line("right", (w, 0), (w, h)),
        line("bottom", (w, h), (0, h)),
        line("left", (0, h), (0, 0)),
    )
    return p


def _has(p, edge):
    """True when *edge* exists on the piece (point_on would blow up otherwise)."""
    try:
        return len(p.edge_points(edge)) >= 2
    except Exception:                                   # noqa: BLE001
        return False


def _finish(p, extra=None, grain=True, notches=(), stitches=(), fold=None,
            label=True, label_size=13.5):
    """Grain, notches, stitch runs, fold line and the title block."""
    x0, y0, x1, y1 = p.bbox()
    w, h = x1 - x0, y1 - y0
    if grain and w > 60 and h > 120:
        p.grain(x0 + w * 0.5, y0 + h * 0.16, y0 + h * 0.84)
    for item in notches:
        edge, frac, code = item[0], item[1], item[2]
        kw = item[3] if len(item) > 3 else {}
        if _has(p, edge):
            p.notch(edge, frac, code, **kw)
    for edge, dist in stitches:
        if _has(p, edge):
            p.add(f'<path d="{p.stitch_path([edge], dist)}" class="stitch"/>')
    if fold:
        fx, fy1, fy2, name = fold
        p.fold(fx, fy1, fx, fy2, name, fx + 10, (fy1 + fy2) / 2, rotate=-90)
    if label:
        p.auto_size = True
        p.label(x0 + 4, y1 + 26, p.name, p.spec, p.material, extra,
                size=label_size)
    return p


def cap_arc(capw, caph, n=24):
    """Arc length of both sleeve-cap halves.

    The control points are identical to the ones used for ``cap_f`` / ``cap_b``
    in :func:`build_top`, so this measures the piece that actually ships.
    """
    def half():
        p0, c1 = (0.0, 0.0), (-capw * 0.36, 6.0)
        c2, p1 = (-capw * 0.9, caph * 0.38), (-capw, caph)
        pts = [bez(p0, c1, c2, p1, k / float(n)) for k in range(n + 1)]
        return sum(vlen(sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1))
    return 2.0 * half()


def sleeve_cap(armhole_len, half_width, ease=1.02, cap_height=None):
    """Sleeve-cap height + width that sew to *armhole_len* (CLO-style).

    Cap height follows the armhole depth (a shirt cap is ~0.75 of the armscye
    depth), then the width is solved so the cap arc equals the armhole plus the
    standard 2 % ease — that is what keeps the sleeve looking like a sleeve.
    """
    target = max(120.0, float(armhole_len) * ease)
    caph = cap_height or (armhole_len / 2.7)
    caph = min(max(caph, 55.0), 230.0)
    def _width_for(ch, lo=half_width * 0.30, hi=half_width * 1.10):
        for _ in range(40):                      # cap arc is monotonic in width
            mid = 0.5 * (lo + hi)
            if cap_arc(mid, ch) < target:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)

    cw = _width_for(caph)
    err = abs(cap_arc(cw, caph) - target) / target
    if err > 0.02:                               # deepen / shallow the cap
        best = (err, caph, cw)
        for i in range(24):
            ch = 55.0 + (230.0 - 55.0) * i / 23.0
            c_ = _width_for(ch)
            e_ = abs(cap_arc(c_, ch) - target) / target
            if e_ < best[0] - 1e-6:
                best = (e_, ch, c_)
        _, caph, cw = best
    return caph, cw


def _neck(style, nw, nd):
    """Front neckline edge from the CF (0, nd) out to the shoulder point."""
    if style == "v":
        return line("neck", (0, nd * 1.25), (nw, 0)), 0.0
    if style == "halter":
        return line("neck", (0, nd * 1.5), (nw * 0.9, 6)), 6.0
    if style == "square":
        return (poly("neck", [(0, nd * 1.1), (nw * 0.6, nd * 1.1),
                              (nw * 0.6, 26), (nw, 26)]), 26.0)
    if style == "boat":
        return (cubic("neck", (0, 34), (nw * 0.45, 22), (nw * 0.85, 24),
                      (nw, 44)), 44.0)
    if style == "offshoulder":
        return (cubic("neck", (0, 40), (nw * 0.5, 26), (nw * 0.9, 26),
                      (nw, 46)), 46.0)
    if style == "scoop":
        return (cubic("neck", (0, nd * 1.2), (-4, nd * 0.45),
                      (nw * 0.5, -4), (nw, -4)), -4.0)
    if style == "sweetheart":
        return (cubic("neck", (0, nd * 1.05), (nw * 0.25, nd * 0.55),
                      (nw * 0.45, nd * 0.5), (nw * 0.7, nd * 0.72)), nd * 0.4)
    if style == "turtle":
        return (cubic("neck", (0, nd * 0.6), (0, nd * 0.25),
                      (nw * 0.5, 0), (nw, 0)), 0.0)
    return (cubic("neck", (0, nd), (0, nd * 0.45), (nw * 0.45, 0),
                  (nw, 0)), 0.0)                                   # crew / henley


# --------------------------------------------------------------------------
# TOP  (shirt / tee / knit / jacket / kurta / vest …)
# --------------------------------------------------------------------------
def build_top(o, M, mat, prefix="", tag=""):
    ease = o.get("ease", 80)
    chest = M["chest"] + ease
    F = chest / 4.0                       # front half width (CF -> side)
    sh = M["shoulder"] / 2.0 * 0.97
    nw = M["neck"] / 6.0 + 22
    ah = o.get("ah") or chest * 0.222
    L = o.get("length", M["back"] + 105)
    hemF = F * o.get("hem_scale", 1.0)
    nd = o.get("neck_drop", 86)
    style = o.get("neck", "crew")
    if style in ("boat", "offshoulder"):
        nw *= 1.35
    if style == "halter":
        nw *= 0.72

    front = _p(_pn(prefix, "FRONT"), "CUT 1 ON FOLD", mat)
    neck_edge, sy = _neck(style, nw, nd)
    hem_edge = (cubic("hem", (hemF, L), (hemF * 0.62, L + 24),
                      (hemF * 0.24, L + 24), (0, L))
                if o.get("hem") == "tail" else
                cubic("hem", (hemF, L), (hemF * 0.62, L + 9),
                      (hemF * 0.24, L + 9), (0, L)))
    front.outline(
        neck_edge,
        line("shoulder", (nw, sy), (sh, sy + 26)),
        cubic("armhole", (sh, sy + 26), (sh + (F - sh) * 0.55, sy + 48),
              (F, ah * 0.52), (F, ah)),
        cubic("side", (F, ah), (F * 1.012, ah + (L - ah) * 0.45),
              (hemF, L - (L - ah) * 0.10), (hemF, L)),
        hem_edge,
        line("cf", (0, L), (0, nd) if style != "v" else (0, nd * 1.25)),
    )

    back = _p(_pn(prefix, "BACK"), "CUT 1 ON FOLD", mat)
    b_nd = 30 if style not in ("boat", "offshoulder") else 40
    back.outline(
        cubic("neck", (0, b_nd), (0, b_nd * 0.4), (nw * 0.5, 4), (nw, 4)),
        line("shoulder", (nw, 4), (sh, 30)),
        cubic("armhole", (sh, 30), (sh + (F - sh) * 0.55, 52),
              (F, ah * 0.54), (F, ah + 10)),
        cubic("side", (F, ah + 10), (F * 1.012, ah + (L - ah) * 0.45),
              (hemF, L + 10 - (L - ah) * 0.10), (hemF, L + 10)),
        cubic("hem", (hemF, L + 10), (hemF * 0.62, L + 19),
              (hemF * 0.24, L + 19), (0, L + 10)),
        line("cb", (0, L + 10), (0, b_nd)),
    )

    pieces = [front, back]

    # ------------------------------------------------ fit: darts + yoke seam --
    ease_now = float(o.get("ease", 80))
    waist_pinch = M["chest"] - M["waist"]
    if ease_now < 70 and waist_pinch > 30:
        for pc in (front, back):
            for side in ((-1, 1) if False else (1,)):
                x0 = F * 0.46
                y_top = ah + 92
                y_bot = min(L * 0.70, ah + 340)
                wdt = min(38.0, waist_pinch / 6.0)
                mid = (y_top + y_bot) * 0.5
                pc.add(f'<path d="M{f(x0)} {f(y_top)} L{f(x0 + wdt / 2)} {f(mid)} '
                       f'L{f(x0)} {f(y_bot)} L{f(x0 - wdt / 2)} {f(mid)} Z" '
                       f'class="mark"/>')
                pc.text(x0 + wdt * 0.7, mid, "DART", 6.4, fill=MUTED, family=MONO)
    if o.get("collar") in ("shirt", "lapel", "mandarin"):
        yk = ah * 0.74
        back.add(f'<path d="M0 {f(yk)} C{f(F * 0.34)} {f(yk + 22)} '
                 f'{f(F * 0.68)} {f(yk + 22)} {f(F)} {f(yk)}" class="mark"/>')
        back.text(14, yk + 34, "YOKE SEAM — CUT BACK HERE", 6.8, fill=MUTED,
                  family=MONO, spacing=0.5)

    # ------------------------------------------------------------- sleeve --
    armhole_len = (front.edge_length("armhole") + back.edge_length("armhole"))
    neck_len = front.edge_length("neck") + back.edge_length("neck")
    sleeve_style = o.get("sleeve", "long")
    if sleeve_style != "none":
        slen = {"cap": 130, "short": 215,
                "three_quarter": M["sleeve"] * 0.74,
                "long": M["sleeve"]}.get(sleeve_style, M["sleeve"])
        caph, capw = sleeve_cap(armhole_len, F * 0.74,
                                cap_height=0.92 * max(60.0, ah - 26.0))
        cuffw = capw * (0.86 if sleeve_style in ("short", "cap") else 0.60)
        sl = _p(_pn(prefix, "SLEEVE"), "CUT 2 (MIRROR)", mat)
        sl.outline(
            cubic("cap_f", (0, 0), (-capw * 0.36, 6), (-capw * 0.9, caph * 0.38),
                  (-capw, caph)),
            cubic("side_f", (-capw, caph), (-capw * 0.94, caph + (slen - caph) * 0.45),
                  (-cuffw * 1.06, slen - 20), (-cuffw, slen)),
            cubic("cuff", (-cuffw, slen), (-cuffw * 0.4, slen + 6),
                  (cuffw * 0.4, slen + 6), (cuffw, slen)),
            cubic("side_b", (cuffw, slen), (cuffw * 1.06, slen - 20),
                  (capw * 0.94, caph + (slen - caph) * 0.45), (capw, caph)),
            cubic("cap_b", (capw, caph), (capw * 0.9, caph * 0.38),
                  (capw * 0.36, 6), (0, 0)),
        )
        pieces.append(sl)

    # ------------------------------------------------------------- collar --
    collar = o.get("collar", "none")
    if collar in ("shirt", "mandarin", "polo"):
        clen = max(120.0, neck_len - 6.0)
        ch = 38 if collar in ("mandarin", "polo") else 92
        col = _p(_pn(prefix, "COLLAR"), "CUT 2 + FUSE", mat)
        col.outline(
            line("neck_edge", (0, 0), (clen, 0)),
            cubic("end", (clen, 0), (clen + 8, ch * 0.45), (clen + 2, ch * 0.8),
                  (clen - 6, ch)),
            cubic("top", (clen - 6, ch), (clen * 0.55, ch + 9),
                  (clen * 0.4, ch + 9), (-6, ch - 4)),
            cubic("start", (-6, ch - 4), (-2, ch * 0.7), (0, ch * 0.35), (0, 0)),
        )
        if collar == "shirt":
            col.rule(0, ch * 0.42, clen - 4, ch * 0.42, w=0.6, dash="9 3 2 3")
        pieces.append(col)
    elif collar == "band":
        blen = max(120.0, neck_len * 0.97)
        band = _strip(_pn(prefix, "NECK BAND"), blen, 34,
                      "CUT 1 ON FOLD", RIB)
        pieces.append(band)
    elif collar in ("lapel", "shawl"):
        flen = L * 0.82
        facing = _p(_pn(prefix, "FACING"), "CUT 2 + FUSE", mat)
        fw = 96
        facing.outline(
            line("cf", (0, 0), (0, flen)),
            cubic("bottom", (0, flen), (fw * 0.5, flen - 6), (fw * 0.9, flen - 26),
                  (fw, flen - 54)),
            cubic("outer", (fw, flen - 54), (fw * 0.82, flen * 0.5),
                  (fw * 0.34, flen * 0.22), (fw * 0.2, 0)),
            line("top", (fw * 0.2, 0), (0, 0)),
        )
        pieces.append(facing)

    # --------------------------------------------------------------- hood --
    if o.get("hood"):
        k = M["neck"] / 398.0
        hside = _p(_pn(prefix, "HOOD SIDE"), "CUT 2 (MIRROR)", mat)
        hside.outline(
            cubic("face", (0, 0), (-6 * k, 70 * k), (0, 150 * k), (10 * k, 215 * k)),
            cubic("neck", (10 * k, 215 * k), (55 * k, 236 * k), (110 * k, 245 * k),
                  (165 * k, 250 * k)),
            cubic("back", (165 * k, 250 * k), (186 * k, 200 * k), (200 * k, 132 * k),
                  (205 * k, 70 * k)),
            cubic("crown", (205 * k, 70 * k), (160 * k, -14 * k), (58 * k, -26 * k),
                  (0, 0)),
        )
        hcen = _p(_pn(prefix, "HOOD CENTRE"), "CUT 1 ON FOLD", mat)
        hcen.outline(
            cubic("top", (0, 0), (22 * k, -4 * k), (44 * k, -4 * k), (66 * k, 0)),
            cubic("right", (66 * k, 0), (62 * k, 62 * k), (58 * k, 122 * k),
                  (54 * k, 182 * k)),
            cubic("bottom", (54 * k, 182 * k), (36 * k, 187 * k), (18 * k, 187 * k),
                  (0, 182 * k)),
            line("fold", (0, 182 * k), (0, 0)),
        )
        pieces += [hside, hcen]

    # --------------------------------------------------------------- trims --
    hem = o.get("hem", "plain")
    if hem == "band":
        hem_len = front.edge_length("hem") + back.edge_length("hem")
        pieces.append(_strip(_pn(prefix, "HEM BAND"), max(200.0, hem_len - 20), 86,
                             "CUT 1 ON FOLD", RIB))
    if sleeve_style != "none" and (hem == "band" or o.get("cuffs")):
        cuff_len = sl.edge_length("cuff")
        pieces.append(_strip(_pn(prefix, "CUFF"), max(60.0, cuff_len - 18), 78,
                             "CUT 2", RIB))

    # ------------------------------------------------------------- pockets --
    pocket = o.get("pocket", "none")
    if pocket == "kangaroo":
        pk = _p(_pn(prefix, "KANGAROO POCKET"), "CUT 1", mat)
        pw, ph = 380, 190
        pk.outline(
            line("ang_l", (0, 44), (34, 0)), line("top", (34, 0), (pw - 34, 0)),
            line("ang_r", (pw - 34, 0), (pw, 44)),
            line("side_r", (pw, 44), (pw, ph)), line("bottom", (pw, ph), (0, ph)),
            line("side_l", (0, ph), (0, 44)),
        )
        pieces.append(pk)
    elif pocket == "patch":
        pk = _strip(_pn(prefix, "POCKET"), 130, 140, "CUT 2", mat)
        pieces.append(pk)

    # ------------------------------------------------------------ annotate --
    fold_front = (0.0, nd if style != "v" else nd * 1.25, L, "CF FOLD")
    _finish(front, extra=[o.get("_line1", ""), o.get("_line2", "")] if o.get("_line1") else None,
            notches=[("shoulder", 0.45, "C"), ("armhole", 0.45, "A"),
                     ("side", 0.28, "D"), ("neck", 0.5, "F")],
            stitches=[("hem", 12)], fold=fold_front)
    _finish(back, notches=[("shoulder", 0.45, "C"), ("armhole", 0.45, "B"),
                           ("side", 0.28, "D")], stitches=[("hem", 12)],
            fold=(0.0, 4, L + 10, "CB FOLD"))
    for pc in pieces[2:]:
        if pc.name.endswith("SLEEVE"):
            _finish(pc, notches=[("cap_f", 0.45, "A"), ("cap_b", 0.45, "B"),
                                 ("cuff", 0.5, "G")], stitches=[("cuff", 10)])
        elif "HOOD" in pc.name:
            _finish(pc, notches=[("neck", 0.5, "F")] if "SIDE" in pc.name else
                    [("right", 0.5, "E")])
        elif "COLLAR" in pc.name:
            _finish(pc, grain=False, notches=[("neck_edge", 0.5, "F")])
        elif "BAND" in pc.name or "CUFF" in pc.name:
            _finish(pc, grain=False, stitches=[("top", 8), ("bottom", 8)])
        elif "FACING" in pc.name:
            _finish(pc, grain=True)
        elif "POCKET" in pc.name:
            _finish(pc, notches=[("top", 0.5, "P")] if "top" in
                    [e for e in ("top",)] else [])
        else:
            _finish(pc)

    # button closure detailing on the CF
    if o.get("closure") in ("button", "placket"):
        y = nd + 60
        while y < L - 40:
            front.button(14, y, 5.0, "")
            y += 82
        front.rule(30, nd + 30, 30, L - 24, w=0.6, dash="7 3")
        front.text(36, nd + 44, "PLACKET 3.0", 6.8, fill=MUTED, family=MONO,
                   spacing=0.6)
    elif o.get("closure") == "zip":
        front.rule(12, nd + 24, 12, L - 16, w=0.9, dash="12 3 2 3")
        front.text(20, nd + 36, "ZIP #5", 6.8, fill=MUTED, family=MONO)
    if o.get("slit"):
        for pc in (front, back):
            pc.rule(pc.bbox()[2] - 4, L - 180, pc.bbox()[2] - 4, L, w=0.7,
                    dash="8 4")
    return pieces


# --------------------------------------------------------------------------
# PANT
# --------------------------------------------------------------------------
def build_pant(o, M, mat, prefix=""):
    waist = M["waist"] + 30
    hip = M["hip"] + 50
    rise = o.get("rise") or M["rise"] + 20
    inseam = o.get("inseam", M["inseam"])
    outseam = rise + inseam
    leg_open = o.get("leg_open", hip * 0.20)
    wq, hq = waist / 4.0, hip / 4.0
    wide = o.get("leg_style") == "wide"

    front = _p(_pn(prefix, "FRONT LEG"), "CUT 2 (MIRROR)", mat)
    front.mirror_x = wq
    front.outline(
        line("waist", (0, 0), (wq, 0)),
        line("fly", (wq, 0), (wq, rise * 0.58)),
        cubic("crotch", (wq, rise * 0.58), (wq + 20, rise * 0.86),
              (hq * 0.66, rise), (hq, rise)),
        cubic("inseam", (hq, rise), (hq + 8, rise + inseam * 0.45),
              (hq + 12, outseam - inseam * 0.18), (hq + 16, outseam)),
        line("hem", (hq + 16, outseam), (hq + 16 - leg_open, outseam)),
        cubic("side", (hq + 16 - leg_open, outseam), (10, outseam * 0.62),
              (-8, rise * 0.42), (0, 0)),
    )

    back = _p(_pn(prefix, "BACK LEG"), "CUT 2 (MIRROR)", mat)
    back.mirror_x = wq + 34
    back.outline(
        line("waist", (0, 0), (wq + 34, 0)),
        line("cb", (wq + 34, 0), (wq + 34, rise * 0.5)),
        cubic("seat", (wq + 34, rise * 0.5), (wq + 30, rise * 0.86),
              (hq * 0.78, rise * 1.06), (hq + 28, rise * 1.06)),
        cubic("inseam", (hq + 28, rise * 1.06),
              (hq + 40, rise + inseam * 0.46),
              (hq + 48, outseam - inseam * 0.18), (hq + 54, outseam + 12)),
        line("hem", (hq + 54, outseam + 12),
             (hq + 54 - leg_open, outseam + 12)),
        cubic("side", (hq + 54 - leg_open, outseam + 12), (8, outseam * 0.62),
              (-10, rise * 0.42), (0, 0)),
    )
    pieces = [front, back]

    wb_style = o.get("waistband", "band")
    wb_h = {"band": 46, "elastic": 38, "drawcord": 44}[wb_style]
    wb = _strip(_pn(prefix, "WAISTBAND"), waist / 2 + 16, wb_h,
                "CUT 1 ON FOLD", RIB if wb_style != "band" else mat)
    pieces.append(wb)

    if o.get("pockets"):
        pk = _p(_pn(prefix, "POCKET BAG"), "CUT 4", "POCKETING")
        pw, ph = 150, 240
        pk.outline(
            cubic("top", (0, 0), (pw * 0.35, -14), (pw * 0.7, -14), (pw, 0)),
            cubic("side_r", (pw, 0), (pw + 8, ph * 0.5), (pw - 6, ph * 0.9),
                  (pw * 0.8, ph)),
            cubic("bottom", (pw * 0.8, ph), (pw * 0.4, ph + 8), (pw * 0.2, ph),
                  (0, ph * 0.92)),
            cubic("side_l", (0, ph * 0.92), (-6, ph * 0.5), (0, ph * 0.2), (0, 0)),
        )
        pieces.append(pk)
    if o.get("cuffs"):
        pieces.append(_strip(_pn(prefix, "CUFF"), leg_open * 1.35, 76,
                             "CUT 2", RIB))
    if o.get("pleats"):
        for i in range(int(o["pleats"])):
            x = wq * (0.14 + 0.16 * i)
            front.rule(x, 6, x, rise * 0.9, w=0.7, dash="10 4")
    if o.get("leg_style") == "taper":
        front.text(wq * 0.3, outseam * 0.55, "TAPER", 6.8, fill=MUTED,
                   family=MONO, rotate=-90)

    _finish(front, notches=[("waist", 0.5, "H"), ("side", 0.35, "D"),
                            ("inseam", 0.5, "I")], stitches=[("hem", 13)])
    _finish(back, notches=[("waist", 0.5, "H"), ("side", 0.35, "D"),
                           ("inseam", 0.5, "I")], stitches=[("hem", 13)])
    _finish(wb, grain=False, stitches=[("bottom", 8)])
    for pc in pieces[2:]:
        if "CUFF" in pc.name:
            _finish(pc, grain=False)
        elif "POCKET" in pc.name:
            _finish(pc, grain=False)
    return pieces


# --------------------------------------------------------------------------
# SKIRT
# --------------------------------------------------------------------------
def build_skirt(o, M, mat, prefix=""):
    waist = M["waist"] + 24
    hip = M["hip"] + 34
    L = o.get("length", M["back"] * 1.3)
    sweep = o.get("sweep", 1.35)
    style = o.get("style", "aline")
    wq, hq = waist / 4.0, hip / 4.0
    hemw = hq * sweep

    front = _p(_pn(prefix, "FRONT"), "CUT 1 ON FOLD", mat)
    front.outline(
        line("waist", (0, 0), (wq, 0)),
        cubic("side", (wq, 0), (hq * 1.02, hip * 0.0 + L * 0.22),
              (hemw * 0.98, L * 0.86), (hemw, L)),
        cubic("hem", (hemw, L), (hemw * 0.62, L + 14), (hemw * 0.24, L + 14),
              (0, L)),
        line("cf", (0, L), (0, 0)),
    )
    back = _p(_pn(prefix, "BACK"), "CUT 1 ON FOLD", mat)
    back.outline(
        line("waist", (0, 0), (wq, 0)),
        cubic("side", (wq, 0), (hq * 1.02, L * 0.22), (hemw * 0.98, L * 0.86),
              (hemw, L)),
        cubic("hem", (hemw, L), (hemw * 0.62, L + 14), (hemw * 0.24, L + 14),
              (0, L)),
        line("cb", (0, L), (0, 0)),
    )
    pieces = [front, back]

    if style in ("pleated", "tiered", "tulle", "circle"):
        for pc in (front, back):
            for f in (0.3, 0.6):
                pc.rule(wq + (hemw - wq) * f, 8, wq + (hemw - wq) * f, L - 6,
                        w=0.7, dash="12 4 2 4")
    if style == "tiered":
        tier = _p(_pn(prefix, "TIER 2"), "CUT 2", mat)
        tw, th = hemw * 1.9, L * 0.46
        tier.outline(
            line("top", (0, 0), (tw, 0)),
            cubic("side_r", (tw, 0), (tw * 1.02, th * 0.5), (tw * 0.99, th * 0.85),
                  (tw, th)),
            cubic("bottom", (tw, th), (tw * 0.62, th + 12), (tw * 0.24, th + 12),
                  (0, th)),
            line("side_l", (0, th), (0, 0)),
        )
        pieces.append(tier)

    wb = _strip(_pn(prefix, "WAISTBAND"), waist / 2 + 14, 40,
                "CUT 1 ON FOLD", mat)
    pieces.append(wb)

    _finish(front, notches=[("waist", 0.5, "H"), ("side", 0.4, "D")],
            stitches=[("hem", 14)], fold=(0.0, 0, L, "CF FOLD"))
    _finish(back, notches=[("waist", 0.5, "H"), ("side", 0.4, "D")],
            stitches=[("hem", 14)], fold=(0.0, 0, L, "CB FOLD"))
    _finish(wb, grain=False, stitches=[("bottom", 8)])
    for pc in pieces[2:]:
        if "TIER" in pc.name:
            _finish(pc, stitches=[("bottom", 12)])
    return pieces


# --------------------------------------------------------------------------
# DRESS  (bodice + skirt)
# --------------------------------------------------------------------------
def build_dress(o, M, mat, prefix=""):
    style = o.get("style", "aline")
    L = o.get("length", M["back"] * 1.55)
    sweep = o.get("sweep", 1.5)
    bodice_L = (M["back"] * 0.5 if style == "empire" else M["back"] * 0.62)
    skirt_L = max(L - bodice_L, 120)

    b_o = {"ease": o.get("ease", 40), "length": bodice_L,
           "sleeve": o.get("sleeve", "none"), "neck": o.get("neck", "v"),
           "collar": "none", "closure": "none", "hem": "plain",
           "hood": False, "pocket": "none", "hem_scale": 1.0, "slit": False}
    top_pieces = build_top(b_o, M, mat, prefix=f"{prefix}BODICE " if prefix else "BODICE ")

    s_o = {"length": skirt_L, "sweep": sweep, "style": style,
           "waistband": "band"}
    skirt = build_skirt(s_o, M, mat, prefix=f"{prefix}SKIRT " if prefix else "SKIRT ")

    pieces = []
    for pc in top_pieces:
        if pc.name.endswith("BAND") or pc.name.endswith("CUFF"):
            continue                      # waist join replaces knit trims
        pieces.append(pc)
    pieces += skirt

    if o.get("straps"):
        strap = _strip(_pn(prefix, "STRAP"), 26, 340, "CUT 2", mat)
        pieces.append(strap)
    if style in ("wrap", "sheath", "bodycon"):
        for pc in pieces:
            if pc.name.endswith("SKIRT BACK"):
                pc.rule(pc.bbox()[0] + 4, 10, pc.bbox()[0] + 4, skirt_L - 6,
                        w=0.8, dash="14 4 2 4")
    return pieces


# --------------------------------------------------------------------------
# INNER BOTTOM
# --------------------------------------------------------------------------
def build_inner_bottom(o, M, mat, prefix=""):
    style = o.get("style", "brief")
    waist = M["waist"] + 6
    hip = M["hip"] + 7
    rise = o.get("rise") or M["rise"]
    leg_open = o.get("leg_open", hip * 0.17)
    leg_len = o.get("leg_length", 0) or 0
    wq, hq = waist / 4.0, hip / 4.0
    leg_end = rise + leg_len

    if style == "thong":
        wq *= 0.55
        hq *= 0.5
        leg_open *= 0.5
    if style in ("panty", "boyshort"):
        wq *= 0.9

    crotch_f = rise * (0.62 if style == "thong" else 0.82)
    crotch_b = rise * (0.5 if style == "thong" else 0.94)
    legx = hq * (0.55 if leg_len else 0.46)

    front = _p(_pn(prefix, "FRONT"), "CUT 1 ON FOLD", mat)
    front.outline(
        line("waist", (0, 0), (wq, 0)),
        cubic("side", (wq, 0), (hq * 0.92, rise * 0.28),
              (hq, leg_end - leg_len * 0.15), (hq, leg_end)),
        line("hem", (hq, leg_end), (legx, leg_end)),
        cubic("leg", (legx, leg_end), (legx * 0.86, rise + leg_len * 0.35),
              (legx * 0.5, crotch_f * 1.06), (0, crotch_f)),
        line("cf", (0, crotch_f), (0, 0)),
    )
    back = _p(_pn(prefix, "BACK"), "CUT 1 ON FOLD", mat)
    back.outline(
        line("waist", (0, 0), (wq * 1.06, 0)),
        cubic("side", (wq * 1.06, 0), (hq * 0.95, rise * 0.3),
              (hq, leg_end - leg_len * 0.15), (hq, leg_end)),
        line("hem", (hq, leg_end), (legx * 0.92, leg_end)),
        cubic("leg", (legx * 0.92, leg_end), (legx * 0.8, rise + leg_len * 0.35),
              (legx * 0.46, crotch_b * 1.04), (0, crotch_b)),
        line("cb", (0, crotch_b), (0, 0)),
    )
    pieces = [front, back]

    if style != "thong":
        gus = _p(_pn(prefix, "GUSSET"), "CUT 2", "COTTON JERSEY LINING")
        gw, gh = 92, 150
        gus.outline(
            cubic("top", (0, 0), (gw * 0.3, -8), (gw * 0.7, -8), (gw, 0)),
            line("right", (gw, 0), (gw, gh)),
            cubic("bottom", (gw, gh), (gw * 0.7, gh + 8), (gw * 0.3, gh + 8), (0, gh)),
            line("left", (0, gh), (0, 0)),
        )
        pieces.append(gus)

    wb = _strip(_pn(prefix, "WAIST ELASTIC"), waist / 2 + 8, 26,
                "CUT 1 ON FOLD", RIB)
    pieces.append(wb)

    _finish(front, notches=[("waist", 0.5, "H"), ("side", 0.35, "D")],
            stitches=[("waist", 9)], fold=(0.0, 0, crotch_f, "CF FOLD"))
    _finish(back, notches=[("waist", 0.5, "H"), ("side", 0.35, "D")],
            stitches=[("waist", 9)], fold=(0.0, 0, crotch_b, "CB FOLD"))
    _finish(wb, grain=False)
    for pc in pieces[2:]:
        _finish(pc, grain=False)
    return pieces


# --------------------------------------------------------------------------
# INNER TOP  (vest / cami / compression / tee)
# --------------------------------------------------------------------------
def build_inner_top(o, M, mat, prefix=""):
    style = o.get("style", "vest")
    sleeve = o.get("sleeve", "none")
    o2 = {
        "ease": o.get("ease", 20 if style != "compression" else -20),
        "length": M["back"] * (0.62 if o.get("crop") else 0.98),
        "sleeve": sleeve,
        "neck": "scoop" if style in ("cami", "vest") else "crew",
        "collar": "none", "closure": "none", "hem": "plain", "hood": False,
        "pocket": "none", "hem_scale": 1.0, "slit": False,
    }
    pieces = build_top(o2, M, mat, prefix=prefix)
    if o.get("straps"):
        pieces.append(_strip(_pn(prefix, "STRAP"), 22, 300, "CUT 2", mat))
    return pieces


# --------------------------------------------------------------------------
# BRA
# --------------------------------------------------------------------------
def build_bra(o, M, mat, prefix=""):
    style = o.get("style", "bralette")
    under = M["chest"] * 0.86
    pieces = []

    if style == "sports":
        o2 = {"ease": 10, "length": M["back"] * 0.30, "sleeve": "none",
              "neck": "scoop", "collar": "none", "closure": "none",
              "hem": "plain", "hood": False, "pocket": "none",
              "hem_scale": 1.0, "slit": False}
        pieces = build_top(o2, M, mat, prefix=prefix)
    else:
        cup = _p(_pn(prefix, "CUP"), "CUT 2 (MIRROR) + FUSE", mat)
        cw, ch = M["chest"] * 0.17, M["chest"] * 0.19
        cup.outline(
            cubic("under", (0, ch), (cw * 0.3, ch + 16), (cw * 0.78, ch + 6),
                  (cw, ch * 0.72)),
            cubic("side", (cw, ch * 0.72), (cw * 1.06, ch * 0.4),
                  (cw * 0.92, ch * 0.12), (cw * 0.62, 0)),
            cubic("top", (cw * 0.62, 0), (cw * 0.34, -8), (cw * 0.12, ch * 0.2),
                  (0, ch * 0.44)),
            cubic("apex", (0, ch * 0.44), (0, ch * 0.66), (0, ch * 0.84), (0, ch)),
        )
        pieces.append(cup)
        if style == "strapless":
            band = _strip(_pn(prefix, "BAND"), under / 2 + 10, 60,
                          "CUT 1 ON FOLD", mat)
            pieces.append(band)
        else:
            band = _strip(_pn(prefix, "UNDERBAND"), under / 2 + 10, 32,
                          "CUT 1 ON FOLD", "ELASTIC 3.0")
            strap = _strip(_pn(prefix, "STRAP"), 20, 360, "CUT 2", "ELASTIC 12 MM")
            pieces += [band, strap]

    # wings for bralette / tshirt bra
    if style in ("bralette", "tshirt", "training", "crop"):
        wing = _p(_pn(prefix, "WING"), "CUT 2 (MIRROR)", mat)
        ww, wh = M["chest"] * 0.14, M["chest"] * 0.13
        wing.outline(
            line("top", (0, 0), (ww, 16)),
            cubic("side", (ww, 16), (ww * 1.04, wh * 0.6), (ww * 0.96, wh * 0.9),
                  (ww * 0.9, wh)),
            line("bottom", (ww * 0.9, wh), (0, wh * 0.86)),
            line("cf", (0, wh * 0.86), (0, 0)),
        )
        pieces.append(wing)

    for pc in pieces:
        _finish(pc, grain=False if "STRAP" in pc.name or "BAND" in pc.name else True,
                stitches=[("under", 8)] if pc.name.endswith("CUP") else [])
    return pieces


# --------------------------------------------------------------------------
# SLIP  (full / half / chemise)
# --------------------------------------------------------------------------
def build_slip(o, M, mat, prefix=""):
    style = o.get("style", "full")
    L = o.get("length", M["back"] * 1.4)
    if style == "half":
        pieces = build_skirt({"length": L, "sweep": 1.3, "style": "aline",
                              "waistband": "elastic"}, M, mat, prefix=prefix)
        for pc in pieces:
            if pc.name.endswith("WAISTBAND"):
                pc.name = _pn(prefix, "ELASTIC WAIST")
        return pieces
    o2 = {"ease": 20, "length": M["back"] * 0.52, "sleeve": "none",
          "neck": "v", "collar": "none", "closure": "none", "hem": "plain",
          "hood": False, "pocket": "none", "hem_scale": 1.0, "slit": False}
    pieces = build_top(o2, M, mat, prefix=f"{prefix}BODICE " if prefix else "BODICE ")
    pieces += build_skirt({"length": L - M["back"] * 0.52,
                           "sweep": 1.35 if style == "full" else 1.5,
                           "style": "aline", "waistband": "band"}, M, mat,
                          prefix=f"{prefix}SKIRT " if prefix else "SKIRT ")
    pieces.append(_strip(_pn(prefix, "STRAP"), 20, 320, "CUT 2",
                         "SATIN RIBBON"))
    return pieces


# --------------------------------------------------------------------------
# JUMPSUIT / ROMPER
# --------------------------------------------------------------------------
def build_jumpsuit(o, M, mat, prefix=""):
    bodice_L = M["back"] * 0.62
    o2 = {"ease": o.get("ease", 50), "length": bodice_L,
          "sleeve": o.get("sleeve", "none"), "neck": o.get("neck", "v"),
          "collar": "none", "closure": "none", "hem": "plain", "hood": False,
          "pocket": "none", "hem_scale": 1.0, "slit": False}
    pieces = [pc for pc in build_top(o2, M, mat,
                                     prefix=f"{prefix}BODICE " if prefix else "BODICE ")
              if not pc.name.endswith(("BAND", "CUFF"))]
    pant = build_pant({"inseam": o.get("inseam", M["inseam"] * 0.92),
                       "leg_open": M["hip"] * (0.26 if o.get("leg_style") == "wide" else 0.17),
                       "waistband": "band", "pockets": False, "pleats": 0,
                       "cuffs": False, "leg_style": o.get("leg_style", "straight"),
                       "rise": M["rise"] * 0.95}, M, mat,
                      prefix=f"{prefix}TROUSER " if prefix else "TROUSER ")
    pieces += pant
    return pieces


# --------------------------------------------------------------------------
# OVERALLS
# --------------------------------------------------------------------------
def build_overalls(o, M, mat, prefix=""):
    pieces = build_pant(o, M, mat, prefix=prefix)
    bib_w = M["chest"] / 4 + 20
    bib_h = M["back"] * 0.42
    bib = _p(_pn(prefix, "BIB"), "CUT 1", mat)
    bib.outline(
        line("top", (0, 0), (bib_w, 0)),
        cubic("side_r", (bib_w, 0), (bib_w * 1.02, bib_h * 0.5),
              (bib_w * 0.98, bib_h * 0.8), (bib_w, bib_h)),
        line("bottom", (bib_w, bib_h), (0, bib_h)),
        line("side_l", (0, bib_h), (0, 0)),
    )
    strap = _strip(_pn(prefix, "STRAP"), 42, M["back"] * 0.62, "CUT 2", mat)
    buckle = _strip(_pn(prefix, "STRAP TAB"), 46, 70, "CUT 2 + FUSE", mat)
    pieces += [bib, strap, buckle]
    _finish(bib, notches=[("top", 0.5, "H")])
    _finish(strap, grain=False)
    _finish(buckle, grain=False)
    return pieces


# --------------------------------------------------------------------------
# PONCHO / CAPE
# --------------------------------------------------------------------------
def build_poncho(o, M, mat, prefix=""):
    ease = o.get("ease", 140)
    F = (M["chest"] + ease) / 4.0 * o.get("sweep", 1.55)
    L = o.get("length", M["back"] + 320)
    nw = M["neck"] / 6 + 34
    p = _p(_pn(prefix, "PONCHO"), "CUT 1 ON FOLD", mat)
    p.outline(
        cubic("neck", (0, 74), (0, 34), (nw * 0.5, 0), (nw, 0)),
        cubic("shoulder", (nw, 0), (nw + (F - nw) * 0.5, 10),
              (F * 0.82, 30), (F, L * 0.36)),
        cubic("side", (F, L * 0.36), (F * 0.94, L * 0.72), (F * 0.66, L),
              (F * 0.40, L)),
        cubic("hem", (F * 0.40, L), (F * 0.28, L + 16), (F * 0.12, L + 16),
              (0, L)),
        line("cf", (0, L), (0, 74)),
    )
    _finish(p, notches=[("neck", 0.5, "F")], stitches=[("hem", 14)],
            fold=(0.0, 80, L, "CF FOLD"))
    return [p]


# --------------------------------------------------------------------------
# SASH / OBI / BELT
# --------------------------------------------------------------------------
def build_sash(o, M, mat, prefix=""):
    w = o.get("width") or M["waist"] * 0.98
    h = o.get("height") or 320
    p = _strip(_pn(prefix, "OBI SASH"), w, h, "CUT 1", mat)
    p.text(w * 0.5, h * 0.5, "SASH / OBI", 9.0, anchor="middle", family=MONO,
           weight=700, spacing=2.0)
    _finish(p, grain=False,
            stitches=[("top", 8), ("bottom", 8)])
    return [p]


# --------------------------------------------------------------------------
# dispatch
# --------------------------------------------------------------------------
BUILDERS = {
    "top": build_top,
    "pant": build_pant,
    "skirt": build_skirt,
    "dress": build_dress,
    "inner_bottom": build_inner_bottom,
    "inner_top": build_inner_top,
    "bra": build_bra,
    "slip": build_slip,
    "jumpsuit": build_jumpsuit,
    "overalls": build_overalls,
    "poncho": build_poncho,
    "sash": build_sash,
}


def build_part(part, M, mat):
    family = part["family"]
    builder = BUILDERS.get(family)
    if builder is None:
        raise ValueError(f"no block for family {family!r}")
    return builder(part.get("opts", {}), M, mat, prefix=part.get("prefix", ""))
