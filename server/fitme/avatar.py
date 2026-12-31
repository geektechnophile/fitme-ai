"""Output 1: a life-size rigged avatar and its measurements, from numbers a person types in.

    python -m fitme.avatar --sex female --age 28 --height 160 --chest 88 --waist 72 --hip 96

Writes `<out>/<avatar_id>/` holding `avatar.glb`, `measurements.json` and `body.npz` (the exact
body, which later stages load). Lengths are centimetres and weight is kilograms everywhere a
person can see them; the code inside works in metres.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from fitme import __version__

SERVER = Path(__file__).parent.parent
SCHEMA = "1.0"
TOLERANCE_CM = 1.0  # a typed measurement and the avatar may differ by this much
TOLERANCE_KG = 3.0
FILE_TOLERANCE_CM = 0.3  # the exported file and our own tape may differ by this much

# Public name -> name used by fitme.body.measure
INTERNAL = {"height": "stature", "weight": "mass"} | {
    k: k for k in ("neck", "shoulder_width", "chest", "underbust", "waist", "hip", "back_length",
                   "sleeve", "upper_arm", "wrist", "inseam", "outseam", "thigh", "knee", "calf",
                   "ankle")}
# Smallest and largest believable value, as a share of height. Wide enough for a newborn and for
# very large adults, narrow enough to catch inches typed as centimetres.
BELIEVABLE = {"chest": (0.40, 1.05), "underbust": (0.36, 1.00), "waist": (0.33, 1.10),
              "hip": (0.40, 1.10), "thigh": (0.20, 0.65), "calf": (0.12, 0.40),
              "upper_arm": (0.10, 0.40), "wrist": (0.06, 0.18), "neck": (0.15, 0.42),
              "shoulder_width": (0.16, 0.34), "sleeve": (0.24, 0.42), "inseam": (0.30, 0.56),
              "back_length": (0.16, 0.36)}
# One measurement divided by another. The limits are a little wider than the extremes among the
# 6,068 adults in the ANSUR II survey, so a pair outside them is probably a typing mistake.
RARELY_OUTSIDE = {("chest", "waist"): (0.82, 1.50), ("waist", "hip"): (0.62, 1.28),
                  ("chest", "hip"): (0.72, 1.30), ("neck", "chest"): (0.27, 0.47),
                  ("thigh", "hip"): (0.50, 0.72), ("calf", "thigh"): (0.46, 0.80)}

Colour = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Size = Annotated[float | None, Field(gt=0, le=250)]


class Person(BaseModel):
    """What someone types in. Only sex, age and height are required; more gives a closer body."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    sex: Literal["male", "female"]
    age: float = Field(ge=0, le=80)
    height: float = Field(ge=45, le=230)
    weight: float | None = Field(None, ge=2, le=300)
    chest: Size = None
    underbust: Size = None
    waist: Size = None
    hip: Size = None
    thigh: Size = None
    calf: Size = None
    upper_arm: Size = None
    wrist: Size = None
    neck: Size = None
    shoulder_width: Size = None
    sleeve: Size = None
    inseam: Size = None
    back_length: Size = None

    @model_validator(mode="after")
    def believable(self) -> Person:
        wrong = []
        for name, (low, high) in BELIEVABLE.items():
            x = getattr(self, name)
            if x is not None and not low * self.height <= x <= high * self.height:
                wrong.append(f"{name} {x:g} cm doesn't fit a height of {self.height:g} cm (expected "
                             f"{low * self.height:.0f} to {high * self.height:.0f} cm)")
        if self.weight is not None and not 9 <= self.weight / (self.height / 100) ** 2 <= 75:
            low, high = (k * (self.height / 100) ** 2 for k in (9, 75))
            wrong.append(f"weight {self.weight:g} kg doesn't fit a height of {self.height:g} cm "
                         f"(expected {low:.0f} to {high:.0f} kg)")
        if wrong:
            raise ValueError("; ".join(wrong) + ". Check the numbers and the units")
        return self

    def unlikely(self) -> list[str]:
        """Pairs of numbers hardly ever found on one person."""
        from fitme.body.growth import typical

        out = []
        usual = typical(self.sex, self.age).height * 100
        if self.age < 18 and not 0.85 * usual <= self.height <= 1.15 * usual:
            hint = " A baby's age can be part of a year, such as 0.5." if self.age < 1 else ""
            out.append(f"{self.height:g} cm is unusual at age {self.age:g}, where {usual:.0f} cm is "
                       f"typical. Check both numbers.{hint}")
        for (a, b), (low, high) in RARELY_OUTSIDE.items():
            x, y = getattr(self, a), getattr(self, b)
            if x and y and not low <= x / y <= high:
                out.append(f"{a} {x:g} cm and {b} {y:g} cm are hardly ever found on one person. "
                           "Check both numbers.")
        return out

    def typed(self) -> dict[str, float]:
        return {k: v for k, v in self.model_dump(exclude={"sex", "age"}).items() if v is not None}

    def targets(self) -> dict[str, float]:
        """The same numbers in metres and kilograms, under their internal names."""
        return {INTERNAL[k]: v if k == "weight" else v / 100 for k, v in self.typed().items()}


