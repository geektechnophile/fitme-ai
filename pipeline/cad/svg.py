"""Read ``panels_raw.svg`` into typed panel/edge geometry.

The reader is dependency-free on purpose: Stage 2 runs in whatever environment
the model needs, and Stage 3 must be able to parse its output without sharing a
single package with it. Everything is normalised on load to **centimetres with
Y pointing up** (pattern convention), so downstream code never thinks about SVG
coordinate systems again.

Canonical form written by :mod:`pipeline.cad.svg_write`::

    <svg width="120cm" height="90cm" viewBox="0 0 120 90"
         data-units="cm" data-origin="bottom-left">
      <g id="front_bodice" data-panel="1">
        <path id="edge_1" d="M 0,60 C ..."/>     <!-- chain, in order -->
        <path id="edge_2" d="M ... L ..."/>
      </g>
    </svg>

Tolerated inputs: arbitrary nesting, ``transform`` chains, ``<polygon>``,
``<polyline>``, arcs, quadratic/smooth curves, relative commands, and one path
per panel (the whole outline becomes ``edge_1``).
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path

Point = tuple[float, float]

__all__ = [
    "Cubic",
    "Edge",
    "Panel",
    "Pattern",
    "SvgError",
    "parse_path_data",
]

IDENTITY: tuple[float, float, float, float, float, float] = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
_NUMBER_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_UNIT_TO_CM = {"cm": 1.0, "mm": 0.1, "m": 100.0, "in": 2.54, "pt": 2.54 / 72.0, "pc": 2.54 / 6.0, "px": 1.0}
_LENGTH_RE = re.compile(r"^\s*(-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\s*([a-z%]*)\s*$", re.I)
_CLOSE_TOL = 2e-3  # cm (0.02 mm: absorbs SVG coordinate rounding)
_EDGE_ID_RE = re.compile(r"^(?:edge|e|seam)[_-]?\d+$", re.I)


class SvgError(ValueError):
    """Raised when a panel file cannot be interpreted as pattern geometry."""


# ---------------------------------------------------------------------------
# Geometry primitives
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Cubic:
    """A cubic Bezier segment; lines are stored as cubics with collinear handles."""

    p0: Point
    p1: Point
    p2: Point
    p3: Point

    def point(self, t: float) -> Point:
        u = 1.0 - t
        a, b, c, d = u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t
        return (
            a * self.p0[0] + b * self.p1[0] + c * self.p2[0] + d * self.p3[0],
            a * self.p0[1] + b * self.p1[1] + c * self.p2[1] + d * self.p3[1],
        )

    def reversed(self) -> Cubic:
        return Cubic(self.p3, self.p2, self.p1, self.p0)

    def transformed(self, m: Sequence[float]) -> Cubic:
        return Cubic(*(_apply(m, p) for p in (self.p0, self.p1, self.p2, self.p3)))

    def chord_length(self) -> float:
        return math.dist(self.p0, self.p3)

    def control_length(self) -> float:
        return (
            math.dist(self.p0, self.p1)
            + math.dist(self.p1, self.p2)
            + math.dist(self.p2, self.p3)
        )

    def is_line(self, tol: float = 1e-9) -> bool:
        return (
            _point_line_distance(self.p1, self.p0, self.p3) <= tol
            and _point_line_distance(self.p2, self.p0, self.p3) <= tol
        )


def _point_line_distance(p: Point, a: Point, b: Point) -> float:
    ax, ay = a
    bx, by = b
    px, py = p
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length < 1e-12:
        return math.dist(p, a)
    return abs(dx * (ay - py) - (ax - px) * dy) / length


def _line(p0: Point, p1: Point) -> Cubic:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    return Cubic(p0, (p0[0] + dx / 3, p0[1] + dy / 3), (p0[0] + 2 * dx / 3, p0[1] + 2 * dy / 3), p1)


# ---------------------------------------------------------------------------
# Path data parsing
# ---------------------------------------------------------------------------
def parse_path_data(data: str) -> list[list[Cubic]]:
    """Parse SVG path data into subpaths of cubic segments (document units)."""
    tokens = _NUMBER_RE.findall(data or "")
    if not tokens:
        raise SvgError("empty path data")

    subpaths: list[list[Cubic]] = []
    curves: list[Cubic] = []
    cx = cy = 0.0
    sx = sy = 0.0
    last_ctrl: Point | None = None
    last_cmd = ""
    started = False
    i = 0

    def flush() -> None:
        nonlocal curves
        if curves:
            subpaths.append(curves)
        curves = []

    def num() -> float:
        nonlocal i
        if i >= len(tokens):
            raise SvgError(f"path data ended mid-command near index {i}")
        raw = tokens[i]
        i += 1
        try:
            return float(raw)
        except ValueError as exc:  # a command letter where a number was needed
            raise SvgError(f"expected a number, found {raw!r}") from exc

    while i < len(tokens):
        token = tokens[i]
        if token.isalpha():
            cmd = token
            i += 1
        else:
            if not last_cmd or not started:
                raise SvgError("path data must start with a moveto command")
            # Implicit repeat: M -> L, m -> l, everything else repeats itself.
            cmd = {"M": "L", "m": "l"}.get(last_cmd, last_cmd)

        rel = cmd.islower()
        upper = cmd.upper()
        if upper != "M" and not started:
            raise SvgError("path data must start with a moveto command")

        if upper == "M":
            started = True
            flush()
            x, y = num(), num()
            cx, cy = (cx + x, cy + y) if rel else (x, y)
            sx, sy = cx, cy
            last_ctrl = None
        elif upper == "L":
            x, y = num(), num()
            target = (cx + x, cy + y) if rel else (x, y)
            curves.append(_line((cx, cy), target))
            cx, cy = target
            last_ctrl = None
        elif upper == "H":
            x = num()
            target = (cx + x, cy) if rel else (x, cy)
            curves.append(_line((cx, cy), target))
            cx = target[0]
            last_ctrl = None
        elif upper == "V":
            y = num()
            target = (cx, cy + y) if rel else (cx, y)
            curves.append(_line((cx, cy), target))
            cy = target[1]
            last_ctrl = None
        elif upper == "C":
            p1 = (num(), num())
            p2 = (num(), num())
            p3 = (num(), num())
            if rel:
                p1 = (cx + p1[0], cy + p1[1])
                p2 = (cx + p2[0], cy + p2[1])
                p3 = (cx + p3[0], cy + p3[1])
            curves.append(Cubic((cx, cy), p1, p2, p3))
            cx, cy = p3
            last_ctrl = p2
        elif upper == "S":
            p2 = (num(), num())
            p3 = (num(), num())
            if rel:
                p2 = (cx + p2[0], cy + p2[1])
                p3 = (cx + p3[0], cy + p3[1])
            if last_ctrl and last_cmd.upper() in {"C", "S"}:
                p1 = (2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1])
            else:
                p1 = (cx, cy)
            curves.append(Cubic((cx, cy), p1, p2, p3))
            cx, cy = p3
            last_ctrl = p2
        elif upper == "Q":
            q = (num(), num())
            p3 = (num(), num())
            if rel:
                q = (cx + q[0], cy + q[1])
                p3 = (cx + p3[0], cy + p3[1])
            p1 = (cx + 2.0 / 3.0 * (q[0] - cx), cy + 2.0 / 3.0 * (q[1] - cy))
            p2 = (p3[0] + 2.0 / 3.0 * (q[0] - p3[0]), p3[1] + 2.0 / 3.0 * (q[1] - p3[1]))
            curves.append(Cubic((cx, cy), p1, p2, p3))
            cx, cy = p3
            last_ctrl = q
        elif upper == "T":
            p3 = (num(), num())
            if rel:
                p3 = (cx + p3[0], cy + p3[1])
            if last_ctrl and last_cmd.upper() in {"Q", "T"}:
                q = (2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1])
            else:
                q = (cx, cy)
            p1 = (cx + 2.0 / 3.0 * (q[0] - cx), cy + 2.0 / 3.0 * (q[1] - cy))
            p2 = (p3[0] + 2.0 / 3.0 * (q[0] - p3[0]), p3[1] + 2.0 / 3.0 * (q[1] - p3[1]))
            curves.append(Cubic((cx, cy), p1, p2, p3))
            cx, cy = p3
            last_ctrl = q
        elif upper == "A":
            rx, ry = num(), num()
            rot = num()
            large = int(num())
            sweep = int(num())
            p3 = (num(), num())
            if rel:
                p3 = (cx + p3[0], cy + p3[1])
            curves.extend(_arc_to_cubics((cx, cy), p3, rx, ry, rot, bool(large), bool(sweep)))
            cx, cy = p3
            last_ctrl = None
        elif upper == "Z":
            if (cx, cy) != (sx, sy):
                curves.append(_line((cx, cy), (sx, sy)))
            cx, cy = sx, sy
            flush()
            last_ctrl = None
        else:  # pragma: no cover - regex only emits known letters
            raise SvgError(f"unsupported path command {cmd!r}")

        last_cmd = cmd
        if upper == "Z":
            continue

    flush()
    return [sub for sub in subpaths if sub]


def _arc_to_cubics(
    p0: Point,
    p1: Point,
    rx: float,
    ry: float,
    rotation_deg: float,
    large_arc: bool,
    sweep: bool,
) -> list[Cubic]:
    """SVG endpoint-parameterised arc -> a chain of <=90 degree cubics."""
    if p0 == p1:
        return []
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-12 or ry < 1e-12:
        return [_line(p0, p1)]

    phi = math.radians(rotation_deg % 360.0)
    cos_phi, sin_phi = math.cos(phi), math.sin(phi)
    dx2 = (p0[0] - p1[0]) / 2.0
    dy2 = (p0[1] - p1[1]) / 2.0
    x1p = cos_phi * dx2 + sin_phi * dy2
    y1p = -sin_phi * dx2 + cos_phi * dy2

    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        scale = math.sqrt(lam)
        rx *= scale
        ry *= scale

    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den > 1e-12 else 0.0
    if large_arc == sweep:
        coef = -coef
    cxp = coef * rx * y1p / ry
    cyp = -coef * ry * x1p / rx
    cx = cos_phi * cxp - sin_phi * cyp + (p0[0] + p1[0]) / 2.0
    cy = sin_phi * cxp + cos_phi * cyp + (p0[1] + p1[1]) / 2.0

    def angle(u: Point, v: Point) -> float:
        dot = u[0] * v[0] + u[1] * v[1]
        det = u[0] * v[1] - u[1] * v[0]
        return math.atan2(det, dot)

    u = ((x1p - cxp) / rx, (y1p - cyp) / ry)
    v = ((-x1p - cxp) / rx, (-y1p - cyp) / ry)
    theta0 = angle((1.0, 0.0), u)
    dtheta = angle(u, v)
    if not sweep and dtheta > 0:
        dtheta -= 2 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2 * math.pi

    segments = max(1, int(math.ceil(abs(dtheta) / (math.pi / 2.0) - 1e-9)))
    delta = dtheta / segments
    alpha = 4.0 / 3.0 * math.tan(delta / 4.0)

    def to_user(t: float) -> Point:
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        return (cx + cos_phi * ex - sin_phi * ey, cy + sin_phi * ex + cos_phi * ey)

    def derivative(t: float) -> Point:
        ex, ey = -rx * math.sin(t), ry * math.cos(t)
        return (cos_phi * ex - sin_phi * ey, sin_phi * ex + cos_phi * ey)

    out: list[Cubic] = []
    t0 = theta0
    for _ in range(segments):
        t1 = t0 + delta
        start = to_user(t0)
        end = to_user(t1)
        d0 = derivative(t0)
        d1 = derivative(t1)
        c1 = (start[0] + alpha * d0[0], start[1] + alpha * d0[1])
        c2 = (end[0] - alpha * d1[0], end[1] - alpha * d1[1])
        out.append(Cubic(start, c1, c2, end))
        t0 = t1
    if out:
        out[0] = Cubic(p0, out[0].p1, out[0].p2, out[0].p3)
        out[-1] = Cubic(out[-1].p0, out[-1].p1, out[-1].p2, p1)
    return out


# ---------------------------------------------------------------------------
# Transform parsing
# ---------------------------------------------------------------------------
_TRANSFORM_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")


def _multiply(
    m: Sequence[float], n: Sequence[float]
) -> tuple[float, float, float, float, float, float]:
    a1, b1, c1, d1, e1, f1 = m
    a2, b2, c2, d2, e2, f2 = n
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _apply(m: Sequence[float], p: Point) -> Point:
    a, b, c, d, e, f = m
    return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)


def parse_transform(text: str | None) -> tuple[float, float, float, float, float, float]:
    """Parse an SVG ``transform`` attribute into one affine matrix."""
    if not text:
        return IDENTITY
    matrix = IDENTITY
    for name, raw_args in _TRANSFORM_RE.findall(text):
        args = [float(v) for v in re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", raw_args)]
        name = name.lower()
        if name == "translate":
            tx = args[0] if args else 0.0
            ty = args[1] if len(args) > 1 else 0.0
            step = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif name == "scale":
            sx = args[0] if args else 1.0
            sy = args[1] if len(args) > 1 else sx
            step = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif name == "rotate":
            deg = args[0] if args else 0.0
            rad = math.radians(deg)
            cos_r, sin_r = math.cos(rad), math.sin(rad)
            step = (cos_r, sin_r, -sin_r, cos_r, 0.0, 0.0)
            if len(args) >= 3:
                cx, cy = args[1], args[2]
                step = _multiply(_multiply((1, 0, 0, 1, cx, cy), step), (1, 0, 0, 1, -cx, -cy))
        elif name == "matrix" and len(args) >= 6:
            step = tuple(args[:6])  # type: ignore[assignment]
        elif name == "skewX":
            step = (1.0, 0.0, math.tan(math.radians(args[0] if args else 0.0)), 1.0, 0.0, 0.0)
        elif name == "skewY":
            step = (1.0, math.tan(math.radians(args[0] if args else 0.0)), 0.0, 1.0, 0.0, 0.0)
        else:
            continue
        matrix = _multiply(matrix, step)
    return matrix


# ---------------------------------------------------------------------------
# Pattern model
# ---------------------------------------------------------------------------
@dataclass
class Edge:
    edge_id: str
    curves: list[Cubic]
    panel_id: str = ""

    @property
    def start(self) -> Point:
        return self.curves[0].p0 if self.curves else (0.0, 0.0)

    @property
    def end(self) -> Point:
        return self.curves[-1].p3 if self.curves else (0.0, 0.0)

    def reversed(self) -> Edge:
        return Edge(self.edge_id, [c.reversed() for c in reversed(self.curves)], self.panel_id)

    def length(self, tol: float = 0.01) -> float:
        from pipeline.cad.geom import flatten

        return _polyline_length(flatten(self.curves, tol))

    def as_dict(self) -> dict:
        return {
            "edge_id": self.edge_id,
            "panel_id": self.panel_id,
            "start": list(self.start),
            "end": list(self.end),
            "segments": len(self.curves),
        }


@dataclass
class Panel:
    panel_id: str
    edges: list[Edge]
    closed: bool = True
    warnings: list[str] = field(default_factory=list)
    cut_count: int = 2

    def edge(self, edge_id: str) -> Edge:
        for item in self.edges:
            if item.edge_id == edge_id:
                return item
        raise KeyError(f"panel {self.panel_id!r} has no edge {edge_id!r}")

    def edge_ids(self) -> list[str]:
        return [e.edge_id for e in self.edges]

    def polygon(self, tol: float = 0.01) -> list[Point]:
        from pipeline.cad.geom import flatten

        pts: list[Point] = []
        for edge in self.edges:
            seg = flatten(edge.curves, tol)
            if not pts:
                pts.extend(seg)
            else:
                pts.extend(seg[1:])
        return _dedupe(pts)

    def bbox(self) -> tuple[float, float, float, float]:
        pts = self.polygon()
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def area_cm2(self) -> float:
        pts = self.polygon()
        return abs(_signed_area(pts))


@dataclass
class Pattern:
    panels: dict[str, Panel]
    cm_per_unit: float = 1.0
    y_flipped: bool = True
    warnings: list[str] = field(default_factory=list)
    source: str = "<memory>"

    # ---- access --------------------------------------------------------
    def panel(self, panel_id: str) -> Panel:
        try:
            return self.panels[panel_id]
        except KeyError as exc:
            raise KeyError(
                f"panel {panel_id!r} not found; available: {sorted(self.panels)}"
            ) from exc

    @property
    def panel_ids(self) -> list[str]:
        return list(self.panels)

    def edge(self, ref: str) -> Edge:
        panel_id, edge_id = split_ref(ref)
        return self.panel(panel_id).edge(edge_id)

    def edge_length(self, ref: str, tol: float = 0.01) -> float:
        return self.edge(ref).length(tol)

    def all_edges(self) -> Iterator[Edge]:
        for panel in self.panels.values():
            yield from panel.edges

    def bbox(self) -> tuple[float, float, float, float]:
        boxes = [p.bbox() for p in self.panels.values()]
        return (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )

    def summary(self) -> dict:
        return {
            "source": self.source,
            "cm_per_unit": self.cm_per_unit,
            "y_flipped": self.y_flipped,
            "panels": {
                panel_id: {
                    "edges": panel.edge_ids(),
                    "closed": panel.closed,
                    "area_cm2": round(panel.area_cm2(), 3),
                }
                for panel_id, panel in self.panels.items()
            },
            "warnings": list(self.warnings),
        }

    # ---- loading -------------------------------------------------------
    @classmethod
    def load(cls, path: str | Path) -> Pattern:
        source = Path(path)
        try:
            root = ET.fromstring(source.read_text(encoding="utf-8"))
        except ET.ParseError as exc:
            raise SvgError(f"{source}: not well-formed XML: {exc}") from exc
        return cls.from_element(root, source=str(source))

    @classmethod
    def from_string(cls, text: str, source: str = "<string>") -> Pattern:
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise SvgError(f"not well-formed XML: {exc}") from exc
        return cls.from_element(root, source=source)

    @classmethod
    def from_element(cls, root: ET.Element, source: str = "<element>") -> Pattern:
        warnings: list[str] = []
        cm_per_unit = _document_scale(root, warnings)
        flip = (root.get("data-origin") or "top-left").strip().lower() != "bottom-left"
        doc_matrix: tuple[float, float, float, float, float, float] = (
            cm_per_unit,
            0.0,
            0.0,
            -cm_per_unit if flip else cm_per_unit,
            0.0,
            0.0,
        )

        panels: dict[str, Panel] = {}
        order: list[str] = []
        panel_edges: dict[str, list[Edge]] = {}

        def resolve_panel(element: ET.Element, tag: str, inherited: str | None) -> str | None:
            """Decide whether a container element opens a new panel."""
            explicit = (element.get("data-panel") or "").strip()
            name = (element.get("id") or "").strip()
            if explicit:
                return name or explicit
            if tag not in {"g", "a", "switch"} or not name:
                return inherited
            child_ids = [
                (child.get("id") or "").strip()
                for child in element
                if child.tag.split("}")[-1].lower() in {"path", "polygon", "polyline"}
            ]
            if child_ids and all(_EDGE_ID_RE.match(cid) for cid in child_ids):
                return name
            return inherited

        cut_counts: dict[str, int] = {}

        def note_cut_count(panel_id: str, element: ET.Element) -> None:
            raw = element.get("data-cut")
            if raw:
                try:
                    cut_counts[panel_id] = max(1, int(float(raw)))
                except ValueError:
                    warnings.append(f"panel {panel_id!r}: data-cut={raw!r} is not a number")

        def walk(element: ET.Element, panel_id: str | None, matrix: Sequence[float]) -> None:
            local = _multiply(matrix, parse_transform(element.get("transform")))
            tag = element.tag.split("}")[-1].lower()
            name = (element.get("id") or "").strip()
            explicit = (element.get("data-panel") or "").strip()

            if tag in {"path", "polygon", "polyline"}:
                curves = _element_curves(element, tag, warnings, source)
                if not curves:
                    return
                curves = [c.transformed(local) for c in curves]
                if panel_id is not None:
                    index = len(panel_edges.get(panel_id, [])) + 1
                    _add_edge(panel_id, _edge_id(element, index), curves)
                    note_cut_count(panel_id, element)
                elif explicit:
                    _add_edge(explicit, element.get("data-edge") or "edge_1", curves)
                    note_cut_count(explicit, element)
                else:
                    own = name or f"panel_{len(order) + 1}"
                    _add_edge(own, element.get("data-edge") or "edge_1", curves)
                    note_cut_count(own, element)
                return

            child_panel = resolve_panel(element, tag, panel_id)
            for child in element:
                walk(child, child_panel, local)

        def _add_edge(panel_id: str, edge_id: str, curves: list[Cubic]) -> None:
            if panel_id not in panel_edges:
                panel_edges[panel_id] = []
                order.append(panel_id)
            existing = {e.edge_id for e in panel_edges[panel_id]}
            unique = edge_id
            suffix = 2
            while unique in existing:
                unique = f"{edge_id}_{suffix}"
                suffix += 1
            if unique != edge_id:
                warnings.append(f"duplicate edge id {edge_id!r} in {panel_id}; renamed {unique!r}")
            panel_edges[panel_id].append(Edge(unique, curves, panel_id))

        walk(root, None, doc_matrix)

        for panel_id in order:
            edges, panel_warnings = _order_edges(panel_edges[panel_id], warnings, panel_id)
            closed = bool(edges) and math.dist(edges[0].start, edges[-1].end) <= _CLOSE_TOL
            panels[panel_id] = Panel(
                panel_id, edges, closed, panel_warnings, cut_counts.get(panel_id, 2)
            )
            if not closed:
                warnings.append(
                    f"panel {panel_id!r} outline is open: first edge starts at "
                    f"{_fmt(edges[0].start)} but last ends at {_fmt(edges[-1].end)}"
                )

        if not panels:
            raise SvgError(f"{source}: no panel geometry found (no <path>/<polygon> with an id)")
        for panel_id, panel in panels.items():
            if len(panel.edges) == 1 and panel.closed:
                warnings.append(
                    f"panel {panel_id!r} is a single closed outline (edge_1); "
                    "stitch pairs can only reference the whole boundary"
                )
        return cls(panels, cm_per_unit, flip, warnings, source)


def split_ref(ref: str) -> tuple[str, str]:
    """``"front_bodice:edge_2"`` -> ``("front_bodice", "edge_2")``."""
    text = str(ref).strip()
    for sep in (":", "."):
        if sep in text:
            panel, _, edge = text.partition(sep)
            if panel and edge:
                return panel.strip(), edge.strip()
    raise SvgError(f"edge reference must be 'panel:edge', got {ref!r}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _element_curves(
    element: ET.Element, tag: str, warnings: list[str], source: str
) -> list[Cubic]:
    if tag == "path":
        subpaths = parse_path_data(element.get("d") or "")
        if not subpaths:
            return []
        if len(subpaths) > 1:
            warnings.append(
                f"{source}: path {element.get('id')!r} has {len(subpaths)} subpaths; "
                "using the first (split it into one <path> per edge)"
            )
        return subpaths[0]
    raw = element.get("points") or ""
    numbers = [float(v) for v in re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", raw)]
    points = list(zip(numbers[0::2], numbers[1::2]))
    curves = [_line(a, b) for a, b in zip(points, points[1:])]
    if tag == "polygon" and len(points) > 1:
        curves.append(_line(points[-1], points[0]))
    return curves


def _edge_id(element: ET.Element, index: int) -> str:
    raw = (element.get("data-edge") or element.get("id") or "").strip()
    if raw:
        for sep in (":", "."):
            if sep in raw:
                head, _, tail = raw.partition(sep)
                if tail:
                    return tail.strip()
        return raw
    return f"edge_{index}"


def _document_scale(root: ET.Element, warnings: list[str]) -> float:
    units = (root.get("data-units") or "").strip().lower()
    if units in _UNIT_TO_CM:
        explicit = _UNIT_TO_CM[units]
    elif units:
        warnings.append(f"unknown data-units={units!r}; assuming centimetres")
        explicit = 1.0
    else:
        explicit = None

    width_cm = _length_to_cm(root.get("width"))
    view_box = root.get("viewBox") or root.get("viewbox")
    if width_cm and view_box:
        parts = [float(v) for v in re.findall(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", view_box)]
        if len(parts) == 4 and parts[2] > 0:
            derived = width_cm / parts[2]
            if explicit is not None and abs(derived - explicit) > 1e-6:
                warnings.append(
                    f"width/viewBox implies {derived:g} cm per unit but data-units implies "
                    f"{explicit:g}; trusting width/viewBox"
                )
            return derived
    if explicit is not None:
        return explicit
    warnings.append("no width/viewBox/data-units on <svg>; assuming 1 user unit = 1 cm")
    return 1.0


def _length_to_cm(raw: str | None) -> float | None:
    if not raw:
        return None
    match = _LENGTH_RE.match(raw)
    if not match:
        return None
    value = float(match.group(1))
    unit = (match.group(2) or "").lower()
    if unit in _UNIT_TO_CM:
        return value * _UNIT_TO_CM[unit]
    if unit == "%":
        return None
    return value  # unitless: assume cm


def _order_edges(
    edges: list[Edge], warnings: list[str], panel_id: str
) -> tuple[list[Edge], list[str]]:
    """Chain edges head-to-tail, reordering only when document order is broken."""
    out: list[Edge] = []
    remaining = list(edges)
    local_warnings: list[str] = []
    current = remaining.pop(0)
    out.append(current)
    reordered = False
    while remaining:
        tail = out[-1].end
        match_index = None
        for index, candidate in enumerate(remaining):
            if math.dist(candidate.start, tail) <= _CLOSE_TOL:
                match_index = index
                break
            if math.dist(candidate.end, tail) <= _CLOSE_TOL:
                remaining[index] = candidate.reversed()
                match_index = index
                reordered = True
                break
        if match_index is None:
            leftover = remaining.pop(0)
            out.append(leftover)
            reordered = True
            continue
        out.append(remaining.pop(match_index))
    if reordered:
        local_warnings.append(
            f"panel {panel_id!r}: edges were not chained in document order; reordered to form an outline"
        )
        warnings.append(local_warnings[-1])
    return out, local_warnings


def _dedupe(points: Iterable[Point], tol: float = 1e-9) -> list[Point]:
    out: list[Point] = []
    for point in points:
        if not out or math.dist(out[-1], point) > tol:
            out.append(point)
    if len(out) > 1 and math.dist(out[0], out[-1]) <= tol:
        out.pop()
    return out


def _polyline_length(points: Sequence[Point]) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def _signed_area(points: Sequence[Point]) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(points, list(points[1:]) + list(points[:1])):
        total += x1 * y2 - x2 * y1
    return total / 2.0


def _fmt(p: Point) -> str:
    return f"({p[0]:.3f}, {p[1]:.3f})"
