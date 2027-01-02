"""The headless worker: one JSON job in, one telemetry file out.

`python -m fitme.worker job.json` validates the job against the schema in `fitme.job`, runs its
template in headless Blender, folds what the template reported into telemetry.json and exits with
a code a queue can act on: 0 passed, 1 broke, 2 the job was refused, 3 a person should look.

`--check` validates a job without running it. `--probe` says which render engine this machine can
use (run it once on a new PC; `auto` already follows its answer).
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

from fitme.contracts.manifests import write_manifest
from fitme.job import JOB_SCHEMA, Job, split

SERVER = Path(__file__).parent.parent
LIMIT = 3600  # seconds one job may take


def place(folder: Path, name: str | None) -> str | None:
    """Output paths are inside the job's folder unless they are absolute."""
    return None if name is None else str(Path(name) if Path(name).is_absolute() else folder / name)


def bounding_box_check(minimum, maximum, stature: float) -> dict:
    """Nothing flew away: the geometry stands on the floor and around the body."""
    k = stature or 1.7
    lo, hi = np.array(minimum, float), np.array(maximum, float)
    extent = hi - lo
    tests = {"on_the_floor": bool(-0.02 * k < lo[2] < 0.10 * k),
             "not_flying": bool(hi[2] < 1.45 * k),
             "around_the_body": bool((extent[:2] < 1.8 * k).all() and extent[2] < 1.5 * k)}
    return {"passed": all(tests.values()), "checks": tests,
            "min_m": lo.round(4).tolist(), "max_m": hi.round(4).tolist(),
            "stature_m": round(k, 3)}


def glb_bbox(path: str | None) -> tuple[list, list] | None:
    """Min and max from the POSITION accessors a .glb already carries."""
    try:
        blob = Path(path).read_bytes()
        if blob[:4] != b"glTF":
            return None
        length = struct.unpack("<I", blob[12:16])[0]
        gltf = json.loads(blob[20:20 + length])
        mins = [a["min"] for a in gltf.get("accessors", []) if a.get("type") == "VEC3" and a.get("min")]
        maxs = [a["max"] for a in gltf.get("accessors", []) if a.get("type") == "VEC3" and a.get("max")]
        return (np.min(mins, 0).tolist(), np.max(maxs, 0).tolist()) if mins else None
    except Exception:
        return None


def status_of(template: str, check: dict) -> tuple[str, list[str]]:
    if template == "avatar_build":
        faults = [k for k in ("closed_surface", "every_vertex_follows_a_bone", "feet_on_floor",
                              "faces_viewer") if not check.get(k, True)]
        return ("needs_review" if faults else "passed"), faults
    tries = check.get("attempts")
    if tries:
        used = check.get("used")
        faults = list(tries[used if used is not None else -1]["faults"])
        return ("needs_review" if faults else "passed"), faults
    faults = list(check.get("faults") or [])
    return ("needs_review" if faults else "passed"), faults


def clipping_vertex_count(check: dict) -> int:
    tries = check.get("attempts") or []
    if not tries:
        return 0
    used = check.get("used")
    attempt = tries[used if used is not None else -1]
    return int(sum(r.get("penetration_count", 0) + r.get("layer_penetration_count", 0)
                   for r in attempt.get("simulated", [])))


