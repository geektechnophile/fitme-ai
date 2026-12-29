"""The core promise: paired seams are equal by construction, on every block."""

from __future__ import annotations

import pytest

from pattern.drafter.blocks import draft
from pattern.drafter.measure import all_avatars, body
from pattern.drafter.qa import check_seams, run_qa

from .conftest import make_spec


def _net(pair, panels):
    a = sum(panels[r.panel].length_of(r.tags) * r.count for r in pair.a)
    b = sum(panels[r.panel].length_of(r.tags) * r.count for r in pair.b)
    return (b - a) - pair.ease


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(design={"silhouette": "top"}),
        dict(neckline="v", sleeve="long", length="tunic", design={"silhouette": "top"}),
        dict(neckline="square", sleeve="elbow", design={"silhouette": "top", "hem_sag_mm": 8}),
        dict(neckline="scoop", sleeve="cap", length="midi", design={"silhouette": "dress", "flare_mm": 90}),
        dict(
            neckline="collar", sleeve="long", length="maxi", design={"silhouette": "dress", "hem_sag_mm": 30}
        ),
        dict(sleeve="none", length="knee", design={"silhouette": "skirt", "flare_mm": 120}),
        dict(sleeve="none", length="ankle", design={"silhouette": "trousers", "trouser_hem_mm": 260}),
    ],
)
def test_every_pair_matches_to_machine_precision(kwargs):
    spec = make_spec(**kwargs)
    d = draft(spec, body(spec.avatar))
    panels = d.by_name()
    assert d.pairs, "a garment with no seams is a bug, not a design"
    for pair in d.pairs:
        net = _net(pair, panels)
        assert abs(net) < 1e-6, f"{pair.label}: {net:+.9f} mm"


@pytest.mark.parametrize("avatar", ["male-s", "male-l", "female-s", "female-l"])
def test_seams_match_for_every_avatar(avatar):
    spec = make_spec(gender=avatar.split("-")[0], avatar=avatar, design={"silhouette": "top"})
    d = draft(spec, body(avatar))
    panels = d.by_name()
    worst = max(abs(_net(p, panels)) for p in d.pairs)
    assert worst < 1e-6


def test_flattened_measurement_agrees_with_analytic():
    """Seam QA must not be an artefact of curve flattening."""
    spec = make_spec(neckline="scoop", sleeve="cap", design={"silhouette": "top"})
    d = draft(spec, body(spec.avatar))
    for check in check_seams(d):
        assert check.flat_gap < 0.05, f"{check.label}: flattening gap {check.flat_gap}"


def test_cap_ease_is_reported_as_designed_ease():
    spec = make_spec(sleeve="long", design={"silhouette": "top", "cap_ease_mm": 10.0})
    d = draft(spec, body(spec.avatar))
    armholes = [p for p in d.pairs if p.label.startswith("armhole")]
    assert armholes
    for pair in armholes:
        assert pair.ease > 0.0
    report = run_qa(d)
    for seam in report.seams:
        if seam.label.startswith("armhole"):
            assert seam.verdict == "PASS"
            assert seam.net_mm == pytest.approx(0.0, abs=1e-6)


def test_shoulder_and_side_seams_share_endpoints():
    """The primitives that make it exact: identical coordinates on both panels."""
    spec = make_spec(design={"silhouette": "top"})
    d = draft(spec, body(spec.avatar))
    front, back = d.panel("bodice_front"), d.panel("bodice_back")
    f_shoulder = next(e for e, t in zip(front.edges, front.tags, strict=True) if t == "shoulder")
    b_shoulder = next(e for e, t in zip(back.edges, back.tags, strict=True) if t == "shoulder")
    assert f_shoulder.p0 == b_shoulder.p0
    assert f_shoulder.p1 == b_shoulder.p1


def test_waistband_matches_the_sum_of_both_waists():
    spec = make_spec(sleeve="none", length="knee", design={"silhouette": "skirt"})
    d = draft(spec, body(spec.avatar))
    band = d.panel("waistband")
    wq = (body(spec.avatar).waist + d.ease.waist) / 4.0
    assert band.edge_length("inner") == pytest.approx(4.0 * wq, abs=1e-6)


def test_all_avatar_profiles_are_complete():
    for av in all_avatars():
        assert av.bust > av.waist
        assert av.hip > av.waist
        assert av.nape_waist > 300
        assert av.rise > 150
