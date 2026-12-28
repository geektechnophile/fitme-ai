#!/usr/bin/env python3
"""Garment front / back technical flats (2D).

Replaces the 3D popup: instead of a shaded shell, the viewer shows the garment
as a CLO-style *technical flat* — a flat front elevation and a flat back
elevation, drawn in millimetres from the same measurement chart and the same
style options that drive the pattern blocks, so the drawing can never disagree
with the sheet.

    from patterncad import flat
    svg = flat.svg_for(spec, "front")     # or "back"

Everything is monochrome line art (ink outline, muted construction lines,
dashed topstitch) so it prints next to the sheet.
"""
import math
import re

from .core import INK, MUTED, LIGHT, STITCH, f

PAD = 70.0


# --------------------------------------------------------------------------
# path helpers — segments carry both end points so they can be mirrored
# --------------------------------------------------------------------------
def L(p0, p1):
    return ("L", p0, p1)


def C(p0, c1, c2, p1):
    return ("C", p0, c1, c2, p1)


def _pt(p):
    return f"{f(p[0])} {f(p[1])}"


def _flip(p):
    return (-p[0], p[1])


def _rev(seg):
    """Reverse a segment's direction (used when mirroring a half outline)."""
    if seg[0] == "L":
        return ("L", _flip(seg[2]), _flip(seg[1]))
    return ("C", _flip(seg[4]), _flip(seg[3]), _flip(seg[2]), _flip(seg[1]))


def path_d(segs, close=True):
    if not segs:
        return ""
    out = ["M" + _pt(segs[0][1])]
    for s in segs:
        if s[0] == "L":
            out.append("L" + _pt(s[2]))
        else:
            out.append("C" + " ".join(_pt(p) for p in s[2:]))
    if close:
        out.append("Z")
    return "".join(out)


def mirror(segs):
    """Right half -> left half, walking back towards the centre front."""
    return [_rev(s) for s in reversed(segs)]


class Fig:
    """Collects shapes for one elevation and tracks its bounds."""

    def __init__(self):
        self.shapes = []           # (cls, d, closed)
        self.texts = []            # (x, y, text, size, cls, anchor)

    # -- shape api ---------------------------------------------------------
    def add(self, segs, cls="o", close=True):
        self.shapes.append((cls, path_d(segs, close), close))

    def path(self, d, cls="o"):
        self.shapes.append((cls, d, True))

    def line(self, p0, p1, cls="t"):
        self.shapes.append((cls, f"M{_pt(p0)}L{_pt(p1)}", False))

    def poly(self, pts, cls="t", closed=False):
        d = "M" + " L".join(_pt(p) for p in pts)
        if closed:
            d += " Z"
        self.shapes.append((cls, d, closed))

    def rect(self, x0, y0, x1, y1, cls="t"):
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], cls, closed=True)

    def text(self, x, y, s, size=22, cls="lbl", anchor="middle"):
        self.texts.append((x, y, s, size, cls, anchor))

    # -- bounds ------------------------------------------------------------
    def bbox(self):
        xs, ys = [], []
        for _, d, _c in self.shapes:
            nums = [float(v) for v in
                    d.replace("M", " ").replace("L", " ").replace("C", " ")
                    .replace("Z", " ").split()]
            for i in range(0, len(nums) - 1, 2):
                xs.append(nums[i])
                ys.append(nums[i + 1])
        for x, y, _s, size, _c, _a in self.texts:
            xs += [x, x]
            ys += [y, y + size]
        if not xs:
            return (0, 0, 1, 1)
        return (min(xs), min(ys), max(xs), max(ys))


# --------------------------------------------------------------------------
# neckline geometry (shared by front and back)
# --------------------------------------------------------------------------
def _neck(style, nw, nd, back=False):
    """Segments from centre (0, nd) out to the shoulder-neck point (nw, y)."""
    p0 = (0.0, nd)
    if back:
        return [C(p0, (0, nd * 0.35), (nw * 0.55, 2), (nw, 2))], 2.0
    if style == "v":
        tip = nd * 1.35
        return [L((0, tip), (nw * 0.92, 10)), L((nw * 0.92, 10), (nw, 0))], 0.0
    if style == "square":
        y = nd * 1.15
        return [L(p0, (0, y)), L((0, y), (nw * 0.62, y)),
                L((nw * 0.62, y), (nw * 0.62, 18)),
                L((nw * 0.62, 18), (nw, 0))], 0.0
    if style == "boat":
        return [C(p0, (nw * 0.35, 26), (nw * 0.80, 6), (nw, 0))], 0.0
    if style == "offshoulder":
        return [C((0, nd * 0.9), (nw * 0.4, 18), (nw * 0.8, 12), (nw, 8))], 8.0
    if style == "scoop":
        return [C(p0, (nw * 0.28, nd * 0.92), (nw * 0.72, 6), (nw, 0))], 0.0
    if style == "sweetheart":
        return [C(p0, (nw * 0.22, nd * 0.7), (nw * 0.30, nd * 0.22),
                  (nw * 0.46, nd * 0.20)),
                C((nw * 0.46, nd * 0.20), (nw * 0.62, nd * 0.18),
                  (nw * 0.86, 6), (nw, 0))], 0.0
    if style == "halter":
        return [C(p0, (nw * 0.35, nd * 1.1), (nw * 0.75, nd * 0.55),
                  (nw * 0.92, 12)), L((nw * 0.92, 12), (nw, 0))], 0.0
    if style == "turtle":
        return [C(p0, (0, nd * 0.5), (nw * 0.5, 0), (nw, 0))], 0.0
    # crew
    return [C(p0, (nw * 0.12, nd * 0.55), (nw * 0.55, 0), (nw, 0))], 0.0


# --------------------------------------------------------------------------
# tops / dresses / outerwear
# --------------------------------------------------------------------------
def _top_geom(spec):
    M = spec["body"]
    o = spec["parts"][0]["opts"] or {}
    e = float(o.get("ease", 80))
    C_ = M["chest"]
    half_chest = (C_ + e) / 4.0
    half_waist = (M["waist"] + e * 0.75) / 4.0
    half_hip = (M["hip"] + e * 0.75) / 4.0
    half_sh = M["shoulder"] / 2.0 + 6
    nw = M["neck"] / 6.0 + 16
    ah = C_ * 0.222 + 8
    L_ = float(o.get("length", M["back"] + 105))
    nd = 74.0
    if o.get("neck") == "v":
        nd = 104.0
    elif o.get("neck") in ("scoop", "square", "sweetheart"):
        nd = 96.0
    elif o.get("neck") == "turtle":
        nd = 52.0
    if o.get("neck") in ("boat", "offshoulder"):
        nw *= 1.32
    if o.get("neck") == "halter":
        nw *= 0.74
    sweep = float(o.get("sweep", 1.0) or 1.0)
    if sweep > 1.02:                       # dresses / tunics flare below the waist
        half_hip = max(half_hip, half_chest * sweep)
    fit = e < 70
    return dict(M=M, o=o, e=e, C=C_, hc=half_chest, hw=half_waist, hh=half_hip,
                hs=half_sh, nw=nw, ah=ah, L=L_, nd=nd, fit=fit,
                sh_y=32.0, wy=min(L_ * 0.46, M["back"]),
                hy=min(L_ * 0.74, M["back"] + 190))


def _bezp(p0, c1, c2, p1, t):
    mt = 1.0 - t
    a, b, c, d = mt ** 3, 3 * mt * mt * t, 3 * mt * t * t, t ** 3
    return (a * p0[0] + b * c1[0] + c * c2[0] + d * p1[0],
            a * p0[1] + b * c1[1] + c * c2[1] + d * p1[1])


def seg_point(seg, t):
    """Point at *t* along a segment (line or cubic)."""
    if seg[0] == "L":
        p0, p1 = seg[1], seg[2]
        return (p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t)
    return _bezp(seg[1], seg[2], seg[3], seg[4], t)


def _sleeve_segs(g, side):
    """Sleeve as part of the silhouette: shoulder -> cuff -> underarm."""
    o, M = g["o"], g["M"]
    style = o.get("sleeve", "long")
    hs, sh_y, hc, ah = g["hs"], g["sh_y"], g["hc"], g["ah"]
    ah = g["ah"]
    slen = {"cap": ah + 34.0, "short": ah + 96.0,
            "three_quarter": max(M["sleeve"] * 0.76, ah + 300.0),
            "long": M["sleeve"] * 0.96}.get(style, M["sleeve"] * 0.96)
    half_w = max(66.0, g["C"] * 0.094)          # sleeve width at the top
    if style in ("short", "cap"):
        half_w *= 0.88
    cuff_w = half_w * (0.98 if style in ("short", "cap") else 0.74)
    ang = math.radians({"cap": 24.0, "short": 17.0,
                        "three_quarter": 5.0, "long": 3.0}.get(style, 5.0))
    S = (side * hs, sh_y)
    U = (side * hc, ah)
    d = (side * math.sin(ang), math.cos(ang))
    per = (side * math.cos(ang), -math.sin(ang))     # outward normal
    Cc = (S[0] + d[0] * slen - side * 10, S[1] + d[1] * slen)
    out = (Cc[0] + per[0] * cuff_w, Cc[1] + per[1] * cuff_w)
    inn = (Cc[0] - per[0] * cuff_w, Cc[1] - per[1] * cuff_w)
    # outer edge: shoulder -> cuff outer, bulging just past the arm
    outer = C(S, (S[0] + per[0] * 10, S[1] + slen * 0.12),
              (out[0] - per[0] * 16, out[1] - slen * 0.30), out)
    # inner edge: cuff inner -> underarm
    inner = L(inn, U)
    return [outer, L(out, inn), inner], dict(style=style, slen=slen,
                                             half_w=half_w, cuff_w=cuff_w,
                                             ang=ang, outer=outer, inner=inner,
                                             out=out, inn=inn, Cc=Cc)


