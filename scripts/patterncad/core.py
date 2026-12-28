"""
patterncad.core
===============
Minimal, dependency-free parametric 2D pattern-drafting engine that emits
CAD-grade SVG sheets (and DXF-ready polylines).

Geometry model
--------------
A pattern piece is a closed outline built from *named edges* (line / cubic
Bezier).  Edges are flattened for measurement + offsetting, then re-emitted as
true cubic Bezier curves (Catmull-Rom fitted through the offset nodes), so the
artwork stays smooth and fully vector at any zoom.

Conventions (mm):
    solid dark  = cut line
    dashed gray = seam allowance
    blue        = straight-of-grain (double headed arrow)
    dash-dot    = fold line
    red ticks   = notches (perpendicular to the seam)
    green dash  = stitch / topstitch run
"""

import math
import re

# --------------------------------------------------------------------------
# palette
# --------------------------------------------------------------------------
INK = "#101418"      # cut line
SA = "#8a929d"       # seam allowance
GRAIN = "#1f4ed8"    # straight of grain
FOLD = "#101418"     # fold line
NOTCH = "#d81f2a"    # notch
STITCH = "#0b7a5a"   # stitch / topstitch
DIM = "#39404c"      # dimension lines
GRID = "#e8ebf0"     # measurement grid
MUTED = "#6d7682"    # secondary type
LIGHT = "#c9ced6"    # hairlines
ACCENT = "#1f4ed8"

TEXT_SCALE = 1.42          # one knob for every label on the sheet

FONT = ("-apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Helvetica Neue', "
        "Helvetica, Arial, 'DejaVu Sans', sans-serif")
MONO = ("ui-monospace, 'SF Mono', Menlo, Monaco, 'DejaVu Sans Mono', monospace")


def f(v, d=2):
    """compact number formatting"""
    s = f"{v:.{d}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


# --------------------------------------------------------------------------
# tiny vector helpers
# --------------------------------------------------------------------------
def add(a, b):
    return (a[0] + b[0], a[1] + b[1])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def mul(a, k):
    return (a[0] * k, a[1] * k)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def vlen(a):
    return math.hypot(a[0], a[1])


def unit(a):
    l = vlen(a) or 1.0
    return (a[0] / l, a[1] / l)


def lerp(a, b, t):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def bez(p0, c1, c2, p1, t):
    mt = 1.0 - t
    a, b, c, d = mt ** 3, 3 * mt * mt * t, 3 * mt * t * t, t ** 3
    return (a * p0[0] + b * c1[0] + c * c2[0] + d * p1[0],
            a * p0[1] + b * c1[1] + c * c2[1] + d * p1[1])


def perp(a):
    """left normal of a direction vector"""
    return (-a[1], a[0])


# --------------------------------------------------------------------------
# edges
# --------------------------------------------------------------------------
class Edge:
    def __init__(self, name, kind, pts, n=26):
        self.name = name
        self.kind = kind
        self.pts = pts
        self.n = n

    # -- geometry ----------------------------------------------------------
    def samples(self):
        if self.kind == "line":
            return [self.pts[0], self.pts[1]]
        if self.kind == "cubic":
            p0, c1, c2, p1 = self.pts
            return [bez(p0, c1, c2, p1, k / self.n) for k in range(self.n + 1)]
        return list(self.pts)

    def path(self, move=False):
        if self.kind == "line":
            p0, p1 = self.pts
            return ("M" if move else "L") + f"{f(p0[0])},{f(p0[1])} L{f(p1[0])},{f(p1[1])}"
        if self.kind == "cubic":
            p0, c1, c2, p1 = self.pts
            head = "M" if move else "C"
            if move:
                return (f"M{f(p0[0])},{f(p0[1])} C{f(c1[0])},{f(c1[1])} "
                        f"{f(c2[0])},{f(c2[1])} {f(p1[0])},{f(p1[1])}")
            return (f"C{f(c1[0])},{f(c1[1])} {f(c2[0])},{f(c2[1])} "
                    f"{f(p1[0])},{f(p1[1])}")
        s = ("M" if move else "L") + f"{f(self.pts[0][0])},{f(self.pts[0][1])}"
        for p in self.pts[1:]:
            s += f" L{f(p[0])},{f(p[1])}"
        return s


def line(name, p0, p1):
    return Edge(name, "line", (p0, p1))


