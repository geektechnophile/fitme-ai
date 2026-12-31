"""The photo intake component (decomposition Phase 7): photo -> gallery asset as a job.

Wraps `fitme.photo.pipeline.run` (classify/QC, mannequin, Blender settle) as a
process-per-job service with the same CLI shape as the body/garment services:
request JSON in, report + manifest out, exit 0 fitted / 3 rejected / 1 broke /
2 refused. The whole pipeline runs under slot 4 of the shared lease (the agent
already leases slot 4 for workflow B; standalone runs now get the same
protection, including cross-process with FITME_SLOT_BACKEND=file).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PhotoJobRequest(Strict):
    front: str
    back: str | None = None
    folder: str  # pipeline output folder (a job folder, not the gallery root)
    sex: Literal["male", "female"] = "female"
    group: str = "young_adults"
    tier: str = "M"
    kind: Literal["top", "skirt", "trousers"] | None = None
    fabric: str | None = None
    name: str | None = None
    pixels: int = Field(900, ge=16, le=8192)
    samples: int = Field(12, ge=1, le=4096)


def check_job(req: PhotoJobRequest) -> None:
    """Filesystem/image checks that need no pipeline run (raises ValueError)."""
    if not Path(req.front).is_file():
        raise ValueError(f"{req.front} does not exist")
    if req.back and not Path(req.back).is_file():
        raise ValueError(f"{req.back} does not exist")
    from PIL import Image

    with Image.open(req.front) as im:
        im.verify()
    if req.back:
        with Image.open(req.back) as im:
            im.verify()


def run_job(req: PhotoJobRequest) -> dict:
    from fitme.agent.slots import lease_service
    from fitme.contracts.manifests import write_manifest
    from fitme.photo.pipeline import run as pipeline_run

    folder = Path(req.folder)
    folder.mkdir(parents=True, exist_ok=True)
    with lease_service().lease(4):
        report = pipeline_run(req.front, folder, back_path=req.back, sex=req.sex,
                              group=req.group, tier=req.tier, kind=req.kind,
                              fabric=req.fabric, name=req.name, pixels=req.pixels,
                              samples=req.samples)
    report_path = folder / "photo_report.json"
    report_path.write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8")
    write_manifest(folder, subject_type="photo",
                   subject_id=str(report.get("outfit_id") or folder.name),
                   producer="fitme.photo")
    return {"folder": str(folder), "outcome": report.get("outcome"),
            "report": str(report_path), "manifest": str(folder / "manifest.json")}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.photo.service",
                                description="Build one gallery asset from a garment photo.")
    p.add_argument("job", nargs="?", help="request JSON: {front, folder, sex?, ...}")
    p.add_argument("--check", action="store_true", help="validate the request and photo, stop")
    p.add_argument("--probe", action="store_true", help="report dependency presence and stop")
    a = p.parse_args(argv)
    if a.probe:
        print(json.dumps({"component": "fitme.photo",
                          "pillow": importlib.util.find_spec("PIL") is not None,
                          "numpy": importlib.util.find_spec("numpy") is not None,
                          "cv2": importlib.util.find_spec("cv2") is not None}, indent=1))
        return 0
    if not a.job:
        p.error("give a request JSON, or --check, or --probe")
    try:
        req = PhotoJobRequest.model_validate(json.loads(Path(a.job).read_text(encoding="utf-8")))
        check_job(req)
    except Exception as e:
        print(f"the request was refused: {e}", file=sys.stderr)
        return 2
    if a.check:
        print(f"valid: would build from {req.front} into {req.folder}")
        return 0
    try:
        result = run_job(req)
    except ModuleNotFoundError as e:
        print(f"missing dependency {e.name!r}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"the photo build broke: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1))
    return {"fitted": 0, "needs_review": 0, "rejected": 3}.get(result.get("outcome"), 1)


if __name__ == "__main__":
    sys.exit(main())
