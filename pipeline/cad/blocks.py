"""Procedural block generator: spec.json -> panel geometry.

This is the commercial-safe Stage 2 backend. It drafts a standard block from
body measurements + ease (the way a pattern cutter works on paper), emits real
Bezier outlines, and produces a sewing graph whose paired edges are equal in
length *by construction* -- so the Stage 3 seam-length gate passes on generated
data and only fires on genuinely inconsistent input.

Covered families: bodice (shirt / tee / blouse / top / dress / jacket / coat /
hoodie) with set-in sleeves, plus skirt and trousers blocks. Everything is in
centimetres, Y up, each panel drafted with its own origin; Stage 3 lays panels
out on a sheet.

This is a *block*, not a graded production pattern: no darts, no plackets, no
waistband. Those are listed in ``notes`` and in ``panels_report.json``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pipeline.cad import geom
from pipeline.cad.svg import Cubic, Point
from pipeline.cad.svg_write import DraftEdge, DraftPanel, DraftPattern
from pipeline.schema import GarmentSpec

__all__ = ["Seam", "build_block", "bodice_family", "SUPPORTED_FAMILIES"]


@dataclass
class Seam:
    """A seam to sew, with the amount of declared ease the QA gate should allow."""

    edge_a: str
    edge_b: str
    ease_mm: float = 0.0
    note: str = ""

    def as_tuple(self) -> tuple[str, str]:
        return self.edge_a, self.edge_b

SUPPORTED_FAMILIES = ("bodice", "skirt", "trousers")
_BODICE_FAMILIES = {"shirt", "tee", "blouse", "top", "dress", "jacket", "coat", "hoodie", "vest", "jumpsuit"}
_TROUSER_FAMILIES = {"trousers", "shorts"}


def bodice_family(category: str) -> str:
    if category in _TROUSER_FAMILIES:
        return "trousers"
    if category == "skirt":
        return "skirt"
    return "bodice"


# ---------------------------------------------------------------------------
# Curve helpers
# ---------------------------------------------------------------------------
def line(p0: Point, p1: Point) -> Cubic:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    return Cubic(p0, (p0[0] + dx / 3, p0[1] + dy / 3), (p0[0] + 2 * dx / 3, p0[1] + 2 * dy / 3), p1)


def curve(p0: Point, c1: Point, c2: Point, p3: Point) -> Cubic:
    return Cubic(p0, c1, c2, p3)


def chain(points: Sequence[Point]) -> list[Cubic]:
    return [line(a, b) for a, b in zip(points, points[1:])]


def quadratic(p0: Point, control: Point, p1: Point) -> Cubic:
    c1 = (p0[0] + 2.0 / 3.0 * (control[0] - p0[0]), p0[1] + 2.0 / 3.0 * (control[1] - p0[1]))
    c2 = (p1[0] + 2.0 / 3.0 * (control[0] - p1[0]), p1[1] + 2.0 / 3.0 * (control[1] - p1[1]))
    return Cubic(p0, c1, c2, p1)


def rigid_map(
    points: Sequence[Point], src_a: Point, src_b: Point, dst_a: Point, dst_b: Point
) -> list[Point]:
    """Map a polyline with a rotation+translation only (length preserving)."""
    src_angle = math.atan2(src_b[1] - src_a[1], src_b[0] - src_a[0])
    dst_angle = math.atan2(dst_b[1] - dst_a[1], dst_b[0] - dst_a[0])
    delta = dst_angle - src_angle
    cos_d, sin_d = math.cos(delta), math.sin(delta)
    out: list[Point] = []
    for x, y in points:
        dx, dy = x - src_a[0], y - src_a[1]
        out.append((dst_a[0] + dx * cos_d - dy * sin_d, dst_a[1] + dx * sin_d + dy * cos_d))
    return out


def similarity_map(
    points: Sequence[Point], src_a: Point, src_b: Point, dst_a: Point, dst_b: Point
) -> list[Point]:
    """Map a polyline with uniform scale + rotation + translation (endpoints exact).

    Unlike :func:`rigid_map` this changes the polyline length by the scale
    factor, which is exactly how sleeve-cap ease arises on a real pattern.
    """
    src_span = math.dist(src_a, src_b)
    dst_span = math.dist(dst_a, dst_b)
    scale = dst_span / src_span if src_span > 1e-9 else 1.0
    src_angle = math.atan2(src_b[1] - src_a[1], src_b[0] - src_a[0])
    dst_angle = math.atan2(dst_b[1] - dst_a[1], dst_b[0] - dst_a[0])
    delta = dst_angle - src_angle
    cos_d, sin_d = math.cos(delta), math.sin(delta)
    out: list[Point] = []
    for x, y in points:
        dx, dy = (x - src_a[0]) * scale, (y - src_a[1]) * scale
        out.append((dst_a[0] + dx * cos_d - dy * sin_d, dst_a[1] + dx * sin_d + dy * cos_d))
    out[0] = dst_a
    out[-1] = dst_b
    return out


def rev(curves: Sequence[Cubic]) -> list[Cubic]:
    return [c.reversed() for c in reversed(curves)]


def polyline_curves(points: Sequence[Point]) -> list[Cubic]:
    return chain(points)


# ---------------------------------------------------------------------------
# Drafting parameters
# ---------------------------------------------------------------------------
@dataclass
class DraftParams:
    chest: float
    waist: float
    hip: float
    height: float
    shoulder: float
    ease_chest: float
    ease_waist: float
    ease_hip: float
    length_cm: float
    sleeve_length_cm: float
    sleeve_present: bool
    neck_depth: float
    armhole_depth: float


def _let_out(value: float, ease: float, divisor: float) -> float:
    return value / divisor + ease / divisor


def _draft_params(spec: GarmentSpec, family: str) -> DraftParams:
    m = spec.measurements_cm
    ease = spec.ease_cm
    family_length = {
        "bodice": min(max(0.28 * m.height, 56.0), 78.0),
        "dress": min(max(0.50 * m.height, 92.0), 130.0),
        "skirt": min(max(0.38 * m.height, 52.0), 72.0),
        "trousers": min(max(0.58 * m.height, 96.0), 112.0),
    }[family]
    length = spec.length_cm() or family_length
    if spec.category in {"coat", "jacket"}:
        length = max(length, 0.33 * m.height)

    sleeve_word = spec.sleeve.lower()
    if sleeve_word in {"sleeveless", "none", "tank", "strapless"}:
        sleeve_present = False
        sleeve_length = 0.0
    elif sleeve_word in {"short", "cap", "short sleeve"}:
        sleeve_present = True
        sleeve_length = 0.11 * m.height
    elif sleeve_word in {"three-quarter", "3/4", "elbow"}:
        sleeve_present = True
        sleeve_length = 0.27 * m.height
    else:
        sleeve_present = True
        sleeve_length = 0.34 * m.height

    neck = spec.neckline.lower()
    neck_depth = 7.5 if "v" in neck and "neck" in neck or neck.startswith("v") else 6.0
    if "scoop" in neck or "sweetheart" in neck:
        neck_depth = 11.0
    if "crew" in neck or "boat" in neck:
        neck_depth = 5.0
    if "high" in neck or "turtle" in neck or "mock" in neck:
        neck_depth = 3.0

    return DraftParams(
        chest=m.chest,
        waist=m.waist,
        hip=m.hip,
        height=m.height,
        shoulder=m.shoulder,
        ease_chest=ease.chest,
        ease_waist=ease.waist,
        ease_hip=ease.hip,
        length_cm=length,
        sleeve_length_cm=sleeve_length,
        sleeve_present=sleeve_present,
        neck_depth=neck_depth,
        armhole_depth=max(22.0, 0.14 * m.height + 4.0),
    )


# ---------------------------------------------------------------------------
# Bodice
# ---------------------------------------------------------------------------
def _bodice_panel(params: DraftParams, side: str, spec: GarmentSpec) -> DraftPanel:
    """Draft a front or back bodice. ``side`` is ``"front"`` or ``"back"``.

    Coordinates: CF/CB at x=0, hem at y=0, neck at y=length.
    """
    length = params.length_cm
    # Seamed edges (shoulder, side seam) are drafted identically for front and
    # back so their arc lengths agree exactly; only the unseamed neckline and the
    # armhole curvature differ between the two panels.
    half_chest = _let_out(params.chest, params.ease_chest, 4.0)
    neck_half = max(5.5, params.chest / 20.0 + 1.6)
    shoulder_total_half = params.shoulder / 2.0
    shoulder_len = max(6.0, shoulder_total_half - neck_half)
    shoulder_drop = 3.0
    neck_drop = params.neck_depth if side == "front" else max(2.0, params.neck_depth * 0.35)
    armhole_depth = params.armhole_depth
    waist_width = _let_out(params.waist, params.ease_waist, 4.0)

    top = length
    cf_neck: Point = (0.0, top)
    neck_pt: Point = (neck_half, top - neck_drop)
    shoulder_tip: Point = (neck_half + shoulder_len, top - neck_drop - shoulder_drop)
    underarm: Point = (half_chest, top - armhole_depth)
    waist_pt: Point = (max(waist_width, half_chest - 3.0), top - armhole_depth - 2.0)
    hem_side: Point = (max(waist_width * 1.06, half_chest - 4.5), 0.0)
    hem_cf: Point = (0.0, 0.0)

    # 1) neckline: CF neck -> neck point
    neck = curve(
        cf_neck,
        (neck_half * 0.55, top - neck_drop * 0.05),
        (neck_half * 0.98, top - neck_drop * 0.55),
        neck_pt,
    )
    # 2) shoulder: straight
    shoulder = line(neck_pt, shoulder_tip)
    # 3) armhole: shoulder tip -> underarm (concave, scooping outward)
    arm_span = math.dist(shoulder_tip, underarm)
    scoop = 1.0 if side == "front" else 0.7  # armhole only pairs with its own cap
    armhole = curve(
        shoulder_tip,
        (shoulder_tip[0] + 1.4 * scoop, shoulder_tip[1] - arm_span * 0.45),
        (underarm[0] - 0.2, underarm[1] + arm_span * 0.32),
        underarm,
    )
    # 4) side seam: underarm -> waist -> hem (careful: do not shadow ``side``)
    side_seam = [
        curve(
            underarm,
            (underarm[0] + 0.5, underarm[1] - 2.2),
            (waist_pt[0] + 0.3, waist_pt[1] + 2.0),
            waist_pt,
        ),
        curve(
            waist_pt,
            (waist_pt[0] - 0.2, waist_pt[1] - 4.0),
            (hem_side[0], hem_side[1] + (waist_pt[1] - hem_side[1]) * 0.45),
            hem_side,
        ),
    ]
    # 5) hem: side -> CF (slight curve for a shaped hem on dresses/coats)
    hem_dip = 0.0 if spec.category not in {"dress", "coat", "blouse"} else 0.8
    hem = [quadratic(hem_side, ((hem_side[0] + hem_cf[0]) / 2, hem_cf[1] - hem_dip), hem_cf)]
    # 6) centre front/back: hem -> CF neck
    centre = line(hem_cf, cf_neck)

    edges = [
        DraftEdge("edge_1", [neck], "neckline"),
        DraftEdge("edge_2", [shoulder], "shoulder"),
        DraftEdge("edge_3", [armhole], "armhole"),
        DraftEdge("edge_4", side_seam, "side_seam"),
        DraftEdge("edge_5", hem, "hem"),
        DraftEdge("edge_6", [centre], "centre_seam"),
    ]
    label = "BODICE FRONT" if side == "front" else "BODICE BACK"
    return DraftPanel(
        panel_id=f"{side}_bodice",
        edges=edges,
        cut_count=2 if side == "front" else 1,
        note=f"{label}: set-in armhole, darts omitted",
    )


def cap_half(start: Point, apex: Point, target_length: float) -> Cubic:
    """One half of a sleeve cap: leaves the underarm vertically, meets the apex flat.

    The cubic's "fullness" is solved by bisection so that its arc length hits
    ``target_length`` exactly. That makes cap ease a number we *choose* and can
    declare, instead of a number we discover later in QA.
    """
    span = math.dist(start, apex)
    direction = 1.0 if apex[0] >= start[0] else -1.0

    def make(fullness: float) -> Cubic:
        handle = 0.55 * fullness * span
        c1 = (start[0], start[1] + handle)
        c2 = (apex[0] - direction * handle, apex[1])
        return Cubic(start, c1, c2, apex)

    shortest = geom.arc_length(geom.flatten([make(0.05)], 0.002))
    if target_length <= shortest:
        return make(0.05)
    lo, hi = 0.05, 2.5
    for _ in range(60):
        mid = (lo + hi) / 2.0
        length = geom.arc_length(geom.flatten([make(mid)], 0.002))
        if length < target_length:
            lo = mid
        else:
            hi = mid
    return make((lo + hi) / 2.0)


def _sleeve_panel(
    params: DraftParams,
    side: str,
    armhole_front: list[Point],
    armhole_back: list[Point],
) -> tuple[DraftPanel, float, float]:
    """Draft a set-in sleeve; returns ``(panel, cap_ease_front_mm, cap_ease_back_mm)``.

    Cap ease is the difference between the cap curve and the armhole it is sewn
    into. It is real, it is necessary, and it is declared on the seam.
    """
    length = params.sleeve_length_cm
    cap_height = max(9.5, params.armhole_depth * 0.62)
    bicep = max(15.0, params.chest / 8.0 + params.ease_chest / 8.0 + 3.0)
    front_underarm: Point = (0.0, length)
    back_underarm: Point = (bicep, length)
    apex: Point = (bicep * 0.5, length + cap_height)

    front_armhole_len = geom.arc_length(armhole_front)
    back_armhole_len = geom.arc_length(armhole_back)
    front_ease_cm = max(0.25, front_armhole_len * 0.06)
    back_ease_cm = max(0.20, back_armhole_len * 0.05)

    cap_front = cap_half(front_underarm, apex, front_armhole_len + front_ease_cm)
    cap_back = cap_half(back_underarm, apex, back_armhole_len + back_ease_cm)

    edges = [
        DraftEdge("edge_1", [cap_front], "cap_front"),
        DraftEdge("edge_2", [cap_back.reversed()], "cap_back"),
        DraftEdge("edge_3", [line(back_underarm, (bicep, 0.0))], "underarm_back"),
        DraftEdge("edge_4", [line((bicep, 0.0), (0.0, 0.0))], "cuff"),
        DraftEdge("edge_5", [line((0.0, 0.0), front_underarm)], "underarm_front"),
    ]
    panel = DraftPanel(
        panel_id=f"sleeve_{side}",
        edges=edges,
        cut_count=2,
        note=(
            f"SLEEVE: set-in cap, {front_ease_cm * 10:.0f} mm front / "
            f"{back_ease_cm * 10:.0f} mm back ease"
        ),
    )
    return panel, front_ease_cm * 10.0, back_ease_cm * 10.0


# ---------------------------------------------------------------------------
# Skirt
# ---------------------------------------------------------------------------
def _skirt_panel(params: DraftParams, side: str) -> DraftPanel:
    length = params.length_cm
    waist_width = _let_out(params.waist, params.ease_waist, 4.0)
    hip_width = _let_out(params.hip, params.ease_hip, 4.0)
    hem_width = hip_width + 3.0
    waist_y = length
    hip_y = length * 0.72

    waist_cf: Point = (0.0, waist_y)
    waist_side: Point = (waist_width, waist_y - 0.2)
    hip_side: Point = (hip_width, hip_y)
    hem_side: Point = (hem_width, 0.0)
    hem_cf: Point = (0.0, 0.0)

    edges = [
        DraftEdge("edge_1", [quadratic(waist_cf, (waist_width * 0.5, waist_y - 0.9), waist_side)], "waist"),
        DraftEdge(
            "edge_2",
            [
                curve(waist_side, (hip_side[0] - 0.2, waist_side[1] - 4), (hip_side[0], hip_y + 6), hip_side),
                curve(hip_side, (hip_side[0] + 0.6, hip_y - 8), (hem_side[0], 12.0), hem_side),
            ],
            "side_seam",
        ),
        DraftEdge("edge_3", [line(hem_side, hem_cf)], "hem"),
        DraftEdge("edge_4", [line(hem_cf, waist_cf)], "centre_seam"),
    ]
    label = "SKIRT FRONT" if side == "front" else "SKIRT BACK"
    return DraftPanel(f"{side}_skirt", edges, cut_count=1, note=f"{label}: straight A-line, waistband omitted")


# ---------------------------------------------------------------------------
# Trousers
# ---------------------------------------------------------------------------
def _trouser_panel(params: DraftParams, side: str, spec: GarmentSpec) -> DraftPanel:
    """One trouser leg (front or back). Identical geometry on both sides so the
    outseam and inseam lengths match exactly."""
    length = params.length_cm
    hip_width = _let_out(params.hip, params.ease_hip, 4.0) + 1.5
    waist_width = _let_out(params.waist, params.ease_waist, 4.0)
    knee_y = length * 0.42
    knee_width = hip_width * 0.62
    hem_width = knee_width * 0.92
    crotch_depth = max(24.0, 0.13 * params.height + 8.0)
    crotch_y = max(length * 0.45, length - crotch_depth)
    hip_y = min(length - 10.0, crotch_y + 12.0)

    waist_cf: Point = (0.0, length)
    waist_side: Point = (waist_width, length - 0.6)
    hip_side: Point = (hip_width, hip_y)
    knee_out: Point = (hip_width * 0.66, knee_y)
    hem_out: Point = (hem_width, 0.0)
    hem_in: Point = (hem_width * 0.18, 0.0)
    knee_in: Point = (knee_width * 0.45, knee_y)
    crotch: Point = (0.0, crotch_y)

    outseam = [
        curve(waist_side, (hip_side[0] - 0.4, waist_side[1] - 4.0), (hip_side[0], hip_y + 5.0), hip_side),
        curve(hip_side, (hip_side[0] + 0.3, hip_y - 8.0), (knee_out[0] + 0.4, knee_y + 6.0), knee_out),
        line(knee_out, hem_out),
    ]
    inseam = [
        line(hem_in, knee_in),
        curve(
            knee_in,
            (knee_in[0] + 0.9, knee_in[1] + 7.0),
            (crotch[0] + 2.4, crotch[1] - 5.0),
            crotch,
        ),
    ]
    rise = curve(crotch, (crotch[0] + 1.0, crotch_y + 5.0), (1.4, length - 6.0), waist_cf)

    edges = [
        DraftEdge("edge_1", [line(waist_cf, waist_side)], "waist"),
        DraftEdge("edge_2", outseam, "outseam"),
        DraftEdge("edge_3", [line(hem_out, hem_in)], "hem"),
        DraftEdge("edge_4", inseam, "inseam"),
        DraftEdge("edge_5", [rise], "rise"),
    ]
    label = "TROUSER FRONT" if side == "front" else "TROUSER BACK"
    return DraftPanel(
        f"{side}_leg",
        edges,
        cut_count=2,
        note=f"{label}: {spec.category} block, fly/waistband omitted",
    )


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------
def build_block(spec: GarmentSpec) -> tuple[DraftPattern, list[Seam]]:
    """Draft the block and return ``(pattern, seams)``.

    ``seams`` carries declared ease, so the Stage 3 gate can distinguish a
    legitimate sleeve-cap ease from a drafting bug.
    """
    family = bodice_family(spec.category)
    params = _draft_params(spec, family)
    stitch = spec.stitch_type.value
    notes: list[str] = []
    seams: list[Seam] = []

    if family == "bodice":
        front = _bodice_panel(params, "front", spec)
        back = _bodice_panel(params, "back", spec)
        panels: dict[str, DraftPanel] = {front.panel_id: front, back.panel_id: back}
        seams += [
            Seam("front_bodice:edge_2", "back_bodice:edge_2", note="shoulder"),
            Seam("front_bodice:edge_4", "back_bodice:edge_4", note="side seam"),
        ]
        if params.sleeve_present:
            front_armhole = geom.flatten(front.edges[2].curves, 0.01)
            back_armhole = geom.flatten(back.edges[2].curves, 0.01)
            for side in ("l", "r"):
                sleeve, front_ease, back_ease = _sleeve_panel(
                    params, side, front_armhole, back_armhole
                )
                panels[sleeve.panel_id] = sleeve
                seams += [
                    Seam(
                        "front_bodice:edge_3",
                        f"sleeve_{side}:edge_1",
                        ease_mm=max(0.0, front_ease),
                        note="front armhole to cap",
                    ),
                    Seam(
                        "back_bodice:edge_3",
                        f"sleeve_{side}:edge_2",
                        ease_mm=max(0.0, back_ease),
                        note="back armhole to cap",
                    ),
                    Seam(f"sleeve_{side}:edge_3", f"sleeve_{side}:edge_5", note="underarm"),
                ]
                for label, ease in (("front", front_ease), ("back", back_ease)):
                    if ease < 0.5:
                        notes.append(
                            f"sleeve_{side} cap ({label}) has {ease:.1f} mm ease: "
                            "equal to its armhole, so the cap will look flat"
                        )
            notes.append(
                "sleeve cap ease is measured and declared on the seam (ease_mm), "
                "not hidden; production caps run 10-25 mm"
            )
        else:
            notes.append("sleeveless: armholes are left raw and require binding or a facing")
        notes += [
            "no darts, plackets, pockets or facings: this is a block, not a finished pattern",
            f"neckline '{spec.neckline}' approximated as a {params.neck_depth:.1f} cm drop curve",
        ]
    elif family == "skirt":
        left, right = _skirt_panel(params, "front"), _skirt_panel(params, "back")
        panels = {left.panel_id: left, right.panel_id: right}
        seams += [Seam("front_skirt:edge_2", "back_skirt:edge_2", note="side seam")]
        notes += ["waistband, zip and darts omitted; waist edges (edge_1) are unpaired"]
    else:
        left, right = _trouser_panel(params, "front", spec), _trouser_panel(params, "back", spec)
        panels = {left.panel_id: left, right.panel_id: right}
        seams += [
            Seam("front_leg:edge_2", "back_leg:edge_2", note="outseam"),
            Seam("front_leg:edge_4", "back_leg:edge_4", note="inseam"),
        ]
        notes += [
            "fly, waistband and front/back rise join omitted; rise edges (edge_5) are unpaired",
        ]

    # Declared-ease parity check: a seam whose length mismatch exceeds its
    # declared ease is a generator bug, not a design choice.
    for seam in seams:
        panel_a, id_a = seam.edge_a.split(":")
        panel_b, id_b = seam.edge_b.split(":")
        len_a = geom.arc_length(panels[panel_a].points_of_edge(id_a))
        len_b = geom.arc_length(panels[panel_b].points_of_edge(id_b))
        delta_mm = abs(len_a - len_b) * 10.0
        if delta_mm > seam.ease_mm + 0.5:
            raise AssertionError(
                f"generator produced a mismatched seam {seam.edge_a} ({len_a:.2f} cm) vs "
                f"{seam.edge_b} ({len_b:.2f} cm): {delta_mm:.1f} mm apart, "
                f"only {seam.ease_mm:.1f} mm declared"
            )

    pattern = DraftPattern(
        panels=panels,
        notes=notes,
        meta={
            "generator": "procedural-block",
            "family": family,
            "stitch": stitch,
            "material": spec.material_type.value,
            "length_cm": round(params.length_cm, 2),
        },
    )
    return pattern, seams