def _armhole(g, side):
    hs, sh_y, hc, ah = g["hs"], g["sh_y"], g["hc"], g["ah"]
    S = (side * hs, sh_y)
    U = (side * hc, ah)
    return [C(S, (side * (hs + (hc - hs) * 0.34), sh_y + 26),
              (side * (hc - (hc - hs) * 0.06), ah * 0.56), U)]


def _hood(fig, g):
    nw = g["nw"]
    w = max(196.0, nw * 1.55)
    segs = [C((-w, 40), (-w * 1.08, -70), (-w * 0.84, -176), (-w * 0.38, -214)),
            C((-w * 0.38, -214), (-w * 0.13, -232), (w * 0.13, -232),
              (w * 0.38, -214)),
            C((w * 0.38, -214), (w * 0.84, -176), (w * 1.08, -70), (w, 40)),
            C((w, 40), (w * 0.5, 62), (-w * 0.5, 62), (-w, 40))]
    fig.add(segs, "behind", close=True)
    fig.line((0, 60), (0, -222), "t")
    fig.line((-w * 0.55, -164), (w * 0.55, -164), "st")


def _band(fig, o, nw, nd, band, back=False):
    """A stand/collar band riding outside the neckline."""
    base, _ny = _neck(o.get("neck") or "crew", nw, nd, back=back)
    outer = []
    for sg in base:
        if sg[0] == "C":
            outer.append(C((sg[1][0], sg[1][1] - band),
                           (sg[2][0], sg[2][1] - band), (sg[3][0], sg[3][1] - band),
                           (sg[4][0], sg[4][1] - band)))
        else:
            outer.append(L((sg[1][0], sg[1][1] - band), (sg[2][0], sg[2][1] - band)))
    fig.add(outer + [_rev(sg) for sg in reversed(outer)], "t", close=True)


def _collar(fig, g, back=False):
    o, nw, nd = g["o"], g["nw"], g["nd"]
    kind = o.get("collar", "none")
    if kind in ("none", None):
        return
    if kind == "shirt":
        band = 13.0
        base, _ny = _neck(o.get("neck") or "crew", nw, nd, back=back)
        outer = []
        for sg in base:
            if sg[0] == "C":
                outer.append(C((sg[1][0], sg[1][1] + band),
                               (sg[2][0], sg[2][1] + band * 0.5),
                               (sg[3][0], sg[3][1] + band * 0.5),
                               (sg[4][0], sg[4][1] + band)))
            else:
                outer.append(L((sg[1][0], sg[1][1] + band),
                               (sg[2][0], sg[2][1] + band)))
        fig.add(base + [_rev(sg) for sg in reversed(outer)], "t", close=True)
        if not back:
            for side in (-1, 1):
                a = (side * 4, nd * 0.66)
                b = (side * nw * 1.06, -4)
                tip = (side * nw * 0.98, nd * 0.86 + 34)
                c = (side * 6, nd * 0.98)
                segs = [C(a, (side * nw * 0.30, nd * 0.40),
                          (side * nw * 0.72, nd * 0.10), b),
                        C(b, (side * nw * 1.12, nd * 0.30),
                          (side * nw * 1.06, nd * 0.72), tip),
                        C(tip, (side * nw * 0.56, nd * 0.86),
                          (side * nw * 0.24, nd * 0.92), c),
                        L(c, a)]
                fig.add(segs, "t", close=True)
        else:
            fig.add([C((-nw * 1.04, 8), (-nw * 0.4, -8), (nw * 0.4, -8),
                       (nw * 1.04, 8)),
                     L((nw * 1.04, 8), (nw * 1.0, 34)),
                     L((nw * 1.0, 34), (-nw * 1.0, 34)),
                     L((-nw * 1.0, 34), (-nw * 1.04, 8))], "t", close=True)
        return
    if kind in ("mandarin", "polo", "band"):
        band = 26.0 if kind == "band" else 30.0
        base, _ny = _neck(o.get("neck") or "crew", nw + band * 0.5,
                          nd + (0 if back else band), back=back)
        outer = []
        for s in base:
            if s[0] == "C":
                outer.append(C((s[1][0], s[1][1] - band * (0.35 if back else 1.0)),
                               (s[2][0], s[2][1] - band), (s[3][0], s[3][1] - band),
                               (s[4][0], s[4][1] - band)))
            else:
                outer.append(L((s[1][0], s[1][1] - band), (s[2][0], s[2][1] - band)))
        fig.add(outer + [_rev(s) for s in reversed(outer)], "t", close=True)
        if kind == "polo" and not back:
            fig.line((-nw * 0.28, nd), (-nw * 0.28, nd + 96), "t")
            fig.line((nw * 0.28, nd), (nw * 0.28, nd + 96), "t")
        return
    if kind in ("lapel", "shawl"):
        if back:
            fig.add([C((-nw * 1.02, 6), (-nw * 0.45, -12), (nw * 0.45, -12),
                       (nw * 1.02, 6)),
                     L((nw * 1.02, 6), (nw * 0.98, 48)),
                     L((nw * 0.98, 48), (-nw * 0.98, 48)),
                     L((-nw * 0.98, 48), (-nw * 1.02, 6))], "t", close=True)
            return
        L_ = g["L"]
        bp = (0.0, L_ * 0.44)
        for side in (-1, 1):
            n1 = (side * nw * 0.94, 2)
            o1 = (side * nw * 1.34, 66)
            p1 = (side * nw * 0.78, 158)
            m1 = (side * 22, L_ * 0.30)
            if kind == "shawl":
                segs = [L(bp, m1),
                        C(m1, (side * nw * 0.34, L_ * 0.22),
                          (side * nw * 0.86, L_ * 0.10), n1),
                        C(n1, (side * nw * 1.30, L_ * 0.10),
                          (side * nw * 1.10, L_ * 0.34), bp)]
            else:
                segs = [L(bp, m1),
                        C(m1, (side * nw * 0.34, L_ * 0.22),
                          (side * nw * 0.88, L_ * 0.08), n1),
                        L(n1, o1), L(o1, p1),
                        C(p1, (side * nw * 0.52, L_ * 0.42),
                          (side * nw * 0.20, L_ * 0.44), bp)]
            fig.add(segs, "t", close=True)
            fig.line(bp, n1, "st")
        # back collar seen behind the neck
        fig.add([L((-nw * 1.02, 4), (nw * 1.02, 4)),
                 L((nw * 1.02, 4), (nw * 0.96, 40)),
                 L((nw * 0.96, 40), (-nw * 0.96, 40)),
                 L((-nw * 0.96, 40), (-nw * 1.02, 4))], "t", close=True)
        return


def _top(spec, back=False):
    fig = Fig()
    g = _top_geom(spec)
    if not g["o"].get("closure"):
        g["o"]["closure"] = spec.get("closure")
    o, nw, nd = g["o"], g["nw"], g["nd"]
    if o.get("hood"):
        _hood(fig, g)

    neck_segs, ny = _neck(o.get("neck") or "crew", nw, nd, back=back)
    hs, sh_y, hc, ah = g["hs"], g["sh_y"], g["hc"], g["ah"]
    L_ = g["L"]
    hem = o.get("hem", "plain")
    hw = g["hw"] if g["fit"] else (g["hc"] + g["hh"]) / 2
    dip = 46.0 if hem == "tail" else 0.0

    # right half: CF neck -> shoulder -> sleeve -> side seam -> hem corner
    segs = list(neck_segs)
    segs.append(L((nw, ny), (hs, sh_y)))
    if o.get("sleeve", "long") != "none":
        sl, _info = _sleeve_segs(g, +1)
        segs += sl
        sl_l, _ = _sleeve_segs(g, -1)
    else:
        segs += _armhole(g, +1)
        sl_l = _armhole(g, -1)
    segs.append(C((hc, ah), (hc * 1.012, ah + 70), (hw * 1.004, g["wy"] - 70),
                  (hw, g["wy"])))
    segs.append(C((hw, g["wy"]), (hw * 1.008, g["wy"] + 60),
                  (g["hh"], g["hy"] - 70), (g["hh"], g["hy"])))
    segs.append(C((g["hh"], g["hy"]), (g["hh"] * 1.004, g["hy"] + 60),
                  (g["hh"] * 0.995, L_ - 40), (g["hh"] * 0.99, L_)))
    right = segs
    left = mirror(segs)
    if dip:
        hem_seg = [C((g["hh"] * 0.99, L_), (g["hh"] * 0.5, L_ + dip),
                     (-g["hh"] * 0.5, L_ + dip), (-g["hh"] * 0.99, L_))]
    else:
        hem_seg = [L((g["hh"] * 0.99, L_), (-g["hh"] * 0.99, L_))]
    fig.add(right + hem_seg + left, "o", close=True)

    # centre front / centre back
    cf_top = nd if not back else 30.0
    fig.line((0, cf_top), (0, L_ + dip * 0.85), "cf")

    if o.get("sleeve", "long") != "none":
        for sd in (-1, 1):
            fig.add(_armhole(g, sd), "t", close=False)
    # sleeve seams (inner edge reads as the underarm seam)
    if o.get("sleeve", "long") != "none":
        for sd in (-1, 1):
            info = _sleeve_segs(g, sd)[1]
            fig.add([info["inner"]], "t", close=False)
            # cuff + cuff band
            cuff_out, cuff_in = info["out"], info["inn"]
            band_t = {"band": 0.90, "cuff": 0.90}.get("band", 0.90)
            if o.get("hem") == "band" or o.get("cuffs"):
                t = 0.90
                p_out = seg_point(info["outer"], t)
                p_in = seg_point(info["inner"], 1 - t)
                fig.line(p_out, p_in, "t")
                fig.line((p_out[0], p_out[1] + 14), (p_in[0], p_in[1] + 14), "st")

    if hem == "band":
        yb = L_ - 82
        fig.line((-g["hh"] * 0.995, yb), (g["hh"] * 0.995, yb), "t")
        fig.line((-g["hh"] * 0.995, yb - 12), (g["hh"] * 0.995, yb - 12), "st")
        for sd in (-1, 1):
            fig.line((sd * g["hh"] * 0.99, yb), (sd * g["hh"] * 0.99, L_), "t")

    _collar(fig, g, back)
    _closure(fig, g, back)
    _details(fig, g, back)
    return fig, g


