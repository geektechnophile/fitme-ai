"""Size charts: which S/M/L/XL suits a shopper, and the mannequin each size is cut for.

`data/size_charts.json` holds the default charts. The adult chest and bust bands follow
EN 13402-3. Waist, hip and stature values, and every band for people under 20, are working values
that a retailer should replace with its own chart, per outfit.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

DATA = Path(__file__).parent.parent / "data"
TIERS = ("S", "M", "L", "XL")
GROUPS = {"infant_toddler": (0, 2), "kids": (3, 12), "teens": (13, 19), "young_adults": (20, 40),
          "middle_aged": (41, 60), "seniors": (61, 80)}
# Which measurements decide the size of each kind of garment.
DECIDES = {"top": ("chest",), "outerwear": ("chest",), "bottom": ("waist", "hip"),
           "dress": ("chest", "waist", "hip"), "full_body": ("chest", "waist", "hip"),
           "ethnic": ("chest", "hip"), "activewear": ("chest", "hip"), "lounge": ("chest", "hip"),
           "accessory": ()}


def group_of(age: float) -> str:
    for name, (_, high) in GROUPS.items():
        if age < high + 1:
            return name
    return "seniors"


Band = tuple[float, float]


class SizeRow(BaseModel):
    """One size: body measurements it is made for, in metres."""

    model_config = ConfigDict(extra="forbid")
    tier: str = Field(pattern=r"^(S|M|L|XL)$")
    label: str = Field("", max_length=40)
    chest: Band
    waist: Band
    hip: Band
    stature: float = Field(ge=0.4, le=2.3)

    @model_validator(mode="after")
    def ordered(self) -> SizeRow:
        for k in ("chest", "waist", "hip"):
            lo, hi = getattr(self, k)
            if not 0.2 <= lo < hi <= 2.2:
                raise ValueError(f"{k} must run from a smaller to a larger value, in metres")
        return self


class SizeChart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field("default", max_length=80)
    rows: list[SizeRow] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def rising(self) -> SizeChart:
        order = [TIERS.index(r.tier) for r in self.rows]
        if order != sorted(set(order)):
            raise ValueError("sizes must be listed once each, smallest first")
        return self


@dataclass(frozen=True)
class Pick:
    tier: str
    label: str
    inside: bool  # every deciding measurement lies in this size's band
    decided_by: str
    margin_mm: float  # how far the deciding measurement is from changing the size
    next_best: str | None

    def to_dict(self) -> dict:
        return asdict(self)


@cache
def _charts() -> dict:
    return json.loads((DATA / "size_charts.json").read_text())


def default_chart(group: str, sex: str) -> SizeChart:
    c = _charts()[f"{group}:{sex}"]
    return SizeChart(source=c["source"], rows=[SizeRow(**r["bands"]) for r in c["rows"]])


def pick(measures: dict[str, float], chart: SizeChart, category: str) -> Pick:
    """Smallest size that every deciding measurement fits into."""
    keys = DECIDES.get(category, ("chest", "hip")) or ("chest",)
    best, deciding = 0, keys[0]
    for k in keys:
        need = next((i for i, r in enumerate(chart.rows) if measures[k] <= getattr(r, k)[1]),
                    len(chart.rows) - 1)
        if need > best or (need == best and k == keys[0]):
            best, deciding = need, k
    row = chart.rows[best]
    inside = all(getattr(row, k)[0] <= measures[k] <= getattr(row, k)[1] for k in keys)
    lo, hi = getattr(row, deciding)
    x = measures[deciding]
    up, down = hi - x, x - lo
    other = best + 1 if up < down else best - 1
    return Pick(row.tier, row.label, inside, deciding, round(min(abs(up), abs(down)) * 1000, 1),
                chart.rows[other].tier if 0 <= other < len(chart.rows) else None)


def mannequin(group: str, sex: str, tier: str, chart: SizeChart | None = None):
    """Body a size is cut for. Custom charts are solved once and cached by the caller."""
    from fitme.body import model
    from fitme.body.model import Shape

    if chart is None or chart.source == "default":
        for r in _charts()[f"{group}:{sex}"]["rows"]:
            if r["bands"]["tier"] == tier:
                return model.build(Shape.from_dict(r["shape"]))
        raise KeyError(tier)
    from fitme.body.solve import from_measurements

    row = next(r for r in chart.rows if r.tier == tier)
    low, high = GROUPS[group]
    mid = {k: sum(getattr(row, k)) / 2 for k in ("chest", "waist", "hip")}
    return from_measurements(sex, (low + high) / 2, {"stature": row.stature} | mid)
