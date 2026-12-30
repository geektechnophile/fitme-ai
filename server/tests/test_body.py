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
    """The owner's eight categories by sex and age — and past 68 the adult walk is
    seniorised, so a 70-year-old still does not stride like a 25-year-old."""
    from fitme.body.gait import Gait

    young = sizes.mannequin("young_adults", "female", "M")
    old = sizes.mannequin("seniors", "female", "M")
    kid = sizes.mannequin("kids", "female", "M")
    assert Gait(young, "auto", 24).preset == "adult_female_walk"
    assert Gait(old, "auto", 24).preset == "senior_walk"
    assert Gait(kid, "auto", 24).preset == "kids_girl_walk"
    # the seniorised walk is the adult category, taken shorter and gentler
    from fitme.body.gait import STYLES

    adult = Gait(young, "auto", 24).style
    senior = Gait(old, "auto", 24).style
    assert senior.step < adult.step and senior.tempo < adult.tempo
    assert senior.variance < adult.variance and senior.turn_speed <= 0.7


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
    """The reusable walk identity: the owner's eight categories, by sex and age."""
    from fitme.body.gait import walk_type

    f = sizes.mannequin("young_adults", "female", "M")
    m = sizes.mannequin("middle_aged", "male", "M")
    girl = sizes.mannequin("kids", "female", "M")
    baby = sizes.mannequin("infant_toddler", "male", "M")   # a nine-month-old
    assert walk_type(f) == "adult_female"
    assert walk_type(m) == "adult_male"
    assert walk_type(girl) == "kids_girl"
    assert walk_type(baby) == "infant_unisex"


def test_the_eight_categories_map_from_sex_and_age():
    """Every person lands in exactly one of the owner's eight walk categories."""
    from fitme.rampwalk import category_for, walk_catalogue

    assert category_for("female", 0.8) == "infant_unisex"
    assert category_for("male", 2.0) == "toddler_unisex"
    assert category_for("female", 9) == "kids_girl"
    assert category_for("male", 9) == "kids_boy"
    assert category_for("female", 16) == "teens_female"
    assert category_for("male", 16) == "young_men_male"   # no 'Teens (Male)' in the spec
    assert category_for("male", 25) == "young_men_male"
    assert category_for("female", 25) == "adult_female"
    assert category_for("male", 45) == "adult_male"
    assert category_for("female", 70) == "adult_female"   # seniors take the adult category
    # the owner's eight lead the catalogue; the six Dress.abc reference walks follow
    assert [w["type_id"] for w in walk_catalogue()][:8] == [
        "infant_unisex", "toddler_unisex", "kids_girl", "kids_boy",
        "teens_female", "young_men_male", "adult_female", "adult_male"]
    assert [w["type_id"] for w in walk_catalogue()][8:] == [
        "ref_kid_female", "ref_kid_male", "ref_teen_female", "ref_teen_male",
        "ref_adult_female", "ref_adult_male"]


def test_each_category_walks_the_way_the_spec_says():
    """The owner's motion lines are concrete style values, per category."""
    from fitme.body.gait import Gait, STYLES

    s = STYLES
    # infant: short rapid unsteady steps, wide stance, arms high and out, head bobbing
    assert s["infant_walk"].step < 0.20 and s["infant_walk"].tempo > 1.4
    assert s["infant_walk"].base > 0.06 and s["infant_walk"].arm_raise > 30
    assert s["infant_walk"].head_bob > 0 and s["infant_walk"].unsteady > 1
    assert s["infant_walk"].counter < 0.5
    # toddler: bouncy, flat-footed, wide
    assert s["toddler_unisex_walk"].bounce >= 1.0 and s["toddler_unisex_walk"].heel < 0.5
    # kids girl vs kids boy: playful bounce vs grounded straight stride
    assert s["kids_girl_walk"].playful > 0 and s["kids_girl_walk"].ending == "pivot_turn"
    assert s["kids_boy_walk"].sway < s["kids_girl_walk"].sway
    assert s["kids_boy_walk"].heel > 1.0 and s["kids_boy_walk"].line > 0
    # adult female: the line and the figure eight; adult male: measured and heavy
    assert s["adult_female_walk"].line == 1.0 and s["adult_female_walk"].hip8 == 1.0
    assert s["adult_female_walk"].ending == "pivot_turn"
    assert s["adult_male_walk"].tempo < s["adult_female_walk"].tempo
    assert s["adult_male_walk"].shoulder < s["adult_female_walk"].shoulder
    assert s["adult_male_walk"].ending == "final_pause"
    # the differences are in the motion, not just the numbers
    female = Gait(sizes.mannequin("young_adults", "female", "M"), "auto", 24)
    assert female.style.hip8 == 1.0


def test_the_walk_ends_the_way_the_spec_says():
    """A pivot turn really turns the body around; a final pause really stops the steps."""
    from fitme.body.gait import Gait

    female = Gait(sizes.mannequin("young_adults", "female", "M"), "auto", 24, clip=(0.0, 15.0))
    fade_start, yaw_start, _, _ = female._ending_state(2.0)
    _, yaw_mid, _, _ = female._ending_state(13.5)
    fade_end, yaw_end, _, settled = female._ending_state(15.0)
    assert (fade_start, yaw_start) == (1.0, 0.0)          # mid-walk: nothing yet
    assert 0 < yaw_mid < 180                              # turning
    assert yaw_end == 180.0 and fade_end == 0.0 and settled

    male = Gait(sizes.mannequin("middle_aged", "male", "M"), "auto", 24, clip=(0.0, 15.0))
    assert male._ending_state(14.9)[0] == 0.0             # the steps have ceased
    assert male._ending_state(14.9)[2] > 0                # the weight has shifted

    # and without a clip nothing changes for anyone
    free = Gait(sizes.mannequin("young_adults", "female", "M"), "auto", 24)
    assert free._ending_state(14.9) == (1.0, 0.0, 0.0, False)


def test_the_ending_is_in_the_real_geometry():
    """The whole body turns with the pivot — the chest really faces back at the end."""
    from fitme.body.gait import Gait
    from fitme.body.pose import transforms

    g = Gait(sizes.mannequin("young_adults", "female", "M"), "auto", 24, clip=(0.0, 15.0))

    def chest_yaw(t):
        pose, root = g.pose(t)
        q, _ = transforms(g.body, pose, root)
        r = q[g.body.bones.index("spine01")]
        return np.degrees(np.arctan2(r[1, 0], r[0, 0]))

    assert abs(abs(chest_yaw(14.9)) - 180.0) < 25          # turned around, not twisted
    assert abs(chest_yaw(2.0)) < 25                       # straight down the ramp mid-walk
