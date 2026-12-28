"""Body measurement profiles and ease/fabric modelling.

All values are millimetres. Profiles are EN 13402-aligned round numbers for S/M/L;
every derived measure below is a documented proportional rule, so the drafting is
reproducible and can be swapped for a measured table without touching the blocks.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Body:
    """Primary measures (mm) plus proportional derivations."""

    key: str
    gender: str
    size: str
    height: float
    bust: float
    waist: float
    hip: float
    neck: float
    shoulder: float
    sleeve_len: float
    inseam: float
    label: str = ""

    # ---- derived ------------------------------------------------------- #
    @property
    def across_back(self) -> float:
        """Half across-back width, bust/2 chest width used to place the armhole."""
        return 0.155 * self.bust + 40.0

    @property
    def across_chest(self) -> float:
        return 0.145 * self.bust + 38.0

    @property
    def nape_waist(self) -> float:
        return 0.25 * self.height - 20.0

    @property
    def bust_level(self) -> float:
        """Height of the bust point above the waist line."""
        return 0.38 * self.nape_waist

    @property
    def waist_hip(self) -> float:
        """Natural waist down to the widest seat/hip line (~10 % of height).

        This used to be 0.13 * height, which put the hip line *at or below* the
        crotch: no real body has its widest hip at the crotch, and a skirt drafted
        from it flares in the wrong place.
        """
        return 0.10 * self.height

    @property
    def neck_width(self) -> float:
        """Half back-neck width, centre back to side neck point."""
        return self.neck / 5.5

    @property
    def shoulder_half(self) -> float:
        return self.shoulder / 2.0

    @property
    def shoulder_slope(self) -> float:
        return 0.22

    @property
    def rise(self) -> float:
        """Waist to crotch depth (natural waist, not the waistband top)."""
        return 0.27 * self.hip - 10.0

    @property
    def armhole_depth(self) -> float:
        """Armscye: shoulder point down to the underarm line.

        Measured on the *body* this is roughly 0.42 of nape-to-waist (~175 mm for a
        175 cm male). The old 0.23 * bust + 5 put the underarm at the waist.
        """
        return 0.42 * self.nape_waist

    @property
    def bicep(self) -> float:
        """Upper-arm girth; a sleeve's flat width is half of it, never all of it."""
        return 0.30 * self.bust + 30.0

    @property
    def wrist(self) -> float:
        return 0.16 * self.bust + 15.0

    @property
    def thigh(self) -> float:
        return 0.52 * self.hip + 40.0

    @property
    def knee(self) -> float:
        return 0.62 * self.thigh + 30.0

    @property
    def knee_height(self) -> float:
        """Waist down to the knee — where a trouser leg stops tapering."""
        return 0.335 * self.height

    @property
    def ankle(self) -> float:
        return 0.55 * self.knee

    @property
    def chest_height(self) -> float:
        """Natural waist up to the underarm/chest line (~half of nape-to-waist)."""
        return 0.50 * self.nape_waist

    @property
    def sleeve_underarm(self) -> float:
        """Armpit-to-wrist length of the sleeve seam."""
        return max(40.0, self.sleeve_len - 0.45 * self.armhole_depth)

    def as_dict(self) -> dict[str, float | str]:
        return {
            "key": self.key,
            "gender": self.gender,
            "size": self.size,
            "height": round(self.height, 1),
            "bust_chest": round(self.bust, 1),
            "waist": round(self.waist, 1),
            "hip": round(self.hip, 1),
            "neck": round(self.neck, 1),
            "shoulder": round(self.shoulder, 1),
            "sleeve_len": round(self.sleeve_len, 1),
            "inseam": round(self.inseam, 1),
            "across_back": round(self.across_back, 1),
            "armhole_depth": round(self.armhole_depth, 1),
            "nape_waist": round(self.nape_waist, 1),
            "rise": round(self.rise, 1),
        }


#: primary measures in cm, mirroring the requirement's 8-key profile
_PROFILES_CM: dict[str, dict[str, float]] = {
    "male-s": dict(height=168, bust=92, waist=78, hip=94, neck=38, shoulder=43, sleeve=60, inseam=78),
    "male-m": dict(height=175, bust=100, waist=86, hip=100, neck=40, shoulder=45, sleeve=62, inseam=81),
    "male-l": dict(height=182, bust=108, waist=96, hip=107, neck=42, shoulder=47, sleeve=64, inseam=84),
    "female-s": dict(height=160, bust=84, waist=66, hip=90, neck=33, shoulder=38, sleeve=56, inseam=74),
    "female-m": dict(height=166, bust=90, waist=72, hip=96, neck=35, shoulder=40, sleeve=58, inseam=76),
    "female-l": dict(height=172, bust=98, waist=80, hip=104, neck=36, shoulder=41, sleeve=59, inseam=78),
}


def body(key: str) -> Body:
    try:
        raw = _PROFILES_CM[key]
    except KeyError as exc:  # pragma: no cover - defensive
        raise KeyError(f"unknown avatar {key!r}; have {sorted(_PROFILES_CM)}") from exc
    gender, size = key.split("-")
    return Body(
        key=key,
        gender=gender,
        size=size.upper(),
        label=f"{gender.capitalize()} {size.upper()}",
        height=raw["height"] * 10.0,
        bust=raw["bust"] * 10.0,
        waist=raw["waist"] * 10.0,
        hip=raw["hip"] * 10.0,
        neck=raw["neck"] * 10.0,
        shoulder=raw["shoulder"] * 10.0,
        sleeve_len=raw["sleeve"] * 10.0,
        inseam=raw["inseam"] * 10.0,
    )


def all_avatars() -> list[Body]:
    return [body(k) for k in _PROFILES_CM]


# --------------------------------------------------------------------------- #
# fabric + ease
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Fabric:
    gsm: int = 180
    stretch_pct: float = 0.0

    @property
    def is_knit(self) -> bool:
        return self.stretch_pct >= 5.0

    @property
    def ease_relief(self) -> float:
        """Millimetres of ease removed by fabric stretch (knits need less ease)."""
        return min(self.stretch_pct * 1.2, 60.0)

    @property
    def cap_ease_penalty(self) -> float:
        """Woven sleeves need cap ease to sit over the shoulder; knits do not."""
        return 0.0 if self.is_knit else 1.0


@dataclass(frozen=True)
class Ease:
    bust: float
    waist: float
    hip: float
    cap: float

    @staticmethod
    def from_spec(ease_cm: float, fabric: Fabric) -> Ease:
        base = ease_cm * 10.0 - fabric.ease_relief
        base = max(base, -40.0)  # allow gentle negative ease on high-stretch knits
        return Ease(
            bust=base,
            waist=max(-25.0, base * 0.8),
            hip=max(-20.0, base * 0.9),
            cap=max(2.0, base * 0.12) * fabric.cap_ease_penalty,
        )


@dataclass
class DraftNotes:
    items: list[str] = field(default_factory=list)

    def add(self, msg: str) -> None:
        self.items.append(msg)