def cubic(name, p0, c1, c2, p1, n=26):
    return Edge(name, "cubic", (p0, c1, c2, p1), n)


def poly(name, pts):
    return Edge(name, "poly", tuple(pts))


# --------------------------------------------------------------------------
# node list helpers
# --------------------------------------------------------------------------
class Node:
    __slots__ = ("x", "y", "corner", "edge", "t")

    def __init__(self, x, y, corner, edge, t):
        self.x, self.y, self.corner, self.edge, self.t = x, y, corner, edge, t

    @property
    def p(self):
        return (self.x, self.y)


def smooth_path(nodes, closed=True, start_corner=False):
    """Catmull-Rom -> cubic bezier path through nodes, honouring corner flags."""
    if not nodes:
        return ""
    pts = [(n.x, n.y) for n in nodes]
    corners = [i for i, n in enumerate(nodes) if n.corner]
    m = len(pts)

    out = [f"M{f(pts[0][0])},{f(pts[0][1])}"]
    if not corners:
        corners = [0]
        closed_all = True
    else:
        closed_all = closed

    def seg(a, b, c, d):
        # cubic from b -> c with CR tangents
        c1 = (b[0] + (c[0] - a[0]) / 6.0, b[1] + (c[1] - a[1]) / 6.0)
        c2 = (c[0] - (d[0] - b[0]) / 6.0, c[1] - (d[1] - b[1]) / 6.0)
        return (f"C{f(c1[0])},{f(c1[1])} {f(c2[0])},{f(c2[1])} "
                f"{f(c[0])},{f(c[1])}")

    for k, c0 in enumerate(corners):
        c1 = corners[(k + 1) % len(corners)] if closed_all else (
            corners[k + 1] if k + 1 < len(corners) else None)
        if c1 is None:
            break
        # indices walking forward from c0 to c1
        idx = [c0]
        i = c0
        while i != c1:
            i = (i + 1) % m
            idx.append(i)
        if not closed_all and c0 == 0:
            idx = list(range(0, c1 + 1))
        run = [pts[i] for i in idx]
        if len(run) < 2:
            continue
        for j in range(len(run) - 1):
            a = run[j - 1] if j - 1 >= 0 else run[j]
            b = run[j]
            c = run[j + 1]
            d = run[j + 2] if j + 2 < len(run) else run[j + 1]
            out.append(seg(a, b, c, d))
    if closed_all:
        out.append("Z")
    return " ".join(out)


