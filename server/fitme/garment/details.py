"""Every trim the garment specification can ask for, built with the tools in `trims.Tailor`."""

from __future__ import annotations

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.sparse import coo_matrix, identity
from scipy.spatial import ConvexHull, cKDTree

from fitme.garment.mesh import polyline, smoothstep
from fitme.garment.spec import Fabric
from fitme.garment.surface import Part, fasten, grid_faces
from fitme.garment.trims import Path, Tailor, even, unit

SIDES = (".L", ".R")


def mix(a, b, t):
    return a + (b - a) * t


# ---------------------------------------------------------------- collars


def standing(t: Tailor, e: Path, high, lean, gap, rows: int = 5, lift=0.0010) -> np.ndarray:
    """Rows of points that rise from the neckline and turn up along the neck.

    `gap` is the least and greatest distance from the neck and `lift` the height above the cloth,
    each one number or one for every point.
    """
    high, lift = (np.broadcast_to(np.asarray(x, float), len(e.p)) for x in (high, lift))
    raw = t.v[e.ids]
    own = e.extra == 0
    base = np.where(own[:, None], raw, e.p) + e.into * 0.004 * t.k
    base[own] = t.flush(base[own], 0.0)  # sewn flat onto the cloth
    base += e.out * lift[:, None]
    q = np.where(own[:, None], mix(raw, e.p, 0.5), e.p) + e.out * lift[:, None]
    out = [base, q]
    for i in range(1, rows + 1):
        way = unit(mix(-e.into, t.up, lean * smoothstep(i / rows * 1.4)))
        q = t.near(q + way * (high / rows)[:, None], *gap, e.closed)
        out.append(q)
    return np.array(out)


def rounded(e: Path, high: float, radius: float) -> np.ndarray:
    """Collar height along the neckline, rounded off at the two front ends."""
    if e.closed:
        return np.full(len(e.p), high)
    d = np.minimum(e.s, e.length - e.s)
    r = min(radius, high * 0.9)
    return high - r * (1 - np.sqrt(np.clip(1 - np.clip(1 - d / r, 0, 1) ** 2, 0, 1)))


def rib_collar(t: Tailor, high: float) -> None:
    ids, closed = t.neckline()
    e = t.path(ids, closed, 2.0)
    tall = high > 0.03
    thick = 0.0014 + 0.0012 * t.k
    rows = standing(t, e, rounded(e, high * t.k, 0.012 * t.k), 0.85 if tall else 0.30,
                    (0.0035, 0.012), 6 if tall else 4, lift=0.0003)
    t.wall("collar", rows, e, thick, "rib", "trim")


def band(t: Tailor) -> float:
    """Half the width of the strip that carries the buttons."""
    return (0.0135 if t.p.opening == "placket" else 0.0160) * t.k


def fold(t: Tailor) -> float:
    return t.t + 0.0008


def over_band(t: Tailor, e: Path):
    """The edge of a collar that reaches across the button band, and how its two ends overlap.

    Returns the longer edge, its height above the cloth, and its distances from the neck.
    """
    low, high = 0.0040, 0.0095
    if e.closed or t.p.opening not in ("placket", "buttons") or "front_left" not in t.c.grids:
        return e, 0.0010, (low, high)
    f, a = t.sheets["front"], band(t)
    x, top = a * np.array([1, 2 / 3, 1 / 3]), np.full(3, f.y[-1])
    e = e.longer(t.spots(f, np.stack([-x, top], 1), lead=".L"),
                 t.spots(f, np.stack([x[::-1], top], 1), lead=".R"))
    upper = 1 - smoothstep((e.s - 2 * a) / (0.6 * a))  # the wearer's left end lies on top
    under = 1 - smoothstep((e.length - e.s - 2 * a) / (0.6 * a))
    lift = 0.0010 + fold(t) * upper - 0.0007 * under
    return e, lift, (low + 0.0022 * upper - 0.0004 * under, high + 0.0016 * upper - 0.0026 * under)


def mandarin(t: Tailor) -> None:
    ids, closed = t.neckline()
    if closed:
        ids = np.append(ids, ids[0])
    e, lift, gap = over_band(t, t.path(ids, False, 2.0))
    rows = standing(t, e, rounded(e, 0.033 * t.k, 0.016 * t.k), 0.9, gap, lift=lift)
    t.wall("collar", rows, e, 0.0022, "fabric", "collar")
    t.mark("collar", "stitch", [(0, 0.012 * t.k), (e.length, 0.012 * t.k)])


def back_of_neck(e: Path) -> int:
    return int(np.argmax(e.p[:, 1] - 0.5 * np.abs(e.p[:, 0])))


def shirt_collar(t: Tailor, knit: bool) -> None:
    """A stand with a leaf folded over it. Knitted polo collars are softer and shorter."""
    ids, closed = t.neckline()
    if closed:
        ids = np.append(ids, ids[0])
    e = t.path(ids, False, 2.0)
    b = back_of_neck(e)
    front = np.where(e.s < e.s[b], 1 - e.s / e.s[b], (e.s - e.s[b]) / (e.length - e.s[b]))
    kind, k = ("rib" if knit else "fabric"), t.k
    whole, lift, gap = (e, 0.0010, (0.0040, 0.0090)) if knit else over_band(t, e)
    more = (len(whole.p) - len(e.p)) // 2
    high = rounded(whole, 0.027 * k, 0.010 * k) * (1 - 0.18 * smoothstep(np.pad(front, more, mode="edge")))
    base = standing(t, whole, high, 0.92, gap, lift=lift)
    outer, faces = t.wall("collar stand", base, whole, 0.0020, kind, "stand")
    own = slice(more, len(whole.p) - more)
    solid = t.outer.plus(outer.reshape(-1, 3), faces)
    away = unit(outer[-1] - base[-1])[own]
    ridge = base[-1][own] + t.up * 0.0015 + away * 0.001

    point = smoothstep((front - 0.45) / 0.55) ** 1.5
    far = mix(0.013, 0.043 if knit else 0.050, point) * k
    aside = np.sign(e.p[:, :1]) * [1.0, 0, 0]
    way = even(unit(e.into + aside * (0.55 * smoothstep((front - 0.72) / 0.28))[:, None]), 2.5, False)
    edge = t.walk(e.p + e.out * 0.003, way, far, [0.0036] * 4, solid, False)[-1]
    span = np.linalg.norm(edge - ridge, axis=1)[:, None]
    p1 = ridge + away * 0.0075 * k + t.up * 0.0045 * k
    p2 = edge + unit(ridge - edge) * span * 0.35 + e.out * 0.0045 * k
    rows = []
    for s in np.linspace(0, 1, 8):
        q = (1 - s) ** 3 * ridge + 3 * s * (1 - s) ** 2 * p1 + 3 * s * s * (1 - s) * p2 + s**3 * edge
        rows.append(q if s < 0.2 else even(solid.push_out(q, 0.0030), 0.8, False))
    t.wall("collar", np.array(rows), e, 0.0022, kind, "collar")
    if not knit:  # stitching follows the edge of the leaf
        drop = np.linalg.norm(np.diff(np.array(rows), axis=0), axis=2).sum(0)
        t.mark("collar", "stitch", np.stack([e.s, drop - 0.005 * k], 1)[1:-1],
               [(0.005 * k, 0.004), (0.005 * k, drop[0] - 0.005 * k)],
               [(e.length - 0.005 * k, 0.004), (e.length - 0.005 * k, drop[-1] - 0.005 * k)])