class Match(BaseModel):
    ok: bool  # every typed number is within tolerance
    largest_difference_cm: float
    differences: dict[str, float]  # avatar minus typed


class FileCheck(BaseModel):
    """What was found when the finished .glb was opened again and measured from scratch."""

    ok: bool
    largest_difference_cm: float  # between the file and the measurements above
    measured_cm: dict[str, float]
    bones: int
    skeleton_matches: bool  # every joint is where the body model put it, under the right parent
    triangles: int
    closed_surface: bool
    every_vertex_follows_a_bone: bool
    feet_on_floor: bool
    faces_viewer: bool
    blender: str
    template: str


class Report(BaseModel):
    """Contents of measurements.json."""

    schema_version: str = SCHEMA
    avatar_id: str
    created_at: datetime
    source: Literal["typed"] = "typed"
    sex: Literal["male", "female"]
    age: float
    units: dict[str, str] = {"length": "cm", "weight": "kg"}
    measurements: dict[str, float]  # taken on the avatar
    typed: dict[str, float]
    estimated: list[str]  # not typed in: the body model's best guess
    match: Match
    file_check: FileCheck
    notes: list[str]
    gpu_memory_mb: float | None  # held after fitting; None if the machine can't tell
    body_model: dict
    software: str = f"fitme {__version__}"


def gpu_memory_mb() -> float | None:
    """GPU memory this process holds right now, as the driver sees it.

    None without an NVIDIA driver, and in a container, where the driver knows us by another number.
    """
    if Path("/.dockerenv").exists():
        return None
    try:
        out = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True,
                             timeout=20, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = [r.split(",") for r in out.splitlines() if "," in r]
    return sum(float(m) for pid, m in rows if pid.strip() == str(os.getpid()))


def public(m: dict[str, float]) -> dict[str, float]:
    return {k: round(m[i] if k == "weight" else m[i] * 100, 1) for k, i in INTERNAL.items()}


def compare(typed: dict[str, float], got: dict[str, float]) -> Match:
    diff = {k: round(got[k] - x, 1) for k, x in typed.items()}
    lengths = [abs(d) for k, d in diff.items() if k != "weight"]
    ok = max(lengths) <= TOLERANCE_CM and abs(diff.get("weight", 0)) <= TOLERANCE_KG
    return Match(ok=ok, largest_difference_cm=max(lengths), differences=diff)


def build_avatar(person: Person, out: Path | str, avatar_id: str | None = None,
                 skin: str | None = None) -> Report:
    """Fit a body to `person`, export it and check the file. Nothing is left behind on failure."""
    from fitme.body import skin as paint
    from fitme.body.solve import from_measurements, measurer

    avatar_id = avatar_id or uuid.uuid4().hex
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", avatar_id):
        raise ValueError("avatar_id may only contain letters, digits, - and _")
    folder = Path(out) / avatar_id
    if folder.exists():
        raise FileExistsError(f"{folder} already exists")

    body = from_measurements(person.sex, person.age, person.targets(), max_iter=40)
    m = measurer().measure(body.vertices, body.heads)
    held = gpu_memory_mb()
    typed, got = person.typed(), public(m)
    match = compare(typed, got)

    notes = person.unlikely()
    if not match.ok:
        far = [k for k, d in match.differences.items()
               if abs(d) > (TOLERANCE_KG if k == "weight" else TOLERANCE_CM)]
        notes.append("The numbers typed in don't fit together on one body, so these are off: "
                     + ", ".join(far) + ".")
    if person.age >= 18 and abs(body.shape.scale - 1) > 0.03:
        notes.append("This height is unusual for an adult, so the whole body was scaled by "
                     f"{body.shape.scale:.2f}. Proportions may be less accurate.")

    folder.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{avatar_id}.", dir=folder.parent))
    try:
        body.save(work / "body.npz")
        base, surface = paint.textures(skin or paint.SKIN)
        base.save(work / "colour.png", optimize=True)
        surface.save(work / "surface.png", optimize=True)
        check = export(body, m, avatar_id, work)
        off = max(abs(x - m[INTERNAL[k]] * 100) for k, x in check["measured_cm"].items())
        joints, parents = check.pop("joints"), check.pop("parents")
        check["bones"] = len(joints)
        check["skeleton_matches"] = parents == {
            n: None if p < 0 else body.bones[p] for n, p in zip(body.bones, body.parents, strict=True)
        } and all(math.dist(joints[n], h) < 1e-3 for n, h in zip(body.bones, body.heads, strict=True))
        good = off <= FILE_TOLERANCE_CM and all(
            check[k] for k in ("skeleton_matches", "closed_surface", "every_vertex_follows_a_bone",
                               "feet_on_floor", "faces_viewer"))
        if not good:
            raise RuntimeError(f"the exported avatar failed its check: off by {off:.2f} cm, {check}")
        report = Report(
            avatar_id=avatar_id, created_at=datetime.now(UTC), sex=person.sex, age=person.age,
            measurements=got, typed=typed, estimated=[k for k in got if k not in typed],
            match=match, notes=notes, gpu_memory_mb=held,
            file_check=FileCheck(ok=good, largest_difference_cm=round(off, 2),
                                 **{k: v for k, v in check.items() if k != "avatar_id"}),
            body_model={"name": "anny", "shape": body.shape.to_dict()})
        (work / "measurements.json").write_text(report.model_dump_json(indent=2) + "\n")
        for name in ("colour.png", "surface.png", "job.json", "check.json"):
            (work / name).unlink()
        work.rename(folder)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return report


