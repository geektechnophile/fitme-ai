"""Compares avatars with real people. The results are quoted in docs/guides/measurements.md.

    python tools/check_people.py FOLDER --people 40

FOLDER holds FEMALE.csv and MALE.csv of the ANSUR II survey, from
https://github.com/hkair/anthropometric-stats/tree/master/data/ansur

Two tests on each person. "Estimated": height, weight, chest, waist and hip are typed in, and the
rest is compared with the survey. "Typed": every size the survey took is typed in, and the avatar
should match all of them.
"""

import argparse
import csv
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

os.environ |= {"CUDA_VISIBLE_DEVICES": "-1", "OMP_NUM_THREADS": "1"}
sys.path.insert(0, str(Path(__file__).parent.parent))

import numpy as np  # noqa: E402

from fitme.avatar import Person, compare, public  # noqa: E402
from fitme.body import model  # noqa: E402
from fitme.body.measure import hull_perimeter  # noqa: E402
from fitme.body.solve import TAPE_SIGMA, fit, from_measurements, measurer  # noqa: E402

# Our name -> the survey's name.
MAIN = {"chest": "chestcircumference", "waist": "waistcircumference", "hip": "buttockcircumference"}
REST = {"neck": "neckcircumference", "shoulder bones": "biacromialbreadth",
        "back_length": "waistbacklength", "sleeve": "sleeveoutseam", "wrist": "wristcircumference",
        "inseam": "crotchheight", "thigh": "thighcircumference", "calf": "calfcircumference",
        "ankle": "anklecircumference"}
# The survey takes these two differently from us, and nobody can type in an ankle.
NOT_TYPED = ("shoulder bones", "back_length", "ankle")


def tape(v: np.ndarray, heads: np.ndarray, navel: float, full: bool = True) -> dict[str, float]:
    """Our tape, but with the waist where the survey took it: at the navel."""
    m = measurer()
    a, b = m.shoulder_tips(v)
    nape = heads[m.bones.index("neck01")][2]
    return m.measure(v, heads, full) | {
        "waist": hull_perimeter(m.slice_z(v, m.trunk_edges, navel)),
        "shoulder bones": float(np.linalg.norm(a - b)), "back_length": (nape - navel) * 1.04}


def check(job: tuple[str, dict]) -> tuple[dict[str, float], dict[str, float]]:
    """Avatar minus person, in cm and kg: for sizes that were estimated, then for typed ones."""
    sex, row = job
    age, height, weight = float(row["Age"]), float(row["stature"]) / 1000, float(row["weightkg"]) / 10
    navel = float(row["waistheightomphalion"]) / 1000
    real = {k: float(row[c]) / 1000 for k, c in (MAIN | REST).items()}
    known = {"mass": weight} | {k: real[k] for k in MAIN}

    def residual(v, heads):
        got = tape(v, heads, navel, full=False)
        return np.array([(got[k] - x) / TAPE_SIGMA[k] for k, x in known.items()])

    body = model.build(fit(sex, age, height, residual, max_iter=25))
    got = tape(body.vertices, body.heads, navel)
    estimated = {k: (got[k] - real[k]) * 100 for k in REST}

    sizes = {k: round(x * 100, 1) for k, x in real.items() if k not in NOT_TYPED}
    person = Person(sex=sex, age=age, height=height * 100, weight=weight, **sizes)
    body = from_measurements(sex, age, person.targets(), max_iter=40)
    got = public(measurer().measure(body.vertices, body.heads))
    return estimated, compare(person.typed(), got).differences


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--people", type=int, default=40, help="how many women and how many men")
    p.add_argument("--seed", type=int, default=11, help="which people are drawn")
    p.add_argument("--jobs", type=int, default=2, help="how many people at once")
    a = p.parse_args()

    results = {}
    with ProcessPoolExecutor(a.jobs, mp_context=get_context("spawn")) as pool:
        for sex in ("female", "male"):
            with open(a.folder / f"{sex.upper()}.csv", encoding="latin-1") as f:
                rows = list(csv.DictReader(f))
            drawn = np.random.default_rng(a.seed).choice(len(rows), a.people, replace=False)
            results[sex] = list(pool.map(check, [(sex, rows[i]) for i in drawn]))

    print("Estimated: average error in cm, and the average person's error in brackets")
    for k in REST:
        errors = [np.array([e[k] for e, _ in results[sex]]) for sex in results]
        print(f"  {k:15}" + "".join(f"  {sex} {np.abs(e).mean():.1f} ({e.mean():+.1f})"
                                    for sex, e in zip(results, errors, strict=True)))
    every = np.abs([x for r in results.values() for e, _ in r for x in e.values()])
    print(f"  within 2 cm {np.mean(every <= 2):.0%}, within 3 cm {np.mean(every <= 3):.0%}, "
          f"worst {every.max():.1f} cm")
    typed = [t for r in results.values() for _, t in r]
    print("Typed: largest miss in cm (weight in kg)")
    print("  " + ", ".join(f"{k} {max(abs(t[k]) for t in typed):.1f}" for k in typed[0]))


if __name__ == "__main__":
    main()
