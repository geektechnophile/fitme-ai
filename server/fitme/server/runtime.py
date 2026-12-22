"""What this machine can actually do — the server's own pre-flight check.

Everything is asked politely and never fatal: the answer is a dict for `--probe` and
`GET /api/runtime`, one line per capability. On the shopper's machine the interesting lines
are `bpy`, `eevee`, `cuda` and `ffmpeg`.
"""

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent.parent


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
    return out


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
    return lines
