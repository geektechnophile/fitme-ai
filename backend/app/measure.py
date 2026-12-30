"""Body charts in centimetres, one row per audience/size.

SwiftTailor works in real units: the sewing pattern comes back in centimetres
(`units_in_meter: 100` in the spec) and the mesh is metres after staging. The
studio needs its own numbers for two reasons — to put a size on the prompt
("a women's wrap dress, size M") and to scale the mock engine's geometry so
the fallback artifacts are dimensionally honest, not decorative.
"""

from __future__ import annotations

from . import catalog

# chest, waist, hip, shoulder, arm length, torso length, inseam
CHART: dict[str, dict[str, tuple[float, float, float, float, float, float, float]]] = {
    "men": {
        "S": (92, 78, 96, 44, 60, 66, 78),
        "M": (98, 84, 100, 46, 62, 68, 80),
        "L": (104, 90, 106, 48, 63, 70, 81),
        "XL": (110, 96, 112, 50, 64, 72, 82),
    },
    "women": {
        "XS": (80, 62, 88, 38, 56, 58, 74),
        "S": (84, 66, 92, 39, 57, 59, 75),
        "M": (88, 70, 96, 40, 58, 60, 76),
        "L": (94, 76, 102, 41, 59, 61, 77),
        "XL": (100, 82, 108, 42, 60, 62, 78),
    },
    "girl": {
        "4Y": (56, 52, 60, 26, 32, 38, 44),
        "6Y": (60, 55, 65, 28, 36, 41, 50),
        "8Y": (64, 58, 70, 30, 40, 45, 56),
        "10Y": (68, 61, 75, 32, 44, 49, 62),
        "12Y": (74, 65, 81, 34, 48, 53, 68),
        "14Y": (80, 69, 87, 36, 52, 57, 74),
    },
    "boy": {
        "4Y": (57, 53, 59, 27, 32, 38, 44),
        "6Y": (61, 56, 64, 29, 36, 41, 50),
        "8Y": (65, 59, 69, 31, 40, 45, 56),
        "10Y": (69, 62, 74, 33, 44, 49, 62),
        "12Y": (75, 66, 80, 35, 48, 53, 68),
        "14Y": (81, 70, 86, 37, 52, 57, 74),
    },
}

FIELDS = ("chest", "waist", "hip", "shoulder", "arm", "torso", "inseam")


def chart(audience_id: str, size: str) -> dict[str, float]:
    """Measurements for one body, falling back to the nearest available size."""
    rows = CHART.get(audience_id) or CHART["women"]
    if size in rows:
        values = rows[size]
    else:
        keys = list(rows)
        values = rows[keys[len(keys) // 2]]
    return dict(zip(FIELDS, values))


def label(audience_id: str, size: str) -> str:
    """'women · M · chest 88 cm' — for the prompt and the log."""
    m = chart(audience_id, size)
    return (f"{audience_id} · {size} · chest {m['chest']:.0f} cm, "
            f"waist {m['waist']:.0f} cm, hip {m['hip']:.0f} cm")


def sizes(audience_id: str) -> list[str]:
    return catalog.sizes(audience_id)
