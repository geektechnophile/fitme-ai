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
import bpy, sys, time, json
s = bpy.context.scene
for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        s.render.engine = name
        break
    except TypeError:
        continue
s.render.resolution_x = s.render.resolution_y = 48
s.render.filepath = sys.argv[-1]
t = time.time()
bpy.ops.render.render(write_still=True)
took = time.time() - t
try:
    import gpu
    renderer = gpu.platform.renderer_get()
except Exception:
    renderer = ""
try:
    open(sys.argv[-1] + ".json", "w").write(json.dumps({"renderer": renderer, "seconds": took}))
except Exception:
    pass
"""

# Renderers that mean "EEVEE is running on the processor, not the graphics card".
# WSL without a GL stack falls back to llvmpipe silently — it renders, but minutes
# per video instead of one.
SOFTWARE_GL = ("llvmpipe", "softpipe", "swrast", "software rasterizer", "gdi generic")

EEVEE_PROBE_VERSION = 2  # v2 answers carry the renderer; older caches are re-probed


def software_gl(renderer: str) -> bool:
    """True when this GL renderer string is a software rasterizer."""
    r = str(renderer or "").lower()
    return any(word in r for word in SOFTWARE_GL)


def eevee_name() -> str:
    for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            bpy.context.scene.render.engine = name
            return name
        except TypeError:
            continue
    return "BLENDER_EEVEE_NEXT"


def devices() -> dict:
    """What Cycles sees, without rendering anything. Each backend is asked for by name
    — the answer must not depend on what an earlier job left in the preferences."""
    found: list[dict] = []
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
    except Exception as e:  # a build without Cycles still has to answer
        return {"devices": [{"error": str(e)}], "optix": False, "cuda": False}
    for kind in ("OPTIX", "CUDA"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
        except Exception:
            continue  # this Blender build has no such backend compiled in
        for d in prefs.devices:
            if d.type == kind and {"type": d.type, "name": d.name} not in found:
                found.append({"type": d.type, "name": d.name})
    return {"devices": found,
            "optix": any(d["type"] == "OPTIX" for d in found),
            "cuda": any(d["type"] == "CUDA" for d in found)}


def _eevee_child(folder: Path | None) -> dict:
    """Run the 48x48 EEVEE test in a child process. Where EEVEE aborts, only the
    child dies. Returns {"ok", "renderer", "seconds"}."""
    ok, renderer, seconds = False, "", None
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        out = Path(tmp) / "probe.png"
        try:
            run = subprocess.run([sys.executable, "-c", EEVEE_TEST, str(out)],
                                 capture_output=True, text=True, timeout=180)
            ok = run.returncode == 0 and out.exists()
        except (subprocess.TimeoutExpired, OSError):
            ok = False
        side = Path(str(out) + ".json")
        if ok and side.exists():
            try:
                info = json.loads(side.read_text())
                renderer = str(info.get("renderer") or "")
                seconds = info.get("seconds")
            except Exception:
                pass
    return {"ok": ok, "renderer": renderer, "seconds": seconds}


def eevee_info(folder: Path | None = None) -> dict:
    """{"ok", "renderer", "seconds"} for EEVEE on this machine, cached on disk — it is
    a property of the machine, not of the job. A software rasterizer (llvmpipe) is
    NOT ok: EEVEE on the processor is slower than Cycles on a graphics card."""
    cache = Path(tempfile.gettempdir()) / "fitme_eevee_probe.json"
    try:
        saved = json.loads(cache.read_text())
        if saved.get("blender") == bpy.app.version_string \
                and saved.get("v") == EEVEE_PROBE_VERSION:
            return {"ok": bool(saved["ok"]), "renderer": str(saved.get("renderer") or ""),
                    "seconds": saved.get("seconds")}
    except Exception:
        pass
    info = _eevee_child(folder)
    if info["ok"] and software_gl(info["renderer"]):
        info["ok"] = False   # it rendered — on the CPU, not the card
    try:
        cache.write_text(json.dumps({"blender": bpy.app.version_string,
                                     "v": EEVEE_PROBE_VERSION, **info}))
    except Exception:
        pass
    return info


def probe_eevee(folder: Path | None = None) -> bool:
    """Can EEVEE render on the graphics card here? (48x48 in a child process; the
    answer is cached on disk and a software rasterizer does not count.)"""
    return bool(eevee_info(folder)["ok"])


def enable_cycles_device(device: str, prefs=None) -> str:
    """Switch the wanted Cycles backend on in the preferences and return what
    `scene.cycles.device` must be set to: "GPU" when the card is there and enabled,
    "CPU" when it turns out not to be. Blender's scene property only accepts those
    two words — "CUDA" or "OPTIX" belong in the preferences, not on the scene — and
    setting them there raised a TypeError that used to be swallowed into a silent
    CPU fallback (a whole video rendered on the processor while the card sat idle).
    `prefs` is injectable so the mapping is testable without a graphics card."""
    if device not in ("OPTIX", "CUDA"):
        return "CPU"
    try:
        if prefs is None:
            prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = device
        prefs.get_devices()
    except Exception:
        return "CPU"
    if not any(d.type == device for d in prefs.devices):
        return "CPU"
    for d in prefs.devices:
        d.use = (d.type == device)
    return "GPU"


def probe() -> dict:
    """The engine this machine should use, and why."""
    d = devices()
    e = eevee_info()
    chosen = ("eevee" if e["ok"] else "cycles_optix" if d["optix"]
              else "cycles_cuda" if d["cuda"] else "cycles")
    return {"blender": bpy.app.version_string, "background": bpy.app.background,
            **d, "eevee": e["ok"], "eevee_renderer": e["renderer"],
            "eevee_probe_seconds": e["seconds"], "chosen": chosen}


def resolve(requested: str) -> tuple[str, str, dict]:
    """(Blender engine, Cycles device, notes) for what the job asked for.

    Auto takes EEVEE only when the child probe proves it renders on the graphics card
    itself — a software rasterizer like llvmpipe renders too, but on the processor, and
    must not win. Then Cycles on OptiX when a card offers it, then Cycles on CUDA, then
    the processor. `FITME_CYCLES=1` forces Cycles; `FITME_EEVEE=1` forces EEVEE."""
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
        if d["cuda"]:
            notes["fallback"] = "no OptiX device: rendering on CUDA"
            return "CYCLES", "CUDA", notes
        notes["fallback"] = "no OptiX or CUDA device: running on the processor"
        return "CYCLES", "CPU", notes
    if os.environ.get("FITME_CYCLES") == "1":
        notes["why"] = "FITME_CYCLES=1"
        return cycles_best(d, notes)
    if os.environ.get("FITME_EEVEE") == "1":
        notes["why"] = "FITME_EEVEE=1"
        return eevee_name(), "GPU", notes
    if probe_eevee():
        notes["why"] = "EEVEE renders on the graphics card (probed)"
        return eevee_name(), "GPU", notes
    if d["optix"]:
        notes["why"] = "no usable EEVEE here; OptiX device present"
        return "CYCLES", "OPTIX", notes
    if d["cuda"]:
        notes["why"] = "no usable EEVEE here; CUDA device present"
        return "CYCLES", "CUDA", notes
    notes["why"] = "no EEVEE, OptiX or CUDA device"
    return "CYCLES", "CPU", notes


def cycles_best(d: dict, notes: dict) -> tuple[str, str, dict]:
    """Cycles on the best device this machine has: OptiX, else CUDA, else CPU."""
    if d.get("optix"):
        return "CYCLES", "OPTIX", notes
    if d.get("cuda"):
        return "CYCLES", "CUDA", notes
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
    device_actual = None
    if name == "CYCLES":
        device_actual = enable_cycles_device(device)
        s.cycles.device = device_actual
    folder = Path(job["folder"])
    (folder / "materials").mkdir(parents=True, exist_ok=True)
    mannequin(body, folder / "materials", np.ones(len(body.faces), bool))
    shoot(Path(job["frame"]))
    report = {"scene_template": SCENE_TEMPLATE, "engine": name, "device": device,
              "device_actual": device_actual, "notes": notes,
              "resolution": [job["width"], job["height"]], "samples": job["samples"],
              "bbox": {"min": body.vertices.min(0).round(4).tolist(),
                       "max": body.vertices.max(0).round(4).tolist()},
              "seconds": round(time.time() - start, 1), "blender": bpy.app.version_string,
              "background": bpy.app.background,
              "template": f"studio_render {TEMPLATE_VERSION}"}
    Path(job["report"]).write_text(json.dumps(report))


if __name__ == "__main__":
    main(sys.argv[1])
