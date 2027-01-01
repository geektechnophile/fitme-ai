"""Standards: numerics smoke tool (`server/tools/gpu_smoke.py`) and the
pure helpers behind it (sqrt LR scaling, eps-safe norms). Runs torch-free
on dev boxes: the smoke reports an honest `skipped` (exit 2) there."""

import importlib.util
import math
from pathlib import Path

import pytest

_TOOL = Path(__file__).resolve().parent.parent / "tools" / "gpu_smoke.py"
_spec = importlib.util.spec_from_file_location("gpu_smoke", _TOOL)
gpu_smoke = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gpu_smoke)


def test_scaled_lr_sqrt_rule():
    assert gpu_smoke.scaled_lr(0.1, 32, 32) == pytest.approx(0.1)
    assert gpu_smoke.scaled_lr(0.1, 128, 32) == pytest.approx(0.2)  # sqrt(4)=2
    assert gpu_smoke.scaled_lr(0.1, 8, 32) == pytest.approx(0.05)
    with pytest.raises(ValueError):
        gpu_smoke.scaled_lr(0.1, 0, 32)
    with pytest.raises(ValueError):
        gpu_smoke.scaled_lr(0.1, 32, 0)


def test_eps_safe_norm():
    assert gpu_smoke.eps_safe_norm(0.0) == pytest.approx(1e-6)
    assert gpu_smoke.eps_safe_norm(25.0) == pytest.approx(5.0, abs=1e-6)
    assert math.isfinite(gpu_smoke.eps_safe_norm(-4.0))  # negatives clamp, never nan


def test_smoke_report_shape_and_honest_skip():
    report = gpu_smoke.smoke(steps=2, device_pref="cpu")
    assert report["schema_version"] == "1.0" and report["steps"] == 2
    try:
        import torch  # noqa: F401
    except Exception:
        assert report["status"] == "skipped" and report["exit"] == 2
        assert "torch" in report["reason"]
    else:  # torch present (GPU host): the CPU path must actually pass
        assert report["status"] == "pass", report
        assert report["exit"] == 0 and report["finite"] is True
        assert math.isfinite(report["final_loss"])
        assert report["grad_norm"] > 0
        assert report["duration_ms"] >= 0


def test_smoke_cuda_request_without_cuda_skips():
    try:
        import torch

        if torch.cuda.is_available():
            pytest.skip("CUDA present; want the unavailable branch")
    except Exception:
        pass
    report = gpu_smoke.smoke(steps=1, device_pref="cuda")
    assert report["status"] == "skipped" and report["exit"] == 2
