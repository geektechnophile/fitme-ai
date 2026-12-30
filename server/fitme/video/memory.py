"""Memory gates at every stage exit (task 2.5).

Slots 1 (pose) and 2 (segmentation) must leave nothing behind — the pipeline snapshots
before and after each stage and records whether the memory came back. GPU bytes come
from torch when there is a card; RAM from /proc/meminfo. On a machine without a GPU the
gate still runs and simply reports zero GPU bytes.
"""

from __future__ import annotations

import os


def snapshot() -> dict:
    out = {"gpu_used_mb": 0.0, "gpu_total_mb": 0.0, "ram_used_mb": None}
    try:
        import torch

        if torch.cuda.is_available():
            out["gpu_used_mb"] = round(torch.cuda.memory_allocated() / 1e6, 1)
            out["gpu_total_mb"] = round(torch.cuda.get_device_properties(0).total_memory / 1e6, 1)
    except Exception:
        pass
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, _, rest = line.partition(":")
                info[key] = int(rest.strip().split()[0])  # kB
        out["ram_used_mb"] = round((info["MemTotal"] - info["MemAvailable"]) / 1024, 1)
    except Exception:
        pass
    return out


def gate(stage: str, before: dict, after: dict, tolerance_mb: float = 64.0) -> dict:
    """Did the stage let go? The tolerance forgives allocator rounding, not leaks."""
    gpu_delta = round((after.get("gpu_used_mb") or 0) - (before.get("gpu_used_mb") or 0), 1)
    ram_delta = None
    if after.get("ram_used_mb") is not None and before.get("ram_used_mb") is not None:
        ram_delta = round(after["ram_used_mb"] - before["ram_used_mb"], 1)
    return {
        "stage": stage,
        "gpu_delta_mb": gpu_delta,
        "ram_delta_mb": ram_delta,
        "released": abs(gpu_delta) <= tolerance_mb,
    }