def _closure(fig, g, back):
    o, nd, L_ = g["o"], g["nd"], g["L"]
    kind = o.get("closure") or "none"
    if back:
        if kind in ("button", "placket", "zip"):
            fig.line((0, 30), (0, L_ - 6), "t")
        return
    if kind in ("button", "placket"):
        fig.line((0, nd), (0, L_ - 6), "t")
        fig.line((24, nd + 18), (24, L_ - 16), "st")
        n = max(4, int((L_ - nd - 60) / 92))
        for i in range(n):
            y = nd + 62 + i * ((L_ - nd - 120) / max(1, n - 1))
            fig.rect(-4.5, y - 14, 4.5, y + 14, "btn")
    elif kind == "zip":
        fig.line((0, nd), (0, L_ - 6), "t")
        fig.line((-10, nd + 18), (-10, L_ - 20), "st")
        fig.line((10, nd + 18), (10, L_ - 20), "st")
        fig.rect(-7, nd + 6, 7, nd + 42, "btn")
    elif kind == "wrap":
        for sd in (-1, 1):
            fig.add([C((0, nd), (sd * g["nw"] * 0.9, nd + 60),
                       (sd * g["hh"] * 0.8, g["hy"]), (sd * g["hh"] * 0.9, L_ * 0.9))],
                    "t", close=False)
    elif kind == "tie":
        fig.line((0, nd), (0, L_ - 6), "st")


def _details(fig, g, back):
    o, L_ = g["o"], g["L"]
    pocket = o.get("pocket", "none")
    if pocket == "patch" and not back:
        pw, ph = 128.0, 132.0
        y0 = g["ah"] + 46
        x0 = g["hc"] * 0.34
        fig.rect(x0, y0, x0 + pw, y0 + ph, "t")
        fig.line((x0 + 10, y0 + 13), (x0 + pw - 10, y0 + 13), "st")
        fig.poly([(x0 + 8, y0), (x0 + pw * 0.5, y0 + 22), (x0 + pw - 8, y0)], "t")
    if pocket == "kangaroo" and not back:
        pw = g["hc"] * 0.72
        y0 = L_ * 0.56
        y1 = L_ * 0.86
        segs = [C((-pw, y0), (-pw * 0.9, y0 + 60), (-pw * 0.66, y0 + 90),
                  (-pw * 0.46, y0 + 96)),
                L((-pw * 0.46, y0 + 96), (pw * 0.46, y0 + 96)),
                C((pw * 0.46, y0 + 96), (pw * 0.66, y0 + 90),
                  (pw * 0.9, y0 + 60), (pw, y0)),
                L((pw, y0), (pw * 0.96, y1)),
                L((pw * 0.96, y1), (-pw * 0.96, y1)),
                L((-pw * 0.96, y1), (-pw, y0))]
        fig.add(segs, "t", close=True)
        for sd in (-1, 1):
            fig.line((sd * pw * 0.30, y0 + 104), (sd * pw * 0.30, y1 - 14), "st")
    if g["fit"]:
        for sd in (-1, 1):
            x = sd * g["hc"] * 0.42
            top = g["ah"] + 70
            bot = g["wy"] + 6
            fig.poly([(x, top), (x + sd * 11, (top + bot) / 2), (x, bot),
                      (x - sd * 11, (top + bot) / 2)], "t", closed=True)
    if o.get("slit"):
        for sd in (-1, 1):
            fig.line((sd * g["hh"] * 0.965, L_ - 170),
                     (sd * g["hh"] * 0.965, L_), "t")
    if back:
        if o.get("collar") in ("shirt", "lapel", "band") or o.get("yoke"):
            y = g["ah"] * 0.80
            fig.add([C((-g["hc"] * 0.99, y), (-g["hc"] * 0.5, y + 20),
                       (g["hc"] * 0.5, y + 20), (g["hc"] * 0.99, y))],
                    "t", close=False)
        if o.get("vent"):
            fig.line((0, L_ - 200), (0, L_), "t")


# --------------------------------------------------------------------------
# trousers
# --------------------------------------------------------------------------
def _pant(spec, back=False):
    fig = Fig()
    M = spec["body"]
    o = spec["parts"][0].get("opts") or {}
    e = float(o.get("ease", 60))
    ww = (M["waist"] + e) / 4.0
    hh = (M["hip"] + e) / 4.0
    rise = float(o.get("rise", M["rise"]))
    inseam = float(o.get("inseam", M["inseam"]))
    band = float(o.get("band", 44))
    short = o.get("short")
    total = rise + (min(inseam, short) if short else inseam)
    leg_out = hh - (46.0 if not short else 16.0)
    hem_w = float(o.get("hem_w", 0)) or (leg_out - 30.0)
    crotch_y = rise + 26
    crotch_x = 8.0

    right = [C((ww, 0), (ww + 8, band * 0.5), (ww + 12, band * 0.5), (ww + 12, band)),
             C((ww + 12, band), (hh, band + rise * 0.55),
               (leg_out, total - (total - band) * 0.35), (leg_out, total)),
             L((leg_out, total), (hem_w * 0.10 + 10, total)),
             C((hem_w * 0.10 + 10, total), (hem_w * 0.14 + 10, crotch_y + 120),
               (crotch_x * 1.4, crotch_y + 40), (crotch_x, crotch_y))]
    left = mirror(right)
    crotch_seg = [C((crotch_x, crotch_y), (crotch_x * 0.5, crotch_y + 16),
                    (-crotch_x * 0.5, crotch_y + 16), (-crotch_x, crotch_y))]
    fig.add(right + crotch_seg + left, "o", close=True)

    # waistband
    fig.line((-ww, band), (ww, band), "t")
    fig.line((0, 0), (0, band), "t")
    for i in range(5):
        x = -ww * 0.86 + i * (ww * 1.72 / 4)
        fig.rect(x - 8, -14 if i in (0, 4) else 0, x + 8, band - 2, "t")
    if back:
        fig.line((0, band), (0, crotch_y), "t")
        y = band + rise * 0.42
        fig.add([C((-ww * 0.98, y), (-ww * 0.4, y + 26), (ww * 0.4, y + 26),
                   (ww * 0.98, y))], "t", close=False)
        for sd in (-1, 1):
            px = sd * hh * 0.46
            py = y + 74
            pw, ph = 168.0, 158.0
            segs = [L((px - pw / 2, py), (px + pw / 2, py)),
                    L((px + pw / 2, py), (px + pw / 2, py + ph - 26)),
                    L((px + pw / 2, py + ph - 26), (px, py + ph)),
                    L((px, py + ph), (px - pw / 2, py + ph - 26)),
                    L((px - pw / 2, py + ph - 26), (px - pw / 2, py))]
            fig.add(segs, "t", close=True)
            fig.line((px - pw / 2 + 10, py + 12), (px + pw / 2 - 10, py + 12), "st")
    else:
        # fly + front pockets + coin pocket
        fig.add([L((0, band), (0, crotch_y - 70)),
                 C((0, crotch_y - 70), (6, crotch_y - 30), (18, crotch_y - 12),
                   (36, crotch_y - 4))], "t", close=False)
        fig.line((14, band + 10), (14, crotch_y - 60), "st")
        for sd in (-1, 1):
            fig.add([C((sd * (ww * 0.90), band + 4), (sd * (ww * 0.80), band + 60),
                       (sd * (ww * 0.66), band + 96), (sd * (ww * 0.56), band + 150))],
                    "t", close=False)
            fig.add([C((sd * (ww * 0.94), band + 4), (sd * (ww * 0.84), band + 66),
                       (sd * (ww * 0.70), band + 104), (sd * (ww * 0.60), band + 158))],
                    "st", close=False)
        fig.rect(ww * 0.30, band + 26, ww * 0.56, band + 84, "t")
        fig.line((ww * 0.30, band + 36), (ww * 0.56, band + 36), "st")

    # crease + hem band
    for sd in (-1, 1):
        fig.line((sd * (leg_out * 0.62 + hem_w * 0.2), band + 30),
                 (sd * (hem_w * 0.66), total - 16), "st")
    if o.get("hem") == "band" or o.get("cuff") or short:
        fig.line((-leg_out, total - 52), (10, total - 52), "t")
        fig.line((10, total - 52), (leg_out, total - 52), "t")
    fig.text(0, total + 90, "FRONT" if not back else "BACK")
    return fig, M


