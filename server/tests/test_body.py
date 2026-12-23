"""The body and the tape measure: typical people must come out typical, sizes must fit."""

import numpy as np
import pytest

from fitme.body import sizes
from fitme.body.solve import from_measurements, measurer

# Averages of the 1,986 women and 4,082 men in the ANSUR II survey: what is typed, what must follow.
# "shoulders" is the straight line between the shoulder tips.
SURVEY = {
    "female": ({"stature": 1.628, "mass": 67.8, "chest": 0.947, "hip": 1.021},
               {"neck": 0.330, "thigh": 0.616, "calf": 0.373, "ankle": 0.216, "wrist": 0.155,
                "sleeve": 0.544, "inseam": 0.782, "shoulders": 0.365, "head": 0.561}),
    "male": ({"stature": 1.756, "mass": 85.5, "chest": 1.059, "hip": 1.020},
             {"neck": 0.398, "thigh": 0.625, "calf": 0.392, "ankle": 0.229, "wrist": 0.176,
              "sleeve": 0.593, "inseam": 0.846, "shoulders": 0.416, "head": 0.574}),
}


def tape(body) -> dict[str, float]:
    m, v = measurer(), body.vertices
    a, b = m.shoulder_tips(v)
    return m.measure(v, body.heads) | {"head": m.head(v, body.heads),
                                       "shoulders": float(np.linalg.norm(a - b))}


@pytest.mark.parametrize("sex", SURVEY)
def test_average_adult_is_average_everywhere(sex):
    typed, expected = SURVEY[sex]
    got = tape(from_measurements(sex, 29, typed, max_iter=25))
    for k, x in typed.items():
        assert got[k] == pytest.approx(x, abs=0.5 if k == "mass" else 0.002), k
    for k, x in expected.items():
        assert got[k] == pytest.approx(x, abs=0.02), k


@pytest.mark.parametrize(("sex", "age", "height", "weight", "head", "chest", "waist"), [
    ("male", 0.25, 0.614, 6.4, 0.405, 0.43, 0.43),
    ("female", 1.25, 0.775, 9.6, 0.457, 0.48, 0.48),
    ("male", 3.5, 0.999, 15.3, 0.499, 0.55, 0.53),
    ("female", 6, 1.135, 18.7, 0.504, 0.60, 0.56),
    ("male", 12, 1.484, 39.0, 0.543, 0.76, 0.68),
])
def test_child_of_typical_height_is_typical(sex, age, height, weight, head, chest, waist):
    """A child is not a small adult. Only the height is given here."""
    got = tape(from_measurements(sex, age, {"stature": height}, max_iter=25))
    assert got["mass"] == pytest.approx(weight, rel=0.08)
    assert got["head"] == pytest.approx(head, abs=0.01)
    assert got["chest"] == pytest.approx(chest, abs=0.015)
    assert got["waist"] == pytest.approx(waist, abs=0.015)


def test_shoulder_tape_is_longer_than_the_straight_line_but_not_much():
    typed, _ = SURVEY["female"]
    got = tape(from_measurements("female", 29, typed))
    assert 1.0 < got["shoulder_width"] / got["shoulders"] < 1.15


@pytest.mark.parametrize("sex", ["female", "male"])
@pytest.mark.parametrize("group", sizes.GROUPS)
def test_every_size_fits_its_own_mannequin(group, sex):
    chart = sizes.default_chart(group, sex)
    heights = [row.stature for row in chart.rows]
    assert heights == sorted(heights)
    for row in chart.rows:
        got = tape(sizes.mannequin(group, sex, row.tier))
        assert got["stature"] == pytest.approx(row.stature, abs=0.002)
        for category in ("top", "bottom", "dress"):
            assert sizes.pick(got, chart, category).tier == row.tier, (row.tier, category)


def test_size_goes_up_when_one_measurement_needs_it():
    chart = sizes.default_chart("young_adults", "female")
    shopper = {"chest": 0.86, "waist": 0.70, "hip": 0.97}  # S, S and M
    assert sizes.pick(shopper, chart, "top").tier == "S"
    dress = sizes.pick(shopper, chart, "dress")
    assert (dress.tier, dress.decided_by) == ("M", "hip")
    assert not sizes.pick(shopper | {"chest": 1.40}, chart, "top").inside


# ------------------------------------------------------------------ the ramp walk
# The walk must be age-appropriate, sex-specific, and biomechanically sound: the
# chest works against the hips, the head stays level, and no two steps are identical.

