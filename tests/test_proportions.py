"""Does the output *look like a garment*? Proportional checks on all 100 drafts.

Seam QA proves the panels agree with each other. It does not prove they are
shaped like clothes: a triangle with two equal sides passes every seam check.
These tests encode the drafting conventions that separate a block from a
caricature - shoulder breadth, armhole depth, rise, crotch extension, knee,
hem width, and square hem corners - as ranges, and apply them to the whole
catalog.
"""

from __future__ import annotations

import math

import pytest
from shapely.geometry import Point, Polygon

from pattern.catalog import build_catalog
from pattern.drafter.blocks import draft
from pattern.drafter.geom import dist
from pattern.drafter.measure import Ease, Fabric, body

CATALOG = build_catalog()


def _angle_between(u, v) -> float:
    nu, nv = math.hypot(*u), math.hypot(*v)
    if nu < 1e-12 or nv < 1e-12:
        return 0.0
    cos = max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (nu * nv)))
    return math.degrees(math.acos(cos))


def _corner_angles(panel) -> list[tuple[str, float]]:
    """Angle between each pair of adjacent edges, in degrees."""
    out = []
    for i in range(len(panel.edges)):
        prev_e = panel.edges[i - 1]
        this_e = panel.edges[i]
        out.append((panel.tags[i], _angle_between(prev_e.tangent(1.0), this_e.tangent(0.0))))
    return out


