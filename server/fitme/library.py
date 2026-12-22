"""The garment library: every catalogue garment, settled on its mannequin, checked and photographed.

    python -m fitme.library --list
    python -m fitme.library young-adults-male-polo-shirt
    python -m fitme.library --wave 1 --workers 4

Writes `<out>/<outfit_id>/` holding `outfit.json` (what it is, its sizes and its check),
`thumbnail.jpg` (front and back) and `pattern.svg` (the flat pattern at real size), and an index of
all of them, `<out>/library.json`. A garment that hasn't changed since it was last built is skipped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from fitme import __version__
from fitme.body.sizes import GROUPS, TIERS, default_chart
from fitme.garment.catalogue import Entry, entries, slug
from fitme.garment.fabrics import PRESETS
from fitme.garment.spec import GarmentSpec

SERVER = Path(__file__).parent.parent
SCHEMA = "1.0"
SIM = {"cloth_substeps": 10, "collision_margin": 0.003, "max_retries": 2}
LIMIT = 1800  # seconds one garment may take, retries included


@dataclass(frozen=True)
class Build:
    """One garment for one sex in one size."""

    entry: Entry
    variant: str
    spec: GarmentSpec
    sex: str
    tier: str = "M"

    @property
    def id(self) -> str:
        sex = self.sex if self.entry.gender == "unisex" else ""
        return slug(*filter(None, (self.entry.id, self.variant, sex, self.tier)))

    @property
    def title(self) -> str:
        style = f" ({self.variant})" if self.variant else ""
        who = {"male": "boys" if GROUPS[self.entry.group][1] < 20 else "men",
               "female": "girls" if GROUPS[self.entry.group][1] < 20 else "women"}[self.sex]
        return f"{self.entry.name}{style}, {self.entry.group.replace('_', ' ')}, {who}, {self.tier}"


class Outfit(BaseModel):
    """Contents of outfit.json."""

    schema_version: str = SCHEMA
    outfit_id: str
    status: Literal["passed", "needs_review"]
    faults: list[str]  # empty when it passed
    created_at: datetime
    name: str
    variant: str
    category: str
    sex: Literal["male", "female"]
    age_group: str
    ages: tuple[int, int]
    simulation_wave: int
    default_fabric: str
    size: dict  # the tier and the body it is cut for
    view_coverage: Literal["front_only", "front_back"] = "front_back"
    spec: GarmentSpec
    fabrics: dict[str, dict]  # cloth settings of every fabric in it
    cloths: list[dict]  # finished measurements of every piece
    check: dict  # every attempt, and which one was kept
    seconds: float
    fingerprint: str
    software: str = f"fitme {__version__}"
    template: str
    blender: str


def builds(wave: int | None = None, names: Iterable[str] = (), tiers: Iterable[str] = ("M",),
           group: str | None = None) -> list[Build]:
    """The garments asked for. A name can be a whole id or the start of one."""
    names = tuple(names)
    out = [Build(e, v, spec, sex, tier) for e in entries() for v, spec in e.variants for sex in e.genders()
           for tier in tiers if wave in (None, e.wave) and group in (None, e.group)]
    for n in names:
        if not any(b.id.startswith(n) for b in out):
            raise KeyError(n)
    return [b for b in out if not names or b.id.startswith(names)]


def fingerprint(b: Build, options: dict) -> str:
    """Changes when the garment, its size, the settings or the code that makes it change."""
    h = hashlib.sha256()
    h.update(json.dumps([b.id, b.spec.model_dump(mode="json"), options,
                         default_chart(b.entry.group, b.sex).model_dump()], sort_keys=True).encode())
    folder = Path(__file__).parent
    for f in sorted([*folder.glob("garment/*.py"), *folder.glob("blender/*.py"), *folder.glob("body/*.py")]):
        if f.name not in ("catalogue.py", "avatar.py", "gait.py", "growth.py", "solve.py"):
            h.update(f.read_bytes())
    return h.hexdigest()[:16]


def finished(folder: Path, mark: str) -> Outfit | None:
    """The garment as it was built last time, if nothing has changed since."""
    try:
        o = Outfit.model_validate_json((folder / "outfit.json").read_text())
    except (OSError, ValueError):
        return None
    return o if o.fingerprint == mark and (folder / "pattern.svg").exists() else None


def make(b: Build, body: Path, out: Path, options: dict, mark: str) -> Outfit:
    """Run the Blender template for one garment and file the result. Leaves nothing half done."""
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix=f".{b.id[:80]}.", dir=out))
    try:
        job = {"spec": b.spec.model_dump(mode="json"), "body": str(body), "folder": str(work),
               "report": str(work / "check.json")} | options
        (work / "job.json").write_text(json.dumps(job))
        # one thread each: several garments run side by side, and more threads only get in the way
        env = os.environ | {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "PYTHONPATH": os.pathsep.join(
            [str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
        run = subprocess.run([sys.executable, "-m", "fitme.blender.garment", str(work / "job.json")],
                             capture_output=True, text=True, timeout=LIMIT, env=env)
        if run.returncode or not (work / "check.json").exists():
            raise RuntimeError(f"Blender stopped with code {run.returncode}: {run.stderr[-1500:]}")
        check = json.loads((work / "check.json").read_text())
        used = check["attempts"][check["used"] if check["used"] is not None else -1]
        row = next(r for r in default_chart(b.entry.group, b.sex).rows if r.tier == b.tier)
        size = {"tier": b.tier, "label": row.label, "height_cm": round(row.stature * 100, 1)} | {
            f"{k}_cm": [round(x * 100, 1) for x in getattr(row, k)] for k in ("chest", "waist", "hip")}
        e = b.entry
        o = Outfit(
            outfit_id=b.id, status="needs_review" if used["faults"] else "passed", faults=used["faults"],
            created_at=datetime.now(UTC), name=e.name, variant=b.variant, category=e.category, sex=b.sex,
            age_group=e.group, ages=(e.min_age, e.max_age), simulation_wave=e.wave, default_fabric=e.fabric,
            size=size, spec=b.spec, fabrics={p.fabric.value: PRESETS[p.fabric].to_dict() for p in b.spec.pieces},
            cloths=check["cloths"], check={"used": check["used"], "attempts": check["attempts"]},
            seconds=check["seconds"], fingerprint=mark, template=check["template"], blender=check["blender"])
        (work / "outfit.json").write_text(o.model_dump_json(indent=2) + "\n")
        for name in ("job.json", "check.json"):
            (work / name).unlink()
        shutil.rmtree(work / "materials", ignore_errors=True)
        work.chmod(0o755)  # temporary folders start out private to one user
        shutil.rmtree(out / b.id, ignore_errors=True)
        work.rename(out / b.id)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    return o


def build_library(wanted: list[Build], out: Path | str, workers: int = 1, again: bool = False,
                  pixels: int = 900, samples: int = 12, say=print) -> tuple[list[Outfit], dict[str, str]]:
    """Build every garment asked for. Returns the finished ones, and what stopped the others."""
    from fitme.body.sizes import mannequin

    out = Path(out)
    options = SIM | {"pixels": pixels, "samples": samples}
    marks = {b.id: fingerprint(b, options) for b in wanted}
    done = {} if again else {b.id: o for b in wanted if (o := finished(out / b.id, marks[b.id]))}
    left = [b for b in wanted if b.id not in done]
    if done:
        say(f"{len(done)} of {len(wanted)} are up to date.")
    broken: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="fitme-") as tmp, ThreadPoolExecutor(workers) as pool:
        bodies = {}
        for b in left:
            key = b.entry.group, b.sex, b.tier
            if key not in bodies:
                bodies[key] = Path(tmp) / ("-".join(key) + ".npz")
                mannequin(*key).save(bodies[key])
        jobs = {pool.submit(make, b, bodies[b.entry.group, b.sex, b.tier], out, options, marks[b.id]): b
                for b in left}
        try:
            for n, job in enumerate(as_completed(jobs), 1):
                b = jobs[job]
                try:
                    o = done[b.id] = job.result()
                    word = "passed" if o.status == "passed" else "LOOK AT"
                    say(f"[{n}/{len(left)}] {word:8}{b.title}  {o.seconds:.0f} s  {b.id}")
                    for f in o.faults:
                        say(f"{'':12}{f}")
                except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:
                    broken[b.id] = str(e)
                    say(f"[{n}/{len(left)}] FAILED  {b.title}  {b.id}\n{'':12}{str(e)[-600:]}")
        except KeyboardInterrupt:
            pool.shutdown(cancel_futures=True)
            raise
    index(out)
    return [done[b.id] for b in wanted if b.id in done], broken


def index(out: Path) -> None:
    """Rewrite library.json from everything in the folder."""
    rows = []
    for f in sorted(out.glob("*/outfit.json")):
        o = json.loads(f.read_text())
        rows.append({k: o[k] for k in ("outfit_id", "name", "variant", "category", "sex", "age_group", "ages",
                                       "simulation_wave", "default_fabric", "status", "faults")}
                    | {"size": o["size"]["tier"]})
    new = out / ".library.json"
    new.write_text(json.dumps({"schema_version": SCHEMA, "outfits": rows}, indent=1) + "\n")
    new.replace(out / "library.json")


def main(argv: list[str] | None = None) -> int:
    """0: every garment passed. 1: something broke. 2: no such garment. 3: some need a person to look."""
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"  # nothing here needs the graphics card
    p = argparse.ArgumentParser(prog="fitme.library", description="Build, check and photograph garments "
                                "from the catalogue.")
    p.add_argument("garments", nargs="*", help="ids, or how they start, such as young-adults-male (see --list)")
    p.add_argument("--wave", type=int, choices=[1, 2, 3], help="only garments of this simulation wave")
    p.add_argument("--group", choices=list(GROUPS), help="only garments of this age group")
    p.add_argument("--size", default="M", help="S, M, L or XL, or several such as S,M,L,XL (default: M)")
    p.add_argument("--out", default="gallery", help="folder to write into (default: gallery)")
    p.add_argument("--workers", type=int, default=1, help="garments built side by side, about 1.5 GB each")
    p.add_argument("--again", action="store_true", help="also rebuild garments that haven't changed")
    p.add_argument("--list", action="store_true", help="show the garments and stop")
    a = p.parse_args(argv)
    tiers = [t.strip().upper() for t in a.size.split(",")]
    if not set(tiers) <= set(TIERS):
        p.error("--size must be S, M, L or XL")
    try:
        wanted = builds(a.wave, a.garments, tiers, a.group)
    except KeyError as e:
        print(f"No garment here starts with {e.args[0]!r}. --list shows them all.", file=sys.stderr)
        return 2
    if a.list:
        for b in wanted:
            print(f"{b.id:72} wave {b.entry.wave}  {b.entry.fabric:10} {b.title}")
        print(f"{len(wanted)} garments")
        return 0
    if not (a.garments or a.wave or a.group):
        p.error("say which garments to build, or use --wave or --group")
    outfits, broken = build_library(wanted, a.out, max(a.workers, 1), a.again)
    review = [o.outfit_id for o in outfits if o.status != "passed"]
    print(f"\n{len(outfits) - len(review)} of {len(wanted)} passed. Saved in {a.out}/")
    if review:
        print(f"Needs a person to look: {', '.join(review)}")
    if broken:
        print(f"Not built: {', '.join(broken)}")
    return 1 if broken else 3 if review else 0


if __name__ == "__main__":
    sys.exit(main())