# --------------------------------------------------------------------------
# skirts
# --------------------------------------------------------------------------
def _skirt(spec, back=False):
    fig = Fig()
    M = spec["body"]
    o = spec["parts"][0].get("opts") or {}
    e = float(o.get("ease", 40))
    ww = (M["waist"] + e) / 4.0
    hw = (M["hip"] + e) / 4.0
    L_ = float(o.get("length", M["back"] + 240))
    hem = float(o.get("hem_scale", 1.0)) * hw
    band = 40.0
    flare = o.get("flare", "a")
    if flare == "pencil":
        hem = hw * 0.78
    elif flare == "a":
        hem = hw * 1.16
    elif flare == "full":
        hem = hw * 1.7
    hip_y = min(L_ * 0.42, 210)
    segs_r = [C((ww, band), (ww + 14, band + 40), (hw, hip_y - 40), (hw, hip_y)),
              C((hw, hip_y), (hw + 6, hip_y + (L_ - hip_y) * 0.5), (hem, L_ - 60),
                (hem, L_))]
    right = segs_r
    left = mirror(segs_r)
    hemd = [L((-hem, L_), (hem, L_))]
    fig.add(right + hemd + left, "o", close=True)
    fig.line((-ww, band), (ww, band), "t")
    if flare in ("pleat", "box"):
        n = 6
        for i in range(1, n):
            t = i / float(n)
            x0 = -hem + 2 * hem * t
            fig.line((x0 * 0.45, band), (x0, L_), "t")
    if back:
        fig.line((0, band), (0, L_ - 20), "t")
        fig.line((0, L_ - 190), (0, L_), "t")
        if o.get("zip"):
            fig.line((0, band), (0, band + 180), "st")
    else:
        for sd in (-1, 1):
            fig.poly([(sd * ww * 0.42, band + 20), (sd * ww * 0.46, band + 140),
                      (sd * ww * 0.42, L_ * 0.62), (sd * ww * 0.38, band + 140)],
                     "t", closed=True)
    fig.text(0, L_ + PAD * 0.8, "FRONT" if not back else "BACK")
    return fig, M


# --------------------------------------------------------------------------
# dresses / jumpsuits / overalls / poncho / sash / innerwear
# --------------------------------------------------------------------------
def _dress(spec, back=False):
    fig, g = _top(spec, back)
    return fig, g["M"]


def _jumpsuit(spec, back=False):
    fig = Fig()
    M = spec["body"]
    o = spec["parts"][0].get("opts") or {}
    e = float(o.get("ease", 70))
    hc = (M["chest"] + e) / 4.0
    ww = (M["waist"] + e) / 4.0
    hh = (M["hip"] + e) / 4.0
    rise = float(M["rise"]) + 40
    inseam = float(M["inseam"]) * 0.92
    total = rise + inseam
    hs = M["shoulder"] / 2.0 + 10
    nw = M["neck"] / 6.0 + 16
    ah = M["chest"] * 0.222 + 10
    ns, ny = _neck(o.get("neck") or "crew", nw, 74 if not back else 30, back=back)
    segs = list(ns) + [L((nw, ny), (hs, 30)),
                       C((hs, 30), (hs + (hc - hs) * 0.5, 64), (hc, ah * 0.55),
                         (hc, ah)),
                       C((hc, ah), (hc, ah + 120), (ww, M["back"] - 60),
                         (ww, M["back"])),
                       C((ww, M["back"]), (ww * 1.02, M["back"] + 90),
                         (hh, M["back"] + 130), (hh, rise)),
                       L((hh, rise), (hh * 0.86, rise + 40)),
                       C((hh * 0.86, rise + 40), (hh * 0.8, total * 0.7),
                         (hh * 0.62, total - 60), (hh * 0.58, total)),
                       L((hh * 0.58, total), (hh * 0.24, total))]
    left = mirror(segs)
    inner_r = [C((hh * 0.24, total), (hh * 0.2, rise + 120), (40, rise + 60),
                 (12, rise + 20))]
    inner_l = [C((-12, rise + 20), (-hh * 0.2, rise + 120),
                 (-hh * 0.24, total - 40), (-hh * 0.24, total))]
    fig.add(segs + inner_r + inner_l + left, "o", close=True)
    fig.line((0, ny), (0, rise - 20), "cf")
    _closure(fig, dict(o=o, nd=ny, nw=nw, hh=hh, hy=M["back"], L=rise, ah=ah,
                       fit=False), back)
    fig.text(0, total + PAD * 0.8, "FRONT" if not back else "BACK")
    return fig, M


def _inner_top(spec, back=False):
    fig, g = _top(spec, back)
    return fig, g["M"]


def _inner_bottom(spec, back=False):
    fig = Fig()
    M = spec["body"]
    o = spec["parts"][0].get("opts") or {}
    ww = (M["waist"] + 30) / 4.0
    hh = (M["hip"] + 20) / 4.0
    L_ = M["rise"] * 0.86
    segs = [L((-ww, 0), (-ww * 0.98, 30)),
            C((-ww * 0.98, 30), (-hh, 60), (-hh, L_ * 0.5), (-hh * 0.86, L_)),
            C((-hh * 0.86, L_), (-hh * 0.5, L_ * 0.2), (-hh * 0.2, L_ * 0.62),
              (0, L_ * 0.5)),
            C((0, L_ * 0.5), (hh * 0.2, L_ * 0.62), (hh * 0.5, L_ * 0.2),
              (hh * 0.86, L_)),
            C((hh * 0.86, L_), (hh, L_ * 0.5), (hh, 60), (ww * 0.98, 30)),
            L((ww * 0.98, 30), (ww, 0))]
    fig.add(segs, "o", close=True)
    fig.line((-ww, 34), (ww, 34), "t")
    fig.line((0, 34), (0, L_ * 0.46), "t")
    if back:
        fig.line((0, L_ * 0.5), (0, L_), "t")
    fig.text(0, L_ + PAD * 0.8, "FRONT" if not back else "BACK")
    return fig, M


def _bra(spec, back=False):
    """Bra elevation: cups (or wings) above an underband at the ribcage.

    The figure's y grows downward (the sheet's convention), so the band is
    drawn at the bottom of the elevation and the straps reach to the top.
    """
    fig = Fig()
    M = spec["body"]
    B = (M["chest"] + 20) / 2.0          # half the band, CF to side seam
    BH = 32.0                            # underband depth
    H = M["back"] * 0.30                 # cup / wing height
    strap = 44.0                         # strap run above the cup
    y_top = 0.0
    y_cup = strap
    y_band = strap + H
    y_bot = y_band + BH
    # underband wraps the ribcage — always at the bottom of the elevation
    fig.rect(-B, y_band, B, y_bot, "o")
    for dy in (9, BH - 9):
        fig.line((-B + 6, y_band + dy), (B - 6, y_band + dy), "st")
    fig.text(0, y_bot + 12, "UNDERBAND", 7)
    if not back:
        for sd in (-1, 1):               # one cup each side of CF
            fig.add([C((0, y_band), (sd * B * 0.30, y_cup + H * 0.38),
                       (sd * B * 0.92, y_cup + H * 0.14), (sd * B, y_band)),
                     L((sd * B, y_band), (0, y_band))], "o", close=True)
            fig.line((sd * B * 0.86, y_band - H * 0.10),        # strap
                     (sd * B * 0.62, y_top), "t")
        fig.text(-B * 0.52, y_cup + H * 0.66, "CUP", 9)
        fig.text(B * 0.52, y_cup + H * 0.66, "CUP", 9)
        fig.text(B * 0.72, y_top + 12, "STRAP", 6)
    else:
        fig.rect(-B, y_band - H * 0.72, B, y_band, "o")         # wing panels
        for sd in (-1, 1):
            fig.line((sd * B * 0.62, y_band - H * 0.72),
                     (sd * B * 0.62, y_top), "t")               # strap
        fig.line((0, y_band - H * 0.72 + 6), (0, y_band - 6), "t")   # hook+eye
        fig.text(0, y_band - H * 0.34, "WING", 9)
        fig.text(B * 0.72, y_top + 12, "STRAP", 6)
    return fig, M


def _poncho(spec, back=False):
    fig = Fig()
    M = spec["body"]
    o = spec["parts"][0].get("opts") or {}
    w = (M["chest"] + 120) / 4.0 + 30
    L_ = float(o.get("length", M["back"] + 160))
    nw = M["neck"] / 6.0 + 14
    segs = [_neck(o.get("neck") or "crew", nw, 80, back=back)[0][0]]
    segs = list(_neck(o.get("neck") or "crew", nw, 76, back=back)[0])
    segs += [L((nw, 0), (w * 0.86, L_ * 0.42)),
             C((w * 0.86, L_ * 0.42), (w * 0.92, L_ * 0.72), (w, L_ * 0.92),
               (w, L_)),
             L((w, L_), (0, L_ - 30))]
    left = mirror(segs)
    fig.add(segs + left, "o", close=True)
    fig.line((0, 76), (0, L_ - 30), "cf")
    # hem and neckline topstitching — a ruana is finished, not raw-edged
    for sd in (-1, 1):
        fig.line((sd * (nw + 4), 84), (sd * w * 0.96, L_ * 0.42 + 12), "st")
        fig.line((sd * (w - 14), L_ - 34 - 6), (sd * 14, L_ - 36), "st")
    fig.text(0, L_ + PAD * 0.7, "FRONT" if not back else "BACK")
    return fig, M


