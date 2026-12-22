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
