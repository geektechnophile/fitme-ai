"""Template `garment_validate`: settles an outfit on its mannequin, finishes it, checks it, photographs it.

Run as `python -m fitme.blender.garment job.json`, in its own process so that all memory is handed
back when it ends. A garment that fails its check is simulated again with a wider collision margin
and smaller steps, twice at most. After that a person has to look at it.
"""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)

from fitme.blender import TEMPLATE_VERSION
from fitme.blender.cloth import fit
from fitme.blender.common import reset
from fitme.blender.dress import garment
from fitme.blender.seen import look
from fitme.blender.studio import mannequin, shoot, studio
from fitme.body.model import Body
from fitme.garment.drawing import draw
from fitme.garment.finish import Outfit, finish
from fitme.garment.outfit import Dressed, assemble, frame_for
from fitme.garment.spec import GarmentSpec

RETRIES = 2  # the most the design allows


def faults(outfit: Outfit, seen: list[dict]) -> list[str]:
    """What is wrong with a finished outfit, in words a catalogue manager can act on."""
    out = []
    for clear, x in zip(outfit.report, seen, strict=True):
        name = x["piece"]
        if clear["penetration_count"]:
            out.append(f"{name}: {clear['penetration_count']} points are up to "
                       f"{clear['penetration_mm']:.1f} mm inside the skin")
        if x["clipping"]:
            what = "skin" if x["skin_through_cm2"] >= x["layer_through_cm2"] else "layer"
            out.append(f"{name}: the {'skin' if what == 'skin' else 'layer below'} shows through on "
                       f"{x[f'{what}_through_cm2']:.1f} square centimetres")
        if x["hole_cm2"] > 0 and x["clipping"] and not x["skin_through_cm2"] and not x["layer_through_cm2"]:
            out[-1] = f"{name}: {x['hole_cm2']:.1f} square centimetres of skin are missing where nothing covers them"
        out += [f"{name}: the {m} can't be seen" for m in x["missing"]]
    return out


def settle(spec: GarmentSpec, dressed: Dressed, sim: dict) -> tuple[Outfit | None, dict]:
    """One attempt: simulate, finish and check."""
    result = fit(dressed.body, dressed.cloths, dressed.fabrics, sim)
    tried = {"cloth_substeps": sim["cloth_substeps"], "collision_margin": sim["collision_margin"],
             "simulation_seconds": result["seconds"], "simulated": result["report"]}
    burst = [r["piece"] for r in result["report"] if r["exploded"]]
    if burst:
        return None, tried | {"faults": [f"{b[3:]}: the cloth exploded" for b in burst]}
    outfit = finish(spec.ordered(), dressed.piece_of, dressed.cloths, result["settled"], result["standing"])
    # the settled points in the RAW cloth's own vertex order — the swing test needs
    # these (outfit.settled belongs to the refined cloths, a different vertex count)
    outfit.raw_settled = result["settled"]
    seen = look(outfit)
    return outfit, tried | {"finished": outfit.report, "before_join_cleanup": outfit.before_join_cleanup,
                            "seen": seen, "faults": faults(outfit, seen)}


def settle_attempts(spec: GarmentSpec, dressed: Dressed, sim: dict, max_retries: int):
    """The retry loop shared by the garment templates. Returns (tries, best, sim_used)."""
    sim = dict(sim)
    tries, best = [], None
    for _ in range(1 + min(max_retries, RETRIES)):
        outfit, tried = settle(spec, dressed, sim)
        tries.append(tried)
        if outfit is not None and (best is None or attempt_rank(tried) < attempt_rank(tries[best[1]])):
            best = outfit, len(tries) - 1
        if not tried["faults"]:
            break
        sim = {"cloth_substeps": round(sim["cloth_substeps"] * 1.5),
               "collision_margin": round(sim["collision_margin"] * 1.3, 5)}
    return tries, best, sim


def attempt_rank(attempt: dict) -> tuple:
    """Prefer fewer fault types, then less penetration in the exported geometry."""
    rows = attempt.get("finished") or []
    return (len(attempt.get("faults") or []),
            sum(int(r.get("penetration_count", 0)) + int(r.get("layer_penetration_count", 0)) for r in rows),
            max((float(r.get("penetration_mm", 0)) for r in rows), default=0.0))