def _sash(spec, back=False):
    fig = Fig()
    M = spec["body"]
    o = spec["parts"][0].get("opts") or {}
    h = float(o.get("width", 210))
    w = float(o.get("length", M["waist"] * 1.1))
    if not back:
        fig.add([L((-w / 2, 0), (w / 2, 0)), L((w / 2, 0), (w / 2, h)),
                 L((w / 2, h), (-w / 2, h)), L((-w / 2, h), (-w / 2, 0))],
                "o", close=True)
        for i in range(4):
            x = -w / 2 + (i + 0.5) * w / 4
            fig.line((x, 12), (x, h - 12), "t")
        for yy in (8, h - 8):                # edge topstitching, both long edges
            fig.line((-w / 2 + 8, yy), (w / 2 - 8, yy), "st")
        fig.text(0, h + PAD * 0.6, "FRONT")
    else:
        fig.add([C((-w / 2, h * 0.4), (-w * 0.3, 0), (w * 0.3, 0), (w / 2, h * 0.4)),
                 C((w / 2, h * 0.4), (w * 0.42, h * 0.9), (w * 0.2, h),
                   (0, h)),
                 C((0, h), (-w * 0.2, h), (-w * 0.42, h * 0.9),
                   (-w / 2, h * 0.4))], "o", close=True)
        fig.line((0, 0), (0, h), "t")
        for yy in (10, h - 10):
            fig.line((-w * 0.44, yy), (w * 0.44, yy), "st")
        fig.text(0, h + PAD * 0.6, "BACK")
    return fig, M


_FAMILY = {
    "top": _top, "dress": _dress, "pant": _pant, "skirt": _skirt,
    "jumpsuit": _jumpsuit, "overalls": _jumpsuit, "inner_top": _inner_top,
    "inner_bottom": _inner_bottom, "bra": _bra, "slip": _inner_top,
    "poncho": _poncho, "sash": _sash,
}


# --------------------------------------------------------------------------
# document
# --------------------------------------------------------------------------
STYLE = """
.o{fill:#ffffff;stroke:#101418;stroke-width:3.2;stroke-linejoin:round}
.sleeve{fill:#ffffff;stroke:#101418;stroke-width:3.0;stroke-linejoin:round}
.behind{fill:#f4f5f7;stroke:#101418;stroke-width:2.6;stroke-linejoin:round}
.t{fill:none;stroke:#101418;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
.cf{fill:none;stroke:#101418;stroke-width:1.4;stroke-dasharray:26 10 5 10}
.st{fill:none;stroke:#5d6570;stroke-width:1.2;stroke-dasharray:9 8}
.btn{fill:#ffffff;stroke:#101418;stroke-width:1.6}
.lbl{fill:#101418;font:600 26px ui-monospace,Menlo,'DejaVu Sans Mono',monospace;
     letter-spacing:.22em;text-transform:uppercase}
.cap{fill:#6d7682;font:500 20px ui-monospace,Menlo,'DejaVu Sans Mono',monospace;
     letter-spacing:.16em;text-transform:uppercase}
.rule{fill:none;stroke:#c9ced6;stroke-width:1.4}
"""


def _area(pc):
    x0, y0, x1, y1 = pc.bbox()
    return abs((x1 - x0) * (y1 - y0))


def _pick(pieces, needle, exclude=()):
    cands = [p for p in pieces
             if needle in p.name.upper()
             and not any(x in p.name.upper() for x in exclude)]
    return max(cands, key=_area) if cands else None


def _rot(px, py, deg):
    a = math.radians(deg)
    return (px * math.cos(a) - py * math.sin(a),
            px * math.sin(a) + py * math.cos(a))


def _path_points(d):
    try:
        nums = [float(v) for v in d.replace("M", " ").replace("L", " ")
                .replace("C", " ").replace("Z", " ").replace(",", " ").split()]
    except ValueError:
        return []
    return [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]


