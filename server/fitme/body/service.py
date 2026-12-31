"""The body component (decomposition Phase 5): one callable, one job CLI.

`build_body` is the Person->body step that used to be open-coded inside
`fitme.avatar.build_avatar`: fit a body shape to typed measurements and
measure the result. Everything downstream of the body (skin textures, the
Blender GLB export, the avatar report) stays with the caller — which is what
makes this the component seam: measurements in, (Body, measurements) out,
torch/anny loaded lazily inside the solve and never at import time.

The CLI is the deployable form of the same seam (process-per-job, like
`fitme.worker`): `python -m fitme.body.service job.json` writes `body.npz` +
`measurements.json` + an artifact manifest into the request's folder.
`--check` validates without building; `--probe` reports dependency presence
without importing any of it. Exit codes mirror the worker: 0 done, 1 broke
(including missing torch/anny/warp), 2 refused.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field

if TYPE_CHECKING:  # pragma: no cover - typing only, keeps import torch-free
    from fitme.body.model import Body


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BodyJobRequest(Strict):
    """One body build: typed measurements (internal names, m/kg) + where to write."""

    sex: Literal["male", "female"]
    age: float = Field(ge=0, le=80)
    targets: dict[str, float]
    folder: str
    max_iter: int = Field(40, ge=1, le=200)


def build_body(sex: str, age: float, targets: dict[str, float], *,
               max_iter: int = 40) -> tuple["Body", dict[str, float]]:
    """Fit a body to `targets` (internal measurement names, metres/kg) and measure it."""
    from fitme.body.solve import from_measurements, measurer

    body = from_measurements(sex, age, targets, max_iter=max_iter)
    measured = measurer().measure(body.vertices, body.heads)
    return body, measured


def build_body_for_person(person, *, max_iter: int = 40) -> tuple["Body", dict[str, float]]:
    """build_body for a fitme.avatar.Person (duck-typed: sex/age/targets())."""
    return build_body(person.sex, person.age, person.targets(), max_iter=max_iter)


def write_body_artifacts(body: "Body", measured: dict, folder,
                         producer: str = "fitme.body") -> dict:
    """Write body.npz + measurements.json into `folder` and commit a manifest."""
    from fitme.contracts.manifests import write_manifest

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    body_path = folder / "body.npz"
    body.save(body_path)
    measurements_path = folder / "measurements.json"
    clean = {str(k): float(v) for k, v in measured.items()}
    measurements_path.write_text(json.dumps(clean, indent=2) + "\n", encoding="utf-8")
    write_manifest(folder, subject_type="body", subject_id=folder.name, producer=producer)
    return {"folder": str(folder), "body": str(body_path),
            "measurements": str(measurements_path),
            "manifest": str(folder / "manifest.json"), "measured": clean}


def run_job(req: BodyJobRequest) -> dict:
    body, measured = build_body(req.sex, req.age, req.targets, max_iter=req.max_iter)
    return write_body_artifacts(body, measured, req.folder)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.body.service",
                                description="Build one measured body (body.npz + measurements.json).")
    p.add_argument("job", nargs="?", help="request JSON: {sex, age, targets, folder}")
    p.add_argument("--check", action="store_true", help="validate the request and stop")
    p.add_argument("--probe", action="store_true", help="report dependency presence and stop")
    a = p.parse_args(argv)
    if a.probe:
        print(json.dumps({
            "component": "fitme.body", "python": sys.version.split()[0],
            "torch": importlib.util.find_spec("torch") is not None,
            "anny": importlib.util.find_spec("anny") is not None,
            "warp": importlib.util.find_spec("warp") is not None}, indent=1))
        return 0
    if not a.job:
        p.error("give a request JSON, or --check, or --probe")
    try:
        req = BodyJobRequest.model_validate(json.loads(Path(a.job).read_text(encoding="utf-8")))
    except Exception as e:
        print(f"the request was refused: {e}", file=sys.stderr)
        return 2
    if a.check:
        print(f"valid: would build a {req.sex} body into {req.folder}")
        return 0
    try:
        result = run_job(req)
    except ModuleNotFoundError as e:
        print(f"missing dependency {e.name!r}: install the body image deps "
              "(torch/anny/warp — see Dockerfile.body)", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"the body build broke: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