def telemetry(job: Job, check: dict, status: str, faults: list[str], seconds: float) -> dict:
    template = job.identifiers.template
    frame = glb_bbox(job.outputs_and_telemetry.output)
    if frame is None and check.get("bbox"):
        frame = (check["bbox"]["min"], check["bbox"]["max"])
    if frame is None:
        try:
            body = np.load(job.geometry_inputs.body, allow_pickle=False)
            v = body["vertices"]
            frame = (v.min(0).tolist(), v.max(0).tolist())
        except Exception:
            frame = ([0, 0, 0], [0, 0, 0])
    stature = check.get("measured_cm", {}).get("height") or (frame[1][2] - frame[0][2])
    stature = stature / 100 if stature and stature > 3 else stature  # avatar reports cm
    clip = clipping_vertex_count(check)
    sample = {"time_s": round(seconds, 1), "clipping_vertex_count": clip,
              "bbox_m": {"min": frame[0], "max": frame[1]}}
    out = {"schema_version": JOB_SCHEMA, "job_id": job.identifiers.job_id, "template": template,
           "status": status, "exit_code": {"passed": 0, "needs_review": 3}.get(status, 1),
           "seconds": round(seconds, 1), "blender": check.get("blender"),
           "background": check.get("background", True),
           "clipping_vertex_count": clip,
           "bounding_box_check": bounding_box_check(frame[0], frame[1], stature or 0),
           "keyframe_samples": [sample],  # a static job has one keyframe; the walk adds a series
           "faults": faults}
    if "engine" in check:
        out["render"] = {k: check[k] for k in ("engine", "device", "scene_template", "resolution",
                                               "samples", "frames", "fps", "seconds", "cuts",
                                               "blank_frames", "video", "video_bytes") if k in check}
    if check.get("series"):
        out["keyframe_samples"] = check["series"]
    return out


def fold_report(code: int, stderr: str, template: str, report_path: Path) -> tuple:
    """(code, check, status, faults) from the template's exit code and its check file.

    A template that finished and says "a person should look" (code 3 — the torn-cloth
    story) is a completed run for review, NOT a break (owner, 24 Dec: this crossed
    wire was why the automatic ease repair never fired). Anything else non-zero, or a
    missing check file, is a genuine break."""
    check: dict = {}
    if code in (0, 3) and report_path.exists():
        check = json.loads(report_path.read_text())
        status, faults = status_of(template, check)
        if code == 3 and status == "passed":
            status = "needs_review"
            faults = list(check.get("faults") or []) or ["a person should look at this result"]
        return code, check, status, faults
    return code, check, "broke", [f"the template stopped with code {code}: {stderr.strip()}"]


