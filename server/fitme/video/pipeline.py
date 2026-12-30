"""The intake pipeline: capture in, fitted avatar or re-capture guidance out.

    upload (2.1) → Stage 1 QC (2.2) → guidance (2.3) if rejected
                → Stage 2 silhouettes (2.4) → memory gates (2.5)
                → silhouette fit on Anny (3.1) → accuracy table (3.4)

Everything lands in the output folder: sampled frames, the four view masks, and
`video_report.json` with the whole story.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import numpy as np

from fitme.video import SCHEMA, contract, fit as fitting, frames, memory, messages, qc, segment


def run(capture: dict | str | Path, out: Path | str, *, expected: dict | None = None,
        model=None, avatar_id: str | None = None) -> dict:
    """Returns the report; `outcome` is "rejected", "fitted" or "broke"."""
    t0 = time.time()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"schema_version": SCHEMA, "started_at": time.time()}
    try:
        data = json.loads(Path(capture).read_text()) if isinstance(capture, (str, Path)) else capture
        cap = contract.Capture.model_validate(data).check_file()
        report["capture"] = cap.model_dump(mode="json")

        info = frames.probe(cap.video)
        paths = frames.decode(cap.video, out / "frames", fps=8.0)
        array = frames.read(paths)
        report["video"] = {**info, "sampled_frames": len(paths)}

        before = memory.snapshot()
        report["qc"] = qc.check(array, fps=8.0, duration_s=info.get("duration_s"), model=model)
        after_slot1 = memory.snapshot()
        report["memory"] = [memory.gate("slot1_pose_qc", before, after_slot1)]

        if not report["qc"]["passed"]:
            report["outcome"] = "rejected"
            report["guidance"] = messages.recapture(report["qc"]["faults"])
        else:
            masks = segment.classical_masks(array)
            views = segment.view_masks(masks)
            after_slot2 = memory.snapshot()
            report["memory"].append(memory.gate("slot2_segmentation", after_slot1, after_slot2))
            _save_views(views, out / "views")

            view_pose = {a: qc.landmarks(array[v["index"]]) for a, v in views.items()}
            report["view_pose"] = {str(a): bool(lm) for a, lm in view_pose.items()}
            measurements = fitting.silhouette_measurements(views, cap.height_m,
                                                           landmarks=view_pose)
            report["silhouette_measurements"] = {k: round(v, 4) for k, v in measurements.items()}
            report["views"] = {str(a): {"index": v["index"], "bbox": v["bbox"],
                                        "width_px": v["width_px"]} for a, v in views.items()}

            avatar_id = avatar_id or f"video-{uuid.uuid4().hex[:10]}"
            built = fitting.fit_avatar(measurements, out / "avatars", avatar_id,
                                       sex=cap.body_base, age=cap.age or 25,
                                       weight=cap.weight)
            report["avatar"] = {"avatar_id": avatar_id, "folder": str(out / "avatars" / avatar_id),
                                "fitted_cm": built.measurements, "typed_cm": built.typed,
                                "estimated": built.estimated}
            report["accuracy_vs_typed"] = fitting.accuracy(built.measurements, built.typed)
            if expected:
                report["accuracy_vs_expected"] = fitting.accuracy(built.measurements, expected)
            report["outcome"] = "fitted"
    except Exception as e:
        report["outcome"] = "broke"
        report["error"] = f"{type(e).__name__}: {e}"
    report["seconds"] = round(time.time() - t0, 1)
    (out / "video_report.json").write_text(json.dumps(report, indent=1, default=str) + "\n")
    return report


def _save_views(views: dict[int, dict], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for angle, v in views.items():
        mask = (v["mask"].astype(np.uint8)) * 255
        frames.save(np.stack([mask] * 3, -1), folder / f"view_{angle:03d}.png")
