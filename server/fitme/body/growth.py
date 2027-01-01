"""What is typical at each age up to 18, so that a child isn't built as a small adult."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# Age in years; for boys and girls the median height (cm), weight (kg) and head girth (cm); and for
# both the chest, waist and hip as a share of height. docs/guides/measurements.md names the sources. Head
# girths between 5 and 18 are a straight line to the adult average.
MEDIANS = np.array([
    (0, 49.9, 49.1, 3.35, 3.23, 34.5, 33.9, 0.700, 0.700, 0.700),
    (0.25, 61.4, 59.8, 6.4, 5.8, 40.5, 39.5, 0.700, 0.700, 0.700),
    (0.75, 72.0, 70.1, 8.9, 8.2, 45.0, 43.8, 0.643, 0.643, 0.650),
    (1.25, 79.1, 77.5, 10.3, 9.6, 46.8, 45.7, 0.616, 0.613, 0.630),
    (2.25, 89.6, 88.3, 12.7, 12.1, 48.6, 47.6, 0.583, 0.567, 0.594),
    (3.5, 99.9, 99.0, 15.3, 15.0, 49.9, 49.0, 0.556, 0.533, 0.580),
    (5, 108.9, 107.5, 17.1, 16.4, 50.7, 49.9, 0.537, 0.502, 0.574),
    (6, 114.8, 113.5, 19.3, 18.7, 51.2, 50.4, 0.527, 0.490, 0.563),
    (9, 131.8, 131.4, 27.9, 27.2, 52.8, 51.8, 0.513, 0.464, 0.551),
    (12, 148.4, 148.4, 39.0, 39.8, 54.3, 53.2, 0.510, 0.455, 0.550),
    (15, 164.5, 156.1, 53.1, 48.4, 55.9, 54.7, 0.510, 0.450, 0.550),
    (18, 173.6, 157.8, 61.6, 52.0, 57.4, 56.1, 0.510, 0.450, 0.550)])


@dataclass(frozen=True)
class Typical:
    """Medians at one age, in metres. Girths other than the head are shares of height."""

    height: float
    bmi: float
    head: float
    chest: float
    waist: float
    hip: float

    @property
    def weight(self) -> float:
        return self.bmi * self.height**2


def typical(sex: str, age: float) -> Typical:
    """Medians for a boy or girl, held at the 18-year values for anyone older."""
    girl = int(sex == "female")
    years = MEDIANS[:, 0]
    height, weight, head = (MEDIANS[:, first + girl] for first in (1, 3, 5))
    columns = (height / 100, weight / (height / 100) ** 2, head / 100, *MEDIANS[:, 7:].T)
    return Typical(*(float(np.interp(age, years, c)) for c in columns))


def grown_up(age: float) -> float:
    """0 for a child, 1 for an adult."""
    return float(np.interp(age, [10, 18], [0, 1]))
