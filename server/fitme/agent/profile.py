"""Peak VRAM/RAM profiling across the slots (task 10.4): does the 8 GB ceiling hold?

`profile()` runs representative worker jobs while the shared slot gate holds each slot and a
sampling thread polls the card every 200 ms, then reports the worst byte counts per slot
against the 8192 MB budget. On the shopper's Ubuntu PC the sampler reads nvidia-smi (it sees
the worker subprocesses, which is what the budget is about); on a CPU-only box the GPU
numbers are zeros and the report says so.

    python -m fitme.agent profile --root server --slots 3,4
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

from fitme.agent.slots import CEILING_MB, SLOTS, TEMPLATE_SLOT, SlotGate, probe_ram_mb, probe_vram_mb

SERVER = Path(__file__).resolve().parents[2]


class Sampler:
    """Polls the card while a stage runs; keeps the worst number it saw."""

    def __init__(self, every: float = 0.2):
        self.every = every
        self.peak_vram = 0.0
        self.peak_ram = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _loop(self):
        while not self._stop.is_set():
            self.peak_vram = max(self.peak_vram, probe_vram_mb())
            self.peak_ram = max(self.peak_ram, probe_ram_mb())
            self._stop.wait(self.every)

    def __enter__(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)


def _run_job(job: dict, folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    job = json.loads(json.dumps(job))
    job.setdefault("outputs_and_telemetry", {})["folder"] = str(folder)
    job["outputs_and_telemetry"].setdefault("report", "check.json")
    job["outputs_and_telemetry"].setdefault("telemetry", "telemetry.json")
    (folder / "job.json").write_text(json.dumps(job, indent=1))
    import os

    env = os.environ | {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                        "PYTHONPATH": os.pathsep.join(
                            [str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
    run = subprocess.run([sys.executable, "-m", "fitme.worker", str(folder / "job.json")],
                         capture_output=True, text=True, timeout=1800, env=env)
    telemetry = folder / "telemetry.json"
    return {"exit_code": run.returncode,
            "telemetry": json.loads(telemetry.read_text()) if telemetry.exists() else {}}


def representative_jobs(root: Path, slots: list[int]) -> list[tuple[int, dict]]:
    """One cheap but real job per requested slot."""
    import numpy as np

    jobs = []
    for slot in slots:
        folder = Path(root) / "jobs" / f"profile-slot{slot}"
        if slot == 3:
            from fitme.body import skin as paint
            from fitme.body.sizes import mannequin
            from fitme.body.solve import measurer

            body = folder / "body.npz"
            folder.mkdir(parents=True, exist_ok=True)
            mannequin("young_adults", "female", "M").save(body)
            colour, surface = paint.textures(paint.SKIN)
            colour.save(folder / "colour.png")
            surface.save(folder / "surface.png")
            from fitme.body.model import Body

            b = Body.load(body)
            m = measurer().measure(b.vertices, b.heads)
            levels = {k: m[f"z_{k}"] for k in ("chest", "waist", "hip")}
            levels |= {"underbust": m["z_chest"] - 0.045 * m["stature"],
                       "thigh": m["z_crotch"] - 0.015 * m["stature"],
                       "knee": float(b.bone("lowerleg01.L")[2])}
            jobs.append((slot, {"schema_version": "1.0",
                                "identifiers": {"job_id": f"profile-slot{slot}",
                                                "template": "avatar_build"},
                                "geometry_inputs": {"body": str(body), "levels": levels,
                                                    "textures": {
                                                        "colour": str(folder / "colour.png"),
                                                        "surface": str(folder / "surface.png")}},
                                "outputs_and_telemetry": {"folder": str(folder),
                                                          "output": "avatar.glb",
                                                          "report": "check.json",
                                                          "telemetry": "telemetry.json"}}))
        elif slot == 4:
            from fitme.garment.catalogue import entries

            entry = entries()[0]
            _, spec = entry.variants[0]
            jobs.append((slot, {"schema_version": "1.0",
                                "identifiers": {"job_id": f"profile-slot{slot}",
                                                "template": "garment_validate"},
                                "geometry_inputs": {"body": str(
                                    Path(root) / "jobs" / "profile-slot3" / "body.npz"),
                                    "spec": spec.model_dump(mode="json")},
                                "simulation_controls": {"cloth_substeps": 10,
                                                        "collision_margin": 0.003,
                                                        "max_retries": 1},
                                "render_controls": {"pixels": 320, "samples": 4},
                                "outputs_and_telemetry": {"folder": str(folder),
                                                          "thumbnail": "thumbnail.jpg",
                                                          "report": "check.json",
                                                          "telemetry": "telemetry.json"}}))
        else:
            jobs.append((slot, {"schema_version": "1.0",
                                "identifiers": {"job_id": f"profile-slot{slot}",
                                                "template": "studio_render"},
                                "geometry_inputs": {"body": str(
                                    Path(root) / "jobs" / "profile-slot3" / "body.npz")},
                                "render_controls": {"resolution": [320, 240], "samples": 4},
                                "outputs_and_telemetry": {"folder": str(folder),
                                                          "frame": "frame.png",
                                                          "report": "check.json",
                                                          "telemetry": "telemetry.json"}}))
    return jobs


def profile(root: Path | str, slots: list[int] | None = None,
            unload_llm=None, sampler=None) -> dict:
    root = Path(root)
    slots = slots or [3, 4]
    gate = SlotGate(unload_llm=unload_llm, sampler=sampler or
                    (lambda: (probe_vram_mb(), probe_ram_mb())))
    rows = []
    for slot, job in representative_jobs(root, slots):
        folder = Path(job["outputs_and_telemetry"]["folder"])
        with Sampler() as poll, gate.hold(TEMPLATE_SLOT.get(job["identifiers"]["template"], slot)):
            result = _run_job(job, folder)
        rows.append({"slot": slot, "name": SLOTS.get(slot, "?"),
                     "template": job["identifiers"]["template"],
                     "exit_code": result["exit_code"],
                     "seconds": result["telemetry"].get("seconds"),
                     "vram_peak_mb": round(max(poll.peak_vram, gate.peaks.get(
                         TEMPLATE_SLOT.get(job["identifiers"]["template"], slot),
                         {}).get("vram_peak_mb", 0.0)), 1),
                     "ram_peak_mb": round(max(poll.peak_ram, gate.peaks.get(
                         TEMPLATE_SLOT.get(job["identifiers"]["template"], slot),
                         {}).get("ram_peak_mb", 0.0)), 1)})
    peak = max((r["vram_peak_mb"] for r in rows), default=0.0)
    report = {"ceiling_mb": CEILING_MB, "vram_peak_mb": peak,
              "within_budget": peak <= CEILING_MB,
              "gpu_present": bool(probe_vram_mb() > 0 or rows and any(
                  r["vram_peak_mb"] > 0 for r in rows)),
              "slots": rows,
              "note": ("GPU numbers come from nvidia-smi; zero means this machine has no "
                       "graphics card — re-run on the target PC for the real verdict")}
    out = root / "jobs" / "profile-report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    return report
