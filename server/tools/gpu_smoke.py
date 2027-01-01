"""GPU/inference numerics smoke test (test-pyramid top tier).

    python tools/gpu_smoke.py [--steps 5] [--device auto|cuda|cpu]

Runs a tiny fp32 optimization loop and verifies the numerics contract the
heavy workers rely on: finite loss, finite parameters and gradients,
eps-safe gradient norms, `zero_grad(set_to_none=True)`, and — on CUDA —
bf16 autocast **without** GradScaler (bf16 needs no scaler on Ada/RTX
4070; GradScaler is gated strictly to fp16). The LR scheduler advances
per optimizer step (not per micro-batch), and `scaled_lr` applies the
sqrt batch-size scaling rule (`lr * sqrt(B_new / B_ref)`) when the
effective batch changes. Reports one structured JSON line:

    {schema_version, status: pass|fail|skipped, device, steps, final_loss,
     grad_norm, peak_vram_mb, vram_used_mb, duration_ms, ...}

Exit codes: 0 = pass, 1 = fail, 2 = skipped (torch missing, or CUDA
requested but unavailable). On a CPU-only dev box run `--device cpu` to
exercise the same checks without a GPU.

Numerical-stability policy (applies to any future training code; current
heavy models are inference-only fp32, e.g. `fitme.body.model`):
- fp32 for geometric/stitch/rotation loss reductions; eps-safe norms
  (`sqrt(sum_sq + eps)`), never bare `norm()` on unreduced buffers.
- LR scaled by sqrt(B_new/B_ref); schedulers step per optimizer step.
- GradScaler only under fp16 autocast; bf16 path runs scaler-free.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

SCHEMA_VERSION = "1.0"


def scaled_lr(base_lr: float, batch_new: float, batch_ref: float) -> float:
    """Square-root LR scaling for batch-size changes (guard-railed > 0)."""
    if batch_ref <= 0 or batch_new <= 0:
        raise ValueError("batch sizes must be positive")
    return float(base_lr) * math.sqrt(float(batch_new) / float(batch_ref))


def eps_safe_norm(sq_sum: float, eps: float = 1e-12) -> float:
    """eps-safe L2 norm from a squared sum (never divides by ~0)."""
    return math.sqrt(max(0.0, float(sq_sum)) + eps)


def smoke(steps: int = 5, device_pref: str = "auto") -> dict:
    t0 = time.time()
    base = {"schema_version": SCHEMA_VERSION, "steps": int(steps)}
    try:
        import torch
        from torch import nn
    except Exception as e:  # torch is an optional extra on dev boxes
        return {**base, "status": "skipped", "reason": f"torch unavailable: {e}",
                "exit": 2}
    cuda = torch.cuda.is_available()
    if device_pref == "cuda" and not cuda:
        return {**base, "status": "skipped", "reason": "CUDA requested but unavailable",
                "exit": 2}
    device = "cuda" if (cuda and device_pref != "cpu") else "cpu"

    torch.manual_seed(0)
    model = nn.Linear(64, 32).to(torch.float32).to(device)
    ref_batch = 32
    batch = 32
    opt = torch.optim.AdamW(model.parameters(), lr=scaled_lr(1e-3, batch, ref_batch))
    # Step-counted scheduler: advances once per optimizer.step(), never per
    # micro-batch (we have no accumulation; the hook keeps the contract).
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: 1.0 / (1.0 + 0.1 * s))
    gen = torch.Generator(device=device).manual_seed(0)
    x = torch.randn(batch, 64, generator=gen, dtype=torch.float32, device=device)
    target = torch.randn(batch, 32, generator=gen, dtype=torch.float32, device=device)

    final_loss = float("nan")
    grad_norm = 0.0
    finite = True
    for _ in range(max(1, int(steps))):
        opt.zero_grad(set_to_none=True)
        if device == "cuda":
            # bf16 autocast on Ada-class cards: scaler-free by design.
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
                pred = model(x)
                loss = nn.functional.mse_loss(pred.float(), target)
        else:
            loss = nn.functional.mse_loss(model(x), target)
        loss.backward()
        sq = 0.0
        for p in model.parameters():
            if p.grad is not None:
                finite = finite and bool(torch.isfinite(p.grad).all())
                sq += float((p.grad.detach() ** 2).sum())
        grad_norm = eps_safe_norm(sq)
        final_loss = float(loss.detach())
        finite = finite and math.isfinite(final_loss) and math.isfinite(grad_norm)
        finite = finite and all(bool(torch.isfinite(p.detach()).all())
                                for p in model.parameters())
        opt.step()
        sched.step()

    peak_mb = None
    if device == "cuda":
        peak_mb = round(torch.cuda.max_memory_allocated() / (1024 * 1024), 1)
        torch.cuda.synchronize()
    used_mb = None
    try:  # broker probe (nvidia-smi): whole-context footprint baseline
        from fitme.agent.slots import probe_vram_mb

        used_mb = round(float(probe_vram_mb() or 0.0), 1) or None
    except Exception:
        used_mb = None

    report = {
        **base,
        "status": "pass" if finite else "fail",
        "device": device,
        "final_loss": final_loss,
        "grad_norm": grad_norm,
        "finite": finite,
        "peak_vram_mb": peak_mb,
        "vram_used_mb": used_mb,
        "duration_ms": int(round((time.time() - t0) * 1000)),
        "exit": 0 if finite else 1,
    }
    return report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="gpu_smoke",
                                description="Numerics/GPU smoke test (see module docstring).")
    p.add_argument("--steps", type=int, default=5)
    p.add_argument("--device", choices=["auto", "cuda", "cpu"], default="auto")
    a = p.parse_args(argv)
    report = smoke(steps=a.steps, device_pref=a.device)
    print(json.dumps(report))
    return int(report.get("exit", 1))


if __name__ == "__main__":
    raise SystemExit(main())
