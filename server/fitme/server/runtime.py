"""What this machine can actually do — the server's own pre-flight check.

Everything is asked politely and never fatal: the answer is a dict for `--probe` and
`GET /api/runtime`, one line per capability. On the shopper's machine the interesting lines
are `bpy`, `eevee`, `cuda` and `ffmpeg`.
"""

from __future__ import annotations

import copy
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent.parent

# The probe spawns child processes that import bpy/torch, so it is far too expensive
# to run on every request. `probe()` stays the uncached pre-flight; HTTP callers use
# `probe_cached()` (Phase 0 of the decomposition — readiness must stay light).
_CACHE: dict = {"at": 0.0, "root": None, "result": None}
_CACHE_LOCK = threading.Lock()


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _yolo_weights() -> str | None:
    """Mirror the candidate search in fitme.video.qc, plus an env override."""
    candidates = []
    if os.environ.get("FITME_YOLO_POSE_WEIGHTS"):
        candidates.append(Path(os.environ["FITME_YOLO_POSE_WEIGHTS"]))
    candidates += [Path("yolo11n-pose.pt"), SERVER / "yolo11n-pose.pt"]
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def _sam_weights() -> str | None:
    if os.environ.get("FITME_SAM_WEIGHTS"):
        p = Path(os.environ["FITME_SAM_WEIGHTS"])
        return str(p) if p.is_file() else None
    for folder in (SERVER, Path.cwd()):
        if folder.is_dir():
            for p in sorted(folder.glob("sam*.pt")):
                return str(p)
    return None


def video_ml_status() -> dict:
    """What the video intake can actually run on this machine — stated honestly.

    Reproduces fitme.video.qc's fallback chain (local YOLO11n-pose weights, else the
    MediaPipe pose landmarker bundled in its wheel, else a silhouette heuristic) so a
    degraded deployment is visible in /api/runtime instead of silently changing QC
    quality. Presence is checked, never imported, so this stays cheap.
    """
    mediapipe = _module_present("mediapipe")
    ultralytics = _module_present("ultralytics")
    yolo = _yolo_weights()
    if ultralytics and yolo:
        method = "yolo11n-pose"
    elif mediapipe:
        method = "mediapipe-pose"
    else:
        method = "silhouette"
    return {"mediapipe": mediapipe, "ultralytics": ultralytics, "cv2": _module_present("cv2"),
            "yolo_weights": yolo, "sam_weights": _sam_weights(),
            "method": method, "degraded": method == "silhouette"}


def _child(code: str, timeout: float = 120) -> dict:
    """Run something import-heavy in a child process; the server itself stays light."""
    env = os.environ | {"PYTHONPATH": os.pathsep.join(
        [str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
    try:
        run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             timeout=timeout, env=env)
        if run.returncode:
            return {"ok": False, "error": run.stderr.strip().splitlines()[-1][:200]}
        return {"ok": True, "value": run.stdout.strip()}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


def probe(root: Path | None = None) -> dict:
    out = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
    }
    try:
        out["ram_bytes"] = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except Exception:
        out["ram_bytes"] = None
    if root is not None:
        try:
            out["disk_free_bytes"] = int(shutil.disk_free_space(root))
        except Exception:
            out["disk_free_bytes"] = None

    bpy = _child("import bpy; print(bpy.app.version_string)")
    out["bpy"] = bpy
    if bpy.get("ok"):
        out["eevee"] = _child(
            f"import json, sys; sys.path.insert(0, {str(SERVER)!r}); "
            "from fitme.blender import render; print(json.dumps(render.probe()))")

    out["ffmpeg"] = _child("import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())")

    cuda = _child("import torch; print(torch.cuda.is_available()); "
                  "print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')")
    out["cuda"] = cuda
    smi = shutil.which("nvidia-smi")
    if smi:
        try:
            run = subprocess.run([smi, "--query-gpu=memory.used,memory.total", "--format=csv,noheader"],
                                 capture_output=True, text=True, timeout=10)
            out["nvidia_smi"] = {"ok": run.returncode == 0, "value": run.stdout.strip()}
        except Exception as e:
            out["nvidia_smi"] = {"ok": False, "error": str(e)[:200]}
    else:
        out["nvidia_smi"] = {"ok": False, "error": "nvidia-smi not found"}
    out["video_ml"] = video_ml_status()
    return out


def probe_cached(root: Path | None = None, ttl: float | None = None) -> dict:
    """probe() with a short in-process cache (default 60 s, FITME_RUNTIME_CACHE_TTL=0 disables).

    The cached copy is marked with ``cached``/``age_s`` so the frontend can tell a fresh
    answer from a remembered one without the probe being re-run per request.
    """
    if ttl is None:
        try:
            ttl = float(os.environ.get("FITME_RUNTIME_CACHE_TTL", "60"))
        except ValueError:
            ttl = 60.0
    key = str(root) if root is not None else None
    if ttl > 0:
        with _CACHE_LOCK:
            age = time.monotonic() - _CACHE["at"]
            if _CACHE["result"] is not None and _CACHE["root"] == key and age < ttl:
                out = copy.deepcopy(_CACHE["result"])
                out["cached"] = True
                out["age_s"] = round(age, 1)
                return out
    out = probe(root)
    if ttl > 0:
        with _CACHE_LOCK:
            _CACHE.update(at=time.monotonic(), root=key, result=copy.deepcopy(out))
    out = dict(out)
    out["cached"] = False
    out["age_s"] = 0.0
    return out


def _clear_probe_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.update(at=0.0, root=None, result=None)


def summary(probe_result: dict) -> list[str]:
    """The probe as readable lines for the console."""
    lines = [f"python {probe_result['python']} on {probe_result['platform']}",
             f"cpu {probe_result['cpu_count']} threads, "
             f"ram {round((probe_result.get('ram_bytes') or 0) / 1e9, 1)} GB"]
    for key in ("bpy", "eevee", "ffmpeg", "cuda"):
        item = probe_result.get(key) or {}
        lines.append(f"{key}: " + (item.get("value", "ok") if item.get("ok") else
                                   f"unavailable ({item.get('error', '?')})"))
    smi = probe_result.get("nvidia_smi") or {}
    lines.append("gpu memory in use: " + (smi.get("value", "ok") if smi.get("ok") else
                                          smi.get("error", "no graphics card")))
    video = probe_result.get("video_ml") or {}
    if video:
        lines.append(f"video pose qc: {video.get('method', '?')}"
                     + (" (degraded: no pose model — silhouette fallback)"
                        if video.get("degraded") else ""))
    return lines