def _bbox_pts(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _seg_point(name, idx):
    try:
        pts = name
    except Exception:                                   # noqa: BLE001
        return None
    return pts


def assemble(spec, pieces, view="front"):
    """Draw the garment *from its own pattern pieces*.

    The elevation is the sewn garment: the front (or back) panel mirrored about
    its centre line, the drafted sleeve set into the armhole, the drafted collar
    on the neckline.  Nothing is approximated — the silhouette is the cut line.
    """
    want = "BACK" if view == "back" else "FRONT"
    skip = ("SLEEVE", "COLLAR", "CUFF", "BAND", "POCKET", "YOKE", "HOOD",
            "FACING", "PLACKET", "WAISTBAND", "TIE", "BELT")
    def _is_panel(p_):
        n = p_.name.upper()
        if "WAISTBAND" in n:                         # spans the centre seam
            return True
        if want not in n:
            return False
        if "YOKE" in n:
            return True
        return not any(k in n for k in skip)

    panels = [p for p in pieces if _is_panel(p)]
    if not panels:
        return None

    def _order(p_):
        n = p_.name.upper()
        if "WAISTBAND" in n:
            return 0                                  # sits on the waist seam
        if "YOKE" in n:
            return 1
        return 2

    panels.sort(key=lambda p_: (_order(p_), p_.bbox()[1]))
    body = panels[-1]                                # the big panel drives it

    bx0, by0, bx1, by1 = body.bbox()
    mx = getattr(body, "mirror_x", 0.0) or 0.0      # centre-front line
    stack, y_prev = [], None
    for i, p_ in enumerate(panels):
        px0, py0, px1, py1 = p_.bbox()
        dy = -py0 if y_prev is None else y_prev - py0
        stack.append((p_, dy))
        y_prev = py1 + dy
    if y_prev is not None:
        by1 = max(y_prev, by1)
    by0 = 0.0
    hw = max([max(abs(p_.bbox()[2] - (getattr(p_, "mirror_x", 0.0) or 0.0)),
                  abs(p_.bbox()[0] - (getattr(p_, "mirror_x", 0.0) or 0.0)))
              for p_ in panels] + [abs(bx1 - mx), abs(bx0 - mx)])
    out = []
    ext = [(mx - hw, by0), (mx + hw, by0), (mx + hw, by1), (mx - hw, by1)]

    # ---- hood (behind everything) ---------------------------------------
    hood = _pick(pieces, "HOOD")
    if hood is not None and view != "back":
        hx0, hy0, hx1, hy1 = hood.bbox()
        hw_, hh_ = hx1 - hx0, hy1 - hy0
        try:
            npts0 = body.edge_points("neck")
        except Exception:                               # noqa: BLE001
            npts0 = []
        nd0 = npts0[0][1] if npts0 else 60.0
        k = min(2.0, (hw * 1.55) / max(1.0, hw_))
        tx, ty = -k * (hx0 + hw_ / 2.0), nd0 + 40.0 - k * hy1
        hg = (f'<g transform="translate({f(tx)} {f(ty)}) scale({f(k, 4)})">'
              f'<path d="{hood.cut_path()}" class="behind"/></g>')
        out.append(hg)
        out.append(f'<g transform="scale(-1 1)">{hg}</g>')
        ext += [(-k * hw_ / 2, ty + k * hy0), (k * hw_ / 2, nd0 + 40)]

    # ---- sleeve, set into the armhole -----------------------------------
    sl = _pick(pieces, "SLEEVE")
    arm = None
    if sl is not None:
        try:
            pts = body.edge_points("armhole")
        except Exception:                               # noqa: BLE001
            pts = []
        if len(pts) >= 2:
            S, U = pts[0], pts[-1]
            arm = (S, U)
            # cap chord of the sleeve piece: outer underarm corner -> inner
            capf = [e for e in sl.edges if e.name == "cap_f"]
            capb = [e for e in sl.edges if e.name == "cap_b"]
            if capf and capb:
                A = capf[0].pts[-1]
                B = capb[0].pts[-1]
                # the sleeve hangs from the shoulder at a drafting angle
                ang = math.radians(18.0)
                apex = (S[0] + 0.10 * abs(B[0] - A[0]), S[1])
                names = ("side_f", "cuff", "side_b", "cap_b", "cap_f")
                d = sl.edge_path(names, move_first=True)
                tr = (f"translate({f(apex[0])} {f(apex[1])}) "
                      f"rotate({f(-math.degrees(ang))})")
                extra = ""
                if _pick(pieces, "CUFF") is not None:
                    yb = sl.bbox()[3] - 70.0
                    try:
                        xa = sl.x_at_y("side_f", yb)
                        xb = sl.x_at_y("side_b", yb)
                    except Exception:                   # noqa: BLE001
                        xa, xb = A[0], B[0]
                    extra = (f'<path d="M{f(xa)} {f(yb)}L{f(xb)} {f(yb)}" class="t"/>'
                             f'<path d="M{f(xa)} {f(yb + 12)}L{f(xb)} {f(yb + 12)}" class="st"/>')
                grp = (f'<g transform="{tr}"><path d="{d}" class="sleeve"/>'
                       f'{extra}</g>')
                out.append(grp)
                out.append(f'<g transform="scale(-1 1)">{grp}</g>')
                ca, sa = math.cos(-ang), math.sin(-ang)
                x0_, y0_, x1_, y1_ = sl.bbox()
                for cx, cy in ((x0_, y0_), (x1_, y0_), (x0_, y1_), (x1_, y1_)):
                    rx = apex[0] + cx * ca - cy * sa
                    ry = apex[1] + cx * sa + cy * ca
                    ext.append((rx, ry))
                    ext.append((-rx, ry))

    # ---- body panel, mirrored about the centre line ---------------------
    mx = getattr(body, "mirror_x", 0.0) or 0.0
    inner = []
    for p_, dy in stack:
        pmx = getattr(p_, "mirror_x", 0.0) or 0.0
        d = p_.cut_path()
        mk = _markup(getattr(p_, "marks", []) or [])
        sx = 1.0
        if "WAISTBAND" in p_.name.upper() and panels and len(panels) > 1:
            below = panels[1] if panels[0] is p_ else panels[-1]
            pb = below.bbox()
            top = [q for q in (q for e in below.edges for q in e.pts)
                   if q[1] <= pb[1] + 8]
            wtarget = ((max(q[0] for q in top) - min(q[0] for q in top))
                       if top else pb[2] - pb[0])
            pw = p_.bbox()[2] - p_.bbox()[0]
            if pw > 1 and wtarget > 1:
                sx = wtarget / pw
        tf = ""
        if dy:
            tf += f"translate(0 {f(dy)}) "
        if abs(sx - 1.0) > 1e-6:
            tf += f"scale({f(sx, 4)} 1) "
        piece_svg = f'<path d="{d}" class="t"/>{mk}'
        if tf:
            inner.append(f'<g transform="{tf.strip()}">{piece_svg}</g>')
        else:
            inner.append(piece_svg)
        if pmx != mx:                                # align centre lines
            inner[-1] = (f'<g transform="translate({f(mx - pmx)} 0)">'
                         f'{inner[-1]}</g>')
    blob = "".join(inner)
    out.append(blob)
    mirror = "scale(-1 1)" if not mx else f"translate({f(2 * mx)} 0) scale(-1 1)"
    out.append(f'<g transform="{mirror}">{blob}</g>')

    # ---- collar (drawn on the neckline) ---------------------------------
    o = (spec.get("parts") or [{}])[0].get("opts") or {}
    try:
        npts = body.edge_points("neck")
    except Exception:                                   # noqa: BLE001
        npts = []
    nd = npts[0][1] if npts else 60.0
    if len(npts) >= 2 and (o.get("collar") or "none") != "none":
        P, Q = npts[0], npts[-1]
        cg = Fig()
        g2 = dict(o=o, nw=abs(Q[0] - P[0]), nd=abs(P[1] - Q[1]) or 60.0,
                  L=by1, sh_y=Q[1], ah=(by1 * 0.3), hc=bx1,
                  M=spec.get("body") or {})
        _collar(cg, g2, back=(view == "back"))
        for cls, d, _closed in cg.shapes:
            out.append(f'<path d="{d}" class="{cls}"/>')
            for cx, cy in _path_points(d):
                ext.append((cx, cy))
                ext.append((-cx, cy))

    # ---- closure + pocket ------------------------------------------------
    o = (spec.get("parts") or [{}])[0].get("opts") or {}
    kind = o.get("closure") or spec.get("closure") or "none"
    try:
        npts = body.edge_points("neck")
    except Exception:                                   # noqa: BLE001
        npts = []
    nd = npts[0][1] if npts else 60.0
    L_ = by1
    if view != "back" and kind in ("button", "placket", "zip"):
        out.append(f'<path d="M0 {f(nd)}L0 {f(L_ - 6)}" class="cf"/>')
        if kind == "zip":
            out.append(f'<path d="M-10 {f(nd + 18)}L-10 {f(L_ - 20)}" class="st"/>')
            out.append(f'<path d="M10 {f(nd + 18)}L10 {f(L_ - 20)}" class="st"/>')
        else:
            n = max(4, int((L_ - nd - 60) / 92))
            for i in range(n):
                y = nd + 62 + i * ((L_ - nd - 120) / max(1, n - 1))
                out.append(f'<rect x="-5" y="{f(y - 14)}" width="10" '
                           f'height="28" rx="3" class="btn"/>')
                ext += [(-6, y - 15), (6, y + 15)]
    if _pick(pieces, "HEM BAND") is not None and view != "back":
        yb = by1 - 84.0
        out.append(f'<path d="M{f(bx0)} {f(yb)}L{f(mx)} {f(yb)}" class="t"/>')
        out.append(f'<path d="M{f(bx0)} {f(yb - 12)}L{f(mx)} {f(yb - 12)}" class="st"/>')
    wb = _pick(pieces, "WAISTBAND")
    if wb is not None:
        out.append(f'<path d="M{f(bx0)} {f(by0 + 44)}L{f(mx)} {f(by0 + 44)}" class="t"/>')
        out.append(f'<path d="M{f(bx0)} {f(by0 + 32)}L{f(mx)} {f(by0 + 32)}" class="st"/>')
    kg = _pick(pieces, "KANGAROO")
    if kg is not None and view != "back":
        kx0, ky0, kx1, ky1 = kg.bbox()
        kw, kh = kx1 - kx0, ky1 - ky0
        tt = f'translate({f(-kw / 2)} {f(by1 - kh * 1.12)})' 
        out.append(f'<g transform="{tt}"><path d="{kg.cut_path()}" class="t"/></g>')
        out.append(f'<path d="M{f(-kw / 2)} {f(by1 - kh * 1.12 + kh + 6)}'
                   f'L{f(kw / 2)} {f(by1 - kh * 1.12 + kh + 6)}" class="st"/>')

    pk = _pick(pieces, "POCKET")
    if (pk is not None and view != "back" and spec.get("family") != "pant"
            and "KANGAROO" not in pk.name.upper()):
        px0, py0, px1, py1 = pk.bbox()
        pw, ph = px1 - px0, py1 - py0
        if 60 < pw < 220 and 60 < ph < 220:
            ax = bx1 * 0.36
            ay = (by0 + by1) * 0.34
            out.append(f'<g transform="translate({f(ax)} {f(ay)})">'
                       f'<path d="{pk.cut_path()}" class="t"/></g>')
            ext += [(ax, ay), (ax + pw + 20, ay + ph + 20)]

    if spec.get("family") == "pant":
        if spec.get("_geometry"):
            _sheet_pants(out, ext, pieces, panels, view, mx, by0, by1, bx0, bx1)
        else:
            _denim(spec, view, out, ext, bx0, bx1, mx, by0, by1, pieces, body)

    if mx:
        out = [f'<g transform="translate({f(-mx)} 0)">'] + out + ["</g>"]
        ext = [(x - mx, y) for x, y in ext]
    return out, ext


class RawEdge:
    """A drafted edge flattened to a polyline (from the sheet's geometry)."""

    def __init__(self, name, pts):
        self.name = name
        self.pts = pts

    def path(self, move=True):
        if not self.pts:
            return ""
        d = [("M" if move else "L") + f"{f(self.pts[0][0])} {f(self.pts[0][1])}"]
        d += [f"L{f(p[0])} {f(p[1])}" for p in self.pts[1:]]
        return " ".join(d)


class RawPiece:
    """A pattern piece as exported by the sheet builder (piece-local mm)."""

    def __init__(self, g):
        self.name = str(g.get("name") or "PIECE")
        self.spec = str(g.get("spec") or "")
        self.mirror_x = float(g.get("mirror_x") or 0.0)
        self.marks = list(g.get("marks") or [])
        self._d = str(g.get("outline") or "")
        self.edges = []
        for e in g.get("edges") or []:
            pts = [(float(q[0]), float(q[1])) for q in e.get("pts") or []]
            if pts:
                self.edges.append(RawEdge(str(e.get("name") or ""), pts))
        pts = [q for e in self.edges for q in e.pts]
        self._bb = ((min(q[0] for q in pts), min(q[1] for q in pts),
                     max(q[0] for q in pts), max(q[1] for q in pts))
                    if pts else (0.0, 0.0, 0.0, 0.0))

    def bbox(self):
        return self._bb

    def cut_path(self):
        return self._d

    def edge_points(self, name):
        out = []
        for e in self.edges:
            if e.name == name:
                out += e.pts
        return out

    def edge_length(self, name):
        pts = self.edge_points(name)
        return sum(math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                   for i in range(len(pts) - 1))

    def edge_path(self, names, move_first=True):
        keep = [e for e in self.edges if e.name in names]
        if not keep:
            return ""
        out, first = [], True
        for e in keep:
            out.append(e.path(move=(first and move_first)))
            first = False
        return " ".join(out)

    def x_at_y(self, name, y):
        pts = self.edge_points(name)
        best = None
        for i in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            if (y0 - y) * (y1 - y) <= 0 and abs(y1 - y0) > 1e-6:
                t = (y - y0) / (y1 - y0)
                x = x0 + (x1 - x0) * t
                if best is None or abs(x - best) < 1e9:
                    best = x
        if best is None:
            best = min(pts, key=lambda q: abs(q[1] - y))[0] if pts else 0.0
        return best


def _markup(marks):
    """Sheet construction marks restyled as elevation lines."""
    out = []
    for m in marks:
        if 'class="' in m:
            out.append(re.sub(r'class="[^"]*"', 'class="t"', m, count=1))
            continue
        head = m[:m.find(" ") + 1] if " " in m else m
        out.append(m.replace(head, head[:-1] + ' class="t" ', 1))
    return "".join(out)



def _sheet_pants(out, ext, pieces, panels, view, mx, by0, by1, bx0, bx1):
    """Waistband loops + patch pockets placed off the sheet's own pieces."""
    side = bx1 if abs(bx1 - mx) >= abs(bx0 - mx) else bx0
    half = abs(mx - side)
    if half < 10:
        return

    waist = half
    if panels and "WAISTBAND" in panels[0].name.upper() and len(panels) > 1:
        below = panels[1]
        pb = below.bbox()
        top = [q for e in below.edges for q in e.pts if q[1] <= pb[1] + 8]
        if top:
            waist = max(q[0] for q in top) - min(q[0] for q in top)

    def at(t):                                   # 0 at the centre seam, 1 at side
        return mx + math.copysign(waist * t, side - mx)

    loop = _pick(pieces, "BELT LOOP", exclude=())
    lw, lh = 25.0, 90.0
    if loop is not None:
        lb = loop.bbox()
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
    spots = (0.30, 0.93) if view != "back" else (0.55,)
    for t in spots:
        for x in (at(t), 2 * mx - at(t)):
            out.append(f'<rect x="{f(x - lw / 2)}" y="{f(by0 + 2)}" '
                       f'width="{f(lw)}" height="{f(lh)}" class="t"/>')
            out.append(f'<path d="M{f(x)} {f(by0 + 10)}L{f(x)} {f(by0 + lh - 8)}" '
                       f'class="st"/>')
    if view == "back":                           # centre-back loop
        out.append(f'<rect x="{f(mx - lw / 2)}" y="{f(by0 + 2)}" width="{f(lw)}" '
                   f'height="{f(lh)}" class="t"/>')
        out.append(f'<path d="M{f(mx)} {f(by0 + 10)}L{f(mx)} {f(by0 + lh - 8)}" '
                   f'class="st"/>')

    # ---- back patch pockets, dropped into the drafted placement outline --
    bpack = _pick(pieces, "BACK POCKET", exclude=())
    body = panels[-1]
    spot = None
    if bpack is not None:
        for m in getattr(body, "marks", []):
            if not m.lstrip().startswith("<path") or "Z" not in m:
                continue
            nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?",
                                                 m.split('d="')[1].split('"')[0])]
            if len(nums) < 6:
                continue
            xs_, ys_ = nums[0::2], nums[1::2]
            w, h = max(xs_) - min(xs_), max(ys_) - min(ys_)
            if 100 < w < 220 and 100 < h < 220:
                spot = (min(xs_), min(ys_), w, h)
                break
    if bpack is not None and spot is not None:
        bb = bpack.bbox()
        pw, ph = bb[2] - bb[0], bb[3] - bb[1]
        if pw > 1 and ph > 1:
            k = min(spot[2] / pw, spot[3] / ph)
            inner = (f'<g transform="translate({f(spot[0])} {f(spot[1])}) '
                     f'scale({f(k, 4)}) translate({f(-bb[0])} {f(-bb[1])})">'
                     f'<path d="{bpack.cut_path()}" class="t"/>'
                     f'{_markup(getattr(bpack, "marks", []))}</g>')
            out.append(inner)
            out.append(f'<g transform="translate({f(2 * mx)} 0) scale(-1 1)">'
                       f'{inner}</g>')
            ext += [(spot[0], spot[1]), (spot[0] + spot[2], spot[1] + spot[3])]


