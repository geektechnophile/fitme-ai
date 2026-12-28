"""Engine selection.

`FITME_ENGINE=auto` (the default) asks SwiftTailor whether it can actually run —
checkout present, weights downloaded, torch importable — and falls back to the
deterministic mock with the reason kept, so the UI can say *why* it is showing a
stand-in instead of silently pretending.
"""

from __future__ import annotations

from typing import Any

from .base import (Engine, EngineConfigError, EngineError, MeshOutput,
                   PatternOutput, TimedStage)
from .mock import MockEngine
from .swifttailor import SwiftTailorEngine

__all__ = ["Engine", "EngineConfigError", "EngineError", "MockEngine", "PatternOutput", "MeshOutput",
           "SwiftTailorEngine", "TimedStage", "build"]


def build(settings: Any) -> tuple[Engine, str]:
    """Return (engine, note). The note explains any fallback in plain words."""
    choice = (settings.engine or "auto").lower()
    if choice == "mock":
        return MockEngine(), "engine forced to mock (FITME_ENGINE=mock)"

    real = SwiftTailorEngine(
        settings.swifttailor_root, device=settings.device,
        precision=settings.precision, timeout=settings.stage_timeout,
        python=getattr(settings, "swifttailor_python", ""),
        env_name=getattr(settings, "swifttailor_env", ""),
        gc_root=getattr(settings, "gc_root", ""),
        resolution=getattr(settings, "resolution", ""),
        gs_checkpoint=getattr(settings, "gs_checkpoint", ""),
    )
    ready, reason = real.ready()
    if choice == "swifttailor":
        if not ready:
            raise EngineError(f"SwiftTailor was requested but is not runnable · {reason}")
        return real, reason
    if ready:
        return real, reason
    mock = MockEngine()
    # keep the refused engine so diagnostics can still report the interpreter,
    # the device and the GarmentCode state instead of "(not configured)"
    mock.fallback_from = real
    return mock, f"SwiftTailor unavailable · {reason}"
