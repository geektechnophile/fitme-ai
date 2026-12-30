"""Virtual fitting: drape a catalogue outfit onto a shopper's avatar, in either fit mode.

`auto_size_tier` cuts every piece for the closest standard size's mannequin (a small shirt with
medium trousers is allowed); `custom_tailored` cuts on the wearer with configurable ease. Either
way the cloth is settled on the wearer and written out as a dressed `.glb` with a
`fit_reconciliation_report.json`: what was asked for, what was cut, and how the cloth sits.

Run as `python -m fitme.fitting --avatar avatars/sample --outfit young-adults-male-polo-shirt`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from fitme.body.model import Body
from fitme.body.sizes import (DECIDES, Pick, SizeChart, default_chart, group_of, mannequin, pick)
from fitme.garment.check import Surface
from fitme.garment.catalogue import entries
from fitme.garment.mesh import Cloth
from fitme.garment.outfit import frame_for
from fitme.garment.spec import EASE, GarmentSpec, Piece

SERVER = Path(__file__).parent.parent
SIM = {"cloth_substeps": 10, "collision_margin": 0.003, "max_retries": 2}
LIMIT = 1800  # seconds one fitting may take, retries included
FAR_MM = 50.0  # anything farther than this from the skin is just "loose"


class Mode(StrEnum):
    auto = "auto_size_tier"
    custom = "custom_tailored"


# ---------------------------------------------------------------- tension and clearance zones

ZONES = (("spine", "trunk"), ("hip", "trunk"), ("pelvis", "trunk"), ("root", "trunk"),
         ("clavicle", "shoulder"), ("shoulder", "shoulder"),
         ("neck", "head & neck"), ("head", "head & neck"), ("eye", "head & neck"),
         ("upperarm", "upper arm"), ("lowerarm", "forearm"), ("wrist", "forearm"),
         ("metacarpal", "hand"), ("finger", "hand"), ("hand", "hand"),
         ("upperleg", "thigh"), ("lowerleg", "calf"), ("foot", "foot"), ("toe", "foot"))


def region_of(bone: str) -> str:
    """The body zone a skeleton bone belongs to."""
    for prefix, name in ZONES:
        if bone.startswith(prefix):
            return name
    return bone


def face_regions(body: Body) -> np.ndarray:
    """The body zone of every body face: the zone most of its corners follow."""
    names = np.array(body.bones)[body.weight_idx[np.arange(len(body.vertices)),
                                                 body.weight_val.argmax(1)]]
    corner = np.array([region_of(n) for n in names], dtype=object)
    out = np.empty(len(body.faces), dtype=object)
    for i, row in enumerate(corner[body.faces]):
        out[i] = max(set(row), key=list(row).count)
    return out


def piece_zones(settled: np.ndarray, rest: np.ndarray, faces: np.ndarray, skin: Surface,
                tree: cKDTree, regions: np.ndarray) -> list[dict]:
    """Where one piece pulls tight and where it gapes, by body zone.

    `faces` are quads sharing topology between `rest` (the cut) and `settled` (what the simulation
    produced). Stretch is the settled edge length over the cut edge length; clearance is how far
    the face centre sits off the skin, in millimetres, capped at 50.
    """
    edges = [np.stack([np.linalg.norm(x[faces[:, i]] - x[faces[:, (i + 1) % 4]], axis=1)
                       for i in range(4)], 1) for x in (settled, rest)]
    stretch = (edges[0] / np.maximum(edges[1], 1e-9)).mean(1)
    good = np.isfinite(stretch) & (edges[1].mean(1) > 1e-9)
    centre = settled[faces].mean(1)
    clearance = np.clip(skin.depth(centre)[0], -0.05, 1.0) * 1000
    clearance = np.minimum(clearance, FAR_MM)
    zone = regions[tree.query(centre)[1]]
    out = []
    for name in sorted(set(zone.tolist())):
        m = good & (zone == name)
        if not m.any():
            continue
        out.append({"zone": name, "faces": int(m.sum()),
                    "stretch_mean": round(float(stretch[m].mean()), 3),
                    "stretch_peak": round(float(np.percentile(stretch[m], 95)), 3),
                    "clearance_mm_min": round(float(clearance[m].min()), 1),
                    "clearance_mm_median": round(float(np.median(clearance[m])), 1)})
    out.sort(key=lambda z: -z["stretch_peak"])
    return out


# ---------------------------------------------------------------- the plan: who gets cut for what


@dataclass(frozen=True)
class PiecePlan:
    piece: Piece
    category: str  # which measurements decide the size
    pick: Pick | None  # the chosen size in auto mode
    cut_for: object  # BodyFrame: what this piece is cut for


@dataclass(frozen=True)
class FitPlan:
    mode: Mode
    spec: GarmentSpec
    worn_by: object  # BodyFrame of the shopper
    chart: SizeChart
    ease: dict[str, float] | None  # metres, per part; None keeps the style's own ease
    pieces: list[PiecePlan] = field(default_factory=list)
    entry_id: str | None = None
    variant: str = ""

    def cut_frames(self) -> list:
        return [p.cut_for for p in self.pieces]

    def to_dict(self) -> dict:
        return {
            "mode": self.mode.value, "entry": self.entry_id, "variant": self.variant,
            "chart": self.chart.source,
            "body_cm": {"stature": round(self.worn_by.stature * 100, 1)}
                       | {k: round(v * 100, 1) for k, v in self.worn_by.girth.items()},
            "ease_cm": None if self.ease is None else {k: round(v * 100, 1)
                                                       for k, v in self.ease.items()},
            "sizes": [{"piece": p.piece.name, "category": p.category,
                       **({"tier": p.pick.tier, "label": p.pick.label, "inside": p.pick.inside,
                           "decided_by": p.pick.decided_by, "margin_mm": p.pick.margin_mm,
                           "next_best": p.pick.next_best} if p.pick else {"tier": "custom"})}
                      for p in self.pieces],
        }


def decide(entry_category: str, spec: GarmentSpec, piece: Piece) -> str:
    """Which measurements choose the size of this piece."""
    if piece.kind in ("trousers", "skirt"):
        return "bottom"
    if piece.kind == "drape":
        return "ethnic"
    if len(spec.pieces) == 1 and entry_category in DECIDES:
        return entry_category
    return "top"


def plan(spec: GarmentSpec, worn_by, mode: Mode | str, sex: str, age: float,
         entry_category: str = "", entry_id: str | None = None, variant: str = "",
         ease: dict[str, float] | None = None, chart: SizeChart | None = None) -> FitPlan:
    """Decide what every piece is cut for. The outfit is always worn by `worn_by`."""
    mode = Mode(mode)
    group = group_of(age)
    chart = chart or default_chart(group, sex)
    made: dict[str, object] = {}
    pieces = []
    for p in spec.ordered():
        key = decide(entry_category, spec, p)
        if mode == Mode.auto:
            pk = pick(worn_by.girth, chart, key)
            if pk.tier not in made:
                made[pk.tier] = frame_for(mannequin(group, sex, pk.tier, chart))
            pieces.append(PiecePlan(p, key, pk, made[pk.tier]))
        else:
            pieces.append(PiecePlan(p, key, None, worn_by))
    return FitPlan(mode, spec, worn_by, chart, ease, pieces, entry_id, variant)


# ---------------------------------------------------------------- the fit reconciliation report


def reconcile(name: str, info: dict, cloths: list[Cloth], piece_of: list[int],
              settled: list[np.ndarray], body: Body, measured: list[dict], seen: list[dict],
              clearance: list[dict]) -> dict:
    """What was asked for, what was cut, and how the cloth now sits on the body.

    `measured` is `check.Checker.measure` per cloth, `clearance` is the finished outfit's own
    report per piece, `seen` is the eye check per piece. `info` carries the plan and the
    software's name and version.
    """
    skin = Surface(body.vertices, body.faces)
    regions = face_regions(body)
    tree = cKDTree(body.vertices[body.faces].mean(1))
    sizes = info.get("sizes", [])
    rows = []
    for j in range(len(sizes)):
        mine = [i for i, k in enumerate(piece_of) if k == j]
        zones = sorted((z for i in mine for z in piece_zones(settled[i], cloths[i].rest,
                                                             cloths[i].faces, skin, tree, regions)),
                       key=lambda z: -z["stretch_peak"])
        stretch = {"median": max(measured[i]["stretch_median"] for i in mine),
                   "p95": max(measured[i]["stretch_p95"] for i in mine),
                   "max": max(measured[i]["stretch_max"] for i in mine)}
        gaps = np.concatenate([np.clip(skin.depth(settled[i])[0], -0.05, 0.05) for i in mine]) * 1000
        rows.append({
            "piece": sizes[j]["piece"], "size": sizes[j],
            "cut_cm": {k: round(x * 100, 1) for k, x in cloths[mine[0]].dims.items()
                       if isinstance(x, float)},
            "stretch": stretch,
            "clearance_mm": {"min": round(float(gaps.min()), 1),
                             "median": round(float(np.median(gaps)), 1),
                             "max": round(float(gaps.max()), 1)},
            "penetration": {"count": clearance[j]["penetration_count"],
                            "mm": clearance[j]["penetration_mm"]},
            "holes_cm2": seen[j].get("hole_cm2", 0.0),
            "zones": zones,
        })
    return {"schema_version": "1.0", "outfit": name,
            "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
            **info, "pieces": rows}


# ---------------------------------------------------------------- running the Blender template


def save_plan(plan: FitPlan, out: Path | str, cut_files: list[Path]) -> Path:
    """Persist the fit's own cut, so the ramp walk wears the garment that was fitted.

    Writes `fit_plan/fit_plan.json` (mode, ease in metres, sizes) plus one saved body per
    distinct cut frame; `cut_files` holds one saved body per `plan.pieces` entry, in the
    outfit's own piece order. Returns the folder.
    """
    out = Path(out)
    folder = out / "fit_plan"
    folder.mkdir(parents=True, exist_ok=True)
    saved: dict[str, str] = {}
    names: list[str] = []
    for src in cut_files:
        key = str(src)
        if key not in saved:
            saved[key] = f"cut_{len(saved)}.npz"
            shutil.copy2(src, folder / saved[key])
        names.append(saved[key])
    doc = plan.to_dict() | {"schema_version": "1.0", "ease_m": plan.ease, "cut_files": names}
    (folder / "fit_plan.json").write_text(json.dumps(doc, indent=1))
    return folder


def fit_outfit(body: Path | str, spec: GarmentSpec, plan: FitPlan, out: Path | str,
               options: dict | None = None) -> dict:
    """Settle the outfit on the body, export Output 2 and the report. Leaves nothing half done."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    # Never expose a previous attempt's placement as the current fit.
    (out / "initial_placement.json").unlink(missing_ok=True)
    # Each retry starts a fresh operation log; previous attempts must not look current.
    try:
        (out / "pipeline_events.jsonl").write_text("", encoding="utf-8")
    except OSError:
        pass
    work = Path(tempfile.mkdtemp(prefix=".fit.", dir=out))
    try:
        cuts, made = [], {}
        for p in plan.pieces:
            key = id(p.cut_for)
            if key not in made:
                made[key] = work / f"cut{len(made)}.npz"
                p.cut_for.body.save(made[key])  # type: ignore[attr-defined]
            cuts.append(made[key])
        job = {"spec": spec.model_dump(mode="json"), "body": str(body),
               "cut": [str(p) for p in cuts], "ease": plan.ease, "plan": plan.to_dict(),
               "folder": str(work), "report": str(work / "check.json"),
               "fit_report": str(work / "fit_reconciliation_report.json"),
               "output": str(work / "output2.glb"),
               "pipeline_events": str(out / "pipeline_events.jsonl")} | (SIM | {"pixels": 900, "samples": 12}) | (options or {})
        (work / "job.json").write_text(json.dumps(job))
        # one thread each: several fittings run side by side, and more threads only get in the way
        env = os.environ | {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "PYTHONPATH":
                            os.pathsep.join([str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
        run = subprocess.run([sys.executable, "-m", "fitme.blender.fitting", str(work / "job.json")],
                             capture_output=True, text=True, timeout=LIMIT, env=env)
        from fitme.server.diagnostics import capture
        capture(out, 'fitting_diagnostics.log', run.stdout, run.stderr)
        if run.returncode or not (work / "check.json").exists():
            raise RuntimeError(f"Blender stopped with code {run.returncode}: {run.stderr[-1500:]}")
        check = json.loads((work / "check.json").read_text())
        for name in ("output2.glb", "fit_reconciliation_report.json", "thumbnail.jpg",
                     "pattern.svg", "job.json", "check.json", "initial_placement.json"):
            if (work / name).exists():
                shutil.copy2(work / name, out / name)
        shutil.rmtree(work / "materials", ignore_errors=True)
        # the walk re-assembles this garment: without the cut frames and ease it would
        # cut a different, tighter outfit straight on the body and the cloth would tear
        save_plan(plan, out, cuts)
        return check
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    """0: the outfit passed. 1: something broke. 2: bad input. 3: a person should look."""
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"  # nothing here needs the graphics card
    p = argparse.ArgumentParser(prog="fitme.fitting", description="Dress an avatar in a catalogue "
                                "outfit, in automatic size-tier or custom-tailored mode.")
    p.add_argument("--avatar", help="folder from fitme.avatar: body.npz + measurements.json")
    p.add_argument("--body", help="a body.npz to wear the outfit (with --sex and --age)")
    p.add_argument("--sex", choices=["male", "female"])
    p.add_argument("--age", type=float)
    p.add_argument("--outfit", help="catalogue id, or how it starts (see fitme.library --list)")
    p.add_argument("--spec", help="a GarmentSpec JSON instead (a photo-built gallery outfit)")
    p.add_argument("--variant", default="", help="which variant of the outfit, if it has several")
    p.add_argument("--mode", default=Mode.auto.value, choices=list(Mode),
                   help="auto_size_tier (default) or custom_tailored")
    p.add_argument("--ease-boost-cm", type=float, default=0.0,
                   help="extra room added to every part's cut, in cm (the tear repair)")
    p.add_argument("--ease", action="append", default=[], metavar="PART=CM",
                   help="ease in custom mode: chest=2 or one value for every part, in centimetres")
    p.add_argument("--cloth-substeps", type=int, dest="cloth_substeps",
                   help="override the cloth quality steps (agent repair path)")
    p.add_argument("--collision-margin", type=float, dest="collision_margin",
                   help="override the collision margin in metres (agent repair path)")
    p.add_argument("--look", help='colour and fabric for every piece, JSON: '
                   '{"palette_id": "sage"} or {"colour": "#9caf88"}, and {"fabric": "linen"}')
    p.add_argument("--out", help="folder to write into (default: fits/<avatar>-<outfit>-<mode>)")
    a = p.parse_args(argv)
    if not (a.outfit or a.spec):
        p.error("say which outfit to fit: --outfit <catalogue id> or --spec <spec.json>")
    if bool(a.avatar) == bool(a.body):
        p.error("give either --avatar or --body")
    ease = parse_ease(a.ease, p)
    try:
        look = json.loads(a.look) if a.look else None
        body, sex, age, avatar_id = load_wearer(a)
        if a.spec:
            spec = GarmentSpec.model_validate(json.loads(Path(a.spec).read_text()))
            entry_id = "".join(c if c.isalnum() else "-" for c in spec.name.lower())[:40]
            entry = type("Outfit", (), {"id": entry_id, "name": spec.name, "category": ""})()
        else:
            entry, spec = find_outfit(a.outfit, a.variant)
        if look:
            from fitme.garment.colourways import apply_look

            spec = apply_look(spec, look)   # the owner's colour and fabric choice
    except (OSError, ValueError, KeyError) as e:
        print(str(e), file=sys.stderr)
        return 2
    worn = frame_for(body)
    pl = plan(spec, worn, a.mode, sex, age, entry.category, entry.id, a.variant, ease)
    out = Path(a.out or f"fits/{avatar_id or 'body'}-{entry.id}-{a.variant + '-' if a.variant else ''}"
                          f"{Mode(a.mode).value}")
    print(f"Fitting {entry.name} on {avatar_id or 'the body'} — {Mode(a.mode).value}"
          + (f", ease {a.ease}" if a.ease else ""))
    check = fit_outfit(Path(a.avatar) / "body.npz" if a.avatar else a.body, spec, pl, out,
                       {k: v for k, v in {"cloth_substeps": a.cloth_substeps,
                                          "collision_margin": a.collision_margin,
                                          "ease_boost_cm": a.ease_boost_cm or None}.items()
                        if v is not None})
    used = check["attempts"][check["used"] if check["used"] is not None else -1]
    faults = used["faults"]
    print(f"Output 2: {out}/output2.glb — report: {out}/fit_reconciliation_report.json")
    for f in faults:
        print(f"  {f}")
    print(f"{check['seconds']} s")
    return 3 if faults else 0


def parse_ease(values: list[str], p) -> dict[str, float] | None:
    """`chest=2` or a bare `2`, in centimetres, into metres per part."""
    if not values:
        return None
    out = {}
    for one in values:
        if "=" in one:
            key, _, x = one.partition("=")
            if key not in EASE[next(iter(EASE))]:
                p.error(f"--ease: no such part {key!r} (try chest, waist, hip, thigh, arm, calf)")
            try:
                out[key] = float(x) / 100
            except ValueError:
                p.error(f"--ease: not a number: {x!r}")
        else:
            try:
                out.update({k: float(one) / 100 for k in EASE[next(iter(EASE))]})
            except ValueError:
                p.error(f"--ease: not a number: {one!r}")
    return out


def load_wearer(a) -> tuple[Body, str, float, str]:
    if a.avatar:
        folder = Path(a.avatar)
        body = Body.load(folder / "body.npz")
        m = json.loads((folder / "measurements.json").read_text())
        return body, m["sex"], float(m["age"]), m.get("avatar_id", folder.name)
    if not (a.sex and a.age is not None):
        raise ValueError("--body needs --sex and --age to pick a size chart")
    return Body.load(a.body), a.sex, a.age, Path(a.body).stem


def find_outfit(name: str, variant: str) -> tuple[object, GarmentSpec]:
    found = [e for e in entries() if e.id.startswith(name)]
    if not found:
        raise KeyError(f"no catalogue outfit starts with {name!r} (see fitme.library --list)")
    if len(found) > 1:
        raise KeyError(f"{name!r} starts several outfits: {', '.join(e.id for e in found)}")
    e = found[0]
    for v, spec in e.variants:
        if v.lower() == variant.lower():
            return e, spec
    raise KeyError(f"{e.id} has no variant {variant!r}; it has "
                   f"{', '.join(repr(v) for v, _ in e.variants) or 'none'}")


if __name__ == "__main__":
    sys.exit(main())