# --------------------------------------------------------------------------
# piece
# --------------------------------------------------------------------------
class Piece:
    def __init__(self, name, spec="", material="", sa=10.0, code=""):
        self.name = name
        self.spec = spec            # e.g. "CUT 2 / SELF"
        self.material = material    # e.g. "SELF"
        self.sa = sa
        self.code = code
        self.edges = []
        self.features = []          # list of svg strings in piece-local space
        self._nodes = None
        self.auto_size = False     # catalog blocks: print W×H in the caption
        self.mirror_x = 0.0        # centre-front line used to mirror into a view

    # -- outline -----------------------------------------------------------
    def outline(self, *edges):
        self.edges = list(edges)
        self._nodes = None
        return self

    def nodes(self):
        if self._nodes is not None:
            return self._nodes
        nodes = []
        for i, e in enumerate(self.edges):
            s = e.samples()
            start = 0 if i == 0 else 1
            for k in range(start, len(s)):
                nodes.append(Node(s[k][0], s[k][1], False, e.name,
                                  k / max(1, len(s) - 1)))
        # corner detection at edge junctions
        m = len(nodes)
        for i, nd in enumerate(nodes):
            prev = nodes[(i - 1) % m]
            nxt = nodes[(i + 1) % m]
            d1 = unit(sub(nd.p, prev.p))
            d2 = unit(sub(nxt.p, nd.p))
            if d1 == (0, 0) or d2 == (0, 0):
                nd.corner = True
                continue
            ang = math.degrees(math.acos(max(-1, min(1, dot(d1, d2)))))
            if ang > 14:
                nd.corner = True
        nodes[0].corner = True
        self._nodes = nodes
        return nodes

    # -- paths -------------------------------------------------------------
    def cut_path(self):
        d = [f"M{f(self.edges[0].pts[0][0])},{f(self.edges[0].pts[0][1])}"]
        for k, e in enumerate(self.edges):
            d.append(e.path(move=False).replace("M", "") if k == 0 else e.path())
        return " ".join(d).replace("M", "", 0) + " Z"

    def edge_path(self, names, move_first=True):
        keep = [e for e in self.edges if e.name in names]
        if not keep:
            return ""
        out = []
        first = True
        for e in keep:
            out.append(e.path(move=(first and move_first)))
            first = False
        return " ".join(out)


    # -- geometry export (flat elevation renderer) -------------------------
    def _mark(self, svg):
        """Keep the construction marks a garment elevation should show."""
        m = re.match(r"<([a-z]+)", svg)
        if not m or m.group(1) not in ("path", "rect", "circle", "line"):
            return None
        if 'class="labelrule"' in svg:
            return None                  # caption furniture, not a construction mark
        col = re.search(r'stroke="([^"]+)"', svg)
        col = (col.group(1) if col else INK).lower()
        if col in (GRAIN.lower(), NOTCH.lower(), SA.lower(), LIGHT.lower(),
                   MUTED.lower(), DIM.lower()):
            return None
        nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", svg)]
        if len(nums) >= 4:
            xs, ys = nums[0::2], nums[1::2]
            x0, y0, x1, y1 = self.bbox()
            pad = 12.0
            if (max(xs) < x0 - pad or min(xs) > x1 + pad
                    or max(ys) < y0 - pad or min(ys) > y1 + pad):
                return None                  # caption rules / dimension leaders
        return svg

    def geometry(self):
        """Outline + named edges + construction marks, piece-local millimetres."""
        return {
            "name": self.name,
            "spec": self.spec,
            "material": self.material,
            "mirror_x": round(self.mirror_x, 3),
            "bbox": [round(v, 2) for v in self.bbox()],
            "outline": self.cut_path(),
            "edges": [{"name": e.name,
                       "pts": [[round(q[0], 2), round(q[1], 2)]
                               for q in e.samples()]}
                      for e in self.edges],
            "marks": [m for m in (self._mark(sv) for sv in self.features) if m],
            "labels": [t for t in (self._label(sv) for sv in self.features) if t],
        }

    @staticmethod
    def _label(svg):
        """Plain text of a label the sheet prints inside/near the piece."""
        m = re.search(r"<text[^>]*>(.*?)</text>", svg, re.S)
        if not m:
            return None
        txt = re.sub(r"<[^>]+>", "", m.group(1))
        txt = (txt.replace("&amp;", "&").replace("&lt;", "<")
                  .replace("&gt;", ">").replace("&quot;", '"'))
        return " ".join(txt.split()) or None

    # -- offsetting --------------------------------------------------------
    def offset_nodes(self, dist, inward=True):
        ns = self.nodes()
        pts = [n.p for n in ns]
        m = len(pts)
        cx = sum(p[0] for p in pts) / m
        cy = sum(p[1] for p in pts) / m
        res = []
        for i in range(m):
            p_prev = pts[(i - 1) % m]
            p = pts[i]
            p_next = pts[(i + 1) % m]
            d1 = unit(sub(p, p_prev))
            d2 = unit(sub(p_next, p))
            if d1 == (0, 0):
                d1 = d2
            if d2 == (0, 0):
                d2 = d1
            n1, n2 = perp(d1), perp(d2)
            k = 1.0 + dot(n1, n2)
            if k < 1e-4:
                mv = n1
            else:
                mv = ((n1[0] + n2[0]) / k, (n1[1] + n2[1]) / k)
            # clamp miter spikes on very sharp reflex corners
            ln = vlen(mv)
            if ln > 1.75:
                mv = mul(mv, 1.75 / ln)
            res.append((p[0] + dist * mv[0], p[1] + dist * mv[1]))
        # decide sign: offset must move toward the centroid
        s = 0.0
        for i in range(0, m, max(1, m // 24)):
            v = sub(res[i], pts[i])
            s += dot(v, sub((cx, cy), pts[i]))
        sign = 1.0 if s > 0 else -1.0
        if not inward:
            sign = -sign
        nodes = [Node(pts[i][0] + sign * (res[i][0] - pts[i][0]),
                      pts[i][1] + sign * (res[i][1] - pts[i][1]),
                      ns[i].corner, ns[i].edge, ns[i].t) for i in range(m)]
        return nodes

    def sa_path(self):
        return smooth_path(self.offset_nodes(self.sa, True))

    def stitch_path(self, edges, dist):
        """offset run restricted to the named edges (open path)"""
        ns = self.nodes()
        on = self.offset_nodes(dist, True)
        sel = [i for i, n in enumerate(ns) if n.edge in edges]
        if not sel:
            return ""
        runs, cur = [], [sel[0]]
        for i in sel[1:]:
            if i == cur[-1] + 1 and not ns[i].corner:
                cur.append(i)
            else:
                if ns[i].corner:
                    cur.append(i)
                runs.append(cur)
                cur = [i]
        runs.append(cur)
        out = []
        for run in runs:
            if len(run) < 2:
                continue
            pts = [(on[i].x, on[i].y) for i in run]
            out.append("M" + f"{f(pts[0][0])},{f(pts[0][1])}")
            for j in range(len(pts) - 1):
                a = pts[j - 1] if j > 0 else pts[j]
                b = pts[j]
                c = pts[j + 1]
                d = pts[j + 2] if j + 2 < len(pts) else c
                c1 = (b[0] + (c[0] - a[0]) / 6.0, b[1] + (c[1] - a[1]) / 6.0)
                c2 = (c[0] - (d[0] - b[0]) / 6.0, c[1] - (d[1] - b[1]) / 6.0)
                out.append(f"C{f(c1[0])},{f(c1[1])} {f(c2[0])},{f(c2[1])} "
                           f"{f(c[0])},{f(c[1])}")
        return " ".join(out)

    # -- measurement helpers ----------------------------------------------
    def edge_points(self, name):
        ns = [n for n in self.nodes() if n.edge == name]
        return [n.p for n in ns]

    def edge_length(self, name):
        pts = self.edge_points(name)
        return sum(vlen(sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1))

    def point_on(self, name, frac=0.5):
        """point + unit tangent at fractional arc length along an edge"""
        pts = self.edge_points(name)
        if len(pts) < 2:
            return pts[0], (1, 0)
        seg = [vlen(sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1)]
        total = sum(seg) or 1.0
        target = total * frac
        acc = 0.0
        for i, L in enumerate(seg):
            if acc + L >= target or i == len(seg) - 1:
                t = (target - acc) / (L or 1.0)
                p = lerp(pts[i], pts[i + 1], t)
                return p, unit(sub(pts[i + 1], pts[i]))
            acc += L
        return pts[-1], unit(sub(pts[-1], pts[-2]))

    def x_at_y(self, name, y):
        pts = self.edge_points(name)
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if (a[1] - y) * (b[1] - y) <= 0 and abs(b[1] - a[1]) > 1e-6:
                t = (y - a[1]) / (b[1] - a[1])
                return a[0] + (b[0] - a[0]) * t
        return pts[-1][0]

    # -- annotation primitives (piece-local) -------------------------------
    def add(self, svg):
        self.features.append(svg)

    def text(self, x, y, s, size=9, cls="", anchor="start", weight=400,
             fill=INK, spacing=0.0, family=FONT, rotate=None, opacity=None):
        size = size * TEXT_SCALE
        spacing = spacing * 1.18 if spacing else 0.0
        tr = f' transform="rotate({f(rotate)} {f(x)} {f(y)})"' if rotate else ""
        sp = f' letter-spacing="{f(spacing)}"' if spacing else ""
        op = f' opacity="{f(opacity)}"' if opacity is not None else ""
        self.add(f'<text x="{f(x)}" y="{f(y)}" font-family="{family}" '
                 f'font-size="{f(size)}" font-weight="{weight}" fill="{fill}" '
                 f'text-anchor="{anchor}"{sp}{tr}{op}>{esc(s)}</text>')

    def rule(self, x1, y1, x2, y2, w=0.5, color=LIGHT, dash=None):
        dd = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" '
                 f'y2="{f(y2)}" stroke="{color}" stroke-width="{f(w)}"{dd}/>')

    def notch(self, edge, frac, label=None, count=1, span=5.0, gap=6.0,
              txt_side=1):
        p, tg = self.point_on(edge, frac)
        if not hasattr(self, "dxf"):
            self.dxf = []
        nrm = perp(tg)
        for k in range(count):
            q = add(p, mul(tg, k * gap))
            a = add(q, mul(nrm, -span))
            b = add(q, mul(nrm, span))
            self.dxf.append(("NOTCH", [a, b]))
            self.add(f'<line x1="{f(a[0])}" y1="{f(a[1])}" x2="{f(b[0])}" '
                     f'y2="{f(b[1])}" stroke="{NOTCH}" stroke-width="1.15" '
                     f'stroke-linecap="round"/>')
        if label:
            q = add(p, mul(nrm, -12 * txt_side))
            self.text(q[0], q[1] + 3, label, 7.5, anchor="middle",
                      fill=NOTCH, weight=700, family=MONO)

    def notch_at(self, x, y, angle=0.0, label=None, span=5.0):
        """A red tick centred on (x, y), perpendicular to *angle* (degrees).

        Used where the match point is known by coordinate rather than by edge
        parameter — knee line ends, crotch point, waistband ends.
        """
        if not hasattr(self, "dxf"):
            self.dxf = []
        th = math.radians(angle)
        nx, ny = -math.sin(th), math.cos(th)
        a = (x - nx * span, y - ny * span)
        b = (x + nx * span, y + ny * span)
        self.dxf.append(("NOTCH", [a, b]))
        self.add(f'<line x1="{f(a[0])}" y1="{f(a[1])}" x2="{f(b[0])}" '
                 f'y2="{f(b[1])}" stroke="{NOTCH}" stroke-width="1.15" '
                 f'stroke-linecap="round"/>')
        if label:
            self.text(x + nx * 13, y + ny * 13 + 3, label, 7.5, anchor="middle",
                      fill=NOTCH, weight=700, family=MONO)

    def grain(self, x, y1, y2, label="STRAIGHT GRAIN", flip=False):
        if not hasattr(self, "dxf"):
            self.dxf = []
        self.dxf.append(("GRAIN", [(x, y1), (x, y2)]))
        self.add(arrow_line((x, y1), (x, y2), GRAIN, 0.9, both=True))
        mid = (y1 + y2) / 2
        rot = 90 if flip else -90
        self.text(x - 4, mid, label, 7, anchor="middle", fill=GRAIN,
                  family=MONO, spacing=1.4, rotate=rot, weight=700)

    def fold(self, x1, y1, x2, y2, label=None, lx=None, ly=None, rotate=None):
        if not hasattr(self, "dxf"):
            self.dxf = []
        self.dxf.append(("FOLD", [(x1, y1), (x2, y2)]))
        self.add(f'<line x1="{f(x1)}" y1="{f(y1)}" x2="{f(x2)}" y2="{f(y2)}" '
                 f'stroke="{FOLD}" stroke-width="1.0" '
                 f'stroke-dasharray="14 3 2.5 3"/>')
        if label:
            self.text(lx if lx is not None else x1 + 8,
                      ly if ly is not None else (y1 + y2) / 2,
                      label, 7.5, fill=INK, family=MONO, spacing=1.2,
                      rotate=rotate, weight=700)

    def button(self, x, y, r=5.0, label="12L"):
        self.add(f'<circle cx="{f(x)}" cy="{f(y)}" r="{f(r)}" fill="none" '
                 f'stroke="{INK}" stroke-width="0.7"/>')
        self.add(f'<circle cx="{f(x)}" cy="{f(y)}" r="1.1" fill="{INK}"/>')
        self.text(x, y + r + 8, label, 6.5, anchor="middle", fill=MUTED,
                  family=MONO)

    def buttonhole(self, x, y, w=17, h=3.4, vertical=False, label=None):
        rot = 90 if vertical else 0
        self.add(f'<rect x="{f(x - (h / 2 if vertical else w / 2))}" '
                 f'y="{f(y - (w / 2 if vertical else h / 2))}" '
                 f'width="{f(h if vertical else w)}" height="{f(w if vertical else h)}" '
                 f'rx="{f(min(w, h) / 2)}" fill="none" stroke="{INK}" '
                 f'stroke-width="0.8"/>')
        if label:
            self.text(x, y - 7, label, 6.5, anchor="middle", fill=MUTED,
                      family=MONO)


# --------------------------------------------------------------------------
# svg snippets
# --------------------------------------------------------------------------
def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;"))


def arrow_head(tip, direction, size=5.0, color=INK, spread=0.42):
    d = unit(direction)
    n = perp(d)
    a = add(tip, mul(d, -size))
    p1 = add(a, mul(n, size * spread))
    p2 = add(a, mul(n, -size * spread))
    return (f'<path d="M{f(tip[0])},{f(tip[1])} L{f(p1[0])},{f(p1[1])} '
            f'L{f(p2[0])},{f(p2[1])} Z" fill="{color}"/>')


def arrow_line(p0, p1, color=INK, w=0.7, both=False, size=5.0):
    d = unit(sub(p1, p0))
    a = add(p0, mul(d, size * 0.6 if both else 0))
    b = add(p1, mul(d, -size * 0.6 if both else 0))
    s = (f'<line x1="{f(a[0])}" y1="{f(a[1])}" x2="{f(b[0])}" y2="{f(b[1])}" '
         f'stroke="{color}" stroke-width="{f(w)}"/>')
    s += arrow_head(p1, d, size, color)
    if both:
        s += arrow_head(p0, mul(d, -1), size, color)
    return s


# --------------------------------------------------------------------------
# placement + rendering (appended helpers)
# --------------------------------------------------------------------------
def _piece_bbox(self):
    ns = self.nodes()
    xs = [n.x for n in ns]
    ys = [n.y for n in ns]
    return min(xs), min(ys), max(xs), max(ys)


def _piece_place(self, x, y):
    bx, by, _, _ = self.bbox()
    self.ox = x - bx
    self.oy = y - by
    return self


def _piece_ap(self, p):
    return (p[0] + getattr(self, "ox", 0.0), p[1] + getattr(self, "oy", 0.0))


def _piece_abs_edge(self, name, frac=0.5):
    p, t = self.point_on(name, frac)
    return self.ap(p), t


def _piece_label(self, x, y, name, spec, mat=None, extra=None, anchor="start",
                 size=12.5):
    """Piece label: 'FRONT LEG (x2)' on line one, cut spec underneath.

    The quantity comes from the piece's own cut spec, so the label can never
    drift from the manifest the agent parses.
    """
    m = re.search(r"CUT\s*(\d+)", spec or "", re.I)
    qty = f" (x{m.group(1)})" if m else ""
    self.text(x, y, name + qty, size, weight=700, spacing=2.2, anchor=anchor,
              family=FONT)
    y2 = y + 12
    self.add(f'<line class="labelrule" '
             f'x1="{f(x if anchor == "start" else x - 150)}" y1="{f(y2)}" '
             f'x2="{f(x + 150 if anchor == "start" else x)}" y2="{f(y2)}" '
             f'stroke="{INK}" stroke-width="0.7"/>')
    bx0, by0, bx1, by1 = self.bbox()
    w, h = bx1 - bx0, by1 - by0
    if mat and w >= 300:
        short = " ".join(str(mat).split("(")[0].split()[:3]).upper()
        short = re.sub(r"[^A-Z0-9)]+$", "", short)
        spec = f"{spec} / {short}"
    if getattr(self, "auto_size", False) and (w < 80 or h < 40):
        spec = (f"{spec}  ·  {w / 10:.1f} × {h / 10:.1f} CM / "
                f"{w / 25.4:.1f} × {h / 25.4:.1f} IN")
    self.text(x, y2 + 11, spec, 7.8, weight=700, anchor=anchor, family=MONO,
              spacing=1.0, fill=INK)
    if extra:
        for i, e in enumerate(extra):
            self.text(x, y2 + 23 + i * 13, e, 7.2, anchor=anchor, family=MONO,
                      fill=MUTED, spacing=0.5)


def _piece_render(self, cls_fill="cut"):
    ox, oy = getattr(self, "ox", 0.0), getattr(self, "oy", 0.0)
    out = [f'<g transform="translate({f(ox)},{f(oy)})">']
    out.append(f'<path class="cut" d="{self.cut_path()}"/>')
    out.append(f'<path class="sa" d="{self.sa_path()}"/>')
    out.append(f'<path class="cutline" d="{self.cut_path()}"/>')
    out.extend(self.features)
    out.append("</g>")
    return "\n".join(out)


Piece.bbox = _piece_bbox
Piece.place = _piece_place
Piece.ap = _piece_ap
Piece.abs_edge = _piece_abs_edge
Piece.label = _piece_label
Piece.render = _piece_render


# --------------------------------------------------------------------------
# open Catmull-Rom path + inset tracing
# --------------------------------------------------------------------------
def cr_open_path(pts):
    if len(pts) < 2:
        return ""
    out = [f"M{f(pts[0][0])},{f(pts[0][1])}"]
    for j in range(len(pts) - 1):
        a = pts[j - 1] if j > 0 else pts[j]
        b, c = pts[j], pts[j + 1]
        d = pts[j + 2] if j + 2 < len(pts) else c
        c1 = (b[0] + (c[0] - a[0]) / 6.0, b[1] + (c[1] - a[1]) / 6.0)
        c2 = (c[0] - (d[0] - b[0]) / 6.0, c[1] - (d[1] - b[1]) / 6.0)
        out.append(f"C{f(c1[0])},{f(c1[1])} {f(c2[0])},{f(c2[1])} "
                   f"{f(c[0])},{f(c[1])}")
    return " ".join(out)


def _piece_inset_pts(self, name, f0, f1, dist, n=18):
    samples = []
    for i in range(n + 1):
        fr = f0 + (f1 - f0) * i / n
        p, t = self.point_on(name, fr)
        samples.append((p, t))
    p_mid, t_mid = samples[len(samples) // 2]
    nrm = perp(t_mid)
    ns = self.nodes()
    cx = sum(q.x for q in ns) / len(ns)
    cy = sum(q.y for q in ns) / len(ns)
    if dot(nrm, sub((cx, cy), p_mid)) < 0:
        nrm = mul(nrm, -1)
    return [(p[0] + nrm[0] * dist, p[1] + nrm[1] * dist) for p, _ in samples]


def _piece_inset_path(self, name, f0, f1, dist, n=18):
    return cr_open_path(self.inset_pts(name, f0, f1, dist, n))


Piece.inset_pts = _piece_inset_pts
Piece.inset_path = _piece_inset_path


# --------------------------------------------------------------------------
# DXF (R12 ASCII) export — one layer per line convention
# --------------------------------------------------------------------------
DXF_LAYERS = [("CUT", 7), ("SEAM_ALLOWANCE", 8), ("GRAIN", 5), ("FOLD", 2),
              ("NOTCH", 1), ("STITCH", 3)]


def _closed_polyline(nodes):
    return [(n.x, n.y) for n in nodes] + [(nodes[0].x, nodes[0].y)]


def write_dxf(path, pieces, sheet_scale=1.0, title="PATTERN"):
    """Write an R12 ASCII DXF: LINE entities grouped by layer (mm, 1:1)."""
    out = []

    def add(*codes):
        out.extend(str(c) for c in codes)

    add(0, "SECTION", 2, "HEADER")
    add(9, "$ACADVER", 1, "AC1009")
    add(9, "$INSUNITS", 70, 4)          # millimetres
    add(9, "$EXTMIN", 10, 0.0, 20, 0.0, 30, 0.0)
    add(0, "ENDSEC")
    add(0, "SECTION", 2, "TABLES")
    add(0, "TABLE", 2, "LAYER", 70, len(DXF_LAYERS))
    for name, colour in DXF_LAYERS:
        add(0, "LAYER", 2, name, 70, 0, 62, colour, 6, "CONTINUOUS")
    add(0, "ENDTAB")
    add(0, "ENDSEC")
    add(0, "SECTION", 2, "ENTITIES")

    def line(layer, p0, p1):
        add(0, "LINE", 8, layer, 10, round(p0[0], 3), 20, round(p0[1], 3),
            30, 0.0, 11, round(p1[0], 3), 21, round(p1[1], 3), 31, 0.0)

    def poly(layer, pts):
        for i in range(len(pts) - 1):
            line(layer, pts[i], pts[i + 1])

    for pc in pieces:
        ox, oy = getattr(pc, "ox", 0.0), getattr(pc, "oy", 0.0)
        cut = [(x + ox, y + oy) for x, y in _closed_polyline(pc.nodes())]
        poly("CUT", cut)
        sa = [(x + ox, y + oy) for x, y in
              _closed_polyline(pc.offset_nodes(pc.sa, True))]
        poly("SEAM_ALLOWANCE", sa)
        for layer, pts in getattr(pc, "dxf", []):
            poly(layer, [(x + ox, y + oy) for x, y in pts])
    add(0, "ENDSEC")
    add(0, "EOF")
    with open(path, "w") as fh:
        fh.write("\n".join(out) + "\n")