def run(job: Job) -> int:
    """Run one validated job. Returns the exit code."""
    module, legacy = split(job)
    folder = Path(job.outputs_and_telemetry.folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = job.outputs_and_telemetry
    legacy["report"] = place(folder, out.report or "check.json")
    for key in ("output", "frame", "thumbnail", "pattern", "fit_report"):
        if legacy.get(key):
            legacy[key] = place(folder, legacy[key])
    (folder / "job.json").write_text(json.dumps(job.model_dump(mode="json"), indent=2) + "\n")
    try:
        from fitme.contracts.trace import emit as _trace_emit
        from fitme.contracts.trace import set_trace_context as _set_trace_context
        # trace_id := job_id — the same correlation id the Blender subprocess
        # receives via FITME_TRACE_ID below.
        _set_trace_context(trace_id=job.identifiers.job_id,
                           job_id=job.identifiers.job_id, job_folder=folder)
        _trace_emit('worker', 'run_job', step='job_start', status='started',
                    job_id=job.identifiers.job_id, job_folder=folder,
                    metrics={'template': job.identifiers.template})
    except Exception:
        pass
    adapted = folder / "template_job.json"
    adapted.write_text(json.dumps({k: v for k, v in legacy.items() if v is not None}))
    env = os.environ | {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "PYTHONPATH":
                        os.pathsep.join([str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])]),
                        "FITME_TRACE_ID": job.identifiers.job_id}
    start = time.time()
    code = 1
    stderr = ""
    proc = None
    try:
        proc = subprocess.Popen([sys.executable, "-m", module, str(adapted)],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, env=env)
    except Exception as e:
        stderr = f"{type(e).__name__}: {e}"
    if proc is not None:
        # The template's stdout is streamed, not swallowed: its `EVENT {…}` lines are
        # live progress (frame counts) and are passed straight on to whoever called us.
        err_lines: list[str] = []
        err_reader = threading.Thread(target=lambda: err_lines.extend(proc.stderr), daemon=True)
        err_reader.start()
        timed_out = threading.Event()

        def _expire():
            timed_out.set()
            try:
                proc.kill()
            except Exception:
                pass

        killer = threading.Timer(LIMIT, _expire)
        killer.start()
        try:
            for line in proc.stdout:
                if line.startswith("EVENT "):
                    print(line.rstrip("\n"), flush=True)
            proc.wait()
        finally:
            killer.cancel()
        code = proc.returncode if proc.returncode is not None else 1
        err_reader.join(timeout=10)
        stderr = "".join(err_lines)[-1500:]
        if timed_out.is_set():
            stderr = f"the job took longer than {LIMIT} seconds"
    seconds = time.time() - start
    report_path = Path(legacy["report"])
    code, check, status, faults = fold_report(code, stderr, job.identifiers.template,
                                             report_path)
    data = telemetry(job, check, status, faults, seconds)
    Path(place(folder, out.telemetry or "telemetry.json")).write_text(
        json.dumps(data, indent=2) + "\n")
    try:
        # Emitted BEFORE write_manifest so the manifest's trace.jsonl size+sha256
        # covers this job_finish line (later viewer-side emits go stale by design —
        # trace_digest() records the live digest when that matters).
        from fitme.contracts.trace import emit as _trace_emit
        _trace_emit('worker', 'run_job', step='job_finish',
                    status='passed' if data["exit_code"] == 0 else 'failed',
                    level='INFO' if data["exit_code"] == 0 else 'ERROR',
                    job_id=job.identifiers.job_id, job_folder=folder,
                    duration_ms=seconds * 1000,
                    metrics={'exit_code': data["exit_code"], 'seconds': data['seconds'],
                             'template': job.identifiers.template,
                             'faults': faults[:5]},
                    errors=faults[:5])
    except Exception:
        pass
    try:
        # The artifact handoff (contracts Phase 2): whoever consumes this job folder
        # next reads manifest.json instead of listing the directory. Bookkeeping only —
        # it must never fail a finished job, so any error here is swallowed.
        write_manifest(folder, subject_type="job", subject_id=job.identifiers.job_id,
                       producer="fitme.worker", schema_version=JOB_SCHEMA)
    except Exception:
        pass
    print(f"{job.identifiers.job_id}: {status} in {data['seconds']} s"
          + (f" — {'; '.join(faults)}" if faults else ""))
    return data["exit_code"]


def main(argv: list[str] | None = None) -> int:
    # CUDA_VISIBLE_DEVICES is deliberately NOT forced here. It used to default to
    # "-1" (hide every CUDA card), which made the Cycles/CUDA path unreachable on
    # machines that have one; an explicitly set value from the environment is still
    # honoured because the child process simply inherits it.
    p = argparse.ArgumentParser(prog="fitme.worker", description="Run one JSON job in headless "
                                "Blender and write telemetry.")
    p.add_argument("job", nargs="?", help="the job.json to run")
    p.add_argument("--check", action="store_true", help="validate the job and stop")
    p.add_argument("--probe", action="store_true", help="which render engine this machine can use")
    a = p.parse_args(argv)
    if a.probe:
        proc = subprocess.run([sys.executable, "-m", "fitme.blender.render", "--probe"],
                              capture_output=True, text=True, timeout=600)
        print(proc.stdout or proc.stderr[-1500:])
        return 0 if proc.returncode == 0 else 1
    if not a.job:
        p.error("give a job.json to run, or --check, or --probe")
    try:
        job = Job.load(a.job)
    except Exception as e:
        print(f"the job was refused: {e}", file=sys.stderr)
        return 2
    if a.check:
        module, _ = split(job)
        print(f"{job.identifiers.job_id}: valid, would run {module}")
        return 0
    return run(job)


if __name__ == "__main__":
    sys.exit(main())
