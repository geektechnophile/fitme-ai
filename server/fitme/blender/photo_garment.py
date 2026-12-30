"""Template `photo_garment`: `garment_validate` with the shopper's photo printed on the cloth.

Run as `python -m fitme.blender.photo_garment job.json`, in its own process so all memory
is handed back when it ends. It settles and checks exactly like `garment_validate` (whose
functions it reuses untouched), then does Sprint 8's two additions before the photographs
and the export: texture projection (task 6.3) — the atlas picture of every piece is
reprinted with the photo's pixels, seams and stitching kept as shading — and the manifold
geometry report (task 6.4).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)
import numpy as np

from fitme.blender import TEMPLATE_VERSION
from fitme.blender.garment import RETRIES, export_preview, photograph, settle
from fitme.body.model import Body
from fitme.garment.drawing import draw
from fitme.garment.outfit import assemble, frame_for
from fitme.garment.spec import GarmentSpec
from fitme.photo import texture, validate


def _photo(path: str | None) -> tuple[np.ndarray, np.ndarray] | None:
    """The photo and its garment mask, as the texture projector wants them."""
    if not path:
        return None
    from PIL import Image

    from fitme.photo.qc import garment_mask

    array = np.asarray(Image.open(path).convert("RGB"))
    return array, garment_mask(array)


def main(job_file: str) -> None:
    job = json.loads(Path(job_file).read_text())
    start = time.time()
    spec = GarmentSpec.model_validate(job["spec"])
    frame = frame_for(Body.load(job["body"]))
    dressed = assemble(spec, frame, frame)
    sim = {"cloth_substeps": job["cloth_substeps"], "collision_margin": job["collision_margin"]}
    tries, best = [], None
    for _ in range(1 + min(job["max_retries"], RETRIES)):
        outfit, tried = settle(spec, dressed, sim)
        tries.append(tried)
        if outfit is not None and (best is None or len(tried["faults"]) < len(tries[best[1]]["faults"])):
            best = outfit, len(tries) - 1
        if not tried["faults"]:
            break
        sim = {"cloth_substeps": round(sim["cloth_substeps"] * 1.5),
               "collision_margin": round(sim["collision_margin"] * 1.3, 5)}
    folder = Path(job["folder"])
    pieces = [spec.ordered()[i] for i in dressed.piece_of]
    (folder / "pattern.svg").write_text(draw(dressed.cloths, pieces, spec.name))
    manifold = None
    if best is not None:
        front = _photo((job.get("photos") or {}).get("front"))
        back = _photo((job.get("photos") or {}).get("back"))
        if front is not None:
            for one in best[0].pieces:
                one.picture = texture.project(one.picture, one.layout, front, back)
        manifold = validate.report(best[0])
        photograph(spec, best[0], folder, folder / "thumbnail.jpg", job["pixels"], job["samples"])
        export_preview(best[0], folder, folder / "outfit.glb")
    cloths = [{"piece": p.name, "fabric": p.fabric.value, "points": len(c.rest),
               "finished_cm": {k: round(x * 100, 1) for k, x in c.dims.items() if isinstance(x, float)}}
              for p, c in zip(pieces, dressed.cloths, strict=True)]
    report = {"attempts": tries, "used": best[1] if best else None, "cloths": cloths,
              "manifold": manifold,
              "seconds": round(time.time() - start, 1), "blender": bpy.app.version_string,
              "template": f"photo_garment {TEMPLATE_VERSION}"}
    Path(job["report"]).write_text(json.dumps(report))


if __name__ == "__main__":
    main(sys.argv[1])
