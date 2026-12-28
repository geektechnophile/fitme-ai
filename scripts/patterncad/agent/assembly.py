"""
Node 2 — Parametric Assembly & Layer Mapper
===========================================

Manifest + drafted pieces -> **Front & Back layer graph**.

Every layer carries an id the critic can look for, the z it is painted at, and
a bounding box measured in millimetres of the real garment.  The mapping is the
one a technical designer would use:

front   silhouette -> seams -> hem topstitch -> pocket openings -> coin pocket
        -> fly J-stitch -> waistband -> belt loops -> rivets / hardware
back    silhouette -> seams -> hem topstitch -> centre-back seam -> yoke
        -> patch pockets -> belt loops

Coordinates are the pattern's own millimetres; nothing is scaled by eye.
"""
from __future__ import annotations

import math
import re

from .. import flat
from ..flat import RawPiece, _pick, f

SKIP_DETAIL = ("SLEEVE", "COLLAR", "CUFF", "BAND", "POCKET", "YOKE", "HOOD",
               "FACING", "PLACKET", "WAISTBAND", "TIE", "BELT")

Z = {
    "silhouette": 10, "sleeves": 8, "seams": 20, "yoke": 24, "cb_seam": 26,
    "hem_stitch": 30, "pockets": 34, "coin_pocket": 36, "pocket_bag": 35,
    "fly": 40, "waistband": 44, "belt_loops": 48, "rivets": 52, "hardware": 54,
    "collar": 46, "details": 42, "text": 60,
}


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def _nums(svg):
    return [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", svg)]


def _mark_box(m):
    """Bounding box of a construction mark (piece-local mm) or None."""
    tag = m[1:m.find(" ") + 1] if " " in m else ""
    if 'd="' in m:
        body = m.split('d="')[1].split('"')[0]
        if not body.strip():
            return None
        n = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", body)]
        if len(n) < 4:
            return None
        xs, ys = n[0::2], n[1::2]
        return (min(xs), min(ys), max(xs), max(ys))
    if tag.startswith("rect"):
        a = dict(re.findall(r'(?<![\w-])(x|y|width|height)="(-?[\d.]+)"', m))
        if len(a) == 4:
            x, y = float(a["x"]), float(a["y"])
            return (x, y, x + float(a["width"]), y + float(a["height"]))
    if tag.startswith("circle"):
        a = dict(re.findall(r'(?<![\w-])(cx|cy|r)="(-?[\d.]+)"', m))
        if len(a) == 3:
            cx, cy, r = float(a["cx"]), float(a["cy"]), float(a["r"])
            return (cx - r, cy - r, cx + r, cy + r)
    if tag.startswith("line"):
        a = dict(re.findall(r'(x1|y1|x2|y2)="(-?[\d.]+)"', m))
        if len(a) == 4:
            x1, y1, x2, y2 = (float(a["x1"]), float(a["y1"]),
                              float(a["x2"]), float(a["y2"]))
            return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    return None


def _mark_kind(m):
    tag = m[1:m.find(" ")].lower() if " " in m else ""
    if tag.startswith("circle"):
        return "rivet"
    if tag.startswith("rect"):
        box = _mark_box(m)
        if box and (box[2] - box[0]) < 26 and (box[3] - box[1]) < 26:
            return "hardware"
        return "stitch"
    if 'class="stitch"' in m or "0b7a5a" in m or "stroke-dasharray" in m:
        return "stitch"
    return "structure"


def _styled(m):
    return flat._markup([m])


def _layer(lid, kind, svg, box=None, count=1, note=""):
    return {"id": lid, "kind": kind, "z": Z.get(kind, 40), "svg": svg,
            "bbox": [round(v, 2) for v in box] if box else None,
            "count": count, "note": note}


def _union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def _shares_seam(a, b):
    """True when two pieces are drafted in the same space (a seam in common)."""
    if a is None or b is None:
        return False
    for ea in a.edges:
        for eb in b.edges:
            if ea.name.strip().lower() != eb.name.strip().lower():
                continue
            (ax, ay), (bx, by) = ea.pts[0], eb.pts[0]
            (ax2, ay2), (bx2, by2) = ea.pts[-1], eb.pts[-1]
            if (math.hypot(ax - bx, ay - by) < 3
                    and math.hypot(ax2 - bx2, ay2 - by2) < 3):
                return True
    return False


def _top_width(piece):
    bb = piece.bbox()
    pts = [q for e in piece.edges for q in e.pts if q[1] <= bb[1] + 8]
    if not pts:
        return bb[2] - bb[0]
    return max(q[0] for q in pts) - min(q[0] for q in pts)


# --------------------------------------------------------------------------
# sheet geometry (a drafted sheet with exported piece geometry)
# --------------------------------------------------------------------------
def _sheet_stack(pieces, want):
    """Waistband on top, then the yoke, then the leg — in one coordinate space."""
    band = _pick(pieces, "WAISTBAND", exclude=())
    yoke = _pick(pieces, want + " YOKE", exclude=()) or (
        _pick(pieces, "YOKE", exclude=()) if want == "BACK" else None)
    leg = None
    cands = [p for p in pieces if want in p.name.upper()
             and not any(k in p.name.upper() for k in SKIP_DETAIL)]
    if cands:
        cands.sort(key=lambda p: -((p.bbox()[2] - p.bbox()[0])
                                   * (p.bbox()[3] - p.bbox()[1])))
        leg = cands[0]
    if leg is None:
        return None, None, None, []
    order, stack, top, prev = [], [], None, None
    for p_ in (band, yoke, leg):
        if p_ is None:
            continue
        bb = p_.bbox()
        if prev is not None and _shares_seam(prev, p_):
            dy = stack[-1][1]                       # same drafting space
        else:
            dy = -bb[1] if top is None else top - bb[1]
        stack.append((p_, dy))
        order.append(p_)
        prev = p_
        top = max(top if top is not None else -1e9, bb[3] + dy)
    return leg, band, yoke, stack


def _draw_stack(stack, mx):
    """Outline svg for the stacked panels + their overall box."""
    out, boxes = [], []
    for p_, dy in stack:
        sx = 1.0
        target = None
        if "WAISTBAND" in p_.name.upper():
            below = stack[1][0] if len(stack) > 1 else None
            if below is not None:
                target = _top_width(below)
        pw = p_.bbox()[2] - p_.bbox()[0]
        if target and pw > 1:
            sx = target / pw
        tf = (f"translate(0 {f(dy)}) " if dy else "") + (
            f"scale({f(sx, 4)} 1)" if abs(sx - 1) > 1e-6 else "")
        body = f'<path class="sil" d="{p_.cut_path()}"/>'
        out.append(f'<g transform="{tf.strip()}">{body}</g>' if tf.strip()
                   else body)
        bb = p_.bbox()
        boxes.append((bb[0] * sx, bb[1] + dy, bb[2] * sx, bb[3] + dy))
    return "".join(out), _union(boxes)


def _sheet_view(pieces, man, view, hints):
    want = "BACK" if view == "back" else "FRONT"
    leg, band, yoke, stack = _sheet_stack(pieces, want)
    if leg is None:
        return None
    mx = float(getattr(leg, "mirror_x", 0.0) or 0.0)
    feats = (man or {}).get("features") or {}
    layer = []

    outline, box = _draw_stack(stack, mx)
    box = box or leg.bbox()
    x0, y0, x1, y1 = box
    side = x1 if abs(x1 - mx) >= abs(x0 - mx) else x0
    half = abs(side - mx) or 1.0
    mirror = f"translate({f(2 * mx)} 0) scale(-1 1)" if mx else "scale(-1 1)"
    sil = outline + f'<g transform="{mirror}">{outline}</g>'

    band_h = 0.0
    if band is not None:
        pb = band.bbox()
        band_h = pb[3] - pb[1]
    off = dict((p_.name, dd) for p_, dd in stack)
    dy_leg = off.get(leg.name, 0.0)

    def mv(svg):                     # piece-local marks -> stacked space
        return (f'<g transform="translate(0 {f(dy_leg)})">{svg}</g>'
                if dy_leg else svg)

    def yy(v):
        return v + (stack[0][1] if stack else 0.0)

    layer.append(_layer(f"{view}.silhouette", "silhouette", sil, box))

    # ---- seams: centre front / back + knee line -------------------------
    seams = []
    if view == "back":
        cb_top = yy(band_h)
        crop = _pts(leg, "backrise") or []
        cb_bot = (max(q[1] for q in crop) + dy_leg) if crop else \
            (y1 - (y1 - y0) * 0.42)
        seams.append(f'<path class="seam" d="M{f(mx)} {f(cb_top)}L{f(mx)} '
                     f'{f(cb_bot)}"/>')
    layer.append(_layer(f"{view}.seams", "seams", "".join(seams), box))

    # ---- hem topstitch: twin needle, offset from the hem ----------------
    hem = []
    hx = leg.edge_points("hem")
    if hx:
        ha, hb = min(q[0] for q in hx), max(q[0] for q in hx)
    else:
        ha, hb = min(side, 2 * mx - side), max(side, 2 * mx - side)
    hy = min((q[1] for q in hx), default=y1) + dy_leg
    for d_ in (12.0, 22.0):
        hem.append(f'<path class="stitch" d="M{f(ha)} {f(hy - d_)}'
                   f'L{f(hb)} {f(hy - d_)}"/>')
        hem.append(f'<path class="stitch" d="M{f(2 * mx - hb)} {f(hy - d_)}'
                   f'L{f(2 * mx - ha)} {f(hy - d_)}"/>')
    layer.append(_layer(f"{view}.hem_stitch", "hem_stitch", "".join(hem),
                        (2 * mx - hb, hy - 22, hb, hy), 2, "twin needle"))

    # ---- waistband: band outline is in the silhouette, add its seam -----
    band_w = half
    if band is not None:
        # the band is exactly as wide as the body it is sewn to: read the
        # leg's own waist (front) or yoke (back) edge rather than the sheet bbox
        edge = _pts(leg, "waist") if view != "back" else _pts(leg, "yoke")
        if edge:
            band_w = max(abs(abs(p[0]) - abs(mx)) for p in edge) or half
        else:
            below = stack[1][0] if len(stack) > 1 else None
            band_w = _top_width(below) if below is not None else (
                band.bbox()[2] - band.bbox()[0])
    if band is not None and feats.get("waistband", True):
        wb = []
        seam_y = yy(band_h)
        a_, b_ = mx - band_w, mx + band_w
        # the band is a separate piece: fill it so the yoke/leg edge behind it
        # does not read as a seam running through the waistband
        wb.append(f'<rect x="{f(a_)}" y="{f(yy(0))}" width="{f(b_ - a_)}" '
                  f'height="{f(band_h)}" fill="#ffffff" stroke="none"/>')
        wb.append(f'<path class="seam" d="M{f(a_)} {f(seam_y)}'
                  f'L{f(b_)} {f(seam_y)}"/>')
        wb.append(f'<path class="stitch" d="M{f(a_)} {f(seam_y - 9)}'
                  f'L{f(b_)} {f(seam_y - 9)}"/>')
        if view != "back":
            cx = mx
            cy = yy(band_h / 2)
            wb.append(f'<circle class="hardware" cx="{f(cx - 8)}" cy="{f(cy)}" '
                      f'r="8"/>')                                  # shank button
            wb.append(f'<rect class="hardware" x="{f(cx - 62)}" y="{f(cy - 5)}" '
                      f'width="26" height="10" rx="5"/>')          # 1 BH
            wb.append(f'<path class="seam" d="M{f(cx - 16)} {f(yy(0) + 3)}L'
                      f'{f(cx - 16)} {f(seam_y)}"/>')              # overlap edge
        layer.append(_layer(f"{view}.waistband", "waistband", "".join(wb),
                            (a_, yy(0), b_, seam_y), 1,
                            f"{feats.get('buttonhole') or 1} BH"))

    # ---- belt loops -----------------------------------------------------
    n_loops = int(feats.get("belt_loops") or 0)
    if n_loops:
        lw, lh = feats.get("belt_loop_cm") or [2.5, 9.0]
        lw, lh = lw * 10.0, lh * 10.0
        lh = min(lh, band_h + 8.0) if band_h else lh
        spots = (0.30, 0.93) if view != "back" else (0.55, 0.0)
        loops = []
        for t in spots:
            centres = [mx + (side - mx) * t * (band_w / half)]
            if t > 0.001:
                centres.append(2 * mx - centres[0])
            for cx in centres:
                loops.append(f'<rect class="seam" x="{f(cx - lw / 2)}" '
                             f'y="{f(yy(0) - 4)}" width="{f(lw)}" '
                             f'height="{f(lh)}"/>')
                loops.append(f'<path class="stitch" d="M{f(cx)} '
                             f'{f(yy(0) + 4)}L{f(cx)} {f(yy(0) + lh - 10)}"/>')
        layer.append(_layer(f"{view}.belt_loops", "belt_loops", "".join(loops),
                            None, len(loops) // 2,
                            f"{feats.get('belt_loops')} total"))

    # ---- front construction: pocket scoop, coin pocket, fly, rivets -----
    if view != "back":
        stitch, structure, rivets, hw, hem_marks = [], [], [], [], []
        for m in getattr(leg, "marks", []):
            kind = _mark_kind(m)
            b = _mark_box(m)
            if kind == "rivet":
                rivets.append(m)
            elif kind == "hardware":
                hw.append(m)
            elif b and b[3] > leg.bbox()[3] - 40:            # near the hem
                hem_marks.append(m)
            elif b and abs((b[0] + b[2]) / 2 - mx) < 80 and b[1] < 300:
                stitch.append(m)                             # fly column
            elif kind == "stitch":
                stitch.append(m)
            else:
                structure.append(m)

        if feats.get("pocket_opening", True) and (stitch or structure):
            pk = "".join(_styled(m) for m in structure[:3])
            st = "".join(_styled(m) for m in stitch[:2])
            n = len(rivets)
            rv = "".join('<circle class="rivet" cx="%.2f" cy="%.2f" r="4"/>'
                         % ((_mark_box(m)[0] + _mark_box(m)[2]) / 2,
                            (_mark_box(m)[1] + _mark_box(m)[3]) / 2)
                         for m in rivets if _mark_box(m))
            one = mv(pk + st + rv)
            svg = one + f'<g transform="{mirror}">{one}</g>' 
            layer.append(_layer(f"{view}.pockets", "pockets", svg, None,
                                max(3, n), "scoop + topstitch"))
            if rivets:
                one = mv("".join(_styled(m) for m in rivets))
                layer.append(_layer(f"{view}.rivets", "rivets",
                                    one + f'<g transform="{mirror}">{one}</g>',
                                    None, 2 * len(rivets), "copper rivets"))

        if feats.get("fly_j_stitch"):
            flym = []
            for m in getattr(leg, "marks", []):
                b = _mark_box(m)
                if not b:
                    continue
                if abs((b[0] + b[2]) / 2 - mx) < 60 and 20 < b[3] < 320:
                    flym.append(m)
            if not flym:
                flym = []
            svg = "".join(_styled(m) for m in flym[:2]) or (
                f'<path class="stitch" d="M{f(mx - 24)} {f(yy(band_h) + 6)}'
                f'L{f(mx - 24)} {f(yy(band_h) + 150)}'
                f'C{f(mx - 24)} {f(yy(band_h) + 176)} {f(mx - 12)} '
                f'{f(yy(band_h) + 186)} {f(mx - 2)} {f(yy(band_h) + 186)}"/>')
            # one J-stitch only: the fly opens on a single side, so mirroring
            # it would read as two fly openings
            bar = (f'<path class="seam" d="M{f(mx + 40)} {f(yy(band_h) + 196)}'
                   f'L{f(mx + 52)} {f(yy(band_h) + 196)}" stroke-width="2.6"/>')
            layer.append(_layer(f"{view}.fly", "fly", mv(svg) + bar, None, 1,
                                "J-stitch + bar tack"))

        if feats.get("coin_pocket"):
            coin = _pick(pieces, "COIN", exclude=())
            if coin is not None:
                bb = coin.bbox()
                cw, ch = bb[2] - bb[0], bb[3] - bb[1]
                cxp = mx - half * 0.52
                cyp = yy(band_h) + 26
                g_ = (f'<g transform="translate({f(cxp - cw)} {f(cyp)})">'
                      f'<path class="seam" d="{coin.cut_path()}"/>'
                      f'{flat._markup(getattr(coin, "marks", []))}</g>')
                layer.append(_layer(f"{view}.coin_pocket", "coin_pocket", g_,
                                    (cxp - cw, cyp, cxp, cyp + ch), 1,
                                    "8.0 x 7.6 cm"))
        if hw:
            one = mv("".join(_styled(m) for m in hw))
            layer.append(_layer(f"{view}.hardware", "hardware",
                                one + f'<g transform="{mirror}">{one}</g>',
                                None, 2 * len(hw), "zip stops"))

    # ---- back construction: yoke seam + patch pockets --------------------
    if view == "back":
        if yoke is not None and feats.get("back_yoke", True):
            yb = yoke.bbox()
            dy = dict((p_.name, dd) for p_, dd in stack).get(yoke.name, 0.0)
            seam_y = yb[3] + dy
            yl, yr = min(x0, 2 * mx - x0), max(x1, 2 * mx - x1)
            # the seam follows the leg's drafted yoke edge, so the band is as
            # wide as the body it is sewn to (not the full sheet bbox)
            pts = _pts(leg, "yoke") or []
            if len(pts) > 2:
                def _d(off):
                    q = [f"M{f(mx + p[0])} {f(p[1] + dy_leg + off)}"
                         for p in (pts[0],)]
                    q += [f"L{f(mx + p[0])} {f(p[1] + dy_leg + off)}"
                          for p in pts[1:]]
                    return "".join(q)
                half = (f'<path class="stitch" d="{_d(9)}"/>'
                        f'<path class="stitch" d="{_d(18)}"/>')
                svg = (f'<path class="seam" d="{_d(0)}"/>' + half +
                       f'<g transform="{mirror}">{half}</g>'
                       f'<g transform="{mirror}"><path class="seam" '
                       f'd="{_d(0)}"/></g>')
            else:
                svg = (f'<path class="seam" d="M{f(yl)} {f(seam_y + 0.4)}'
                       f'L{f(yr)} {f(seam_y + 0.4)}"/>'
                       f'<path class="stitch" d="M{f(yl)} {f(seam_y + 9)}'
                       f'L{f(yr)} {f(seam_y + 9)}"/>'
                       f'<path class="stitch" d="M{f(yl)} {f(seam_y + 18)}'
                       f'L{f(yr)} {f(seam_y + 18)}"/>')
            drop = feats.get("yoke_drop_cm") or [round((yb[3] - yb[1]) / 10, 2)]
            layer.append(_layer(f"{view}.yoke", "yoke", svg,
                                (x0, yb[1] + dy, x1, seam_y), 1,
                                f"drop {drop[0]} CB"))
        bpack = _pick(pieces, "BACK POCKET", exclude=())
        n_pockets = int(feats.get("back_pockets") or 0)
        spot = None
        for m in getattr(leg, "marks", []):
            if not m.lstrip().startswith("<path") or "Z" not in m:
                continue
            b = _mark_box(m)
            if b and 100 < (b[2] - b[0]) < 220 and 100 < (b[3] - b[1]) < 220:
                spot = b
                break
        if bpack is not None and n_pockets:
            bb = bpack.bbox()
            pw, ph = bb[2] - bb[0], bb[3] - bb[1]
            if spot and pw > 1 and ph > 1:
                sw_, sh_ = spot[2] - spot[0], spot[3] - spot[1]
                k = min(sw_ / pw, sh_ / ph)
                one = (f'<g transform="translate({f(spot[0])} {f(spot[1])}) '
                       f'scale({f(k, 4)}) translate({f(-bb[0])} {f(-bb[1])})">'
                       f'<path class="seam" d="{bpack.cut_path()}"/>'
                       f'{flat._markup(getattr(bpack, "marks", []))}</g>')
                svg = one + f'<g transform="{mirror}">{one}</g>'
                w_cm = round(sw_ / 10.0, 2)
                h_cm = round(sh_ / 10.0, 2)
                layer.append(_layer(f"{view}.pockets", "pockets", svg,
                                    (spot[0], spot[1], spot[2], spot[3]),
                                    2, f"{n_pockets} x {w_cm} x {h_cm} cm"))
        if feats.get("cb_seam", True):
            crop = _pts(leg, "backrise") or []
            cb_bot = (max(q[1] for q in crop) + dy_leg) if crop else \
                (y1 - (y1 - y0) * 0.42)
            cb = (f'<path class="stitch" d="M{f(mx - 7)} {f(yy(band_h) + 4)}'
                  f'L{f(mx - 7)} {f(cb_bot)}"/>'
                  f'<path class="stitch" d="M{f(mx + 7)} {f(yy(band_h) + 4)}'
                  f'L{f(mx + 7)} {f(cb_bot)}"/>')
            layer.append(_layer(f"{view}.cb_seam", "cb_seam", cb, None, 2,
                                "double row 0.6"))

    ex = [min(x0, 2 * mx - x1), y0, max(x1, 2 * mx - x0), y1]
    return {"view": view, "layers": layer, "bbox": ex,
            "content": list(box), "mirror_x": mx, "mode": "sheet"}


# --------------------------------------------------------------------------
# catalog draft (no exported sheet geometry)
# --------------------------------------------------------------------------
def _family_figure(spec, view):
    """The procedural elevation of a family — used when no panel can be stacked.

    Bras, slips and innerwear are made of cups/bands/straps rather than a
    front+back panel, so the piece-stack renderer has nothing to mirror; the
    family figure still draws the garment at 1:1 from the same body chart.
    """
    fam = str(spec.get("family") or "top")
    builder = flat._FAMILY.get(fam) or flat._top
    try:
        fig, _M = builder(spec, back=(view == "back"))
    except Exception:                                   # noqa: BLE001
        return [], None
    order = {"behind": 0, "sleeve": 1, "o": 2, "cf": 3, "t": 3, "st": 4, "btn": 5}
    # the figure's short classes are the sheet's vocabulary under other names
    alias = {"st": "stitch", "lbl": "tag", "o": "o", "t": "t"}
    items = []
    for cls, d, _closed in sorted(fig.shapes, key=lambda sh: order.get(sh[0], 3)):
        items.append('<path d="%s" class="%s"/>' % (d, alias.get(cls, cls)))
    for x, y, txt, size, cls, anchor in fig.texts:      # part labels are ink too
        if str(txt).strip().upper() in ("FRONT", "BACK"):
            continue                 # the document captions the elevation
        items.append('<text x="%s" y="%s" class="%s" text-anchor="%s" '
                     'style="font-size:%spx">%s</text>'
                     % (flat.f(x), flat.f(y), alias.get(cls, cls), anchor,
                        flat.f(size), txt))
    x0, y0, x1, y1 = fig.bbox()
    return items, [(x0, y0), (x1, y1)]


def _catalog_view(spec, pieces, view, man=None):
    built = flat.assemble(spec, pieces, view)
    if not built:
        items, extent = _family_figure(spec, view)
        if not items:
            return None
        # the figure knows its own extent; never guess it from the markup
        built = (items, extent or [(0.0, 0.0), (1.0, 1.0)])
    items, ext = built
    buckets = {"silhouette": [], "sleeves": [], "seams": [], "details": [],
               "hardware": []}
    def _area(it):
        n = _nums(it)
        if len(n) < 4:
            return 0.0
        xs, ys = n[0::2], n[1::2]
        return (max(xs) - min(xs)) * (max(ys) - min(ys))
    body_i, body_a = None, 0.0
    for i, it in enumerate(items):
        if 'class="t"' not in it:
            continue
        a = _area(it)
        if a > body_a:
            body_i, body_a = i, a
    if body_i is not None:                    # the drawer's body outline
        items = list(items)
        items[body_i] = items[body_i].replace('class="t"', 'class="sil"')
    for it in items:
        if 'class="sleeve"' in it:
            buckets["sleeves"].append(it)
        elif 'class="o"' in it or 'class="sil"' in it:
            buckets["silhouette"].append(it)
        elif 'class="btn"' in it:
            buckets["hardware"].append(it)
        elif 'class="cf"' in it:
            buckets["seams"].append(it)
        else:
            buckets["details"].append(it)
    box = (min(p[0] for p in ext), min(p[1] for p in ext),
           max(p[0] for p in ext), max(p[1] for p in ext))
    layer = []
    feats = (man or {}).get("features") or {}
    if feats.get("waistband") and not any("waistband" in k for k in buckets):
        wb = []
        bw = (box[2] - box[0]) * 0.92
        bh = (feats.get("waistband_cm") or [0, 4.0])[1] * 10.0
        cy = box[1] + (box[3] - box[1]) * 0.42
        cx = (box[0] + box[2]) / 2.0
        a_, b_ = cx - bw / 2.0, cx + bw / 2.0
        wb.append(f'<path class="seam" d="M{f(a_)} {f(cy)}L{f(b_)} {f(cy)}'
                  f'L{f(b_)} {f(cy + bh)}L{f(a_)} {f(cy + bh)}Z"/>')
        wb.append(f'<path class="stitch" d="M{f(a_)} {f(cy + 9)}'
                  f'L{f(b_)} {f(cy + 9)}"/>')
        wb.append(f'<path class="stitch" d="M{f(a_)} {f(cy + bh - 9)}'
                  f'L{f(b_)} {f(cy + bh - 9)}"/>')
        if view != "back":
            wb.append(f'<circle class="hardware" cx="{f(cx - 6)}" '
                      f'cy="{f(cy + bh / 2)}" r="8"/>')
            wb.append(f'<rect class="hardware" x="{f(cx - 48)}" '
                      f'y="{f(cy + bh / 2 - 5)}" width="26" height="10" '
                      f'rx="5"/>')
        layer.append(_layer(f"{view}.waistband", "waistband", "".join(wb),
                            (a_, cy, b_, cy + bh), 1,
                            f"{feats.get('buttonhole') or 1} BH"))
    for kind, svg in buckets.items():
        if not svg:
            continue
        layer.append(_layer(f"{view}.{kind}", kind, "".join(svg), box,
                            len(svg)))
    return {"view": view, "layers": layer, "bbox": list(box), "mirror_x": 0.0,
            "mode": "catalog"}


# --------------------------------------------------------------------------
# tops: the sheet's own body panels, sleeves, collar and trims
# --------------------------------------------------------------------------
def _exact(pieces, name):
    up = name.upper()
    for p in pieces:
        if p.name.upper() == up:
            return p
    for p in pieces:
        n = p.name.upper()
        if n.startswith(up + " ") or n.endswith(" " + up):
            return p
    return None


def _pts(piece, name):
    for e in getattr(piece, "edges", []):
        if e.name == name:
            return e.pts
    fn = getattr(piece, "edge_points", None)
    if fn:
        return fn(name)
    return None


def _xf(tx, ty, deg=0.0, ox=0.0, oy=0.0):
    """p -> R(deg)·(p - o) + t  as an SVG transform string."""
    out = []
    if abs(tx) > 1e-6 or abs(ty) > 1e-6:
        out.append(f"translate({f(tx)} {f(ty)})")
    if abs(deg) > 1e-6:
        out.append(f"rotate({f(deg, 3)})")
    if abs(ox) > 1e-6 or abs(oy) > 1e-6:
        out.append(f"translate({f(-ox)} {f(-oy)})")
    return " ".join(out)


def _axis(body):
    """The centre-front / centre-back line of a drafted panel."""
    bb = body.bbox()
    best = None
    for nm in ("cfe", "cf", "cb", "cbe", "fold", "plkt"):
        pts = _pts(body, nm)
        if not pts:
            continue
        xs = [q[0] for q in pts]
        cand = min(xs, key=lambda v: abs(v - bb[0]))
        if abs(cand - bb[0]) < 8:
            return cand
        if best is None:
            best = cand
    return bb[0] if best is None else best


def _collar(body, pieces, ax):
    """Collar band + fall traced off the drafted neckline (mm from pieces)."""
    stand = _exact(pieces, "COLLAR STAND")
    collar = _exact(pieces, "COLLAR")
    if stand is None and collar is None:
        return None, None
    hs = (stand.bbox()[3] - stand.bbox()[1]) if stand is not None else 32.0
    hf = (collar.bbox()[3] - collar.bbox()[1]) if collar is not None else 85.0
    hs = min(max(hs, 22.0), 46.0)
    hf = min(max(hf, hs + 30.0), 105.0)
    nk = _pts(body, "neck")
    if not nk:
        return None, None
    pts = sorted(nk, key=lambda q: q[0])
    base = [(q[0], q[1]) for q in pts]
    cf = base[0]                                   # centre-front end of neck
    out = base[-1]                                 # shoulder-neck end
    stand_top = [(x, y - hs) for x, y in base]
    tip = (ax + max(52.0, (out[0] - ax) * 0.62), cf[1] + hf * 0.52)
    corner = (out[0] + 26.0, out[1] + hf * 0.30)

    def line(seq):
        return "L".join(f"{f(x)} {f(y)}" for x, y in seq)

    fall = (f"M{f(cf[0])} {f(cf[1] - hs)}L{line(stand_top[1:])}"
            f"L{f(corner[0])} {f(corner[1])}L{f(tip[0])} {f(tip[1])}Z")
    band = (f"M{line(base)}L{line(list(reversed(stand_top)))}Z")
    svg = (f'<path class="o" d="{fall}"/>'
           f'<path class="seam" d="{band}"/>'
           f'<path class="stitch" d="M{line(stand_top)}"/>')
    box = (ax, out[1] - hs, corner[0], cf[1] + hf * 0.52)
    return svg, box


def _sleeve(body, sleeve, cuff, ax, out_deg=21.0):
    """Sewn-looking sleeve: drafted length + drafted cuff, hung off the panel.

    The drafted cap chord is wider than the armhole it sews into (the cap is
    gathered into the seam), so the elevation draws the sleeve as it hangs:
    shoulder -> bicep -> drafted cuff, with the real sleeve length and the real
    cuff width taken from the pieces.
    """
    sh = _pts(body, "shoulder")
    ah = _pts(body, "armhole")
    if not sh or not ah:
        return None, None
    S = max(sh, key=lambda q: q[0])                    # shoulder tip
    P = max(ah, key=lambda q: q[1])                    # underarm
    sbb = sleeve.bbox()
    length = max(240.0, sbb[3] - sbb[1])
    cbb = cuff.bbox() if cuff is not None else None
    ce = _pts(sleeve, "cuff") or []
    if cbb is not None:
        cw = (cbb[2] - cbb[0]) / 2.0
        ch = cbb[3] - cbb[1]
    elif ce:
        cw = (max(q[0] for q in ce) - min(q[0] for q in ce)) / 2.0
        ch = 0.0                            # no drafted cuff: a plain hem
    else:
        cw, ch = 120.0, 0.0
    a = math.radians(out_deg)
    u = (math.sin(a), math.cos(a))                     # down the arm
    nv = (math.cos(a), -math.sin(a))                   # outward
    O = ((S[0] + P[0]) / 2.0, (S[1] + P[1]) / 2.0)
    span = length - (S[1] - O[1]) * 0.0 - 60.0
    C = (O[0] + u[0] * span, O[1] + u[1] * span)       # cuff midpoint
    c_in = (C[0] - nv[0] * cw, C[1] - nv[1] * cw)
    c_out = (C[0] + nv[0] * cw, C[1] + nv[1] * cw)
    bicep = min(200.0, cw * 1.7, length * 0.62)
    o1 = (S[0] + nv[0] * bicep * 0.55 + u[0] * 70,
          S[1] + nv[1] * bicep * 0.55 + u[1] * 70)
    i1 = (P[0] - nv[0] * 26 + u[0] * 170, P[1] - nv[1] * 26 + u[1] * 170)
    d = (f"M{f(S[0])} {f(S[1])}"
         f"C{f(o1[0])} {f(o1[1])} {f(c_out[0] - nv[0] * 30)} "
         f"{f(c_out[1] - nv[1] * 30)} {f(c_out[0])} {f(c_out[1])}"
         f"L{f(c_in[0])} {f(c_in[1])}"
         f"C{f(i1[0])} {f(i1[1])} {f(P[0] + u[0] * 60)} {f(P[1] + u[1] * 60)} "
         f"{f(P[0])} {f(P[1])}Z")
    svg = f'<path class="sleeve" d="{d}"/>'
    # cuff band across the drafted cuff width
    if ch > 1.0:
        band = (f'M{f(c_in[0])} {f(c_in[1])}L{f(c_out[0])} {f(c_out[1])}'
                f'L{f(c_out[0] + u[0] * ch)} {f(c_out[1] + u[1] * ch)}'
                f'L{f(c_in[0] + u[0] * ch)} {f(c_in[1] + u[1] * ch)}Z')
        svg += f'<path class="seam" d="{band}"/>'
        btn = (c_in[0] + nv[0] * 40 + u[0] * ch * 0.5,
               c_in[1] + nv[1] * 40 + u[1] * ch * 0.5)
        svg += (f'<circle class="btn" cx="{f(btn[0])}" cy="{f(btn[1])}" r="7"/>')
    svg += (f'<path class="stitch" d="M{f(c_in[0] + u[0] * 9)} '
            f'{f(c_in[1] + u[1] * 9)}L{f(c_out[0] + u[0] * 9)} '
            f'{f(c_out[1] + u[1] * 9)}"/>')
    box = (min(S[0], P[0], c_in[0] - nv[0] * 10), min(S[1], c_in[1]),
           max(c_out[0], S[0]), max(c_in[1], c_out[1]) + ch)
    return svg, box


# --------------------------------------------------------------------------
# node 0 output: researched construction details, drawn parametrically
# --------------------------------------------------------------------------
def _box_union(a, b):
    if a is None:
        return tuple(b)
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


class _Group:
    """Small builder: keeps one layer's svg, element count and millimetre bbox.

    Two rules: everything a group draws is inside its bbox (so the critic and
    the fact verifier can measure it), and a mirrored group's bbox covers the
    mirrored copy as well.
    """

    def __init__(self, lid, kind, note, ax, mirror, mirrored=True):
        self.lid, self.kind, self.note = lid, kind, note
        self.ax, self.mirror, self.mirrored = ax, mirror, mirrored
        self.parts, self.n, self.bb = [], 0, None

    def box(self, xa, ya, xb, yb):
        self.bb = _box_union(self.bb, (min(xa, xb), min(ya, yb),
                                   max(xa, xb), max(ya, yb)))
        if self.mirrored:
            self.bb = _box_union(self.bb, (2 * self.ax - max(xa, xb), min(ya, yb),
                                       2 * self.ax - min(xa, xb), max(ya, yb)))

    def add(self, svg, n=0, box=None):
        self.parts.append(svg)
        self.n += n
        if box:
            self.box(*box)

    def layer(self, note=None, count=None):
        svg = "".join(self.parts)
        if self.mirrored:
            svg += f'<g transform="{self.mirror}">{svg}</g>'
        return _layer(self.lid, self.kind, svg, self.bb,
                      count if count is not None else max(1, self.n),
                      note or self.note)


def _researched(body, man, view, ax, mirror, bb, feats):
    """Layers for the facts node 0 filled in — numbers only, never artwork.

    Every position is a proportion of the drafted panel and every dimension is
    the researched millimetre value, so nothing here can drift from the draft.
    Each feature keeps its own layer and its own bbox: that is what lets the
    verifier measure the drawing back against the researched number.
    """
    d = (man or {}).get("researched_details") or {}
    if not d:
        return []
    x0, y0, x1, y1 = bb
    h = max(1.0, y1 - y0)
    w = max(1.0, x1 - ax)
    layers = []

    def look_url():
        src = ((man or {}).get("research") or {}).get("sources") or [{}]
        return src[0].get("url") or ""

    def group(kind, note, mirrored=True):
        return _Group(f"{view}.researched_{kind}", kind, note, ax, mirror,
                      mirrored)

    # ---- closure: buttons + buttonholes on the researched columns ---------
    btn = d.get("buttons")
    if btn and view != "back":
        cols = max(1, int(btn.get("columns") or 1))
        count = max(1, int(btn.get("count") or cols))
        bm = float(btn.get("button_mm") or 20.0)
        rows = max(1, int(round(count / float(cols))))
        top = y0 + h * 0.135
        pl = float(d.get("placket_length_cm") or 0.0) * 10.0
        bot = (top + pl) if pl else (y0 + h * 0.66)
        bot = min(bot, y0 + h * 0.86)
        step = (bot - top) / max(1, rows - 1)
        off = w * (0.115 if cols > 1 else 0.06)
        # one column sits ON the centre front: the mirror maps it onto itself,
        # so a 7-button shirt reads as one row, not two
        cols_x = [ax] if cols < 2 else [ax - off, ax + off]
        hw = group("hardware", f"{cols} x {rows} buttons · {look_url()}")
        bh = group("buttonholes", "buttonholes")
        for cx in cols_x:
            for i in range(rows):
                cy = top + step * i
                hw.add(f'<circle class="btn" cx="{f(cx)}" cy="{f(cy)}" '
                       f'r="{f(bm / 2.0)}"/>', 1,
                       (cx - bm / 2, cy - bm / 2, cx + bm / 2, cy + bm / 2))
                hw.add(f'<circle class="btn" cx="{f(cx)}" cy="{f(cy)}" '
                       f'r="{f(max(1.6, bm / 2.0 - 3.0))}"/>')
                bh.add(f'<rect class="hardware" '
                       f'x="{f(cx + bm * 0.9)}" y="{f(cy - 4.5)}" '
                       f'width="26" height="9" rx="4.5"/>', 1,
                       (cx + bm * 0.9, cy - 4.5, cx + bm * 0.9 + 26, cy + 4.5))
        if cols > 1:                                # the overlap edge
            hw.add(f'<path class="seam" d="M{f(ax - off - bm)} {f(top - 14)}'
                   f'L{f(ax - off - bm)} {f(bot + 26)}"/>', 0,
                   (ax - off - bm, top - 14, ax - off - bm, bot + 26))
        hw.note = f"{cols} x {rows} buttons · {look_url()}"
        layers.append(hw.layer())
        layers.append(bh.layer())

    # ---- pockets ----------------------------------------------------------
    pockets = d.get("pockets")
    if pockets and view != "back":
        pk_l = group("pockets", "researched pocket placement")
        for pk in pockets:
            style = str(pk.get("style") or "patch")
            cnt = int(pk.get("count") or 1)
            if style == "chest" or pk.get("note") == "chest":
                pw, ph = 130.0, 14.0
                px, py = ax + w * 0.34, y0 + h * 0.30
                pk_l.add(f'<rect class="seam" x="{f(px)}" y="{f(py)}" '
                         f'width="{f(pw)}" height="{f(ph)}"/>', 1,
                         (px, py, px + pw, py + ph))
                continue
            pw = float(pk.get("width_mm") or w * 0.34)
            ph = float(pk.get("height_mm") or 58.0)
            for i in range(max(1, cnt)):
                px = (ax + w * 0.78) if i % 2 == 0 else (ax - w * 0.78 - pw)
                py = y0 + h * (0.62 + 0.06 * (i // 2))
                pk_l.add(f'<rect class="seam" x="{f(px)}" y="{f(py)}" '
                         f'width="{f(pw)}" height="{f(ph)}"/>', 1,
                         (px, py, px + pw, py + ph))
                pk_l.add(f'<path class="stitch" d="M{f(px + 7)} '
                         f'{f(py + ph - 9)}L{f(px + pw - 7)} '
                         f'{f(py + ph - 9)}"/>')
                pk_l.add(f'<path class="stitch" d="M{f(px + 7)} '
                         f'{f(py + 9)}L{f(px + pw - 7)} {f(py + 9)}"/>')
        if pk_l.n:
            layers.append(pk_l.layer())

    # ---- yoke (front), darts, pleats, vents, slits, overlap, lapel --------
    if d.get("front_yoke") and view != "back":
        yk = y0 + float(d.get("yoke_drop_cm") or 8.5) * 10.0
        g = group("yoke", f"front yoke drop {round((yk - y0) / 10.0, 1)} cm",
                  mirrored=False)
        g.add(f'<path class="seam" d="M{f(ax)} {f(yk)}L{f(x1)} {f(yk)}"/>', 1,
              (ax, y0, x1, yk))          # the band, top edge to the seam
        g.add(f'<path class="stitch" d="M{f(ax)} {f(yk + 8)}'
              f'L{f(x1)} {f(yk + 8)}"/>')
        layers.append(g.layer())

    if d.get("darts"):
        g = group("darts", f"{d['darts']} back darts")
        for k in range(int(d["darts"])):
            dx = ax + w * (0.42 + 0.16 * k)
            g.add(f'<path class="seam" d="M{f(dx - 7)} {f(y0 + h * 0.86)}'
                  f'L{f(dx)} {f(y0 + h * 0.46)}L{f(dx + 7)} '
                  f'{f(y0 + h * 0.86)}Z"/>', 1,
                  (dx - 7, y0 + h * 0.46, dx + 7, y0 + h * 0.86))
        layers.append(g.layer())

    if d.get("pleats") and view == "back":
        g = group("pleats", f"{d['pleats']} box pleats")
        for k in range(int(d["pleats"])):
            px = ax + 22 + 44 * k
            g.add(f'<path class="seam" d="M{f(px)} {f(y0 + h * 0.18)}'
                  f'L{f(px)} {f(y1)}"/>', 1, (px, y0 + h * 0.18, px, y1))
        layers.append(g.layer())

    if d.get("vents") and view == "back":
        g = group("vents", f"{d['vents']} back vents", mirrored=False)
        vlen = h * 0.26
        for k in range(int(d["vents"])):
            vx = ax if k == 0 else (x1 - 6 if k == 1 else (2 * ax - x1 + 6))
            g.add(f'<path class="seam" d="M{f(vx)} {f(y1 - vlen)}'
                  f'L{f(vx)} {f(y1)}"/>', 1, (vx, y1 - vlen, vx, y1))
        layers.append(g.layer())

    if d.get("side_slits"):
        sl = float(d.get("side_slit_length_cm") or 16.5) * 10.0
        g = group("slits", f"side slits {round(sl / 10.0, 2)} cm")
        for sx in (x1 - 4, 2 * ax - x1 + 4):
            g.add(f'<path class="seam" d="M{f(sx)} {f(y1 - sl)}'
                  f'L{f(sx)} {f(y1)}"/>', 1, (sx, y1 - sl, sx, y1))
            g.add(f'<path class="stitch" d="M{f(sx - 9)} {f(y1 - sl)}'
                  f'L{f(sx - 9)} {f(y1)}"/>', 0, (sx - 9, y1 - sl, sx - 9, y1))
        layers.append(g.layer())

    if d.get("overlap") and view != "back":
        ow = float(d.get("overlap_width_cm") or 15.0) * 10.0
        ox = ax - ow
        g = group("overlap", f"front overlap {round(ow / 10.0, 2)} cm",
                  mirrored=False)
        g.add(f'<path class="seam" d="M{f(ox)} {f(y0 + h * 0.13)}'
              f'L{f(ox)} {f(y1)}"/>', 1, (ox, y0 + h * 0.13, ox, y1))
        g.add(f'<path class="stitch" d="M{f(ox + 9)} {f(y0 + h * 0.15)}'
              f'L{f(ox + 9)} {f(y1 - 12)}"/>', 1,
              (ox + 9, y0 + h * 0.15, ox + 9, y1 - 12))
        # the band runs from the fold edge to the centre front: the bbox must
        # cover that width, or the layer claims an overlap it does not show
        g.box(ox, y0 + h * 0.13, ax, y1)
        layers.append(g.layer())

    if d.get("lapel") and view != "back":
        sh = _pts(body, "shoulder") or []
        neck = _pts(body, "neck") or []
        sy = min((q[1] for q in sh), default=y0)
        sx = min(max((q[0] for q in sh), default=ax + w * 0.7), x1 - 6)
        ny = min((q[1] for q in neck), default=y0)
        nx = max((q[0] for q in neck), default=ax + w * 0.25)
        brk = y0 + h * 0.34                    # break point, above the top button
        gorge = (ax + w * 0.15, ny + 10.0)     # collar meets lapel here
        wide = (ax + w * 0.55, y0 + h * 0.21)  # lapel's widest point
        g = group("lapel", "notch lapel, gorge to break point")
        g.add(f'<path class="seam" d="M{f(gorge[0])} {f(gorge[1])}'
              f'C{f(gorge[0] + w * 0.26)} {f(gorge[1] + h * 0.03)} '
              f'{f(wide[0] - 6)} {f(wide[1] - h * 0.05)} '
              f'{f(wide[0])} {f(wide[1])}'
              f'L{f(ax + w * 0.30)} {f(brk - h * 0.03)}'
              f'L{f(ax + w * 0.22)} {f(brk)}Z"/>', 1,
              (gorge[0], gorge[1], wide[0], brk))
        g.add(f'<path class="stitch" d="M{f(gorge[0] + 6)} '
              f'{f(gorge[1] + 12)}L{f(ax + w * 0.23)} {f(brk - 9)}"/>')
        layers.append(g.layer())
    return layers


def _top_view(pieces, man, view, hints=None):
    want = "BACK" if view == "back" else "FRONT"
    body = _exact(pieces, want)
    if body is None:
        return None
    bb = body.bbox()
    ax = _axis(body)
    mirror = f"translate({f(2 * ax)} 0) scale(-1 1)"
    feats = (man or {}).get("features") or {}
    layer = []
    pieces_pocket = any("POCKET" in p.name.upper() and
                        p.name.upper() in ("KANGAROO POCKET", "PATCH POCKET",
                                           "CHEST POCKET")
                        for p in pieces)

    # ---- sleeves (drawn as sewn, behind the body)
    sleeve = None
    for p in pieces:
        n = p.name.upper()
        if "SLEEVE" in n and "PLACKET" not in n and "CAP" not in n:
            sleeve = p
            break
    cuff = _exact(pieces, "CUFF")
    if sleeve is not None:
        one, sbox = _sleeve(body, sleeve, cuff, ax)
        if one:
            svg = one + f'<g transform="{mirror}">{one}</g>'
            layer.append(_layer(f"{view}.sleeves", "sleeves", svg, sbox, 2,
                                "set-in sleeve + cuff"))

    # ---- body silhouette
    sil = f'<path class="sil" d="{body.cut_path()}"/>'
    sil += f'<g transform="{mirror}">{sil}</g>'
    layer.append(_layer(f"{view}.silhouette", "silhouette", sil, bb))

    # ---- skirt: sew the drafted skirt panel onto the bodice waist
    skirt = None
    for p in pieces:
        n = p.name.upper()
        if "SKIRT" in n and "WAISTBAND" not in n and want in n:
            skirt = p
            break
    if skirt is None:
        for p in pieces:
            n = p.name.upper()
            if "SKIRT" in n and "WAISTBAND" not in n:
                skirt = p
                break
    if skirt is not None:
        wpts = _pts(skirt, "waist") or _pts(skirt, "top") or []
        hem = _pts(body, "hem") or []
        sk = None
        if wpts and hem:
            ww = max(q[0] for q in wpts) - min(q[0] for q in wpts)
            hw = max(q[0] for q in hem) - min(q[0] for q in hem)
            hy = max(q[1] for q in hem)
            wy = min(q[1] for q in wpts)
            sx = (hw / ww) if ww > 1 else 1.0
            sk = (sx, hy - wy)
        sk_svg = ""
        if sk is not None:
            sx, dy = sk
            inner = f'<path class="sil" d="{skirt.cut_path()}"/>'
            sk_svg = (f'<g transform="translate(0 {f(dy)}) scale({f(sx, 4)} 1)">'
                      f'{inner}</g>')
            sk_svg += f'<g transform="{mirror}">{sk_svg}</g>'
            sbb2 = skirt.bbox()
            sk_box = (min(sbb2[0] * sx, 2 * ax - sbb2[2] * sx), sbb2[1] + dy,
                      max(sbb2[2] * sx, 2 * ax - sbb2[0] * sx), sbb2[3] + dy)
            layer.append(_layer(f"{view}.skirt", "skirt", sk_svg, sk_box, 1,
                                "drafted skirt panel"))
        band = _exact(pieces, "SKIRT WAISTBAND")
        if band is not None and sk is not None:
            sx, dy = sk
            bbb = band.bbox()
            bh = bbb[3] - bbb[1]
            bw = bbb[2] - bbb[0]
            hw2 = (max(q[0] for q in _pts(body, "hem")) -
                   min(q[0] for q in _pts(body, "hem"))) if _pts(body, "hem") else bw
            sb = (hw2 / bw) if bw > 1 else 1.0
            nb = (f'<g transform="translate(0 {f(dy)}) '
                  f'scale({f(sb, 4)} 1)">'
                  f'<path class="seam" d="{band.cut_path()}"/></g>')
            if view != "back" and feats.get("buttonhole"):
                nb += (f'<circle class="hardware" cx="{f(ax - 6)}" '
                       f'cy="{f(dy + bh / 2)}" r="8"/>'
                       f'<rect class="hardware" x="{f(ax - 48)}" '
                       f'y="{f(dy + bh / 2 - 5)}" width="26" height="10" '
                       f'rx="5"/>')
            nb += f'<g transform="{mirror}">{nb}</g>'
            layer.append(_layer(f"{view}.waistband", "waistband", nb,
                                (min(bbb[0] * sb, 2 * ax - bbb[2] * sb),
                                 bbb[1] + dy,
                                 max(bbb[2] * sb, 2 * ax - bbb[0] * sb),
                                 bbb[3] + dy), 1,
                                f"band {round(bh / 10, 1)} cm"))

    # ---- the drafted construction marks (placket, buttons, pocket, seams)
    stitch, struct, hw, riv = [], [], [], []
    n_btn = 0
    for m in getattr(body, "marks", []):
        kind = _mark_kind(m)
        if kind == "rivet":
            riv.append(m)
            n_btn += 1
        elif kind == "hardware":
            hw.append(m)
        elif kind == "stitch":
            stitch.append(m)
        else:
            struct.append(m)
    def paired(marks):
        """Mirror the centre-front group; single trims (a chest pocket) stay."""
        near, lone = [], []
        for m in marks:
            b = _mark_box(m)
            if b and abs((b[0] + b[2]) / 2.0 - ax) > 78:
                lone.append(m)
            else:
                near.append(m)
        out = "".join(_styled(m) for m in near)
        if out:
            out += f'<g transform="{mirror}">{out}</g>'
        return out + "".join(_styled(m) for m in lone)

    def _guide(m):
        b = _mark_box(m)
        return bool(pieces_pocket and b and (b[2] - b[0]) > 120
                    and (b[3] - b[1]) > 80
                    and b[1] > (bb[1] + bb[3]) / 2.0)

    stitch = [m for m in stitch if not _guide(m)]
    struct = [m for m in struct if not _guide(m)]
    if stitch or struct:
        layer.append(_layer(f"{view}.topstitch", "topstitch",
                            paired(stitch + struct), None,
                            len(stitch) + len(struct), "placket + pocket"))
    if riv or hw:
        layer.append(_layer(f"{view}.hardware", "hardware", paired(riv + hw),
                            None, 2 * (len(riv) + len(hw)),
                            f"{n_btn} button{'s' if n_btn != 1 else ''}"))

    # ---- collar (both views: the fall shows above the back neck too)
    band, cbox = _collar(body, pieces, ax)
    if band:
        svg = band + f'<g transform="{mirror}">{band}</g>'
        layer.append(_layer(f"{view}.collar", "collar", svg, cbox, 1,
                            f"stand {round((cbox[3] - cbox[1]) / 10, 1)} cm"))

    # ---- hem: single-needle topstitch inset from the drafted hem
    hem = _pts(body, "hem") or []
    if hem:
        hy = max(q[1] for q in hem)
        xs = [q[0] for q in hem]
        a_, b_ = ax - (ax - min(xs)), max(xs)
        lo, hi = min(min(xs), 2 * ax - max(xs)), max(max(xs), 2 * ax - min(xs))
        st = (f'<path class="stitch" d="M{f(lo)} {f(hy - 14)}'
              f'L{f(hi)} {f(hy - 14)}"/>')
        layer.append(_layer(f"{view}.hem_stitch", "hem_stitch", st,
                            (lo, hy - 14, hi, hy), 1, "hem 14 mm"))

    # ---- trims drafted as their own pieces
    hood = [p for p in pieces if p.name.upper().startswith("HOOD")]
    if hood:
        nk = _pts(body, "neck") or []
        ny = (min(q[1] for q in nk) + 30.0) if nk else bb[1]
        g = []
        for p in hood:
            pbb = p.bbox()
            ty = ny - pbb[3]                     # the neck edge meets the neck
            if "CENTRE" in p.name.upper() or "CENTER" in p.name.upper():
                one = (f'<g transform="translate({f(ax - pbb[0])} {f(ty)})">'
                       f'<path class="sil" d="{p.cut_path()}"/></g>')
                g += [one, f'<g transform="{mirror}">{one}</g>']
            else:
                one = (f'<g transform="translate({f(ax - pbb[0])} {f(ty)})">'
                       f'<path class="sil" d="{p.cut_path()}"/></g>')
                g += [one, f'<g transform="{mirror}">{one}</g>']
        hb = [p.bbox() for p in hood]
        hood_box = (ax - max(q[2] for q in hb), ny - max(q[3] - q[1] for q in hb),
                    ax + max(q[2] for q in hb), ny)
        hood_layer = _layer(f"{view}.hood", "hood", "".join(g), hood_box,
                            len(hood), "drafted hood panels")
        hood_layer["z"] = 6
        layer.append(hood_layer)

    for p in pieces:
        n = p.name.upper()
        pbb = p.bbox()
        pw, ph = pbb[2] - pbb[0], pbb[3] - pbb[1]

        if n == "CHEST POCKET":
            continue                      # already drafted into the panel marks
        if view == "back" and "BACK" not in n:
            continue                      # a front pocket does not sit on the back
        if n in ("KANGAROO POCKET", "PATCH POCKET"):
            y = bb[3] - ph - (60.0 if ph > 150 else 250.0)
            tx = ax - pw / 2.0 - pbb[0]
            one = (f'<g transform="translate({f(tx)} {f(y - pbb[1])})">'
                   f'<path class="o" d="{p.cut_path()}"/>'
                   f'{flat._markup(getattr(p, "marks", []))}</g>')
            svg = one if n == "KANGAROO POCKET" else (
                one + f'<g transform="{mirror}">{one}</g>')
            layer.append(_layer(f"{view}.pockets", "pockets", svg,
                                (ax - pw / 2.0, y, ax + pw / 2.0, y + ph),
                                1 if n == "KANGAROO POCKET" else 2,
                                f"{round(pw / 10, 1)} x {round(ph / 10, 1)} cm"))
        elif n in ("HEM BAND", "WAISTBAND") and ph < 140:
            y = bb[3] - ph
            tx = ax - pw / 2.0 - pbb[0]
            one = (f'<g transform="translate({f(tx)} {f(y - pbb[1])})">'
                   f'<path class="seam" d="{p.cut_path()}"/>'
                   f'{flat._markup(getattr(p, "marks", []))}</g>')
            layer.append(_layer(f"{view}.band", "band", one,
                                (ax - pw / 2.0, y, ax + pw / 2.0, bb[3]), 1,
                                f"band {round(ph / 10, 1)} cm"))

    # ---- back yoke: same drafting space as the mirrored back panel
    if view == "back":
        yoke = _exact(pieces, "YOKE")
        if yoke is not None and feats.get("back_yoke", True):
            ybb = yoke.bbox()
            svg = (f'<path class="seam" d="{yoke.cut_path()}"/>'
                   f'{flat._markup(getattr(yoke, "marks", []))}')
            svg += (f'<path class="stitch" d="M{f(min(ybb[0], 2 * ax - ybb[0]))} '
                    f'{f(ybb[3] + 8)}L{f(max(ybb[2], 2 * ax - ybb[2]))} '
                    f'{f(ybb[3] + 8)}"/>')
            layer.append(_layer(f"{view}.yoke", "yoke", svg, ybb, 1,
                                f"drop {round((ybb[3] - ybb[1]) / 10, 1)} CB"))
        cb = _pts(body, "cb") or []
        if cb and feats.get("cb_seam", True):
            top = min(q[1] for q in cb)
            bot = max(q[1] for q in cb)
            cbs = (f'<path class="stitch" d="M{f(ax)} {f(top + 12)}'
                   f'L{f(ax)} {f(bot - (bot - top) * 0.42)}"/>')
            layer.append(_layer(f"{view}.cb_seam", "cb_seam", cbs, None, 2,
                                "double row 0.6"))

    if feats.get("hem_twin_needle"):
        hem_layer = next((l for l in layer if l.get("kind") == "hem_stitch"), None)
        hem_pts = _pts(body, "hem") or []
        hy = max((q[1] for q in hem_pts), default=bb[3]) - 6
        lo, hi = bb[0] + 4, bb[2] - 4
        if hem_layer is None:
            rows = "".join(
                f'<path class="stitch" d="M{f(lo)} {f(hy - d)}'
                f'L{f(hi)} {f(hy - d)}"/>' for d in (14.0, 24.0))
            layer.append(_layer(f"{view}.hem_stitch", "hem_stitch", rows,
                                (lo, hy - 24, hi, hy), 2,
                                "researched twin needle"))
        elif int(hem_layer.get("count") or 0) < 2:
            x0, y0b, x1b, y1b = hem_layer.get("bbox") or (lo, hy, hi, hy)
            second = y1b - 10.0
            hem_layer["svg"] = (hem_layer.get("svg") or "") + \
                f'<path class="stitch" d="M{f(x0)} {f(second)}' \
                f'L{f(x1b)} {f(second)}"/>'
            hem_layer["count"] = 2
            hem_layer["bbox"] = (x0, min(y0b, second), x1b, max(y1b, second))
            hem_layer["note"] = "researched twin needle"

    has_yoke = any(l.get("kind") == "yoke" or "yoke" in (l.get("id") or "")
                   for l in layer)
    if not has_yoke and view == "back" and \
            ((man or {}).get("researched_details") or {}).get("back_yoke"):
        yk = bb[1] + float((man["researched_details"].get("yoke_drop_cm")
                            or 8.5)) * 10.0
        one = (f'<path class="seam" d="M{f(bb[0])} {f(yk)}L{f(bb[2])} {f(yk)}"/>'
               f'<path class="stitch" d="M{f(bb[0])} {f(yk + 8)}'
               f'L{f(bb[2])} {f(yk + 8)}"/>')
        layer.append(_layer(f"{view}.yoke", "yoke", one,
                            (bb[0], bb[1], bb[2], yk), 1,
                            "researched yoke drop"))
    for extra in _researched(body, man, view, ax, mirror, bb, feats):
        layer.append(extra)

    lay = sorted(layer, key=lambda L: L["z"])
    xs = []
    for L in lay:
        if L["bbox"]:
            xs.append(L["bbox"])
    box = _union(xs) or bb
    x0, y0, x1, y1 = box
    return {"view": view, "layers": lay,
            "bbox": [min(x0, 2 * ax - x1), y0, max(x1, 2 * ax - x0), y1],
            "content": list(box), "mirror_x": ax, "mode": "top"}


# --------------------------------------------------------------------------
def build(spec, man, view, hints=None):
    """-> layer graph for one elevation (or None when the draft has no panel)."""
    hints = hints or {}
    pieces = flat._pieces_for(spec)
    geo = spec.get("_geometry")
    if geo and spec.get("family") == "pant":
        graph = _sheet_view(pieces, man, view, hints)
        if graph:
            return graph
    if spec.get("family") != "pant":
        drafted = [RawPiece(g) for g in geo] if geo else pieces
        if drafted:
            graph = _top_view(drafted, man, view, hints)
            if graph:
                return graph
    return _catalog_view(spec, pieces, view, man)