def straight(e: Path, way: np.ndarray, wide: float, share: np.ndarray) -> np.ndarray:
    """Widths that give a lapel a straight outer edge from its tip to the top button."""
    tip, foot = int(np.argmax(share)), int(np.argmin(share))
    a, b = e.p[foot][[0, 2]], (e.p[tip] + way[tip] * wide)[[0, 2]]
    line = b - a
    cross = lambda u, v: u[..., 0] * v[..., 1] - u[..., 1] * v[..., 0]  # noqa: E731
    d = way[:, [0, 2]]
    turn = cross(d, line)
    r = cross(a - e.p[:, [0, 2]], line) / np.where(np.abs(turn) < 1e-9, 1e-9, turn)
    x = np.linalg.norm(e.p[:, [0, 2]] + d * r[:, None] - a, axis=1) / np.linalg.norm(line)
    r = np.where((r < 0) | (r > 1.15 * wide), wide * np.clip(share, 0, 1) ** 0.8, r)
    return r + 0.007 * wide / 0.078 * np.sin(np.pi * np.clip(x, 0, 1))


def lapels(t: Tailor, wide: float, notch: float | None, tilt: float) -> None:
    """Turned-back front edges that run into a collar, with a notch between them."""
    f, o, k = t.sheets["front"], t.c.loops, t.k
    ring, closed = t.neckline()
    last = int(np.flatnonzero(f.shut)[-1]) if f.shut.any() else 0
    if closed or last >= len(f.y) - 1:  # nothing is open, so the fold starts at the neckline
        ids = np.append(ring, ring[0]) if closed else ring
        lead = 0
    else:
        left, right = f.half[".L"].ids[last:, 0], f.half[".R"].ids[last:, -1][::-1]
        ids, lead = np.concatenate([left, ring[1:-1], right]), len(left) - 1
    e = t.path(ids, False, 2.5)
    n = len(ids)
    side = len(o.get("neck_front.L", o["neck_front"][len(o["neck_front"]) // 2:])) - 1
    i, j = lead + side, n - 1 - lead - side
    front = np.where(np.arange(n) <= i, e.s / e.s[i],
                     np.where(np.arange(n) >= j, (e.length - e.s) / (e.length - e.s[j]), 2.0))
    split = notch or 1.0
    solid = t.outer
    if notch is None:  # a shawl collar is one piece all the way round
        width = wide * k * np.where(front < 2, smoothstep(np.clip(front, 0, 1) * 1.6) ** 0.7, 1.0)
        parts = [("collar", np.ones(n, bool), width, 0.0)]
    else:
        width = wide * k * np.clip(front / split, 0, 1) ** 0.72
        parts = [("lapel", (front <= split) & (np.arange(n) <= i), width, tilt),
                 ("lapel", (front <= split) & (np.arange(n) >= j), width, tilt)]
    for name, keep, far, lift in parts:
        p = e.cut(np.flatnonzero(keep))
        up = lift * smoothstep((front[keep] / split - 0.55) / 0.45)
        way = p.into
        if notch is not None:  # a lapel folds along one line, so all of it turns the same way
            line = p.p[np.argmax(front[keep])] - p.p[np.argmin(front[keep])]
            aside = p.into.mean(0) - (p.into.mean(0) @ line) * line / (line @ line)
            way = unit(aside - (p.out @ aside)[:, None] * p.out)
        way = unit(way + t.up * up[:, None])
        if notch is not None:
            far = far.copy()
            far[keep] = straight(p, way, wide * k, front[keep] / split)
        walked = t.walk(p.p + p.out * 0.0035, way, np.maximum(far[keep], 1e-4),
                        [0.0062, 0.0056, 0.0048, 0.0042, 0.0038, 0.0034], solid, False)
        n_rows = len(walked)
        for r in range(n_rows):  # an even outer edge, but keep the tip sharp
            soft = even(walked[r], 2.5, False)
            keep_tip = smoothstep((front[keep] / split - 0.80) / 0.2)[:, None]
            walked[r] = mix(soft, walked[r], keep_tip)
        rows = np.concatenate([(p.p + p.out * 0.0030)[None], walked])
        outer, faces = t.wall(name, rows, p, 0.0024, "fabric", name)
        solid = solid.plus(outer.reshape(-1, 3), faces, -0.0022)
    if notch is None:
        return
    lap = 0.011 * k / e.s[i]  # the collar starts a little below the end of the lapel and covers the seam
    p = e.cut(np.flatnonzero(front > split - lap))
    m = len(p.p)
    rise = smoothstep(np.minimum(np.arange(m), np.arange(m)[::-1]) / max(0.22 * m, 1))
    base = standing(t, p, 0.004 + 0.015 * k * rise, 0.80, (0.004, 0.016))
    outer, faces = t.wall("collar stand", base, p, 0.0020, "fabric", "stand")
    solid = solid.plus(outer.reshape(-1, 3), faces)
    away = unit(outer[-1] - base[-1])
    ridge = base[-1] + away * 0.001
    way = unit(p.into + t.up * (0.75 * (1 - smoothstep(np.minimum(np.arange(m), np.arange(m)[::-1])
                                                      / max(0.16 * m, 1))))[:, None])
    far = mix(0.40 * wide, 0.020, rise) * k
    edge = t.walk(p.p + p.out * 0.004, way, far, [0.0050] * 4, solid, False)[-1]
    span = np.linalg.norm(edge - ridge, axis=1)[:, None]
    p1 = ridge + away * (0.0080 * k * rise)[:, None] + t.up * (0.004 * k * rise)[:, None] + p.out * 0.001
    p2 = edge + unit(ridge - edge) * span * 0.35 + p.out * 0.0045 * k
    rows = []
    for s in np.linspace(0, 1, 8):
        q = (1 - s) ** 3 * ridge + 3 * s * (1 - s) ** 2 * p1 + 3 * s * s * (1 - s) * p2 + s**3 * edge
        rows.append(q if s < 0.2 else even(solid.push_out(q, 0.0042), 0.8, False))
    t.wall("collar", np.array(rows), p, 0.0024, "fabric", "collar")


def collar(t: Tailor) -> None:
    p = t.p
    knit = p.rib_hem or p.cuff == "rib"
    if "neck_front" not in t.c.loops:  # straps have no neckline to put a collar on
        return
    if p.collar == "rib":
        jacket = p.layer >= 2 and p.opening in ("zip", "buttons")
        rib_collar(t, 0.045 if jacket else 0.024 if knit else 0.019)
    elif p.collar == "turtle":
        rib_collar(t, 0.085)
    elif p.collar == "mandarin":
        mandarin(t)
    elif p.collar in ("shirt", "polo"):
        shirt_collar(t, p.collar == "polo")
    elif p.collar == "notch":
        lapels(t, 0.078 if p.layer >= 3 else 0.055, 0.72, 0.10)
    elif p.collar == "peak":
        lapels(t, 0.092, 0.72, 0.75)
    elif p.collar == "shawl":
        lapels(t, 0.075, None, 0.0)
    elif knit:
        rib_collar(t, 0.020)
    elif p.collar == "none":
        for sheet, top in (("front", True), ("back", True)):
            if sheet in t.sheets:
                neck_stitch(t, sheet)


def neck_stitch(t: Tailor, sheet: str) -> None:
    """A row of stitching just below a faced neckline."""
    s = t.sheets[sheet]
    ids = set(np.concatenate([v for k, v in t.c.loops.items() if k.startswith("neck_")]).tolist())
    cols = [c for c in range(s.ids.shape[1]) if s.ids[-1, c] in ids]
    if len(cols) > 3:
        t.mark(sheet, "stitch", s.flat[-1, cols] - [0, 0.009 * t.k])


# ---------------------------------------------------------------- front openings


def opening(t: Tailor) -> None:
    p, k = t.p, t.k
    if p.opening == "none" or "front" not in t.sheets:
        return
    f = t.sheets["front"]
    y, shut = f.y, np.flatnonzero(f.shut)
    low, top = float(y[0]) + 0.001, float(y[-1])
    first = float(y[shut[0]]) if len(shut) else low
    meet = float(y[shut[-1]]) if len(shut) else low  # the fronts are closed up to here
    up = fold(t)
    if p.opening == "zip":
        zip_up(t, f, low, meet, top)
    elif p.opening == "wrap":
        wrap(t, f)
    elif p.opening == "double" or (p.opening == "buttons" and p.collar in ("notch", "peak") and p.layer >= 3):
        # a jacket front laps over the other by a few centimetres
        lap = (0.075 if p.opening == "double" else 0.022) * k
        t.ribbon("front lap", f, [(0, low), (0, meet - 0.001)], [-lap, -lap * 0.6, 0, 0.02 * k, 0.035 * k],
                 [up, up, up * 0.8, up * 0.4, 0.0001], lead=".L")
        t.mark("front", "edge", [(-lap, low), (-lap, meet)])
        spots = [meet - 0.008 * k - 0.105 * k * i for i in range(3 if p.opening == "double" else 2)]
        for s in spots:
            if s > first + 0.01 * k:
                t.button(f, (0.0 if p.opening == "buttons" else -lap * 0.75, s), 0.0100, lift=up)
                if p.opening == "double":
                    t.button(f, (lap * 0.75, s), 0.0100, lift=0.0008)
    elif p.opening in ("buttons", "placket"):
        a = band(t)
        long = 0.24 if p.collar == "mandarin" else 0.150  # kurta or polo
        start = low if p.opening == "buttons" else max(min(meet - 0.022 * k, top - long * k), low)
        kind = "rib" if t.p.rib_hem and t.p.fabric in (Fabric.wool, Fabric.jersey) else "fabric"
        t.ribbon("placket", f, [(0, start), (0, top)], [-a, -a * 0.5, 0, a * 0.5, a], up, kind, lead=".L")
        t.mark("front", "stitch", *([(x, start), (x, top)] for x in (-a + 0.004 * k, a - 0.004 * k)))
        t.mark("front", "edge", *([(x, start), (x, top)] for x in (-a, a)))
        if p.opening == "placket":
            t.mark("front", "stitch", [(-a, start + 0.003), (a, start + 0.003)],
                   [(-a, start + 0.018 * k), (a, start + 0.018 * k)])
            count = 3 if top - start < 0.18 * k else 4
            spots = np.linspace(start + 0.032 * k, top - 0.016 * k, count)
        else:
            end = low + (0.045 if p.tucked else 0.075) * k
            count = max(int(round((meet - end) / (0.088 * k))), 1)
            spots = meet - 0.010 * k - np.arange(count + 1) * (meet - 0.010 * k - end) / count
        metal = t.denim or (p.layer >= 2 and p.fabric == Fabric.leather)
        for s in spots:
            t.button(f, (0.0, float(s)), 0.0070 if metal else 0.0056, "metal" if metal else "button",
                     lift=up, lead=".L")
            t.mark("front", "hole", [(0, s - 0.008 * t.small), (0, s + 0.008 * t.small)])


def zip_up(t: Tailor, f, low: float, meet: float, top: float) -> None:
    s = t.small
    t.ribbon("zip tape", f, [(0, low), (0, meet)], np.array([-7, -3.5, 0, 3.5, 7]) * 1e-3 * s, 0.0008, "tape")
    t.mark("front", "stitch", *([(x, low), (x, top)] for x in (-0.010 * s, 0.010 * s)))
    pitch = 0.0036 * s
    y = np.arange(low + 0.004, meet, pitch)
    x = np.where(np.arange(len(y)) % 2, 1, -1) * 0.0013 * s
    at, shift = f.fix(np.stack([x, y], 1))
    size = (0.0052 * s, 0.0021 * s, 0.0018 * s)
    metal = t.p.fabric in (Fabric.denim, Fabric.leather, Fabric.wool)
    t.blocks("zip teeth", at, shift + [0, 0, 0.0007], size, "metal" if metal else "tape")
    if top - meet > 0.012:
        for side, sign in ((".L", 1), (".R", -1)):
            t.ribbon("zip tape", f, [(0, meet), (0, top)], sorted(np.array([0, 3.5, 7]) * 1e-3 * s * sign),
                     0.0008, "tape", lead=side)
            y = np.arange(meet + pitch, top, pitch * 2)
            at, shift = f.fix(np.stack([np.full(len(y), 0.0012 * sign * s), y], 1), lead=side)
            t.blocks("zip teeth", at, shift + [0, 0, 0.0007], size, "metal" if metal else "tape")
    at, shift = f.fix(np.array([(0.0, meet), (0.0, meet - 0.016 * s)]))
    t.blocks("zip slider", at, shift + [[0, 0, 0.0016], [0, 0, 0.0034]],
             (np.array([0.0085, 0.0055]) * s, np.array([0.0115, 0.021]) * s, np.array([0.0030, 0.0014]) * s),
             "metal")


def wrap(t: Tailor, f) -> None:
    """The edge of the upper layer, from the bottom of the neckline across to the side and down."""
    k, d = t.k, t.c.dims
    y = float(f.y[-1])
    waist = d["length"] - d["waist_drop"]
    if y <= waist + 0.02 * k:
        return
    x_waist = t.sides(f, waist)[0] * 0.72
    x_hem = t.sides(f, 0.0)[0] * 0.55
    path = polyline(np.array([(0.004, y - 0.002), (x_waist * 0.55, mix(y, waist, 0.62)), (x_waist, waist),
                              (mix(x_waist, x_hem, 0.5), waist * 0.5), (x_hem, 0.002)]), 60)
    path = gaussian_filter1d(path, 2.0, axis=0, mode="nearest")
    out = [t.t + 0.0012, t.t + 0.0012, t.t + 0.0006, 0.0001]
    t.ribbon("wrap edge", f, path, [0, 0.006, 0.014, 0.030], out)
    side = np.gradient(path, axis=0)
    side = unit(np.stack([side[:, 1], -side[:, 0]], 1))
    t.mark("front", "edge", path)
    t.mark("front", "stitch", path + side * 0.009 * k)


# ---------------------------------------------------------------- pockets


def patch(t: Tailor, sheet, cx: float, top: float, w: float, h: float, point=0.0, corner=0.012,
          lift=0.0, name="pocket", lines=1, puff=0.0, arcs=False, **more) -> None:
    """A sewn-on pocket whose opening is centred on (cx, top) of the pattern."""
    nu, nv = max(int(w / 0.008), 6) + 1, max(int(h / 0.008), 5) + 1
    u, v = np.linspace(-1, 1, nu), np.linspace(0, 1, nv)[:, None]
    c = np.clip(corner / (w / 2), 1e-3, 1)
    over = np.clip((np.abs(u) - (1 - c)) / c, 0, 1)
    high = h / 2  # the board touches the cloth in the middle of the pocket
    foot = -high + point * np.abs(u) + corner * (1 - np.sqrt(1 - over**2))
    board = t.square_to(sheet, (cx, top - high), 0.75 * np.hypot(w, h))
    xy = board(np.stack(np.broadcast_arrays(u * w / 2, foot + (high - foot) * v), -1))
    out = t.t + 0.0009 + lift + 0.0010 * v**3 + puff * np.sqrt(np.clip((1 - u**2) * 4 * v * (1 - v), 0, 1))
    t.lay(name, sheet, xy, out, **more)
    outline = np.concatenate([[(-w / 2, high)], np.stack([u * w / 2, foot], 1), [(w / 2, high)]])
    t.mark(sheet.name, "edge", board(outline), board(polyline(outline[[0, -1]], nu)))
    for i in range(lines):
        gap = (0.0040 + 0.0055 * i) * t.k
        t.mark(sheet.name, "stitch", board(outline * [1 - 2 * gap / w, 1 - 2 * gap / h] + [0, gap]))
    t.mark(sheet.name, "stitch", board(polyline(outline[[0, -1]], nu) - [0, 0.013 * t.k]))
    if arcs:  # decorative stitching on jeans
        a = np.linspace(-1, 1, 25)
        for i in (0, 1):
            y = high - (0.063 + 0.006 * i) * t.k + 0.020 * t.k * np.abs(np.sin(np.pi * a))
            t.mark(sheet.name, "stitch", board(np.stack([a * w * 0.46, y], 1)))


def flap(t: Tailor, sheet, cx: float, top: float, w: float, h: float, point=0.0, lift=0.0) -> None:
    u = np.linspace(-1, 1, max(int(w / 0.008), 6) + 1)
    v = np.linspace(0, 1, max(int(h / 0.007), 4) + 1)[:, None]
    c = np.clip(0.012 * t.k / (w / 2), 1e-3, 1)
    over = np.clip((np.abs(u) - (1 - c)) / c, 0, 1)
    high = h / 2
    foot = -high + point * np.abs(u) + 0.012 * t.k * (1 - np.sqrt(1 - over**2))
    board = t.square_to(sheet, (cx, top - high), 0.75 * np.hypot(w, h))
    xy = board(np.stack(np.broadcast_arrays(u * w / 2, foot + (high - foot) * v), -1))
    t.lay("pocket flap", sheet, xy, t.t + 0.0022 + lift + 0.0014 * (1 - v))
    t.mark(sheet.name, "edge", board(np.stack([u * w / 2, foot], 1)))
    t.mark(sheet.name, "stitch", board(np.stack([u * w / 2 * 0.95, foot + 0.005 * t.k], 1)))


def welt(t: Tailor, sheet, a, b, wide: float) -> None:
    """A narrow strip beside a slit that runs from a to b on the pattern."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    long = float(np.linalg.norm(b - a))
    board = t.square_to(sheet, (a + b) / 2, 0.6 * long)
    d = (b - a) / long
    side = np.array([d[1], -d[0]]) * wide / 2
    line = d * np.linspace(-long / 2, long / 2, max(int(long / 0.006), 3) + 1)[:, None]
    xy = board(line[:, None] + side * np.array([-1, 0, 1.0])[:, None])
    t.lay("pocket welt", sheet, xy, t.t + 0.0010)
    t.mark(sheet.name, "slot", board(line - side))
    t.mark(sheet.name, "edge", board(line + side))


def top_pockets(t: Tailor) -> None:
    p, k, d = t.p, t.k, t.c.dims
    f = t.sheets.get("front")
    if f is None:
        return
    chest_y = d["length"] - d["armhole_depth"]
    waist_y = d["length"] - d["waist_drop"]
    half = t.sides(f, max(chest_y, 0.02))[1]
    jacket = p.collar in ("notch", "peak") and p.layer >= 3
    for kind in p.pockets:
        if kind == "chest":
            if p.neckline in ("straps", "square"):  # bibs wear it in the middle
                patch(t, f, 0.0, chest_y + 0.02 * k, 0.135 * k, 0.115 * k, corner=0.02 * k)
            elif jacket or p.collar == "mandarin" and p.layer >= 2:
                x = 0.46 * half
                welt(t, f, (x - 0.050 * k, chest_y + 0.030 * k), (x + 0.050 * k, chest_y + 0.040 * k), 0.022 * k)
            else:
                sides = (1, -1) if t.denim else (1,)
                for s in sides:
                    x = s * 0.45 * half
                    w = 0.112 * k
                    patch(t, f, x, chest_y + 0.045 * k, w, 0.128 * k, point=-0.018 * k + 0.036 * k,
                          corner=0.004, lines=2 if t.denim else 1)
                    if t.denim:
                        flap(t, f, x, chest_y + 0.058 * k, w * 1.06, 0.045 * k, 0.014 * k, 0.0012)
                        t.button(f, (x, chest_y + 0.027 * k), 0.0070, "metal", 0.005)
        elif kind == "patch":
            for s in (1, -1):
                patch(t, f, s * 0.52 * half, max(waist_y - 0.035 * k, 0.21 * k), 0.150 * k, 0.165 * k,
                      corner=0.022 * k)
        elif kind == "flap":
            for s in (1, -1):
                y = max(waist_y - 0.075 * k, 0.085 * k)
                flap(t, f, s * 0.56 * half, y, 0.145 * k, 0.052 * k)
                t.mark("front", "slot", [(s * 0.56 * half - 0.072 * k, y), (s * 0.56 * half + 0.072 * k, y)])
        elif kind == "welt":
            for s in (1, -1):
                low = 0.070 * k if waist_y < 0.24 * k else waist_y - 0.14 * k
                if p.sleeve == "none" and p.opening == "buttons":  # waistcoats: short and almost level
                    welt(t, f, (s * 0.35 * half, low + 0.05 * k), (s * 0.75 * half, low + 0.065 * k), 0.016 * k)
                else:
                    welt(t, f, (s * 0.70 * half, low), (s * 0.52 * half, low + 0.135 * k), 0.018 * k)
        elif kind == "kangaroo":
            w, h = 1.25 * half, 0.185 * k
            v = np.linspace(0, 1, 18)[:, None]
            u = np.linspace(-1, 1, 41)
            wide = 1 - 0.34 * smoothstep((v - 0.18) / 0.82)
            y0 = 0.055 * k
            xy = np.stack(np.broadcast_arrays(u * wide * w / 2, y0 + v * h), -1)
            t.lay("pocket", f, xy, t.t + 0.0016 + 0.002 * (1 - u**2))
            t.mark("front", "edge", xy[:, 0], xy[:, -1], xy[-1])
            t.mark("front", "stitch", xy[:, 0] + [0.006, 0], xy[:, -1] - [0.006, 0], xy[-1] - [0, 0.005])


def leg_pockets(t: Tailor) -> None:
    p, k = t.p, t.k
    band = (0.036 if p.waistband == "elastic" else 0.038) * k
    for side, s in ((".L", -1), (".R", 1)):  # s: which way the front lies from the side seam
        leg = t.sheets["leg" + side]
        top = float(leg.flat[-1, leg.ids.shape[1] // 2, 1]) - band
        reach = abs(t.sides(leg, top)[0 if s < 0 else 1])  # side seam to centre front
        rear = abs(t.sides(leg, top)[1 if s < 0 else 0])
        for kind in p.pockets:
            if kind == "side" and t.denim:  # curved scoop with rivets
                a = np.linspace(0, np.pi / 2, 16)
                path = np.stack([s * 0.58 * reach * np.cos(a), top - 0.070 * k * np.sin(a)], 1)
                hem = [0, 0.004, 0.010] if s > 0 else [-0.010, -0.004, 0]
                t.ribbon("pocket edge", leg, path, hem, t.t + 0.0008)
                t.mark(leg.name, "slot", path)
                off = unit(np.stack([path[:, 0] * 0.4, path[:, 1] - top - 0.001], 1))
                t.mark(leg.name, "stitch", path + off * 0.004 * k, path + off * 0.0095 * k)
                for q in (path[1] + [0, -0.004], path[-2] + [s * 0.006, 0]):
                    t.button(leg, q + off[1] * 0.004, 0.0042, "metal", 0.0016)
            elif kind == "side":
                a, b = (s * 0.42 * reach, top - 0.002), (s * 0.004, top - 0.165 * k)
                strip = [0, 0.005, 0.012] if s > 0 else [-0.012, -0.005, 0]
                path = np.array([b, a])
                t.ribbon("pocket edge", leg, path, strip, t.t + 0.0007)
                t.mark(leg.name, "slot", path)
                d = unit(path[1] - path[0])
                t.mark(leg.name, "stitch", path + np.array([d[1], -d[0]]) * s * 0.008 * k)
            elif kind == "back" and t.denim:
                x = np.linspace(0, 1, 12)  # the yoke dips towards the centre back
                y = top - (0.028 + 0.036 * x) * k
                line = np.stack([x * t.sides(leg, y)[1 if s < 0 else 0], y], 1)
                t.mark(leg.name, "seam", line)
                t.mark(leg.name, "stitch", line - [0, 0.004 * k], line - [0, 0.0095 * k])
                x = -s * 0.52 * rear
                w, h = 0.140 * k, 0.150 * k
                patch(t, leg, x, top - 0.072 * k, w, h, point=0.022 * k, corner=0.003, lines=2, arcs=True)
            elif kind == "back":
                x, y = -s * 0.52 * rear, top - 0.070 * k
                welt(t, leg, (x - 0.062 * k, y), (x + 0.062 * k, y), 0.012 * k)
                t.button(leg, (x, y - 0.018 * k), 0.0062, lift=0.0004)
            elif kind == "cargo":
                y = top - 0.235 * k
                patch(t, leg, 0.0, y, 0.165 * k, 0.175 * k, corner=0.014 * k, lift=0.0015, puff=0.006 * k)
                flap(t, leg, 0.0, y + 0.012 * k, 0.176 * k, 0.058 * k, lift=0.0030)
                for x in (-0.055 * k, 0.055 * k):
                    t.button(leg, (x, y - 0.030 * k), 0.0062, lift=0.0070)


# ---------------------------------------------------------------- waists, cuffs and hems


def waistband(t: Tailor) -> None:
    p, k = t.p, t.k
    if p.kind == "skirt":
        for name in ("front", "back"):
            s = t.sheets[name]
            t.ring("waistband", s, 0.0, 0.032 * k, t.t + 0.0010, top=True)
            t.level(s, 0.032 * k, "edge", True)
            t.level(s, 0.028 * k, "stitch", True)
        return
    legs = [t.sheets["leg" + s] for s in SIDES]
    if p.waistband == "joined":  # sewn to the top
        for s in legs:
            t.level(s, 0.0, "seam", True)
            t.level(s, 0.004 * k, "stitch", True)
        return
    if p.waistband == "elastic":
        deep = (0.050 if p.rise == "high" and p.fit == "skin" else 0.036) * k
        for s in legs:
            at = t.zone(s, deep, "rib" if p.fit == "skin" else "gather", top=True)
            t.level(s, at, "seam", True)
        loose = p.fit != "skin" and p.hem != "brief" and "back" not in p.pockets
        if loose and t.body.stature > 1.25:  # no cords on small children's clothes, for safety
            for s in legs:
                x = s.flat[-1, 0, 0] if s.name.endswith(".L") else s.flat[-1, -1, 0]
                y, turn = float(s.flat[-1, 0, 1]) - 0.018 * k, 1 if s.name.endswith(".L") else -1
                w = np.linspace(0, 1, 6)
                path = np.stack([x + turn * (0.012 + 0.010 * np.sin(2.2 * w)) * k, y - 0.125 * k * w], 1)
                t.cord("drawcord", s, path, 0.0022 * t.small, 0.0004)
                t.button(s, path[0], 0.0042, "metal", 0.0002)
        return
    deep = 0.038 * k
    for s, side in zip(legs, SIDES, strict=True):
        t.ring("waistband", s, 0.0, deep, t.t + 0.0010, top=True)
        t.level(s, deep, "edge", True)
        t.level(s, deep - 0.0035 * k, "stitch", True)
        t.level(s, 0.0035 * k, "stitch", True)
        top = float(s.flat[-1, 0, 1])
        lo, hi = t.sides(s, top - 0.01)
        front, rear = (lo, hi) if side == ".L" else (hi, lo)
        for x in (0.52 * front, 0.12 * rear, 0.80 * rear):
            board = t.square_to(s, (x, top - deep / 2 - 0.003 * k), 0.75 * deep)
            y = np.linspace(-0.5, 0.5, 9)[:, None] * (deep + 0.004 * k)
            xy = np.stack(np.broadcast_arrays(np.array([-0.0050, 0, 0.0050]) * k, y), -1)
            t.lay("belt loop", s, board(xy), t.t + 0.0042)
        if side == ".L":  # fly: a curved line of stitching, and the waist button
            a = np.linspace(0, np.pi / 2, 9)
            y = np.concatenate([np.linspace(0, 0.115, 8), 0.115 + 0.040 * np.sin(a)]) * -k + top - deep
            x = np.concatenate([np.ones(8), np.cos(a)]) * 0.034 * k
            t.mark(s.name, "stitch", np.stack([t.sides(s, y)[0] + x, y], 1))
            y = np.linspace(0, 0.15, 9) * -k + top - deep
            t.mark(s.name, "slot", np.stack([t.sides(s, y)[0] + 0.002, y], 1))
            t.button(s, (lo + 0.010 * k, top - deep / 2), 0.0078, "metal" if t.denim else "button", t.t + 0.002)


def crease(t: Tailor) -> None:
    for side in SIDES:
        s = t.sheets["leg" + side]
        cols = s.ids.shape[1]
        rise = float(s.flat[-1, 0, 1]) - 0.16 * t.k
        rows = np.flatnonzero(s.flat[:, cols // 2, 1] < rise)
        fade = np.minimum(1, (rise - s.flat[rows, cols // 2, 1]) / (0.10 * t.k))
        for c in (cols // 4, 3 * cols // 4):
            for d, h in ((-1, 0.0008), (0, 0.0030), (1, 0.0008)):
                t.shift[s.ids[rows, c + d], 2] += h * t.k * fade
            t.mark(s.name, "crease", s.flat[rows, c])


def cuffs(t: Tailor) -> None:
    p, k = t.p, t.k
    names = [f"sleeve{s}" for s in SIDES] if p.kind == "top" else [f"{a}{s}" for a in ("leg", "inner") for s in SIDES]
    for name in names:
        s = t.sheets.get(name)
        if s is None:
            continue
        long = p.kind == "trousers" or p.sleeve in ("long", "three_quarter")
        if p.cuff == "rib":
            whole = float(np.ptp(s.flat[..., 1]))
            deep = {"sleeve": 0.085, "leg": 0.062, "inner": 0.080}[name.split(".")[0]] * whole
            t.level(s, t.zone(s, max(deep, 0.018 * k), "rib"), "seam")
        elif p.cuff == "button" and long and p.sleeve == "long":
            deep = 0.056 * k
            t.ring("cuff", s, 0.0, deep, t.t + 0.0012)
            t.level(s, deep, "edge")
            t.level(s, 0.004 * k, "stitch")
            t.level(s, deep - 0.004 * k, "stitch")
            row = t.v[s.ids[2]]  # the cuff buttons sit at the back, on the outside
            mid = row[:-1].mean(0)
            c = int(np.argmax((row - mid) @ [0.45 * np.sign(mid[0]), 0.9, 0.1]))
            x, y = s.flat[2, c, 0], s.flat[0, c, 1]
            t.button(s, (x, y + deep / 2), 0.0056, lift=t.t + 0.0014)
            t.mark(name, "slot", [(x + 0.014 * k, y + 0.002), (x + 0.014 * k, y + deep)])
            t.mark(name, "stitch", [(x + 0.012 * k, y + deep), (x + 0.012 * k, y + 0.15 * k),
                                    (x - 0.012 * k, y + 0.15 * k), (x - 0.012 * k, y + deep)])
        elif t.denim:
            t.level(s, 0.013 * k, "stitch")
        else:
            if getattr(p, "footed", False):
                continue
            d = (0.028 if p.kind == "trousers" else 0.020 if p.collar != "shirt" else 0.012) * k
            t.level(s, d, "stitch")
            t.level(s, d, "seam", size=0.35)


def hems(t: Tailor) -> None:
    p, k = t.p, t.k
    for name in ("front", "back"):
        s = t.sheets.get(name)
        if s is None:
            continue
        if p.kind == "top" and p.rib_hem:
            t.level(s, t.zone(s, 0.075 * float(t.c.dims["length"]), "rib"), "seam")
        elif not getattr(p, "tucked", False):
            d = (0.010 if getattr(p, "collar", "") == "shirt" else 0.022) * k
            t.level(s, d, "stitch")
            t.level(s, d, "seam", size=0.35)
        if p.kind == "top" and p.waist_seam:
            y = t.c.dims["length"] - t.c.dims["waist_drop"]
            a, b = t.sides(s, y)
            t.mark(name, "seam", [(a, y), (b, y)], [(a, y - 0.003), (b, y - 0.003)])


def quilt(t: Tailor) -> None:
    """Padded channels round the body and arms."""
    step = 0.085 * t.k
    for name in ("front", "back", "sleeve.L", "sleeve.R"):
        s = t.sheets.get(name)
        if s is None:
            continue
        y = s.flat[..., 1] - s.flat[0, :, 1]
        t.shift[s.ids, 2] = np.maximum(t.shift[s.ids, 2], 0.013 * t.k * np.abs(np.sin(np.pi * y / step)) ** 0.6)
        for i in range(1, int(y.max() / step) + 1):
            t.level(s, i * step, "edge")
            t.level(s, i * step, "stitch")


# ---------------------------------------------------------------- belts


def belt(t: Tailor) -> None:
    """A strap round the waist: with a buckle, or tied where the garment wraps."""
    k, d = t.k, t.c.dims
    y = d["length"] - d["waist_drop"]
    tie = t.p.opening == "wrap" or t.p.fabric == Fabric.silk
    wide = (0.040 if tie else 0.034) * k
    ids = []
    for name in ("front", "back"):
        s = t.sheets[name]
        rows = np.flatnonzero(np.abs(s.flat[..., 1].mean(1) - y) < 0.9 * wide)
        ids.append(s.ids[rows].ravel())
    ids = np.unique(np.concatenate(ids))
    p = t.v[ids]
    n = 88
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    way = np.stack([np.sin(a), -np.cos(a)], 1)  # from the front, round by the wearer's left
    centre = (p[:, :2].min(0) + p[:, :2].max(0)) / 2
    angle = np.arctan2(p[:, 0] - centre[0], -(p[:, 1] - centre[1])) % (2 * np.pi)
    near = np.abs((angle[None] - a[:, None] + np.pi) % (2 * np.pi) - np.pi)
    w = np.exp(-0.5 * (near / 0.22) ** 2)
    height = even((w * p[:, 2]).sum(1) / w.sum(1), 2.0, True)
    local = p[:, 2] - np.interp(angle, np.append(a, 2 * np.pi), np.append(height, height[0]))

    def reach(q):  # distance from the centre to a tight loop round the points
        h = q[ConvexHull(q).vertices] - centre
        ang = np.arctan2(h[:, 0], -h[:, 1]) % (2 * np.pi)
        o = np.argsort(ang)
        h = np.concatenate([h[o], h[o][:1]])
        out = np.zeros(n)
        for u, v in zip(h[:-1], h[1:], strict=True):
            e = v - u
            det = way[:, 0] * e[1] - way[:, 1] * e[0]
            with np.errstate(divide="ignore", invalid="ignore"):
                r = (u[0] * e[1] - u[1] * e[0]) / det
                s = (u[0] * way[:, 1] - u[1] * way[:, 0]) / det
            hit = (s >= -1e-9) & (s <= 1 + 1e-9) & (r > 0)
            out[hit] = np.maximum(out[hit], r[hit])
        return even(out, 1.5, True)

    low, high = reach(p[local < 0.006, :2]), reach(p[local > -0.006, :2])
    rows = []
    for s in np.linspace(-1, 1, 5):
        r = mix(low, high, (s + 1) / 2) + 0.0030
        rows.append(np.concatenate([centre + way * r[:, None], (height + s * wide / 2)[:, None]], 1))
    rows = np.array(rows)
    dist, j = cKDTree(p).query(rows[2], k=6)
    weight = np.exp(-0.5 * (dist / 0.02) ** 2) + 1e-6
    weight /= weight.sum(1, keepdims=True)
    at = coo_matrix((weight.ravel(), (np.repeat(np.arange(n), 6), ids[j].ravel())), (n, len(t.v))).tocsr()
    along = np.stack([np.cos(a), np.sin(a), 0 * a], 1)
    out = np.concatenate([way, np.zeros((n, 1))], 1)
    e = Path(ids[j[:, 0]], True, rows[0], along, np.tile([0, 0, -1.0], (n, 1)), out,
             a * float(low.mean()), at, np.zeros(n))
    t.wall("belt", rows, e, 0.0026, "fabric", "belt")
    t.mark("belt", "stitch", *([(0, x), (e.s[-1], x)] for x in (0.004 * k, wide - 0.004 * k)))
    front = Path(e.ids[:1], False, e.p[:1], along[:1], e.into[:1], out[:1], np.zeros(1), at[:1], np.zeros(1))
    if tie:
        bow(t, front if t.p.opening != "wrap" else spot(e, 0.78), rows[2], out, k)
    else:
        buckle(t, front, rows[2][0], wide)


def spot(e: Path, share: float) -> Path:
    i = int(share * len(e.p)) % len(e.p)
    keep = np.array([i])
    return Path(e.ids[keep], False, e.p[keep], e.along[keep], e.into[keep], e.out[keep], np.zeros(1), e.at[keep], np.zeros(1))


def solid(t: Tailor, name: str, p: np.ndarray, faces, kind: str, at, panel="plain", flat=None) -> None:
    """Add points given in space, all fastened to the same spot."""
    many = at[np.zeros(len(p), int)]
    flat = np.zeros((len(p), 2)) if flat is None else flat
    t._add(name, faces, kind, panel, flat, many, fasten(many, p, t.v, t.axes))


def buckle(t: Tailor, e: Path, mid: np.ndarray, wide: float) -> None:
    out, along, up = e.out[0], e.along[0], np.array([0, 0, 1.0])
    w, h, r = 0.62 * wide, 0.66 * wide, 0.0022 * t.small
    a = np.linspace(0, 2 * np.pi, 33)[:-1]
    ring = np.sign(np.cos(a)) * np.abs(np.cos(a)) ** 0.35, np.sign(np.sin(a)) * np.abs(np.sin(a)) ** 0.35
    line = mid + out * 0.0032 + np.outer(ring[0] * w, along) + np.outer(ring[1] * h, up)
    b = np.linspace(0, 2 * np.pi, 7)[:-1]
    side = unit(line - mid - out * 0.0032)
    p = line[None] + r * (np.cos(b)[:, None, None] * side[None] + np.sin(b)[:, None, None] * out)
    faces = grid_faces(6, 32, closed=True)
    faces = np.concatenate([faces, np.stack([np.arange(160, 192), np.roll(np.arange(160, 192), -1),
                                             np.roll(np.arange(32), -1), np.arange(32)], 1)])
    solid(t, "buckle", p.reshape(-1, 3), faces, "metal", e.at)
    pin = np.array([(-w, 0), (w * 0.9, 0)])
    q = np.array([mid + out * (0.0046 + z) + along * x + up * y * r * 0.8 for x, _ in pin
                  for y, z in ((-1, 0), (1, 0), (1, r), (-1, r))])
    solid(t, "buckle", q, grid_faces(2, 4, closed=True), "metal", e.at)


def bow(t: Tailor, e: Path, ring: np.ndarray, outs: np.ndarray, k: float) -> None:
    """A soft knot with two loops and two hanging ends."""
    out, up = e.out[0], np.array([0, 0, 1.0])
    along = unit(np.cross(up, out))
    mid = e.p[0] + up * 0.020 * k + out * 0.006
    s = np.linspace(0, 1, 15)
    solid_ = t.outer
    for sign in (1, -1):
        for name, long, wide, fall in (("bow", 0.085, 0.046, 0.35), ("tie end", 0.26, 0.036, 0.96)):
            way = unit(sign * along * np.sqrt(1 - fall**2) - up * fall)
            across = unit(np.cross(way, out))
            line = mid + np.outer(s * long * k, way)
            line += out * (0.010 * k * np.sin(np.pi * s) if name == "bow" else 0.004 * np.sin(5 * s) + 0.003)[:, None]
            half = wide * k / 2 * (0.35 + 0.65 * np.sin(np.pi * np.clip(s * 0.80 + 0.08, 0, 1)) if name == "bow"
                                   else 0.45 + 0.55 * smoothstep(s * 2.5))
            u = np.linspace(-1, 1, 5)
            p = line[:, None] + across * (u[None] * half[:, None])[..., None]
            p = p + out * (0.004 * k * np.cos(np.pi * u / 2))[None, :, None]
            p = solid_.push_out(p.reshape(-1, 3), 0.0055 if name == "bow" else 0.0035).reshape(p.shape)
            for lift, flip in ((0.0008, 1), (-0.0008, -1)):
                f = grid_faces(len(s), 5)[:, ::flip]
                flat = np.stack(np.broadcast_arrays(u[None] * wide * k / 2, (s * long * k)[:, None]), -1)
                solid(t, name, (p + out * lift).reshape(-1, 3), f, "fabric", e.at, "trim", flat.reshape(-1, 2))
    a = np.linspace(0, 2 * np.pi, 13)[:-1]
    b = np.linspace(-1, 1, 7)
    r = np.sqrt(np.clip(1 - b**2 * 0.92, 0, 1))
    p = np.stack([mid + out * (0.004 + 0.008 * k * r[i] * np.cos(x)) + along * 0.013 * k * r[i] * np.sin(x)
                  + up * 0.018 * k * b[i] for i in range(7) for x in a])
    solid(t, "knot", p, grid_faces(7, 12, closed=True), "fabric", e.at, "trim")


# ---------------------------------------------------------------- sleepsuit feet, bib ties, turned edges


def feet(t: Tailor) -> None:
    """Closes the legs of a sleepsuit round the feet, ring by ring from the ankle to the toes."""
    body, k = t.body, t.k
    names = np.array(body.bones)[body.weight_idx[np.arange(len(body.vertices)), body.weight_val.argmax(1)]]
    for side in SIDES:
        ids = t.c.loops["hem" + side]
        ring = t.v[ids]
        mine = np.array([n.endswith(side) and n.startswith(("foot", "toe", "lowerleg")) for n in names])
        foot = body.vertices[mine & (body.vertices[:, 2] < ring[:, 2].max() + 0.02 * k)]
        n = len(ids)
        first = int(np.argmin(ring[:, 1]))
        ring = np.roll(ring, -first, 0)
        ids = np.roll(ids, -first)
        toe = foot[:, 1].min()
        pivot = np.array([ring[:, 0].mean(), ring[:, 1].min() + 0.004, ring[:, 2].mean() + 0.004])
        # planes turn round the front of the ankle, then slide forward to the toes
        planes = [(pivot, np.radians(x)) for x in (18, 36, 54, 72, 90)]
        run = pivot[1] - toe
        planes += [(pivot - [0, run * x, 0], np.pi / 2) for x in (0.25, 0.5, 0.72, 0.88, 0.97)]
        rings = [ring]
        for origin, turn in planes:
            way = np.array([0, -np.sin(turn), -np.cos(turn)])  # direction of travel
            fall = np.array([0, np.cos(turn), -np.sin(turn)])  # from the instep towards the heel, then the sole
            d = (foot - origin) @ way
            near = foot[np.abs(d) < 0.010 * k + 0.004]
            if len(near) < 6:
                near = foot[np.argsort(np.abs(d))[:12]]
            q = np.stack([(near - origin)[:, 0], (near - origin) @ fall], 1)
            hull = q[ConvexHull(q).vertices]
            mid = hull.mean(0)
            hull = mid + (hull - mid) * (1 + 0.0110 / np.linalg.norm(hull - mid, axis=1, keepdims=True))
            hull = np.concatenate([hull, hull[:1]])
            loop = polyline(hull, 4 * n + 1)[:-1]
            loop = gaussian_filter1d(loop, 5, axis=0, mode="wrap")
            loop = np.roll(loop, -int(np.argmin(loop[:, 1])), 0)[::4]
            p = origin + np.outer(loop[:, 0], [1, 0, 0]) + np.outer(loop[:, 1], fall)
            other = np.roll(p[::-1], 1, 0)  # the same ring the other way round
            last = rings[-1]
            rings.append(p if np.linalg.norm(p - last) < np.linalg.norm(other - last) else other)
        for i, w in ((1, 0.55), (2, 0.20)):  # the leg narrows into the foot
            rings[i] = mix(rings[i], ring + (rings[i].mean(0) - ring.mean(0)), w)
        tip = rings[-1].mean(0) + [0, -0.007 * k, 0]
        rings += [mix(rings[-1], tip, 0.55) + [0, -0.004 * k, 0], np.tile(tip + [0, -0.004 * k, 0], (n, 1))]
        p = np.array(rings)
        p[1:-1] = gaussian_filter1d(p, 0.7, axis=0, mode="nearest")[1:-1]
        # just below the floor, so no ray can graze along the bottom edge and slip under the foot
        p[..., 2] = np.maximum(p[..., 2], -0.0001)
        m = len(p)
        at = coo_matrix((np.ones(m * n), (np.arange(m * n), np.tile(ids, m))), (m * n, len(t.v))).tocsr()
        x = np.linspace(0, float(np.linalg.norm(np.diff(ring, axis=0), axis=1).sum()), n)
        y = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=2).mean(1))])
        flat = np.stack(np.broadcast_arrays(x[None], y[:, None]), -1).reshape(-1, 2)
        faces = grid_faces(m, n, closed=True)
        f0 = p.reshape(-1, 3)[faces[n // 3 + n]]
        facing = np.cross(f0[1] - f0[0], f0[3] - f0[0]) @ (f0.mean(0) - p[1].mean(0))
        t._add("foot", faces, "fabric", "foot", flat, at, fasten(at, p.reshape(-1, 3), t.v, t.axes), facing > 0)


def bib_strap(t: Tailor) -> None:
    """Joins the two shoulders of a bib behind the neck."""
    o = t.c.loops
    a, b = t.v[o["shoulder.L"]], t.v[o["shoulder.R"]]
    a, b = a[np.argsort(np.abs(a[:, 0]))], b[np.argsort(np.abs(b[:, 0]))]
    wide = 0.020 * t.k
    s = np.linspace(0, 1, 25)
    start, end = a[: max(len(a) // 2, 1)].mean(0), b[: max(len(b) // 2, 1)].mean(0)
    neck = t.body.bone("neck01")
    mid = np.array([neck[0], max(start[1], end[1]) + 0.10 * t.k, max(start[2], end[2]) + 0.012 * t.k])
    line = (1 - s)[:, None] ** 2 * start + (2 * s * (1 - s))[:, None] * (2 * mid - (start + end) / 2) * 1.0 \
        + s[:, None] ** 2 * end
    p = np.stack([line - t.up * wide / 2, line, line + t.up * wide / 2])
    p = t.inner.push_out(p.reshape(-1, 3), 0.003).reshape(p.shape)
    n = len(s)
    ids = np.where(s < 0.5, o["shoulder.L"][0], o["shoulder.R"][0])
    at = coo_matrix((np.ones(n), (np.arange(n), ids)), (n, len(t.v))).tocsr()
    along = unit(np.gradient(line, axis=0))
    out = unit(line - neck - ((line - neck) @ t.up)[:, None] * t.up)
    e = Path(ids, False, p[0], along, np.tile(-t.up, (n, 1)), out,
             np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]), at, np.zeros(n))
    t.wall("strap", p, e, 0.002, "fabric", "trim")


def edges(t: Tailor) -> None:
    """Folds a hem inwards along every free edge, which gives the cloth a visible thickness."""
    f, n = t.c.faces, len(t.v)
    a, b = f.ravel(), np.roll(f, -1, 1).ravel()
    code, twin = a * n + b, b * n + a
    order = np.argsort(code)
    keys = code[order]

    def find(c):  # face corner that runs along the directed edge, or -1
        i = np.minimum(np.searchsorted(keys, c), len(keys) - 1)
        return np.where(keys[i] == c, order[i], -1)

    free = np.flatnonzero((find(twin) < 0) & (a != b))
    if not len(free):
        return
    deep = max(t.t * 1.2, 0.0014)
    quads, flats, panel, kind = [], [], [], []
    face, i = free // 4, free % 4
    at = lambda s: (face * 4 + (i + s) % 4)  # noqa: E731
    corner, flat = f.ravel(), t.c.flat.reshape(-1, 2)
    a0, b0, c0, d0 = (corner[at(s)] for s in range(4))
    fa, fb, fc, fd = (flat[at(s)] for s in range(4))
    level = lambda ids, z: ids * 3 + z  # noqa: E731  (0 on the edge, 1 folded under it, 2 further in)
    quads += [np.stack([level(b0, 0), level(a0, 0), level(a0, 1), level(b0, 1)], 1),
              np.stack([level(b0, 1), level(a0, 1), level(d0, 2), level(c0, 2)], 1)]
    flats += [np.stack([fb, fa, fa, fb], 1), np.stack([fb, fa, fd, fc], 1)]
    panel += [t.panel[face]] * 2
    kind += [t.kind[face]] * 2
    nxt = find(d0 * n + c0)
    ok = nxt >= 0
    g, j = nxt[ok] // 4, nxt[ok] % 4
    c1, d1 = f[g, (j + 2) % 4], f[g, (j + 3) % 4]
    quads.append(np.stack([level(c0[ok], 2), level(d0[ok], 2), level(d1, 2), level(c1, 2)], 1))
    flats.append(np.stack([fc[ok], fd[ok], fd[ok], fc[ok]], 1))
    panel.append(t.panel[face[ok]])
    kind.append(t.kind[face[ok]])
    q = np.concatenate(quads)
    used, inverse = np.unique(q, return_inverse=True)
    ids, z = used // 3, used % 3
    offset = np.zeros((len(used), 3))
    offset[:, 2] = np.where(z == 0, 0.0, -deep)
    t.parts.append(Part("hem", inverse.reshape(q.shape), np.concatenate(kind), np.concatenate(panel),
                        np.concatenate(flats), identity(n, format="csr")[ids], offset + t.shift[ids]))


def seams(t: Tailor) -> None:
    """Lines where the pattern pieces are sewn together."""
    for name, s in t.sheets.items():
        f = s.flat
        t.mark(s.name, "seam", np.concatenate([f[0], f[1:, -1], f[-1, ::-1][1:], f[::-1, 0][1:]]))
        if name.startswith("leg"):
            mid = f[:, f.shape[1] // 2]
            t.mark(s.name, "seam", mid)
            if t.denim:
                t.mark(s.name, "stitch", mid + [0.004, 0])
        if t.denim and name.startswith("inner"):
            t.mark(s.name, "stitch", f[:, 0] + [0.004, 0], f[:, 0] + [0.009, 0])
        if t.denim and name in ("front", "back"):
            for d in (0.004, 0.009):
                t.mark(s.name, "stitch", f[:, 0] + [d, 0], f[:, -1] - [d, 0])


def finish(t: Tailor) -> Tailor:
    """Add everything the piece asks for."""
    p = t.p
    seams(t)
    if p.kind == "top":
        hems(t)
        cuffs(t)
        if p.quilted:
            quilt(t)
        opening(t)
        top_pockets(t)
        collar(t)
        if p.belt:
            belt(t)
        if p.front_only:
            bib_strap(t)
    elif p.kind == "trousers":
        cuffs(t)
        if p.crease:
            crease(t)
        leg_pockets(t)
        waistband(t)
        if p.footed:
            feet(t)
    elif p.kind == "skirt":
        hems(t)
        waistband(t)
    edges(t)
    n = len(t.v)
    t.parts.insert(0, Part("cloth", t.c.faces, t.kind, t.panel, t.c.flat, identity(n, format="csr"), t.shift))
    return t