def _walk_probe(gait, n=48):
    """Over one cycle: crown height, chest yaw, head world rotation, hip yaw."""
    from fitme.body.pose import skin, transforms

    zs, chest_yaw, head_rot, hip_yaw = [], [], [], []
    for i in range(n):
        pose, root = gait.pose(gait.period * i / n)
        q, p = transforms(gait.body, pose, root)
        zs.append(skin(gait.body, q, p)[:, 2].max())
        for name, store in (("spine01", chest_yaw), ("root", hip_yaw), ("head", head_rot)):
            r = q[gait.body.bones.index(name)]
            store.append(np.degrees(np.arctan2(r[1, 0], r[0, 0]))
                         if name != "head" else
                         np.degrees(np.arccos(np.clip((np.trace(r) - 1) / 2, -1, 1))))
    return np.array(zs), np.array(chest_yaw), np.array(head_rot), np.array(hip_yaw)


def test_auto_preset_follows_the_age_band():
    """A 70-year-old does not stride like a 25-year-old — the preset follows the age."""
    from fitme.body.gait import Gait

    young = sizes.mannequin("young_adults", "female", "M")
    old = sizes.mannequin("seniors", "female", "M")
    kid = sizes.mannequin("kids", "female", "M")
    assert Gait(young, "auto", 24).preset == "ramp_walk"
    assert Gait(old, "auto", 24).preset == "senior_walk"
    assert Gait(kid, "auto", 24).preset == "child_walk"


def test_female_and_male_walk_the_same_runway_differently():
    """The same preset, two presentations: the female walk carries more hip and a
    quieter arm, the male walk a squarer hip and a stronger arm swing."""
    from fitme.body.gait import Gait

    f = Gait(sizes.mannequin("young_adults", "female", "M"), "ramp_walk", 24)
    m = Gait(sizes.mannequin("young_adults", "male", "M"), "ramp_walk", 24)
    assert f.style.sway > m.style.sway          # the catwalk hip line
    assert f.style.arms < m.style.arms          # a quieter arm carriage
    assert f.style.base < m.style.base          # a narrower track
    _, f_chest, _, f_hip = _walk_probe(f)
    _, m_chest, _, m_hip = _walk_probe(m)
    assert np.ptp(f_hip) > np.ptp(m_hip)        # the difference is in the motion too


def test_the_chest_counter_rotates_against_the_hips():
    """Shoulder and hip turn against each other, as in every real human walk."""
    from fitme.body.gait import Gait

    g = Gait(sizes.mannequin("young_adults", "female", "M"), "ramp_walk", 24)
    _, chest_yaw, _, hip_yaw = _walk_probe(g)
    hip = hip_yaw - hip_yaw.mean()
    chest = chest_yaw - chest_yaw.mean()
    assert np.corrcoef(hip, chest)[0, 1] < -0.5   # opposite phase, clearly


def test_the_head_stays_level_while_the_chest_turns():
    """The gaze is the steadiest thing in the frame — runway technique."""
    from fitme.body.gait import Gait

    g = Gait(sizes.mannequin("young_adults", "female", "M"), "ramp_walk", 24)
    _, chest_yaw, head_rot, _ = _walk_probe(g)
    assert np.ptp(head_rot) < np.ptp(chest_yaw) * 0.25


def test_a_lifted_chest_raises_the_crown():
    """Posture is real geometry, not a label: the chest lift shows in the height."""
    from fitme.body.gait import Gait, STYLES, Style, adapted

    body = sizes.mannequin("young_adults", "female", "M")
    lifted = Gait(body, "ramp_walk", 24, style=adapted(STYLES["ramp_walk"], "female"))
    flat = Style(**{**STYLES["ramp_walk"].__dict__, "posture": 0.0})
    flat_g = Gait(body, "custom", 24, style=adapted(flat, "female"))
    z_lifted, *_ = _walk_probe(lifted)
    z_flat, *_ = _walk_probe(flat_g)
    assert z_lifted.mean() > z_flat.mean()


def test_no_two_steps_are_identical_but_they_repeat_smoothly():
    """A perfectly periodic walk reads robotic; a chaotic one breaks the cloth sim.
    The pose is deterministic, and one period later it is close but not the same."""
    from fitme.body.gait import Gait

    g = Gait(sizes.mannequin("young_adults", "female", "M"), "ramp_walk", 24)
    t = 3.3
    a, root_a = g.pose(t)
    b, _ = g.pose(t)                                # deterministic
    c, _ = g.pose(t + g.period)                    # one step later
    same = max(np.abs(a[k] - b[k]).max() for k in a)
    drift = max(np.abs(a[k] - c[k]).max() for k in a)
    assert same < 1e-9
    assert 1e-5 < drift < 0.05                     # different, but the same walk


def test_walk_type_names_sex_age_and_preset():
    """The reusable walk identity: what the Assets tab will list and reuse."""
    from fitme.body.gait import walk_type

    f = sizes.mannequin("young_adults", "female", "M")
    m = sizes.mannequin("middle_aged", "male", "M")
    assert walk_type(f) == "female_young_adults_ramp_walk"
    assert walk_type(m) == "male_middle_aged_ramp_walk"