def _dbl(out, x0, y0, x1, y1, dx=0.0, dy=6.0):
    """Outline plus a parallel topstitch row."""
    out.append(f'<path d="M{f(x0)} {f(y0)}L{f(x1)} {f(y1)}" class="t"/>')
    out.append(f'<path d="M{f(x0 + dx)} {f(y0 + dy)}L{f(x1 + dx)} {f(y1 + dy)}" '
               f'class="st"/>')


def _rivet(out, x, y, r=6.0):
    out.append(f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r)}" class="t"/>')
    out.append(f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r * 0.38)}" class="t"/>')


def _denim(spec, view, out, ext, bx0, bx1, mx, by0, by1, pieces, body=None):
    """Denim / trouser construction drawn over the leg panels.

    Everything is measured off the drafted leg: the band sits on the waist
    edge, the fly runs one fly-length below it, the pocket scoop sweeps from
    the band to the side seam, the yoke drops 10.0 cm at the CB and 7.8 cm at
    the side, the patch pockets are 15.0 × 15.0 pointed.
    """
    name = str(spec.get("garment") or "").lower()
    fab = str(spec.get("fabric") or "").lower()
    if spec.get("family") != "pant":
        return
    denim = "jean" in name or "denim" in fab or "5-pocket" in name
    side, cf = bx0, mx
    band = by0 + 46.0                    # waistband seam
    fly = 170.0                          # fly J-stitch length
    half = cf - side

    def xs(t):                           # 0 at the CF, 1 at the side seam
        return cf + (side - cf) * t

    left, centre = [], []
    # ---- waistband: seam + stitch rows + centre-front overlap -------------
    _dbl(left, side, band, cf, band, 0, -9)
    if view != "back":
        centre.append(f'<path d="M{f(cf - 16)} {f(by0 + 2)}L{f(cf - 16)} '
                      f'{f(band)}" class="t"/>')
        centre.append(f'<path d="M{f(cf - 11)} {f(by0 + 4)}L{f(cf - 11)} '
                      f'{f(band - 4)}" class="st"/>')
        # shank button + buttonhole on the overlap
        centre.append(f'<circle cx="{f(cf - 8)}" cy="{f(by0 + 23)}" r="8" '
                      f'class="btn"/>')
        centre.append(f'<circle cx="{f(cf - 8)}" cy="{f(by0 + 23)}" r="3" '
                      f'class="t"/>')
        centre.append(f'<rect x="{f(cf - 62)}" y="{f(by0 + 18)}" width="26" '
                      f'height="10" rx="5" class="t"/>')
        # ---- fly: J-stitch with a bar tack -------------------------------
        fx = cf - 22
        centre.append(f'<path d="M{f(fx)} {f(band)}L{f(fx)} {f(band + fly - 34)}'
                      f'C{f(fx)} {f(band + fly - 12)} {f(cf - 12)} {f(band + fly)} '
                      f'{f(cf - 2)} {f(band + fly)}" class="t"/>')
        centre.append(f'<path d="M{f(fx - 6)} {f(band + 4)}L{f(fx - 6)} '
                      f'{f(band + fly - 36)}C{f(fx - 6)} {f(band + fly - 16)} '
                      f'{f(cf - 16)} {f(band + fly - 7)} {f(cf - 8)} '
                      f'{f(band + fly - 7)}" class="st"/>')
        centre.append(f'<path d="M{f(cf - 16)} {f(band + fly - 13)}L{f(cf - 16)} '
                      f'{f(band + fly - 3)}" class="t"/>')

    # ---- front scoop pocket opening --------------------------------------
    if view != "back":
        p0 = (xs(0.52), band)
        p3 = (side + 3, band + 196)
        left.append(f'<path d="M{f(p0[0])} {f(p0[1])}C{f(xs(0.56))} {f(band + 62)} '
                    f'{f(xs(0.80))} {f(band + 128)} {f(p3[0])} {f(p3[1])}" '
                    f'class="t"/>')
        left.append(f'<path d="M{f(p0[0] - 7)} {f(p0[1] + 6)}'
                    f'C{f(xs(0.56) - 7)} {f(band + 68)} {f(xs(0.80) - 7)} '
                    f'{f(band + 130)} {f(p3[0] - 4)} {f(p3[1] - 4)}" class="st"/>')
        _rivet(left, p0[0] + 2, p0[1] + 4)
        _rivet(left, p3[0] + 5, p3[1] - 6)
        # front belt loops (the side one is shared with the back view)
        for t in (0.22,):
            lx = xs(t)
            left.append(f'<rect x="{f(lx - 12)}" y="{f(by0 - 6)}" width="24" '
                        f'height="88" class="t"/>')
            left.append(f'<path d="M{f(lx)} {f(by0 + 2)}L{f(lx)} {f(band + 26)}" '
                        f'class="st"/>')

    # ---- coin pocket (inside the right-hand opening) ---------------------
    if denim and view != "back":
        cx0, cx1 = xs(0.34), xs(0.34) - 80.0
        coin = []
        cy0, cy1 = band + 14, band + 90
        coin.append(f'<path d="M{f(cx0)} {f(cy0)}L{f(cx1)} {f(cy0)}'
                    f'L{f(cx1)} {f(cy1 - 12)}L{f((cx0 + cx1) / 2)} {f(cy1 + 12)}'
                    f'L{f(cx0)} {f(cy1 - 12)}Z" class="t"/>')
        coin.append(f'<path d="M{f(cx0 - 7)} {f(cy0 + 7)}L{f(cx1 + 7)} {f(cy0 + 7)}'
                    f'L{f(cx1 + 7)} {f(cy1 - 16)}L{f((cx0 + cx1) / 2)} '
                    f'{f(cy1 + 3)}L{f(cx0 - 7)} {f(cy1 - 16)}" class="st"/>')
        _rivet(coin, cx0 - 6, cy0 + 8)
        _rivet(coin, cx1 + 6, cy0 + 8)

    # ---- back yoke + patch pockets ---------------------------------------
    if view == "back":
        y0, y1 = band + 100.0, band + 78.0            # CB / side drop
        left.append(f'<path d="M{f(cf)} {f(y0)}C{f(xs(0.35))} {f(y0 + 16)} '
                    f'{f(xs(0.72))} {f(y1 + 12)} {f(side)} {f(y1)}" class="t"/>')
        left.append(f'<path d="M{f(cf)} {f(y0 + 9)}C{f(xs(0.35))} {f(y0 + 25)} '
                    f'{f(xs(0.72))} {f(y1 + 21)} {f(side)} {f(y1 + 9)}" '
                    f'class="st"/>')
        pcx = xs(0.55)
        px0, px1 = pcx - 75, pcx + 75
        py0, py1 = band + 150.0, band + 300.0
        left.append(f'<path d="M{f(px0)} {f(py0)}L{f(px1)} {f(py0)}'
                    f'L{f(px1)} {f(py1 - 26)}L{f(pcx)} {f(py1 + 20)}'
                    f'L{f(px0)} {f(py1 - 26)}Z" class="t"/>')
        left.append(f'<path d="M{f(px0 + 7)} {f(py0 + 7)}L{f(px1 - 7)} {f(py0 + 7)}'
                    f'L{f(px1 - 7)} {f(py1 - 30)}L{f(pcx)} {f(py1 + 10)}'
                    f'L{f(px0 + 7)} {f(py1 - 30)}" class="st"/>')
        for bx_ in (px0, px1):                        # corner bar tacks
            left.append(f'<path d="M{f(bx_)} {f(py0 + 3)}L{f(bx_)} {f(py0 + 19)}" '
                        f'class="t"/>')
        crotch = by0 + 0.32 * (by1 - by0)
        if body is not None:
            for nm in ("crotch", "seat"):
                try:
                    cp = body.edge_points(nm)
                except Exception:                       # noqa: BLE001
                    continue
                if cp:
                    crotch = max(p[1] for p in cp)
                    break
        left.append(f'<path d="M{f(cf)} {f(band)}L{f(cf)} {f(crotch)}" class="st"/>')
        for t in (0.55, 0.0):
            lx = xs(t)
            left.append(f'<rect x="{f(lx - 12)}" y="{f(by0 - 6)}" width="24" '
                        f'height="88" class="t"/>')
            left.append(f'<path d="M{f(lx)} {f(by0 + 2)}L{f(lx)} {f(band + 20)}" '
                        f'class="st"/>')
        centre.append(f'<rect x="{f(cf - 12)}" y="{f(by0 - 6)}" width="24" '
                      f'height="88" class="t"/>')
        centre.append(f'<path d="M{f(cf)} {f(by0 + 2)}L{f(cf)} {f(band + 20)}" '
                      f'class="st"/>')
        centre.append(f'<path d="M{f(cf - 7)} {f(band + 6)}L{f(cf - 7)} '
                      f'{f(crotch)}" class="t"/>')
        centre.append(f'<path d="M{f(cf + 7)} {f(band + 6)}L{f(cf + 7)} '
                      f'{f(crotch)}" class="t"/>')

    # ---- side loop sits on the silhouette in both views -------------------
    for bucket in (left,):
        bucket.append(f'<path d="M{f(side)} {f(by0 - 6)}L{f(side)} {f(by0 + 82)}" '
                      f'class="t"/>')

    # ---- twin-needle hem: follows the drafted leg at the hem -------------
    for d in (14.0, 34.0):
        yy = by1 - d
        xa, xb = side, cf
        if body is not None:
            try:
                xa = body.x_at_y("side", yy + 2)
                xb = body.x_at_y("inseam", yy + 2)
            except Exception:                           # noqa: BLE001
                pass
        left.append(f'<path d="M{f(xa)} {f(yy)}L{f(xb)} {f(yy)}" class="t"/>')
        left.append(f'<path d="M{f(xa)} {f(yy - 8)}L{f(xb)} {f(yy - 8)}" class="st"/>')

    blob = "".join(left)
    if view != "back" and denim:
        out.extend(coin)
    out.append(blob)
    out.append(f'<g transform="translate({f(2 * mx)} 0) scale(-1 1)">{blob}</g>')
    out.extend(centre)
    ext += [(xs(0.34) - 80, band), (cf + 8, by0)]