def objects(spec: GarmentSpec, outfit: Outfit, folder: Path) -> list:
    """The mannequin and its garments as Blender objects, with materials."""
    body, work = outfit.body, folder / "materials"
    work.mkdir(parents=True, exist_ok=True)
    things = [mannequin(body, work, outfit.bare, **spec.underneath())]
    for i, (one, points) in enumerate(zip(outfit.pieces, outfit.points, strict=True)):
        things.append(garment(f"piece{i}", one, points, work))
    return things


def photograph(spec: GarmentSpec, outfit: Outfit, folder: Path, path: Path, pixels: int, samples: int) -> None:
    """Front and back, side by side."""
    reset()
    things = objects(spec, outfit, folder)
    half = 0.33 * outfit.body.stature
    for o in things:
        back = o.copy()
        bpy.context.scene.collection.objects.link(back)
        o.location, back.location = (half, 0, 0), (3 * half, 0, 0)
        back.rotation_euler = (0, 0, math.pi)
    studio(4 * half, -0.02 * outfit.body.stature, 1.03 * outfit.body.stature, pixels, samples)
    shoot(path)


def export_preview(outfit: Outfit, folder: Path, path: Path) -> None:
    """The settled garment on its own: the gallery's 3D preview."""
    reset()
    work = folder / "materials"
    work.mkdir(parents=True, exist_ok=True)
    for i, (one, points) in enumerate(zip(outfit.pieces, outfit.points, strict=True)):
        garment(f"piece{i}", one, points, work)
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", export_yup=True, export_skins=False,
        export_animations=False, export_morph=False, export_extras=True, export_normals=True,
        export_texcoords=True, export_image_format="AUTO", export_cameras=False,
        export_lights=False)


def main(job_file: str) -> None:
    job = json.loads(Path(job_file).read_text())
    start = time.time()
    spec = GarmentSpec.model_validate(job["spec"])
    frame = frame_for(Body.load(job["body"]))
    folder = Path(job["folder"])
    # Cloth is built from the verified pattern_ir.json when the folder has
    # one; the procedural assemble() path is the explicit fallback.
    from fitme.garment.ir_cloth import ir_dressed_for_spec
    dressed, ir_doc, ir_used = None, None, False
    try:
        dressed, ir_doc, ir_used = ir_dressed_for_spec(spec, folder, frame, frame)
    except Exception as exc:
        print(f"IR cloth unavailable ({type(exc).__name__}: {exc}); using procedural panels", file=sys.stderr)
        dressed, ir_doc, ir_used = None, None, False
    if dressed is None:
        dressed = assemble(spec, frame, frame)
    sim = {"cloth_substeps": job["cloth_substeps"], "collision_margin": job["collision_margin"]}
    try:
        tries, best, sim = settle_attempts(spec, dressed, sim, job["max_retries"])
    except Exception:
        if not ir_used:
            raise
        print("IR cloth failed to settle/finish; falling back to procedural panels", file=sys.stderr)
        dressed = assemble(spec, frame, frame)
        ir_used = False
        tries, best, sim = settle_attempts(spec, dressed, sim, job["max_retries"])
    pieces = [spec.ordered()[i] for i in dressed.piece_of]
    if ir_used and ir_doc is not None:
        from fitme.pattern_first.export import svg as ir_svg
        (folder / "pattern.svg").write_text(ir_svg(ir_doc), encoding="utf-8")
    else:
        (folder / "pattern.svg").write_text(draw(dressed.cloths, pieces, spec.name))
    if best is not None:
        photograph(spec, best[0], folder, folder / "thumbnail.jpg", job["pixels"], job["samples"])
        export_preview(best[0], folder, folder / "outfit.glb")
    cloths = [{"piece": p.name, "fabric": p.fabric.value, "points": len(c.rest),
               "finished_cm": {k: round(x * 100, 1) for k, x in c.dims.items() if isinstance(x, float)}}
              for p, c in zip(pieces, dressed.cloths, strict=True)]
    report = {"attempts": tries, "used": best[1] if best else None, "cloths": cloths,
              "cloth_source": "pattern_ir.json (verified)" if ir_used else "procedural assemble",
              "seconds": round(time.time() - start, 1), "blender": bpy.app.version_string,
              "template": f"garment_validate {TEMPLATE_VERSION}"}
    Path(job["report"]).write_text(json.dumps(report))


if __name__ == "__main__":
    main(sys.argv[1])
