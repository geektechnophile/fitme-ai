"""Template `outfit_fit`: settles an outfit on its wearer and writes Output 2 and the fit report.

Run as `python -m fitme.blender.fitting job.json`, in its own process so that all memory is handed
back when it ends. The outfit is cut for the bodies in `cut` (one per piece: a size's mannequin in
auto mode, the wearer for custom tailoring) and worn by the body in `body`. A piece that fails its
check is simulated again with a wider collision margin and smaller steps, twice at most.

Writes `output2.glb` (the dressed avatar for 360° viewing), `fit_reconciliation_report.json`
(what was asked for, what was cut, how the cloth sits), `pattern.svg`, `thumbnail.jpg` and the
template's own `check.json`.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)

from fitme.blender import TEMPLATE_VERSION
from fitme.blender.common import reset
from fitme.blender.garment import RETRIES, attempt_rank, objects, photograph, settle, settle_attempts
from fitme.body.model import Body
from fitme.fitting import reconcile
from fitme.pipeline_events import record as record_progress
from fitme.garment.drawing import draw
from fitme.garment.outfit import assemble, frame_for, placement_record
from fitme.garment.spec import GarmentSpec


def export_glb(spec: GarmentSpec, outfit, folder: Path, path: Path) -> None:
    """Output 2: the dressed avatar as one .glb, for smooth 360° rotation and zoom."""
    reset()
    objects(spec, outfit, folder)
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format="GLB", export_yup=True, export_skins=False,
        export_animations=False, export_morph=False, export_extras=True, export_normals=True,
        export_texcoords=True, export_image_format="AUTO", export_cameras=False,
        export_lights=False)


def main(job_file: str) -> None:
    job = json.loads(Path(job_file).read_text())
    start = time.time()
    spec = GarmentSpec.model_validate(job["spec"])
    worn = frame_for(Body.load(job["body"]))
    frames = [frame_for(Body.load(p)) for p in job["cut"]]
    progress = job.get("pipeline_events")
    # Cloth is built from the verified pattern_ir.json when the folder has
    # one; the procedural assemble() path is the explicit fallback.
    from fitme.garment.ir_cloth import ir_dressed_for_spec
    dressed, ir_doc, ir_used = None, None, False
    try:
        dressed, ir_doc, ir_used = ir_dressed_for_spec(
            spec, Path(job["folder"]), frames[0] if frames else worn, worn)
    except Exception as exc:
        print(f"IR cloth unavailable ({type(exc).__name__}: {exc}); using procedural panels", file=sys.stderr)
        dressed, ir_doc, ir_used = None, None, False
    if dressed is None:
        dressed = assemble(spec, frames, worn, ease=job.get("ease"),
                           extra_ease=max(0.0, float(job.get("ease_boost_cm") or 0.0)) / 100.0,
                           progress=progress)
    # Preserve the actual initial placement for future jobs; do not reconstruct it
    # from the settled mesh or claim these preconnected surfaces are unsewn panels.
    try:
        (Path(job["folder"]) / "initial_placement.json").write_text(
            json.dumps(placement_record(dressed), indent=2, allow_nan=False) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError) as exc:
        print(f"Placement snapshot unavailable: {type(exc).__name__}: {exc}", file=sys.stderr)
    record_progress(progress, "garment_settle", "running", "Settling the assembled procedural garment")
    sim = {"cloth_substeps": job["cloth_substeps"], "collision_margin": job["collision_margin"]}
    try:
        tries, best, sim = settle_attempts(spec, dressed, sim, job["max_retries"])
    except Exception:
        if not ir_used:
            raise
        print("IR cloth failed to settle/finish; falling back to procedural panels", file=sys.stderr)
        dressed = assemble(spec, frames, worn, ease=job.get("ease"),
                           extra_ease=max(0.0, float(job.get("ease_boost_cm") or 0.0)) / 100.0,
                           progress=progress)
        ir_used = False
        tries, best, sim = settle_attempts(spec, dressed, sim, job["max_retries"])
    record_progress(progress, "garment_settle", "done" if best is not None else "failed",
                    "Settling attempts finished" if best is not None else "No settled garment produced")
    folder = Path(job["folder"])
    pieces = [spec.ordered()[i] for i in dressed.piece_of]
    record_progress(progress, "procedural_pattern_preview", "running", "Generating the 2D pattern from the flattened garment panels")
    if ir_used and ir_doc is not None:
        from fitme.pattern_first.export import svg as ir_svg
        (folder / "pattern.svg").write_text(ir_svg(ir_doc), encoding="utf-8")
    else:
        (folder / "pattern.svg").write_text(draw(dressed.cloths, pieces, spec.name))
    record_progress(progress, "procedural_pattern_preview", "done", "2D pattern generated from the flattened garment panels")
    info = {"template": f"outfit_fit {TEMPLATE_VERSION}", "blender": bpy.app.version_string,
            "cloth_source": "pattern_ir.json (verified)" if ir_used else "procedural assemble",
            "seconds": round(time.time() - start, 1)} | job["plan"]
    swing = None
    record_progress(progress, "fit_report", "running", "Preparing fit reconciliation")
    if best is not None:
        outfit, used = best
        tried = tries[used]
        report = reconcile(spec.name, info, dressed.cloths, dressed.piece_of, outfit.settled,
                           outfit.body, tried["simulated"], tried["seen"], outfit.report)
        report["faults"] = tried["faults"]
        if not tried["faults"] and job.get("swing_check", True):
            # The walk-swing test (owner, 24 Dec): a clean standing fit can still tear
            # the moment the walk swings the arms — catch it here, in seconds.
            from fitme.blender.cloth import swing_check
            from fitme.garment.check import SWING_TORN

            sw = swing_check(dressed.body, dressed.cloths, dressed.fabrics, sim,
                             outfit.raw_settled)
            swing = {"torn": sw["torn"], "seconds": sw["seconds"]}
            if sw["torn"]:
                msg = SWING_TORN.format(pieces=", ".join(sw["torn"]))
                tried["faults"] = list(tried["faults"]) + [msg]
                report["faults"] = list(report.get("faults") or []) + [msg]
    else:
        report = {"schema_version": "1.0", "outfit": spec.name,
                  "faults": [f for t in tries for f in t["faults"]]} | info
    (folder / "fit_reconciliation_report.json").write_text(json.dumps(report, indent=2) + "\n")
    record_progress(progress, "fit_report", "done" if best is not None else "failed",
                    "Fit report written" if best is not None else "Report contains faults; no settled garment")
    if best is not None:
        record_progress(progress, "fitted_glb", "running", "Exporting the fitted model")
        export_glb(spec, best[0], folder, folder / "output2.glb")
        record_progress(progress, "fitted_glb", "done", "Fitted GLB exported")
        record_progress(progress, "fit_thumbnail", "running", "Rendering fit thumbnail")
        photograph(spec, best[0], folder, folder / "thumbnail.jpg", job["pixels"], job["samples"])
        record_progress(progress, "fit_thumbnail", "done", "Fit thumbnail rendered")
    check = {"attempts": tries, "used": best[1] if best else None,
             "seconds": round(time.time() - start, 1), "blender": bpy.app.version_string,
             "swing": swing,
             "ease_boost_cm_used": float(job.get("ease_boost_cm") or 0.0),
             "faults": list(report.get("faults") or []),
             "template": f"outfit_fit {TEMPLATE_VERSION}"}
    Path(job["report"]).write_text(json.dumps(check))


if __name__ == "__main__":
    main(sys.argv[1])
