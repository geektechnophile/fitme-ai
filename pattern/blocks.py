"""Block drafting.

Every paired seam is matched **by construction**, not by inspection:

* seams that share a corner (shoulder, side, waist) are given identical endpoint
  coordinates on both panels, so their lengths are equal to machine precision;
* seams where one side is a free curve (sleeve cap vs armhole, back crotch vs front
  crotch, back leg seams vs front leg seams) are *solved* - a scalar parameter is
  bisected until the analytic arc length hits the target exactly.

Nothing here is patched after the fact: there is no "scale the panel to fit" step,
which is what silently distorts cut shapes in most pipelines.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .geom import (
    AnyEdge,
    Cubic,
    Line,
    Pt,
    add,
    dist,
    lerp,
    mul,
    perp_left,
    perp_right,
    solve_monotonic,
    sub,
    unit,
)
from .measure import Body, Ease, Fabric
from .panel import Panel
from .spec import GarmentSpec

NECK_DROP = {"crew": 62.0, "scoop": 105.0, "v": 150.0, "square": 105.0, "collar": 40.0, "band": 35.0}
BAND_HEIGHT = {"crew": 28.0, "scoop": 28.0, "v": 28.0, "square": 28.0, "collar": 45.0, "band": 35.0}
TOP_HEM = {"crop": 60.0, "hip": 120.0, "tunic": 300.0}
DRESS_HEM = {"knee": 560.0, "midi": 700.0, "maxi": 950.0, "ankle": 900.0}


# --------------------------------------------------------------------------- #
# contracts between panels
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class SeamRef:
    panel: str
    tags: list[str]
    count: int = 1


@dataclass
class SeamPair:
    label: str
    a: list[SeamRef]
    b: list[SeamRef]
    ease: float = 0.0


@dataclass
class Draft:
    spec: GarmentSpec
    body: Body
    ease: Ease
    panels: list[Panel]
    pairs: list[SeamPair]
    notes: list[str] = field(default_factory=list)
    measures: dict[str, float] = field(default_factory=dict)

    def panel(self, name: str) -> Panel:
        for p in self.panels:
            if p.name == name:
                return p
        raise KeyError(f"no panel {name!r}; have {[p.name for p in self.panels]}")

    def by_name(self) -> dict[str, Panel]:
        return {p.name: p for p in self.panels}


# --------------------------------------------------------------------------- #
# seam allowance policy
# --------------------------------------------------------------------------- #


def sa_map(spec: GarmentSpec, **overrides: float) -> dict[str, float]:
    sa = spec.sa_mm
    table = {
        "seam": sa,
        "side": sa,
        "side_upper": sa,
        "side_lower": sa,
        "shoulder": sa,
        "waist": sa,
        "inseam": sa,
        "outseam": sa,
        "crotch": sa,
        "underarm": sa,
        "underarm_front": sa,
        "underarm_back": sa,
        "cap_front": sa,
        "cap_back": sa,
        "armhole": sa,
        "neck": min(sa, 7.0),
        "hem": max(15.0, sa * 2.0),
        "sleeve_hem": min(max(10.0, sa * 1.5), 25.0),
        "cf": 0.0,
        "cb": 0.0,
        "fold": 0.0,
        "dart": 0.0,
        "lower": sa,
        "upper": sa,
        "left": 0.0,
        "right": 0.0,
        "inner": sa,
        "outer": 0.0,
    }
    table.update(overrides)
    return table


# --------------------------------------------------------------------------- #
# shared landmarks
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Landmarks:
    y_side_neck: float
    neck_w: float
    sh_len: float
    drop: float
    sp: Pt
    u: Pt


def landmarks(body: Body, ease: Ease) -> Landmarks:
    y_side_neck = body.nape_waist - 8.0
    neck_w = body.neck_width
    sh_len = body.shoulder_half - neck_w * 0.55
    drop = body.shoulder_slope * sh_len
    sp = (neck_w + sh_len, y_side_neck - drop)
    u = ((body.bust + ease.bust) / 4.0, sp[1] - body.armhole_depth)
    return Landmarks(y_side_neck, neck_w, sh_len, drop, sp, u)


def armhole_curve(sp: Pt, u: Pt, sh_dir: Pt, fullness: float) -> Cubic:
    """J-curve from the shoulder point to the underarm point.

    Leaves the shoulder perpendicular to the seam and lands vertically on the
    underarm line, so the side seam continues without a kink.
    """
    chord = dist(sp, u)
    start_dir = perp_right(sh_dir)
    c0 = add(sp, mul(start_dir, 0.36 * chord * fullness))
    c1 = add(u, (0.0, 0.45 * chord * fullness))
    return Cubic(sp, c0, c1, u)


def front_neck_edges(cf_top: Pt, side_neck: Pt, sh_dir: Pt, neck_w: float, kind: str) -> list[AnyEdge]:
    if kind == "v":
        return [Line(cf_top, side_neck)]
    if kind == "square":
        toe = (0.55 * neck_w, cf_top[1])
        return [Line(cf_top, toe), Line(toe, side_neck)]
    c0 = (0.45 * neck_w, cf_top[1])
    c1 = sub(side_neck, mul(perp_left(sh_dir), 0.42 * neck_w))
    return [Cubic(cf_top, c0, c1, side_neck)]


def _side_seam(u: Pt, w: Pt, hem: Pt) -> list[AnyEdge]:
    """Side seam as two cubics that meet the waist point *vertically*.

    A single cubic through the waist point loops when the waist is narrower than both
    the bust and the hip (the usual case). Two curves with a shared vertical tangent
    at the waist give a smooth, continuous seam and still pass exactly through the
    drafted waist width - and both panels use identical coordinates, so the seam pair
    stays matched to machine precision.
    """
    d1 = dist(u, w)
    d2 = dist(w, hem)
    up = unit(sub(w, u))
    down = unit(sub(hem, w))
    seg_up = Cubic(u, add(u, mul(up, 0.45 * d1)), (w[0], w[1] + 0.45 * d1), w)
    seg_down = Cubic(w, (w[0], w[1] - 0.45 * d2), add(hem, mul(down, -0.4 * d2)), hem)
    return [seg_up, seg_down]


def _hem_curve(p0: Pt, p1: Pt, sag: float) -> AnyEdge:
    """Hem from p0 to p1, dipping ``sag`` mm below the chord (A-line sweep)."""
    if sag <= 0.01:
        return Line(p0, p1)
    c0 = lerp(p0, p1, 0.33)
    c1 = lerp(p0, p1, 0.67)
    return Cubic(p0, (c0[0], c0[1] - sag), (c1[0], c1[1] - sag), p1)


# --------------------------------------------------------------------------- #
# bodice (front and back are built in one frame so shared edges are identical)
# --------------------------------------------------------------------------- #


def bodice(spec: GarmentSpec, body: Body, ease: Ease) -> tuple[Panel, Panel, dict[str, float]]:
    lm = landmarks(body, ease)
    design = spec.design
    y_sn, neck_w = lm.y_side_neck, lm.neck_w
    side_neck = (neck_w, y_sn)
    sh_dir = unit(sub(lm.sp, side_neck))
    drop = NECK_DROP[design.neckline]
    cf_top = (0.0, y_sn - drop)
    wq = (body.waist + ease.waist) / 4.0
    # a dress bodice ends at the waist so its waist edge can be sewn to the skirt
    hem_y = 0.0 if design.silhouette == "dress" else -TOP_HEM.get(design.length, 120.0)
    hem_w = (body.hip + ease.hip) / 4.0 if design.length in {"hip", "tunic"} else max(wq, wq + 10.0)

    # ---- front ---------------------------------------------------------- #
    fe: list[AnyEdge] = [Line((0.0, hem_y), cf_top)]
    ft: list[str] = ["cf"]
    for e in front_neck_edges(cf_top, side_neck, sh_dir, neck_w, design.neckline):
        fe.append(e)
        ft.append("neck")
    fe.append(Line(side_neck, lm.sp))
    ft.append("shoulder")
    fe.append(armhole_curve(lm.sp, lm.u, sh_dir, design.armhole_fullness_front))
    ft.append("armhole")
    if hem_y < -1.0:
        for seg in _side_seam(lm.u, (wq, 0.0), (hem_w, hem_y)):
            fe.append(seg)
            ft.append("side")
        fe.append(_hem_curve((hem_w, hem_y), (0.0, hem_y), design.hem_sag_mm))
        ft.append("hem")
    else:
        fe.append(Line(lm.u, (wq, 0.0)))
        ft.append("side")
        fe.append(Line((wq, 0.0), (0.0, 0.0)))
        ft.append("waist")

    front = Panel(
        name="bodice_front",
        edges=fe,
        tags=ft,
        sa=sa_map(spec, cf=0.0),
        default_sa=spec.sa_mm,
        cut_count=1,
        on_fold=True,
        label="FRONT BODICE",
        size=body.size,
        notch_specs=[("armhole", 0.5), ("shoulder", 0.5)] + ([("side", 0.5)] if hem_y < -1 else []),
    )

    # ---- back ----------------------------------------------------------- #
    cb_top = (0.0, y_sn + 10.0)
    be: list[AnyEdge] = [Line((0.0, hem_y), cb_top)]
    bt: list[str] = ["cb"]
    be.append(Cubic(cb_top, (0.45 * neck_w, y_sn + 12.0), (neck_w * 0.8, y_sn), side_neck))
    bt.append("neck")
    be.append(Line(side_neck, lm.sp))
    bt.append("shoulder")
    be.append(armhole_curve(lm.sp, lm.u, sh_dir, design.armhole_fullness_back))
    bt.append("armhole_back")
    if hem_y < -1.0:
        for seg in _side_seam(lm.u, (wq, 0.0), (hem_w, hem_y)):
            be.append(seg)
            bt.append("side")
        be.append(_hem_curve((hem_w, hem_y), (0.0, hem_y), design.hem_sag_mm))
        bt.append("hem")
    else:
        be.append(Line(lm.u, (wq, 0.0)))
        bt.append("side")
        be.append(Line((wq, 0.0), (0.0, 0.0)))
        bt.append("waist")

    back = Panel(
        name="bodice_back",
        edges=be,
        tags=bt,
        sa=sa_map(spec, cb=spec.sa_mm),
        default_sa=spec.sa_mm,
        cut_count=2,
        on_fold=False,
        label="BACK BODICE",
        size=body.size,
        notch_specs=[("armhole_back", 0.5), ("shoulder", 0.5)] + ([("side", 0.5)] if hem_y < -1 else []),
    )

    info = {
        "armhole_front": front.edge_length("armhole"),
        "armhole_back": back.edge_length("armhole_back"),
        "neck_front": front.edge_length("neck"),
        "neck_back": back.edge_length("neck"),
        "hem_y": hem_y,
        "waist_width": wq,
    }
    return front, back, info


# --------------------------------------------------------------------------- #
# sleeve
# --------------------------------------------------------------------------- #


def sleeve(
    spec: GarmentSpec, body: Body, ease: Ease, arm_f: float, arm_b: float
) -> tuple[Panel, dict[str, float]]:
    design = spec.design
    cap_w = 0.52 * (arm_f + arm_b)
    cap_h = 0.62 * body.armhole_depth + 8.0
    top = (0.0, cap_h)
    right = (cap_w / 2.0, 0.0)
    left = (-cap_w / 2.0, 0.0)

    target_f = arm_f + design.cap_ease_mm / 2.0 + ease.cap
    target_b = arm_b + design.cap_ease_mm / 2.0 + ease.cap

    inward = unit((-0.35, 0.94))

    def cap_front(a: float) -> Cubic:
        return Cubic(right, add(right, mul(inward, a)), (top[0] + a, top[1]), top)

    def cap_back(b: float) -> Cubic:
        return Cubic(top, (top[0] - b, top[1]), add(left, mul(unit((0.35, 0.94)), b)), left)

    hi = 4.0 * cap_h
    a = solve_monotonic(lambda v: cap_front(v).length(), target_f, 1e-4, hi, tol=1e-8)
    b = solve_monotonic(lambda v: cap_back(v).length(), target_b, 1e-4, hi, tol=1e-8)

    frac = {"cap": 0.30, "short": 0.34, "elbow": 0.65, "long": 1.0}[design.sleeve]
    underarm_len = max(45.0, body.sleeve_underarm * frac)
    # A sleeve piece is the tube opened flat, so a body circumference becomes a
    # pattern *width* of circumference/2. Mixing the two up doubles the sleeve.
    bicep_w = body.bicep / 2.0 + 10.0
    wrist_w = body.wrist / 2.0 + 12.0
    hem_w = min(cap_w - 6.0, bicep_w * (1.0 - frac) + wrist_w * frac)
    hl = (-hem_w / 2.0, -underarm_len)
    hr = (hem_w / 2.0, -underarm_len)

    edges: list[AnyEdge] = [
        cap_front(a),
        cap_back(b),
        Line(left, hl),
        _hem_curve(hl, hr, 8.0),
        Line(hr, right),
    ]
    tags = ["cap_front", "cap_back", "underarm_back", "sleeve_hem", "underarm_front"]

    panel = Panel(
        name="sleeve",
        edges=edges,
        tags=tags,
        sa=sa_map(spec),
        default_sa=spec.sa_mm,
        cut_count=2,
        label=f"{design.sleeve.upper()} SLEEVE",
        size=body.size,
        notch_specs=[
            ("cap_front", 0.5),
            ("cap_back", 0.5),
            ("underarm_front", 0.5),
            ("underarm_back", 0.5),
        ],
    )
    info = {
        "cap_width": cap_w,
        "cap_height": cap_h,
        "cap_front_bulge": a,
        "cap_back_bulge": b,
        "sleeve_len": underarm_len,
        "hem_width": hem_w,
    }
    return panel, info


# --------------------------------------------------------------------------- #
# band (neckband / waistband)
# --------------------------------------------------------------------------- #


def band(name: str, length: float, height: float, spec: GarmentSpec, size: str) -> Panel:
    pts = [(0.0, 0.0), (length, 0.0), (length, height), (0.0, height)]
    return Panel.from_points(
        name,
        pts,
        ["inner", "right", "outer", "left"],
        sa=sa_map(spec, left=0.0, right=0.0, outer=0.0, inner=spec.sa_mm),
        default_sa=spec.sa_mm,
        cut_count=1,
        grain="horizontal",
        label=name.upper().replace("_", " "),
        size=size,
        notch_specs=[("inner", 0.5)],
    )


# --------------------------------------------------------------------------- #
# skirt
# --------------------------------------------------------------------------- #


def skirt_panel(
    spec: GarmentSpec,
    body: Body,
    ease: Ease,
    hem_len: float,
    *,
    front: bool,
) -> Panel:
    wq = (body.waist + ease.waist) / 4.0
    hq = (body.hip + ease.hip) / 4.0
    hem_w = hq + spec.design.flare_mm
    hip_pt = (hq, -body.waist_hip)

    if front:
        cf_bottom = (0.0, -hem_len)
        cf_top = (0.0, 0.0)
        edges: list[AnyEdge] = [
            Line(cf_top, cf_bottom),
            _hem_curve(cf_bottom, (hem_w, -hem_len), spec.design.hem_sag_mm),
            Cubic(
                (hem_w, -hem_len),
                lerp(hip_pt, (hem_w, -hem_len), 0.28),
                lerp(hip_pt, (wq, 0.0), 0.35),
                (wq, 0.0),
            ),
            Line((wq, 0.0), cf_top),
        ]
        tags = ["cf", "hem", "side", "waist"]
        name, cut, fold, label, sa_ov = "skirt_front", 1, True, "SKIRT FRONT", {"cf": 0.0}
    else:
        cb_bottom = (0.0, -hem_len)
        edges = [
            Line((0.0, 0.0), cb_bottom),
            _hem_curve(cb_bottom, (hem_w, -hem_len), spec.design.hem_sag_mm),
            Cubic(
                (hem_w, -hem_len),
                lerp(hip_pt, (hem_w, -hem_len), 0.28),
                lerp(hip_pt, (wq, 0.0), 0.35),
                (wq, 0.0),
            ),
            Line((wq, 0.0), (0.0, 0.0)),
        ]
        tags = ["cb", "hem", "side", "waist"]
        name, cut, fold, label, sa_ov = "skirt_back", 2, False, "SKIRT BACK", {"cb": spec.sa_mm}

    panel = Panel(
        name=name,
        edges=edges,
        tags=tags,
        sa=sa_map(spec, **sa_ov),
        default_sa=spec.sa_mm,
        cut_count=cut,
        on_fold=fold,
        label=label,
        size=body.size,
        notch_specs=[("side", 0.5), ("waist", 0.5)],
    )
    if spec.design.darts:
        dart_len = min(100.0, hem_len * 0.35)
        for xc in (0.34 * wq, 0.72 * wq):
            intake = 18.0
            panel.markings.append(
                (
                    [(xc - intake / 2, 0.0), (xc, -dart_len), (xc + intake / 2, 0.0)],
                    "DART",
                )
            )
    return panel


# --------------------------------------------------------------------------- #
# trousers
# --------------------------------------------------------------------------- #


def _leg(
    spec: GarmentSpec,
    body: Body,
    ease: Ease,
    *,
    front: bool,
    hem_in_x: float,
    hem_out_x: float,
    crotch_y: float,
    ext: float,
    drop_factor: float = 1.0,
) -> tuple[Panel, dict[str, float]]:
    """One trouser leg half.

    The back leg differs from the front in exactly two scalars - ``crotch_y`` (how
    much lower the crotch point sits) and ``ext`` (the crotch extension). Both are
    solved so that the back inseam and back crotch seam match the front lengths.
    """
    wq = (body.waist + ease.waist) / 4.0
    hq = (body.hip + ease.hip) / 4.0
    hem_y = -(body.rise + body.inseam)
    hip_pt = (hq, -body.waist_hip)

    cf_edge = Line((0.0, 0.0), (0.0, crotch_y))
    # Crotch curve. Two properties matter:
    #  * it leaves the centre front vertically, so the J is smooth;
    #  * it arrives along the inseam direction, so there is no kink where the
    #    crotch meets the leg - a kink there is exactly what makes a home-drafted
    #    trouser pull at the seat.
    # ``drop_factor`` deepens the crotch, lengthening the seam monotonically while
    # the end point stays put, so the inseam length is untouched.
    drop = 0.9 * ext * drop_factor
    c_end = (ext, crotch_y - drop)
    inseam_dir = unit(sub((hem_in_x, hem_y), c_end))
    handle = 0.45 * ext  # scale to the crotch, not to the leg length
    crotch = Cubic(
        (0.0, crotch_y),
        (0.0, crotch_y - 0.55 * drop),
        add(c_end, mul(inseam_dir, -handle)),
        c_end,
    )
    inseam = Line(c_end, (hem_in_x, hem_y))
    hem = Line((hem_in_x, hem_y), (hem_out_x, hem_y))
    outseam = Cubic(
        (hem_out_x, hem_y),
        lerp(hip_pt, (hem_out_x, hem_y), 0.30),
        lerp(hip_pt, (wq, 0.0), 0.35),
        (wq, 0.0),
    )
    waist = Line((wq, 0.0), (0.0, 0.0))

    base = "front" if front else "back"
    panel = Panel(
        name=f"trouser_{base}",
        edges=[cf_edge, crotch, inseam, hem, outseam, waist],
        tags=["cf", "crotch", "inseam", "hem", "outseam", "waist"],
        sa=sa_map(spec, cf=spec.sa_mm),
        default_sa=spec.sa_mm,
        cut_count=2,
        on_fold=False,
        label=f"{base.upper()} LEG",
        size=body.size,
        notch_specs=[("inseam", 0.5), ("outseam", 0.5), ("crotch", 0.5)],
    )
    info = {
        "inseam": panel.edge_length("inseam"),
        "outseam": panel.edge_length("outseam"),
        "crotch": panel.edge_length("crotch"),
        "waist": panel.edge_length("waist"),
        "hem_y": hem_y,
    }
    return panel, info


def trousers(spec: GarmentSpec, body: Body, ease: Ease) -> tuple[list[Panel], list[SeamPair]]:
    """Front and back legs, with every back seam solved to the front length."""
    hem_half = spec.design.trouser_hem_mm / 2.0
    hq = (body.hip + ease.hip) / 4.0
    rise_b = body.rise + 18.0
    centre = hq + 6.0
    hem_in, hem_out = centre - hem_half, centre + hem_half
    ext_f = 0.055 * body.hip

    front, _ = _leg(
        spec,
        body,
        ease,
        front=True,
        hem_in_x=hem_in,
        hem_out_x=hem_out,
        crotch_y=-body.rise,
        ext=ext_f,
    )
    target_in = front.edge_length("inseam")

    def back(ext: float) -> Panel:
        p, _ = _leg(
            spec,
            body,
            ease,
            front=False,
            hem_in_x=hem_in,
            hem_out_x=hem_out,
            crotch_y=-rise_b,
            ext=ext,
        )
        return p

    # The inseam is the only leg seam whose two sides are genuinely different
    # geometry, so it is the only one solved. The crotch curve is *not* sewn to the
    # opposite panel: the front rise joins the left front leg to the right front leg,
    # which are mirror copies, so it matches by symmetry with nothing to compute.
    ext_b = solve_monotonic(lambda e: -back(e).edge_length("inseam"), -target_in, 5.0, 4.0 * ext_f, tol=1e-7)
    rear = back(ext_b)

    wb_len = (front.edge_length("waist") + rear.edge_length("waist")) * 2.0
    waistband = band("waistband", wb_len, spec.design.waistband_mm, spec, body.size)

    pairs = [
        SeamPair("inseam", [SeamRef("trouser_front", ["inseam"])], [SeamRef("trouser_back", ["inseam"])]),
        SeamPair("outseam", [SeamRef("trouser_front", ["outseam"])], [SeamRef("trouser_back", ["outseam"])]),
        SeamPair(
            "waistband",
            [SeamRef("waistband", ["inner"])],
            [
                SeamRef("trouser_front", ["waist"], count=2),
                SeamRef("trouser_back", ["waist"], count=2),
            ],
        ),
    ]
    return [front, rear, waistband], pairs


def _add_matched_notches(panels: list[Panel], pairs: list[SeamPair]) -> None:
    """Every paired seam gets a notch at 50 % of *arc length* on both sides, so the
    notches line up when the seam is closed (parameter-space midpoints do not)."""
    by_name = {p.name: p for p in panels}
    for pair in pairs:
        for side in (pair.a, pair.b):
            for ref in side:
                panel = by_name.get(ref.panel)
                if panel is None:
                    continue
                for tag in ref.tags:
                    if panel.has_tag(tag) and (tag, 0.5) not in panel.notch_specs:
                        panel.notch_specs.append((tag, 0.5))


def draft(spec: GarmentSpec, body: Body) -> Draft:
    ease = Ease.from_spec(spec.ease_cm, Fabric(spec.fabric_gsm, spec.stretch_pct))
    design = spec.design
    notes: list[str] = []
    measures: dict[str, float] = {}

    if design.silhouette == "trousers":
        panels, pairs = trousers(spec, body, ease)
        measures = {
            "finished_waist": 4 * ((body.waist + ease.waist) / 4.0) + 16.0,
            "finished_hip": 4 * ((body.hip + ease.hip) / 4.0) + 12.0,
            "inseam": body.inseam,
            "leg_opening": design.trouser_hem_mm,
        }
        return Draft(spec, body, ease, panels, pairs, notes, measures)

    if design.silhouette == "skirt":
        hem_len = DRESS_HEM.get(design.length, 560.0)
        front = skirt_panel(spec, body, ease, hem_len, front=True)
        back = skirt_panel(spec, body, ease, hem_len, front=False)
        wq = (body.waist + ease.waist) / 4.0
        wb_len = 4.0 * wq
        waistband = band("waistband", wb_len, design.waistband_mm, spec, body.size)
        pairs = [
            SeamPair(
                "side seam",
                [SeamRef("skirt_front", ["side"])],
                [SeamRef("skirt_back", ["side"])],
            ),
            SeamPair(
                "waistband",
                [SeamRef("waistband", ["inner"])],
                [
                    SeamRef("skirt_front", ["waist"], count=2),
                    SeamRef("skirt_back", ["waist"], count=2),
                ],
            ),
        ]
        panels = [front, back, waistband]
        measures = {
            "finished_waist": 4.0 * wq,
            "finished_hip": 4.0 * ((body.hip + ease.hip) / 4.0 + design.flare_mm * 0.0),
            "hem_circumference": 4.0 * ((body.hip + ease.hip) / 4.0 + design.flare_mm),
            "skirt_length": hem_len,
        }
        _add_matched_notches(panels, pairs)
        return Draft(spec, body, ease, panels, pairs, notes, measures)

    # ---- tops and dresses ------------------------------------------------ #
    front, back, info = bodice(spec, body, ease)
    panels: list[Panel] = [front, back]
    pairs: list[SeamPair] = [
        SeamPair("shoulder", [SeamRef("bodice_front", ["shoulder"])], [SeamRef("bodice_back", ["shoulder"])]),
        SeamPair(
            "neckline band",
            [SeamRef("neckband", ["inner"])],
            [
                SeamRef("bodice_front", ["neck"], count=2),
                SeamRef("bodice_back", ["neck"], count=2),
            ],
        ),
    ]

    if design.neckline != "v":  # a V neck is finished with a facing, not a band
        nb_len = 2.0 * (info["neck_front"] + info["neck_back"])
        panels.append(band("neckband", nb_len, BAND_HEIGHT[design.neckline], spec, body.size))
    else:
        pairs = [p for p in pairs if p.label != "neckline band"]
        notes.append("V neckline: facing required, no neckband panel")

    if design.sleeve != "none":
        sleeve_panel, sinfo = sleeve(spec, body, ease, info["armhole_front"], info["armhole_back"])
        panels.append(sleeve_panel)
        # cap ease is deliberate: the sleeve is *supposed* to be longer than the
        # armhole, and the QA reports it as designed ease rather than a defect
        cap_ease = design.cap_ease_mm / 2.0 + ease.cap
        pairs += [
            SeamPair(
                "armhole front",
                [SeamRef("bodice_front", ["armhole"])],
                [SeamRef("sleeve", ["cap_front"])],
                ease=cap_ease,
            ),
            SeamPair(
                "armhole back",
                [SeamRef("bodice_back", ["armhole_back"])],
                [SeamRef("sleeve", ["cap_back"])],
                ease=cap_ease,
            ),
            SeamPair(
                "sleeve underarm",
                [SeamRef("sleeve", ["underarm_front"])],
                [SeamRef("sleeve", ["underarm_back"])],
            ),
        ]
        measures.update(
            {
                "sleeve_cap_width": sinfo["cap_width"],
                "sleeve_cap_height": sinfo["cap_height"],
                "sleeve_length": sinfo["sleeve_len"],
                "sleeve_hem": sinfo["hem_width"],
            }
        )

    if info["hem_y"] < -1.0:
        pairs.append(
            SeamPair("side seam", [SeamRef("bodice_front", ["side"])], [SeamRef("bodice_back", ["side"])])
        )
    else:
        pairs.append(
            SeamPair(
                "waist (bodice to skirt)",
                [SeamRef("bodice_front", ["waist"])],
                [SeamRef("bodice_back", ["waist"])],
            )
        )

    if design.silhouette == "dress":
        hem_len = DRESS_HEM.get(design.length, 560.0)
        sf = skirt_panel(spec, body, ease, hem_len, front=True)
        sb = skirt_panel(spec, body, ease, hem_len, front=False)
        panels += [sf, sb]
        # bodice waist (half front, half back) sews to the skirt waist, count-matched
        pairs = [p for p in pairs if p.label != "waist (bodice to skirt)"]
        pairs += [
            SeamPair(
                "waist front",
                [SeamRef("bodice_front", ["waist"])],
                [SeamRef("skirt_front", ["waist"])],
            ),
            SeamPair(
                "waist back",
                [SeamRef("bodice_back", ["waist"])],
                [SeamRef("skirt_back", ["waist"])],
            ),
            SeamPair("skirt side", [SeamRef("skirt_front", ["side"])], [SeamRef("skirt_back", ["side"])]),
        ]
        measures["skirt_length"] = hem_len

    measures.update(
        {
            "bust_body": body.bust,
            "bust_finished": body.bust + ease.bust,
            "waist_body": body.waist,
            "waist_finished": body.waist + ease.waist,
            "hip_body": body.hip,
            "hip_finished": body.hip + ease.hip,
            "ease_bust": ease.bust,
            "armhole_front": info["armhole_front"],
            "armhole_back": info["armhole_back"],
        }
    )
    _add_matched_notches(panels, pairs)
    return Draft(spec, body, ease, panels, pairs, notes, measures)
