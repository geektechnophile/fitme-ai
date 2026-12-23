"""Template `studio_render`: the canonical studio scene and one clean frame.

Also answers `--probe`: which render engine this machine can actually use. Run as
`python -m fitme.blender.render job.json` or `python -m fitme.blender.render --probe`.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)
import numpy as np

from fitme.blender import TEMPLATE_VERSION
from fitme.blender.common import reset
from fitme.blender.studio import SCENE_TEMPLATE, mannequin, scene, shoot
from fitme.body.model import Body

EEVEE_TEST = """
import bpy, sys
s = bpy.context.scene
for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        s.render.engine = name
        break
    except TypeError:
        continue
s.render.resolution_x = s.render.resolution_y = 48
s.render.filepath = sys.argv[-1]
bpy.ops.render.render(write_still=True)
"""


def eevee_name() -> str:
    for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            bpy.context.scene.render.engine = name
            return name
        except TypeError:
            continue
    return "BLENDER_EEVEE_NEXT"


def devices() -> dict:
    """What Cycles sees, without rendering anything."""
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.get_devices()
        seen = [{"type": d.type, "name": d.name} for d in prefs.devices]
    except Exception as e:  # a build without Cycles still has to answer
        seen = [{"error": str(e)}]
    return {"devices": seen,
            "optix": any(d.get("type") == "OPTIX" for d in seen),
            "cuda": any(d.get("type") == "CUDA" for d in seen)}


def probe_eevee(folder: Path | None = None) -> bool:
    """Render 48x48 in a child process: where EEVEE aborts, only the child dies.

    The answer is cached on disk — it is a property of the machine, not of the job."""
    cache = Path(tempfile.gettempdir()) / "fitme_eevee_probe.json"
    try:
        saved = json.loads(cache.read_text())
        if saved.get("blender") == bpy.app.version_string:
            return bool(saved["ok"])
    except Exception:
        pass
    ok = False
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        out = Path(tmp) / "probe.png"
        try:
            run = subprocess.run([sys.executable, "-c", EEVEE_TEST, str(out)],
                                 capture_output=True, text=True, timeout=180)
            ok = run.returncode == 0 and out.exists()
        except (subprocess.TimeoutExpired, OSError):
            ok = False
    try:
        cache.write_text(json.dumps({"blender": bpy.app.version_string, "ok": ok}))
    except Exception:
        pass
    return ok


def probe() -> dict:
    """The engine this machine should use, and why."""
    d = devices()
    eevee = probe_eevee()
    return {"blender": bpy.app.version_string, "background": bpy.app.background,
            **d, "eevee": eevee,
            "chosen": "eevee" if eevee else "cycles_optix" if d["optix"] else "cycles"}


def resolve(requested: str) -> tuple[str, str, dict]:
    """(Blender engine, Cycles device, notes) for what the job asked for.

    Auto takes EEVEE whenever this machine can actually run it (proved by a safe child
    probe — a local GPU box renders the walk video in minutes, not hours), then Cycles
    on OptiX when a card offers it, then Cycles on the processor. `FITME_CYCLES=1`
    forces the Cycles path; `FITME_EEVEE=1` forces EEVEE."""
    notes = {"requested": requested}
    if requested == "cycles":
        return "CYCLES", "CPU", notes
    if requested == "eevee":
        return eevee_name(), "GPU", notes
    d = devices()
    notes |= d
    if requested == "cycles_optix":
        if d["optix"]:
            return "CYCLES", "OPTIX", notes
        notes["fallback"] = "no OptiX device: running on the processor"
        return "CYCLES", "CPU", notes
    if os.environ.get("FITME_CYCLES") == "1":
        notes["why"] = "FITME_CYCLES=1"
        return ("CYCLES", "OPTIX", notes) if d["optix"] else ("CYCLES", "CPU", notes)
    if os.environ.get("FITME_EEVEE") == "1":
        notes["why"] = "FITME_EEVEE=1"
        return eevee_name(), "GPU", notes
    if probe_eevee():
        notes["why"] = "EEVEE works on this machine (probed)"
        return eevee_name(), "GPU", notes
    if d["optix"]:
        notes["why"] = "no EEVEE here; OptiX device present"
        return "CYCLES", "OPTIX", notes
    notes["why"] = "no EEVEE and no OptiX device"
    return "CYCLES", "CPU", notes


def main(job_file: str) -> None:
    if job_file == "--probe":
        print(json.dumps(probe(), indent=2))
        return
    job = json.loads(Path(job_file).read_text())
    start = time.time()
    body = Body.load(job["body"])
    reset()
    name, device, notes = resolve(job["engine"])
    s = bpy.context.scene
    scene(body.stature, job["width"], job["height"], job["samples"])
    s.render.engine = name
    if name == "CYCLES":
        s.cycles.device = device
    folder = Path(job["folder"])
    (folder / "materials").mkdir(parents=True, exist_ok=True)
    mannequin(body, folder / "materials", np.ones(len(body.faces), bool))
    shoot(Path(job["frame"]))
    report = {"scene_template": SCENE_TEMPLATE, "engine": name, "device": device, "notes": notes,
              "resolution": [job["width"], job["height"]], "samples": job["samples"],
              "bbox": {"min": body.vertices.min(0).round(4).tolist(),
                       "max": body.vertices.max(0).round(4).tolist()},
              "seconds": round(time.time() - start, 1), "blender": bpy.app.version_string,
              "background": bpy.app.background,
              "template": f"studio_render {TEMPLATE_VERSION}"}
    Path(job["report"]).write_text(json.dumps(report))


if __name__ == "__main__":
    main(sys.argv[1])
