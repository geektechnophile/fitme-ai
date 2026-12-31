"""The video intake component (decomposition Phase 7): capture -> fitted avatar as a job.

Wraps `fitme.video.pipeline.run` (QC -> silhouettes -> Anny fit -> avatar) as a
process-per-job service: request JSON in ({capture, folder, expected?,
pose_weights?}), report.json + manifest.json out, exit 0 fitted / 3 rejected /
1 broke / 2 refused. The pipeline runs under slots 1+2+3 of the shared lease
(the same slots workflow A holds), so a standalone run cannot share the GPU
with a render. ML presence is reported honestly via --probe (the YOLO ->
MediaPipe -> silhouette chain from fitme.server.runtime.video_ml_status);
nothing here silently upgrades a degraded deployment.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VideoJobRequest(Strict):
    capture: dict  # the fitme.video.contract.Capture contract as JSON
    folder: str
    expected: dict | None = None  # tape measurements (cm) for the accuracy table
    pose_weights: str | None = None  # local yolo11n-pose.pt, when one is around


def validate_capture(data: dict):
    """The Capture contract plus its filesystem checks (raises on refusal)."""
    from fitme.video.contract import Capture

    return Capture.model_validate(data).check_file()


def run_job(req: VideoJobRequest) -> dict:
    from fitme.agent.slots import lease_service
    from fitme.contracts.manifests import write_manifest
    from fitme.video import pipeline

    folder = Path(req.folder)
    folder.mkdir(parents=True, exist_ok=True)
    model = None
    pose_weights = req.pose_weights
    with lease_service().lease(1, 2, 3):
        if pose_weights:
            from fitme.video import qc

            model = qc.yolo_weights(pose_weights)
        report = pipeline.run(req.capture, folder, expected=req.expected, model=model)
    report_path = folder / "report.json"
    report_path.write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    avatar = (report.get("avatar") or {})
    write_manifest(folder, subject_type="video",
                   subject_id=str(avatar.get("avatar_id") or folder.name),
                   producer="fitme.video")
    return {"folder": str(folder), "outcome": report.get("outcome"),
            "report": str(report_path), "manifest": str(folder / "manifest.json"),
            "qc_method": (report.get("qc") or {}).get("lm_method")}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.video.service",
                                description="Fit an avatar from one capture video.")
    p.add_argument("job", nargs="?", help="request JSON: {capture, folder, expected?, pose_weights?}")
    p.add_argument("--check", action="store_true", help="validate the capture contract and stop")
    p.add_argument("--probe", action="store_true", help="report ML presence (honest degradation) and stop")
    a = p.parse_args(argv)
    if a.probe:
        from fitme.server.runtime import video_ml_status

        print(json.dumps({"component": "fitme.video", "video_ml": video_ml_status()}, indent=1))
        return 0
    if not a.job:
        p.error("give a request JSON, or --check, or --probe")
    try:
        req = VideoJobRequest.model_validate(json.loads(Path(a.job).read_text(encoding="utf-8")))
        validate_capture(req.capture)
    except Exception as e:
        print(f"the request was refused: {e}", file=sys.stderr)
        return 2
    if a.check:
        print(f"valid: would process {req.capture.get('video')} into {req.folder}")
        return 0
    try:
        result = run_job(req)
    except ModuleNotFoundError as e:
        print(f"missing dependency {e.name!r}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"the video intake broke: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1))
    return {"fitted": 0, "rejected": 3}.get(result.get("outcome"), 1)


if __name__ == "__main__":
    sys.exit(main())
