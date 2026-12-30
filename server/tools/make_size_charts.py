"""Builds fitme/data/size_charts.json: default bands and the solved mannequin shape per size."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fitme.body.growth import typical  # noqa: E402
from fitme.body.solve import from_measurements, measurer  # noqa: E402

M = "male"
W = "female"
# (chest, waist, hip) bands in cm and stature in cm
ADULT = {
    M: [("S", (86, 94), (74, 82), (88, 94), 168), ("M", (94, 102), (82, 90), (94, 101), 172),
        ("L", (102, 110), (90, 99), (101, 108), 175), ("XL", (110, 118), (99, 109), (108, 115), 177)],
    W: [("S", (82, 90), (64, 72), (88, 95), 155), ("M", (90, 98), (72, 80), (95, 102), 158),
        ("L", (98, 107), (80, 90), (102, 110), 160), ("XL", (107, 119), (90, 103), (110, 121), 161)],
}
TEEN = {
    M: [("S", (72, 80), (62, 69), (74, 82), 158), ("M", (80, 88), (69, 76), (82, 90), 166),
        ("L", (88, 96), (76, 84), (90, 97), 171), ("XL", (96, 105), (84, 94), (97, 105), 174)],
    W: [("S", (72, 79), (57, 63), (78, 86), 150), ("M", (79, 86), (63, 69), (86, 93), 155),
        ("L", (86, 94), (69, 77), (93, 100), 158), ("XL", (94, 104), (77, 88), (100, 109), 160)],
}
# Under 13 a size stands for an age: the label, and the age in years it is cut for.
YOUNG = {
    "infant_toddler": [("S", "0-6 months", 0.25), ("M", "6-12 months", 0.75),
                       ("L", "12-18 months", 1.25), ("XL", "18-36 months", 2.25)],
    "kids": [("S", "3-4 years", 3.5), ("M", "5-7 years", 6), ("L", "8-10 years", 9),
             ("XL", "11-12 years", 12)],
}
out = {}
for sex in (M, W):
    for group, age, bands in (("teens", 16, TEEN), ("young_adults", 30, ADULT),
                              ("middle_aged", 50, ADULT), ("seniors", 70, ADULT)):
        rows = []
        for tier, chest, waist, hip, st in bands[sex]:
            mid = {"stature": st / 100, "chest": sum(chest) / 200, "waist": sum(waist) / 200,
                   "hip": sum(hip) / 200}
            b = from_measurements(sex, age, mid)
            got = measurer().measure(b.vertices, b.heads)
            off = max(abs(got[k] - mid[k]) for k in mid) * 100
            print(group, sex, tier, f"worst miss {off:.2f} cm, {got['mass']:.0f} kg", flush=True)
            rows.append({"bands": {"tier": tier, "label": tier, "stature": st / 100,
                                   **{k: [round(x / 100, 3) for x in v] for k, v in
                                      (("chest", chest), ("waist", waist), ("hip", hip))}},
                         "shape": b.shape.to_dict()})
        out[f"{group}:{sex}"] = {"source": "default", "rows": rows}
    for group, tiers in YOUNG.items():
        usual = [(age, typical(sex, age)) for _, _, age in tiers]
        bodies = [from_measurements(sex, age, {"stature": t.height, "mass": t.weight})
                  for age, t in usual]
        meas = [measurer().measure(b.vertices, b.heads) for b in bodies]
        rows = []
        for i, (tier, label, _) in enumerate(tiers):
            bands = {}
            for k in ("chest", "waist", "hip"):
                x = [m[k] for m in meas]
                up = (x[i] + x[i + 1]) / 2 if i < 3 else x[i] + (x[i] - x[i - 1]) / 2
                lo = (x[i] + x[i - 1]) / 2 if i else x[i] - (x[i + 1] - x[i]) / 2
                bands[k] = [round(min(lo, up - 0.005), 3), round(up, 3)]
            print(group, sex, tier, bands, f"{meas[i]['stature']:.3f} m, {meas[i]['mass']:.1f} kg",
                  flush=True)
            rows.append({"bands": {"tier": tier, "label": label, "stature": round(bodies[i].stature, 3),
                                   **bands}, "shape": bodies[i].shape.to_dict()})
        out[f"{group}:{sex}"] = {"source": "default", "rows": rows}
path = Path(__file__).parent.parent / "fitme" / "data" / "size_charts.json"
path.write_text(json.dumps(out, indent=1))
print("wrote", path)