def export(body, m: dict[str, float], avatar_id: str, work: Path) -> dict:
    """Run the Blender template in its own process and return its check of the file."""
    levels = {k: m[f"z_{k}"] for k in ("chest", "waist", "hip")}
    levels |= {"underbust": m["z_chest"] - 0.045 * m["stature"],
               "thigh": m["z_crotch"] - 0.015 * m["stature"],
               "knee": float(body.bone("lowerleg01.L")[2])}
    job = {"avatar_id": avatar_id, "body": str(work / "body.npz"), "levels": levels,
           "colour": str(work / "colour.png"), "surface": str(work / "surface.png"),
           "output": str(work / "avatar.glb"), "report": str(work / "check.json")}
    (work / "job.json").write_text(json.dumps(job))
    env = os.environ | {"PYTHONPATH": os.pathsep.join(
        [str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
    # Same gate the queue holds for the avatar_build template (slot 3): the synchronous
    # API path must not share the GPU with a queued/agent stage (Phase 0 fix).
    from fitme.agent.slots import lease_service

    with lease_service().lease(3):
        run = subprocess.run([sys.executable, "-m", "fitme.blender.avatar", str(work / "job.json")],
                             capture_output=True, text=True, timeout=300, env=env)
    if run.returncode or not (work / "check.json").exists():
        raise RuntimeError(f"Blender stopped with code {run.returncode}: {run.stderr[-2000:]}")
    return json.loads((work / "check.json").read_text())


# ---------------------------------------------------------------- command line


def show(report: Report, folder: Path) -> str:
    c = report.file_check
    lines = [f"Avatar saved in {folder}", "", f"{'':16}{'typed':>8}{'avatar':>9}"]
    for k, x in report.measurements.items():
        unit = "kg" if k == "weight" else "cm"
        t = f"{report.typed[k]:8.1f}" if k in report.typed else f"{'-':>8}"
        lines.append(f"  {k.replace('_', ' '):14}{t}{x:9.1f} {unit}")
    lines += ["", f"Checked the saved file: {c.bones} bones, {c.triangles} triangles, sizes within "
                  f"{c.largest_difference_cm:.2f} cm."]
    if report.gpu_memory_mb is not None:
        lines.append(f"GPU memory in use: {report.gpu_memory_mb:.0f} MB.")
    return "\n".join(lines + [f"Note: {n}" for n in report.notes])


def main(argv: list[str] | None = None) -> int:
    """0: done. 2: the numbers typed in can't be right. 3: done, but some numbers don't match."""
    # Fitting runs on the processor. Hiding the graphics card stops the maths libraries from
    # reserving memory on it, so the whole card stays free for rendering.
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
    p = argparse.ArgumentParser(prog="fitme.avatar", description="Build a rigged avatar from body "
                                "measurements. Lengths in centimetres, weight in kilograms.")
    p.add_argument("--sex", required=True, choices=["male", "female"])
    for name, field in Person.model_fields.items():
        if name != "sex":
            p.add_argument(f"--{name.replace('_', '-')}", type=float, required=field.is_required())
    p.add_argument("--skin", help="skin colour, for example #c08f73")
    p.add_argument("--out", default="avatars", help="folder to write into (default: avatars)")
    p.add_argument("--id", help="name for the avatar's folder (default: a random one)")
    a = vars(p.parse_args(argv))
    out, avatar_id, skin = Path(a.pop("out")), a.pop("id"), a.pop("skin")
    if skin and not re.fullmatch(r"#[0-9a-fA-F]{6}", skin):
        p.error("--skin must look like #c08f73")
    try:
        person = Person(**{k: v for k, v in a.items() if v is not None})
    except ValidationError as e:
        for x in e.errors():
            where = f"{x['loc'][0]}: " if x["loc"] else ""
            print(where + x["msg"].removeprefix("Value error, "), file=sys.stderr)
        return 2
    try:
        report = build_avatar(person, out, avatar_id, skin)
    except (FileExistsError, ValueError) as e:
        print(e, file=sys.stderr)
        return 2
    print(show(report, out / report.avatar_id))
    return 0 if report.match.ok else 3


if __name__ == "__main__":
    sys.exit(main())