def _pieces_for(spec):
    """The garment's pieces: the sheet's own draft when we have it."""
    if spec.get("_pieces") is not None:
        return spec["_pieces"]
    geo = spec.get("_geometry")
    if geo and spec.get("family") == "pant":
        # trousers assemble cleanly from the sheet's own legs + band + yoke
        spec["_pieces"] = [RawPiece(g) for g in geo]
        return spec["_pieces"]
    try:
        from . import blocks
        out = []
        for part in spec.get("parts") or [{"family": "top", "opts": {}}]:
            out += blocks.build_part(part, spec["body"],
                                     spec.get("fabric") or "SELF")
    except Exception:                                   # noqa: BLE001
        out = []
    spec["_pieces"] = out
    return out


def svg_for(spec, view="front"):
    """Complete SVG document for one elevation of *spec*."""
    name = (spec.get("garment") or "GARMENT").upper()
    pieces = _pieces_for(spec)
    built = assemble(spec, pieces, view) if pieces else None

    if built:
        items, ext = built
        x0, y0, x1, y1 = _bbox_pts(ext)
        body_markup = "\n".join(items)
    else:                                   # procedural fallback
        fam = spec.get("family", "top")
        builder = _FAMILY.get(fam, _top)
        fig, _M = builder(spec, back=(view == "back"))
        x0, y0, x1, y1 = fig.bbox()
        order = {"behind": 0, "sleeve": 1, "o": 2, "cf": 3, "t": 3, "st": 4,
                 "btn": 5}
        chunks = []
        for cls, d, _closed in sorted(fig.shapes,
                                      key=lambda sh: order.get(sh[0], 3)):
            chunks.append(f'<path d="{d}" class="{cls}"/>')
        for x, y, txt, size, cls, anchor in fig.texts:
            chunks.append(f'<text x="{f(x)}" y="{f(y)}" class="{cls}" '
                          f'text-anchor="{anchor}" '
                          f'style="font-size:{f(size)}px">{txt}</text>')
        body_markup = "\n".join(chunks)

    cap_h = 150.0
    vw = (x1 - x0) + PAD * 2
    vh = (y1 - y0) + PAD * 2 + cap_h
    ox, oy = PAD - x0, PAD - y0

    sub = "  ·  ".join(x for x in [view.upper() + " VIEW",
                                   f"SIZE {spec.get('size', '')}",
                                   (spec.get("fabric") or "").upper()[:26],
                                   f"{spec.get('audience', '').upper()}"] if x)
    cap_y = vh - cap_h + 44
    cap_fs = 20.0                       # shrink rather than clip the caption
    est = len(sub) * cap_fs * 0.80
    if est > vw - PAD * 2 and sub:
        cap_fs = max(10.0, (vw - PAD * 2) / (len(sub) * 0.80))
    lbl_fs = 30.0
    if len(name) * lbl_fs * 0.86 > vw - PAD * 2 and name:
        lbl_fs = max(14.0, (vw - PAD * 2) / (len(name) * 0.86))
    svg = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{f(vw)}mm" '
        f'height="{f(vh)}mm" viewBox="0 0 {f(vw)} {f(vh)}" role="img" '
        f'aria-label="{name} {view} view">',
        f"<style>{STYLE}</style>",
        f'<rect x="0" y="0" width="{f(vw)}" height="{f(vh)}" fill="#ffffff"/>',
        f'<g transform="translate({f(ox)} {f(oy)})">',
        body_markup,
        "</g>",
        f'<line x1="0" y1="{f(cap_y - 40)}" x2="{f(vw)}" y2="{f(cap_y - 40)}" '
        'class="rule"/>',
        f'<text x="{f(vw / 2)}" y="{f(cap_y)}" class="lbl" '
        f'text-anchor="middle" style="font-size:{f(lbl_fs)}px">{name}</text>',
        f'<text x="{f(vw / 2)}" y="{f(cap_y + 40)}" class="cap" '
        f'text-anchor="middle" style="font-size:{f(cap_fs)}px">{sub}</text>',
        "</svg>",
    ]
    return "\n".join(svg)


def spec_for_meta(meta):
    """Resolve a usable garment spec from a sheet sidecar.

    Preset sheets only carry a display name ("Shirt"), so fall back through
    the catalog: exact match, then substring, then a generic block so the
    viewer always has something to draw.
    """
    from . import catalog, garments, measure
    g = str(meta.get("garment_key") or meta.get("garment")
            or meta.get("title") or "Garment")
    aud = str(meta.get("audience") or "").lower() or None
    cat = str(meta.get("category") or "").lower() or None
    size = meta.get("size")

    def _caption(sp):
        """The sheet's own size / fabric labels win over the catalog's."""
        if meta.get("size"):
            sp = dict(sp, size=str(meta["size"]))
        if meta.get("fabric"):
            sp = dict(sp, fabric=str(meta["fabric"]))
        if meta.get("geometry"):
            sp = dict(sp, _geometry=meta["geometry"])
        return sp

    try:
        return _caption(garments.resolve(g, aud or "men", cat or "outerwear", size))
    except Exception:                                   # noqa: BLE001
        pass
    pool = [(a, c, n) for a in catalog.audiences()
            for c in catalog.categories(a) for n in catalog.garments(a, c)]
    gl = g.lower()
    for want in (lambda n: n.lower() == gl,
                 lambda n: gl in n.lower(),
                 lambda n: n.lower().split()[0] in gl):
        for a, c, n in pool:
            if want(n) and (aud is None or a == aud) and (cat is None or c == cat):
                try:
                    return _caption(garments.resolve(n, a, c, size))
                except Exception:                       # noqa: BLE001
                    continue
        for a, c, n in pool:
            if want(n):
                try:
                    return _caption(garments.resolve(n, a, c, size))
                except Exception:                       # noqa: BLE001
                    continue
    body = measure.chart(aud or "men", size)
    return {
        "garment": g, "audience": aud or "men", "category": cat or "outerwear",
        "size": measure.nearest_size(aud or "men", size), "body": body,
        "parts": [{"family": "top", "prefix": "", "opts": {}}], "family": "top",
        "fabric": meta.get("fabric") or "", "closure": meta.get("closure") or "",
        "notes": [],
    }


def pair(spec):
    return {"front": svg_for(spec, "front"), "back": svg_for(spec, "back")}