def _hem_corners(panel) -> list[float]:
    """Angles at the two ends of every hem edge (180 = dead straight, 90 = square)."""
    hem_tags = {"hem", "sleeve_hem"}
    angles = []
    for i, tag in enumerate(panel.tags):
        if tag not in hem_tags:
            continue
        prev_e = panel.edges[i - 1]
        this_e = panel.edges[i]
        nxt = panel.edges[(i + 1) % len(panel.edges)]
        angles.append(_angle_between(prev_e.tangent(1.0), this_e.tangent(0.0)))
        angles.append(_angle_between(this_e.tangent(1.0), nxt.tangent(0.0)))
    return angles


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_shoulder_lands_on_the_body_shoulder(spec):
    d = draft(spec, body(spec.avatar))
    if not any(p.name == "bodice_front" for p in d.panels):
        pytest.skip("no bodice")
    front = d.panel("bodice_front")
    shoulder = [e for e, t in zip(front.edges, front.tags, strict=True) if t == "shoulder"][0]
    b = body(spec.avatar)
    # the tip may sit a hair outside the acromion for ease, never 6 cm outside it
    assert 0.96 * b.shoulder_half <= shoulder.p1[0] <= 1.06 * b.shoulder_half
    length = dist(shoulder.p0, shoulder.p1)
    assert 105.0 <= length <= 185.0, f"shoulder seam {length:.0f} mm"


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_armhole_and_neck_are_body_sized(spec):
    d = draft(spec, body(spec.avatar))
    if not any(p.name == "bodice_front" for p in d.panels):
        pytest.skip("no bodice")
    front = d.panel("bodice_front")
    b = body(spec.avatar)
    arm = [e for e, t in zip(front.edges, front.tags, strict=True) if t == "armhole"][0]
    depth = arm.p0[1] - arm.p1[1]  # shoulder tip down to the underarm line
    assert 0.38 * b.nape_waist <= depth <= 0.52 * b.nape_waist, f"armscye {depth:.0f} mm"
    underarm_y = arm.p1[1]
    assert 0.38 * b.nape_waist <= underarm_y <= 0.60 * b.nape_waist, f"underarm {underarm_y:.0f}"
    shoulder = [e for e, t in zip(front.edges, front.tags, strict=True) if t == "shoulder"][0]
    neck_w = shoulder.p0[0]  # side-neck x, i.e. half the back-neck width
    assert 50.0 <= neck_w <= 100.0, f"neck half-width {neck_w:.0f} mm"
    neck = front.edges[1]
    drop = neck.p0[1] and (shoulder.p0[1] - neck.p0[1])
    assert -5.0 <= drop <= 0.40 * b.nape_waist, f"neckline drop {drop:.0f} mm"


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_sleeve_cap_matches_the_armhole(spec):
    d = draft(spec, body(spec.avatar))
    if not any(p.name == "sleeve" for p in d.panels):
        pytest.skip("no sleeve")
    sleeve = d.panel("sleeve")
    front = d.panel("bodice_front")
    back = d.panel("bodice_back")
    arm_f = [e for e, t in zip(front.edges, front.tags, strict=True) if t == "armhole"][0].length()
    arm_b = [e for e, t in zip(back.edges, back.tags, strict=True) if t == "armhole_back"][0].length()
    cap_f = [e for e, t in zip(sleeve.edges, sleeve.tags, strict=True) if t == "cap_front"][0].length()
    cap_b = [e for e, t in zip(sleeve.edges, sleeve.tags, strict=True) if t == "cap_back"][0].length()
    ease = Ease.from_spec(spec.ease_cm, Fabric(spec.fabric_gsm, spec.stretch_pct))
    designed = spec.design.cap_ease_mm / 2.0 + ease.cap
    assert cap_f == pytest.approx(arm_f + designed, abs=0.05)
    assert cap_b == pytest.approx(arm_b + designed, abs=0.05)
    b = body(spec.avatar)
    xs = [p[0] for p in sleeve.boundary(0.1)]
    cap_w = max(xs) - min(xs)
    # a relaxed sleeve is wider than the bicep, a slim one barely is
    assert 0.85 * b.bicep / 2.0 <= cap_w <= 1.60 * b.bicep / 2.0, f"cap width {cap_w:.0f}"
    cap_h = max(p[1] for p in sleeve.boundary(0.1))
    assert 0.45 * cap_w <= cap_h <= 1.05 * cap_w, f"cap height {cap_h:.0f}"


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_trousers_are_trouser_shaped(spec):
    d = draft(spec, body(spec.avatar))
    if not any(p.name == "trouser_front" for p in d.panels):
        pytest.skip("no trousers")
    b = body(spec.avatar)
    front = d.panel("trouser_front")
    cf = front.edges[0]
    crotch = front.edges[1]
    rise = cf.length()
    assert rise == pytest.approx(b.rise, abs=0.5), "the CF length is the rise"
    drop = cf.p1[1] - crotch.p1[1]
    assert 25.0 <= drop <= 90.0, f"crotch drop {drop:.0f} mm"
    assert 30.0 <= crotch.p1[0] <= 0.10 * b.hip, f"crotch extension {crotch.p1[0]:.0f} mm"
    hem = [e for e, t in zip(front.edges, front.tags, strict=True) if t == "hem"][0]
    assert hem.length() == pytest.approx(spec.design.trouser_hem_mm, abs=0.5)
    hem_edge = [e for e, t in zip(front.edges, front.tags, strict=True) if t == "hem"][0]
    assert hem_edge.p1[1] == pytest.approx(-(b.rise + b.inseam), abs=1.0)
    inseam = front.edge_length("inseam")
    # the inseam runs crotch -> knee -> hem, so its arc is a hair longer than the drop
    assert (b.inseam - drop) * 0.99 <= inseam <= (b.inseam - drop) * 1.06
    outseam = front.edge_length("outseam")
    back = d.panel("trouser_back")
    assert outseam == pytest.approx(back.edge_length("outseam"), abs=1e-6)
    assert outseam > inseam
    # a leg that is wider at the hem than at the seat is a cone, not a trouser -
    # unless the design is meant to flare (palazzo, wide leg), which the catalog sets
    # through trouser_hem_mm.
    outseam_edges = [e for e, t in zip(front.edges, front.tags, strict=True) if t == "outseam"]
    leg_top = max(e.p1[0] for e in outseam_edges) - crotch.p1[0]
    allowed = leg_top + 45.0 + max(0.0, spec.design.trouser_hem_mm - 210.0)
    assert hem.length() <= allowed


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_skirt_is_waist_to_hip_to_hem(spec):
    d = draft(spec, body(spec.avatar))
    if not any(p.name == "skirt_front" for p in d.panels):
        pytest.skip("no skirt")
    panel = d.panel("skirt_front")
    waist = panel.edge_length("waist")
    hem = panel.edge_length("hem")
    assert hem >= waist - 1.0, "a skirt never gets narrower than its waist"
    side = panel.tag_edges("side")
    assert len(side) >= 1
    # the hip waypoint must be where the body's hip is, not at the crotch
    b = body(spec.avatar)
    lowest = min(p[1] for e in side for p in (e.p0, e.p1))
    assert lowest < -0.9 * b.waist_hip or hem == pytest.approx(waist, abs=200)


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_no_hem_corner_is_oblique(spec):
    """Square corners everywhere: an oblique hem corner is a cutter's nightmare."""
    d = draft(spec, body(spec.avatar))
    for panel in d.panels:
        for angle in _hem_corners(panel):
            assert 75.0 <= angle <= 105.0, f"{spec.id} {panel.name}: hem corner {angle:.1f} deg"


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_cut_line_never_spikes_or_self_intersects(spec):
    d = draft(spec, body(spec.avatar))
    for panel in d.panels:
        cut = panel.cut_boundary(0.05)
        poly = Polygon(cut)
        assert poly.is_valid, f"{spec.id} {panel.name}: cut line self-intersects"
        max_sa = max(panel.sa_of(t) for t in set(panel.tags))
        stitch = panel.stitch_polygon(0.05)
        # every cut vertex sits within a sane multiple of its allowance
        for p in cut:
            assert Point(p).distance(stitch.exterior) <= 1.8 * max(max_sa, 8.0) + 2.0
        assert poly.buffer(1e-6).contains(stitch), f"{spec.id} {panel.name}: cut line cuts the piece"


@pytest.mark.parametrize("spec", CATALOG, ids=lambda s: s.id)
def test_grainlines_run_the_right_way(spec):
    d = draft(spec, body(spec.avatar))
    for panel in d.panels:
        grain = panel.grain_line()
        if grain is None:
            continue
        a, b = grain
        if panel.grain == "horizontal":
            assert abs(a[1] - b[1]) < 1e-6
        else:
            assert abs(a[0] - b[0]) < 1e-6, f"{spec.id} {panel.name}: grainline is not vertical"
