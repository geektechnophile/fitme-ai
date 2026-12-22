"""Sequential slot locking for the 8 GB VRAM budget (NFR-01, HLD §4/§6, Slot 0).

Slots 0–7 are the pipeline's memory stages:

    0  orchestrator LLM   (must be off the card before any of 1–7 starts)
    1  pose QC            2  segmentation        3  body fit / avatar build
    4  photo build        5  walk bake           6  walk render / studio render
    7  video assembly

One gate, one GPU stage at a time — the queue and the agent share it, so a queued Blender
job and an agent stage can never hold the card together. Before any GPU slot is acquired
the gate fires the LLM hand-off (`keep_alive=0`: the model is evicted, Slot 0 releases).
Each hold records a peak sample (nvidia-smi on the target PC, zero on a CPU-only box) and
lets the stage go, so `peak_report()` answers "did the 8 GB ceiling hold?" per slot.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager

SLOTS = {0: "orchestrator_llm", 1: "pose_qc", 2: "segmentation", 3: "body_fit",
         4: "photo_build", 5: "walk_bake", 6: "walk_render", 7: "video_assemble"}
GPU_SLOTS = frozenset(range(1, 8))
CEILING_MB = 8192  # the whole machine's VRAM budget, all slots combined

# which slot a worker template occupies (standalone jobs, outside the agent)
TEMPLATE_SLOT = {"avatar_build": 3, "outfit_fit": 3, "garment_validate": 4,
                 "walk_bake": 5, "walk_render": 6, "studio_render": 6}


def probe_vram_mb() -> float:
    """Whole-card VRAM in use, in MB — the number that must stay under 8 GB.

    nvidia-smi sees child processes too, which matters: the workers are subprocesses.
    On a CPU-only machine this is simply 0.
    """
    smi = shutil.which("nvidia-smi")
    if not smi:
        return 0.0
    try:
        run = subprocess.run([smi, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10)
        if run.returncode == 0:
            return max(float(line.strip()) for line in run.stdout.splitlines() if line.strip())
    except Exception:
        pass
    return 0.0


def probe_ram_mb() -> float:
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, _, rest = line.partition(":")
                info[key] = int(rest.strip().split()[0])
        return round((info["MemTotal"] - info["MemAvailable"]) / 1024, 1)
    except Exception:
        return 0.0


class SlotGate:
    """One lock across every GPU stage. Tests inject their own sampler and hand-off."""

    def __init__(self, unload_llm=None, sampler=None):
        self._lock = threading.RLock()
        self._busy = False
        self.unload_llm = unload_llm
        self.sampler = sampler or (lambda: (probe_vram_mb(), probe_ram_mb()))
        self.held: tuple[int, ...] | None = None
        self.holds: list[dict] = []      # every hold, with its peaks
        self.peaks: dict[int, dict] = {}  # slot -> worst vram/ram seen while it was held

    @contextmanager
    def hold(self, *slots: int):
        slots = tuple(slots)
        for s in slots:
            if s not in SLOTS:
                raise ValueError(f"no such slot {s}")
        with self._lock:  # sequential: another stage waits here (NFR-01)
            if any(s in GPU_SLOTS for s in slots) and self.unload_llm:
                self.unload_llm()  # Slot 0 hands off: the LLM is evicted first
            before = self.sampler()
            self.held = slots
            self._busy = True
            entry = {"slots": list(slots), "started": time.time(),
                     "vram_before_mb": before[0], "ram_before_mb": before[1]}
            try:
                yield entry
            finally:
                after = self.sampler()
                entry.update(seconds=round(time.time() - entry["started"], 2),
                             vram_peak_mb = max(before[0], after[0]),
                             ram_peak_mb = max(before[1], after[1]))
                self.holds.append(entry)
                for s in slots:
                    worst = self.peaks.get(s, {"vram_peak_mb": 0.0, "ram_peak_mb": 0.0})
                    self.peaks[s] = {"vram_peak_mb": max(worst["vram_peak_mb"],
                                                         entry["vram_peak_mb"]),
                                     "ram_peak_mb": max(worst["ram_peak_mb"],
                                                        entry["ram_peak_mb"])}
                self.held = None
                self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    def peak_report(self) -> dict:
        """The 8 GB verdict: worst VRAM seen on the card while any slot was held."""
        worst = max((p["vram_peak_mb"] for p in self.peaks.values()), default=0.0)
        return {"ceiling_mb": CEILING_MB, "vram_peak_mb": worst,
                "within_budget": worst <= CEILING_MB,
                "slots": {SLOTS[s]: self.peaks.get(s, {}) for s in sorted(self.peaks)}}


_default: SlotGate | None = None
_default_lock = threading.Lock()


def default_gate() -> SlotGate:
    """The process-wide gate the queue and the agent share."""
    global _default
    with _default_lock:
        if _default is None:
            def unload():
                from fitme.agent.llm import LLM

                LLM().unload()
            _default = SlotGate(unload_llm=unload)
        return _default
