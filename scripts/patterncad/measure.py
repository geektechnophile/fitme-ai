#!/usr/bin/env python3
"""Body measurement charts (mm, 1:1) used by the catalog generator.

Every audience has its own size run; a missing size falls back to the nearest
entry so a URL never fails. Values are body measurements, not garment
measurements — ease is applied per garment family in ``blocks.py``.
"""

FIELDS = ("chest", "waist", "hip", "shoulder", "back", "sleeve", "neck",
          "inseam", "rise", "height")

CHART = {
    "men": {
        "S":  dict(chest=920, waist=780, hip=950, shoulder=440, back=465,
                   sleeve=605, neck=385, inseam=775, rise=268, height=1680),
        "M":  dict(chest=980, waist=840, hip=1010, shoulder=455, back=485,
                   sleeve=620, neck=398, inseam=785, rise=276, height=1740),
        "L":  dict(chest=1040, waist=900, hip=1070, shoulder=470, back=505,
                   sleeve=630, neck=410, inseam=795, rise=284, height=1800),
        "XL": dict(chest=1100, waist=960, hip=1130, shoulder=485, back=525,
                   sleeve=640, neck=425, inseam=805, rise=292, height=1860),
    },
    "women": {
        "XS": dict(chest=780, waist=600, hip=850, shoulder=375, back=385,
                   sleeve=565, neck=330, inseam=735, rise=258, height=1580),
        "S":  dict(chest=830, waist=650, hip=900, shoulder=385, back=395,
                   sleeve=575, neck=340, inseam=745, rise=264, height=1630),
        "M":  dict(chest=880, waist=700, hip=950, shoulder=395, back=405,
                   sleeve=585, neck=350, inseam=755, rise=270, height=1680),
        "L":  dict(chest=940, waist=760, hip=1010, shoulder=410, back=420,
                   sleeve=595, neck=362, inseam=762, rise=278, height=1730),
        "XL": dict(chest=1000, waist=820, hip=1070, shoulder=425, back=435,
                   sleeve=605, neck=375, inseam=768, rise=286, height=1780),
    },
    "girl": {
        "4Y":  dict(chest=560, waist=520, hip=590, shoulder=265, back=265,
                    sleeve=380, neck=280, inseam=470, rise=180, height=1040),
        "6Y":  dict(chest=600, waist=545, hip=630, shoulder=280, back=290,
                    sleeve=410, neck=290, inseam=530, rise=195, height=1160),
        "8Y":  dict(chest=645, waist=570, hip=680, shoulder=295, back=315,
                    sleeve=445, neck=300, inseam=600, rise=210, height=1280),
        "10Y": dict(chest=690, waist=600, hip=730, shoulder=310, back=340,
                    sleeve=480, neck=310, inseam=670, rise=225, height=1400),
        "12Y": dict(chest=740, waist=630, hip=785, shoulder=325, back=365,
                    sleeve=512, neck=320, inseam=740, rise=240, height=1520),
        "14Y": dict(chest=790, waist=660, hip=840, shoulder=340, back=390,
                    sleeve=545, neck=332, inseam=800, rise=255, height=1640),
    },
    "boy": {
        "4Y":  dict(chest=575, waist=525, hip=585, shoulder=270, back=270,
                    sleeve=385, neck=285, inseam=475, rise=182, height=1050),
        "6Y":  dict(chest=615, waist=550, hip=630, shoulder=288, back=295,
                    sleeve=415, neck=295, inseam=535, rise=196, height=1170),
        "8Y":  dict(chest=660, waist=580, hip=680, shoulder=305, back=320,
                    sleeve=450, neck=306, inseam=605, rise=212, height=1290),
        "10Y": dict(chest=710, waist=610, hip=735, shoulder=320, back=345,
                    sleeve=485, neck=316, inseam=675, rise=228, height=1410),
        "12Y": dict(chest=760, waist=645, hip=790, shoulder=338, back=370,
                    sleeve=516, neck=326, inseam=745, rise=244, height=1530),
        "14Y": dict(chest=815, waist=680, hip=845, shoulder=355, back=395,
                    sleeve=548, neck=338, inseam=805, rise=258, height=1650),
    },
}

DEFAULT_SIZE = {
    "men": "M",
    "women": "M",
    "girl": "8Y",
    "boy": "8Y",
}


def sizes(audience):
    return list(CHART.get(audience, CHART["men"]).keys())


def chart(audience, size=None):
    """Body measurements for *audience*/*size* (nearest size on a miss)."""
    table = CHART.get(str(audience or "").lower())
    if not table:
        raise ValueError(f"unknown audience {audience!r} — "
                         f"choose from {', '.join(CHART)}")
    if size in table:
        return dict(table[size])
    keys = list(table)
    want = str(size or DEFAULT_SIZE.get(audience, keys[0]))
    idx = len(keys) // 2
    try:                                    # numeric-ish sizes: pick nearest
        target = float("".join(ch for ch in want if ch.isdigit() or ch == "."))
        best, best_d = keys[0], 1e9
        for k in keys:
            d = abs(float("".join(c for c in k if c.isdigit() or c == ".")) - target)
            if d < best_d:
                best, best_d = k, d
        idx = keys.index(best)
    except ValueError:
        if want.upper() in ("M", "MEDIUM"):
            idx = keys.index("M") if "M" in keys else idx
    return dict(table[keys[idx]])


def nearest_size(audience, size):
    """The size label that :func:`chart` would resolve to."""
    table = CHART.get(str(audience or "").lower(), CHART["men"])
    if size in table:
        return size
    resolved = chart(audience, size)
    for k, v in table.items():
        if v == resolved:
            return k
    return list(table)[len(table) // 2]
