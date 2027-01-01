"""Self-healing QC policy (tasks 9.3 and 9.4): verdicts and bounded repairs.

Pre-render fit QC reads a settle/bake check (vertex penetration, exploding cloth, manifold
faults) and says how to re-bake: raise `cloth_substeps` and `collision_margin` by the same
bounded step the garment template uses, capped at the job schema's limits.

Post-render video QC looks at what the camera cuts actually produced — head/feet framing,
exposure, black or corrupted frames — and says how to re-render just the affected cut:
pull the camera back or push it in (`distance_scale`), shift exposure (`exposure_ev`) and
name the frame span to render again. Everything here is pure Python over reports and PNGs,
so the policy is testable without Blender and the agent applies it through the job contract.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

# bounded repair steps (the same bump blender/garment.py applies between attempts)
BUMP_SUBSTEPS = 1.25
BUMP_MARGIN = 1.5
SIM_CEIL = {"cloth_substeps": 40, "collision_margin": 0.02,
            "collision_quality": 8, "air": 6.0, "ramp_scale": 2.5}

# framing and exposure bands for a rendered cut
TOO_TIGHT = 0.94      # figure taller than this fraction of the frame → head/feet at risk
TOO_LOOSE = 0.35      # figure smaller than this fraction → camera too far away
TARGET_FRAC = 0.78    # the figure height fraction the camera distance is corrected toward
DARK_MEAN = 45.0      # 8-bit luminance of the figure region
LIGHT_MEAN = 215.0
FRAME_RE = re.compile(r"f_(\d+)\.png$")


# ------------------------------------------------------------------ pre-render fit QC

def _used_attempt(check: dict) -> dict:
    tries = (check or {}).get("attempts") or []
    if not tries:
        return check or {}
    used = check.get("used")
    return tries[used if used is not None else -1]


def pre_render_fit_qc(check: dict, sim: dict | None = None) -> dict:
    """Verdict on a settle/bake check: did the cloth sit, and if not, how to re-bake.

    Reads `exploded`, `penetration_count`, `layer_penetration_count`, `manifold` and
    `faults` where they exist. `sim` is what the run used; the repair bumps it.
    """
    check = check or {}
    attempt = _used_attempt(check)
    pieces = attempt.get("simulated") or ([] if "attempts" in check else [attempt])
    exploded = [p.get("piece", "?") for p in pieces if p.get("exploded")]
    if check.get("exploded") and not exploded:
        exploded = [check.get("piece", "?")]
    pen_sim = sum(int(p.get("penetration_count", 0)) + int(p.get("layer_penetration_count", 0))
                  for p in pieces) or int(attempt.get("penetration_count", 0) or 0)
    finished = attempt.get("finished") or []
    pen_fin = sum(int(p.get("penetration_count", 0)) +
                  int(p.get("layer_penetration_count", 0)) for p in finished)
    # The exported (finished) geometry is what ships: raw-simulation grazes
    # that cleanup lifted clear must not fail an otherwise clean garment
    # (agent-3a5427c195 broke on 7 raw points the finished mesh no longer
    # had, after 190 s of retries). Checks without a finished report
    # (exploded settles, walk-bake frame reports) are still judged on the
    # simulated counts, so a poor simulation is never hidden there.
    pen = pen_fin if finished else pen_sim
    faults = list(check.get("faults") or attempt.get("faults") or [])
    # fault strings are evidence too: walk bakes and garment settles speak in words
    if not exploded and any("explod" in f.lower() for f in faults):
        exploded = []
        for f in faults:
            if "explod" not in f.lower():
                continue
            if " — " in f:                       # bake faults: "...exploded — 00 Top, 01 Pants"
                head, sep, tail = f.rpartition(" — ")
            else:                                # settle faults: "the cloth exploded: 00 Top"
                head, sep, tail = f.partition(": ")
            if sep and "explod" not in tail.lower() and len(tail) <= 80:
                exploded += [p.strip(" .)") for p in tail.split(",") if p.strip(" .)")]
            else:
                exploded.append(head.strip(" .(") or f)
    if not pen and any("inside the skin" in f or "points are up to" in f for f in faults):
        pen = 1
    manifold_faults = [f for f in faults
                       if "manifold" in f.lower() or "degenerate" in f.lower()]
    problems = []
    if exploded:
        problems.append("the cloth exploded: " + ", ".join(sorted(set(exploded))))
    if pen:
        problems.append(f"{pen} vertices are inside the skin or another layer")
    problems += manifold_faults
    base = {"faults": faults + [p for p in problems if p not in faults]}
    if not problems:
        # Unknown or visual faults still require review; never vote them away.
        return base | {"passed": not bool(faults), "repairable": False, "repair": {}}
    sim = sim or {}
    repair = {}
    if "cloth_substeps" in sim or exploded:
        repair["cloth_substeps"] = min(SIM_CEIL["cloth_substeps"],
                                       round(float(sim.get("cloth_substeps", 10)) * BUMP_SUBSTEPS))
    if "collision_margin" in sim or pen or exploded:
        repair["collision_margin"] = round(
            min(SIM_CEIL["collision_margin"],
                float(sim.get("collision_margin", 0.003)) * BUMP_MARGIN), 5)
    if exploded:   # the walk ladder's cheap stabilisers first — they cost no run time
        repair["collision_quality"] = min(SIM_CEIL["collision_quality"],
                                          int(sim.get("collision_quality", 2)) + 2)
        repair["air"] = min(SIM_CEIL["air"], round(float(sim.get("air", 2.0)) + 1.5, 1))
        repair["ramp_scale"] = min(SIM_CEIL["ramp_scale"],
                                   round(float(sim.get("ramp_scale", 1.0)) * 1.4, 2))
    return base | {"passed": False, "repairable": True, "repair": repair}


# ------------------------------------------------------------------ post-render video QC

def frame_index(path: str | Path) -> int | None:
    m = FRAME_RE.search(str(path))
    return int(m.group(1)) if m else None


def figure_mask(a: np.ndarray, tol: float = 12.0) -> np.ndarray:
    """The figure = pixels that differ from the row's own side-margin background.

    Per-row reference (like the video segmenter): a sky gradient stays background, and
    only the actual subject is measured for framing.
    """
    g = a.mean(2) if a.ndim == 3 else a
    h, w = g.shape
    side = max(2, w // 20)
    bg = np.median(np.concatenate([g[:, :side], g[:, -side:]], axis=1), axis=1)
    return np.abs(g - bg[:, None]) > tol


def framing_metrics(a: np.ndarray) -> dict:
    """Head/feet framing from the frame itself: margins and how much of it the figure fills."""
    g = a.mean(2) if a.ndim == 3 else a
    mask = figure_mask(a)
    h = g.shape[0]
    rows = np.nonzero(mask.any(1))[0]
    if len(rows) == 0:
        return {"figure_height_fraction": 0.0, "top_margin": 1.0, "bottom_margin": 1.0,
                "cut_off_top": False, "cut_off_bottom": False}
    top, bottom = int(rows[0]), int(rows[-1])
    return {"figure_height_fraction": round((bottom - top + 1) / h, 3),
            "top_margin": round(top / h, 3),
            "bottom_margin": round((h - 1 - bottom) / h, 3),
            "cut_off_top": top <= 1,
            "cut_off_bottom": bottom >= h - 2}


def exposure_mean(a: np.ndarray) -> float:
    """Mean 8-bit luminance of the figure region (all pixels when there is no figure)."""
    mask = figure_mask(a)
    g = a.mean(2) if a.ndim == 3 else a
    return round(float(g[mask].mean()) if mask.any() else float(g.mean()), 1)


def _load(path: Path) -> np.ndarray | None:
    try:
        from PIL import Image

        return np.asarray(Image.open(path).convert("RGB"))
    except Exception:
        return None


def post_render_video_qc(report: dict, frames_dir: str | Path | None = None,
                         sample: int = 3) -> dict:
    """Verdict on a render check: blank frames, framing and exposure, per camera cut.

    `report` is walk_render's check (cuts with first/last frame numbers, blank_frames).
    `frames_dir` holds the `f_%06d.png` files; when it is given, each cut is judged on a
    sample of its own frames. The repair names the affected cut's frame span and the
    camera/exposure adjustment — only that span is re-rendered.
    """
    report = report or {}
    cuts = report.get("cuts") or []
    blanks = set()
    for b in report.get("blank_frames") or []:
        idx = frame_index(b)
        if idx is not None:
            blanks.add(idx)
    per_cut = []
    for cut in cuts:
        first, last = int(cut.get("first", 0)), int(cut.get("last", -1)) + 1
        problems, repair = [], {}
        span_blanks = sorted(i for i in blanks if first <= i < last)
        if span_blanks:
            problems.append(f"{len(span_blanks)} blank or corrupted frames")
        if frames_dir:
            folder = Path(frames_dir)
            picks = np.unique(np.linspace(first, max(first, last - 1),
                                          min(sample, max(1, last - first))).astype(int))
            metrics = [framing_metrics(a) for a in (_load(folder / f"f_{i:06d}.png")
                                                   for i in picks) if a is not None]
            exposure = [exposure_mean(a) for a in (_load(folder / f"f_{i:06d}.png")
                                                   for i in picks) if a is not None]
            projected = report.get("geometry_framing") or {}
            geometry = [projected.get(str(i)) for i in picks]
            # Use the subject mesh bounds when all sampled frames have them. Image
            # masks on white stages include shadows and can produce false clipping.
            if all(isinstance(m, dict) for m in geometry):
                frac = max((m.get("top", 1) - m.get("bottom", -1)) / 2 for m in geometry)
                clipped = any(m.get("behind_camera") or m.get("top", 1) >= 1 or
                              m.get("bottom", -1) <= -1 or m.get("left", -1) <= -1 or
                              m.get("right", 1) >= 1 for m in geometry)
            elif metrics:
                frac = max(m["figure_height_fraction"] for m in metrics)
                clipped = any(m["cut_off_top"] or m["cut_off_bottom"] for m in metrics)
            else:
                frac, clipped = None, False
            if frac is not None:
                if clipped or frac > TOO_TIGHT:
                    problems.append("the head or feet are cut off at the frame edge")
                    # Pull the camera back by the measured overshoot: a figure filling
                    # `frac` of the frame needs roughly frac / TARGET_FRAC the distance.
                    # The renderer frames geometrically, so this only fires for stages
                    # with unusual lenses or cameras — and it now converges in one pass
                    # instead of a fixed guess that could still leave the head clipped.
                    repair["distance_scale"] = round(
                        min(2.5, max(1.05, frac / TARGET_FRAC)), 3)
                elif frac < TOO_LOOSE:
                    problems.append("the figure is too small in the frame")
                    repair["distance_scale"] = round(
                        max(0.6, min(0.95, frac / TARGET_FRAC)), 3)
            if exposure:
                mean = float(np.mean(exposure))
                if mean < DARK_MEAN:
                    problems.append(f"the cut is underexposed (mean {mean:.0f})")
                    repair["exposure_ev"] = 0.75
                elif mean > LIGHT_MEAN:
                    problems.append(f"the cut is overexposed (mean {mean:.0f})")
                    repair["exposure_ev"] = -0.75
        if problems:
            repair["frame_span"] = [first, last]
            per_cut.append({"cut": cut.get("name", "?"), "first": first, "last": last - 1,
                            "faults": problems, "repair": repair})
    faults = [f"{c['cut']}: {f}" for c in per_cut for f in c["faults"]]
    merged: dict = {}
    for c in per_cut:
        for k, v in c["repair"].items():
            if k != "frame_span":
                merged[k] = v  # one adjustment set; the spans below cover the affected cuts
    if per_cut:
        merged["frame_spans"] = [c["repair"]["frame_span"] for c in per_cut]
    return {"passed": not per_cut, "repairable": bool(per_cut),
            "faults": faults, "per_cut": per_cut, "repair": merged}
