"""The agent state machine (task 9.2, 9.5): routing, sequential slot locking, bounded
self-healing, status updates and escalation logs.

Workflows (the plan's three user journeys):

    A  360° video in → avatar out                       (Slots 1–3)
    B  outfit photo in → gallery asset out              (Slot 4)
    C  avatar + outfit → Output 2, then Output 3 walk   (Slots 3, 5, 6, 7)

Every failing stage gets a diagnosis (the local LLM, or deterministic rules) and at most
**two automated retries** — the hard cap of task 9.5. Repairs are bounded adjustments
applied through the job contract (bump collision margin/substeps and re-bake; adjust
camera distance/exposure and re-render the affected cut). After the cap the stage escalates
into `agent_log.json` and the run ends gracefully — never a crash, never an OOM loop.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from fitme.agent import qc as qcpolicy
from fitme.agent import stage_validation
from fitme.agent.llm import Rules, pick
from fitme.agent.contracts import AttemptEvent
from fitme.edna.log import get_request_id, log_event
from fitme.agent.slots import lease_service
from fitme.contracts.events import pipeline_job_event as _pipeline_job_event
from fitme.contracts.quality import build_quality, downshift_fix, suggest_profile
from fitme.server.eventbus import get_bus as _get_bus

SERVER = Path(__file__).resolve().parents[2]  # the folder that holds the fitme package
LIMIT = 3600
SEVERITY = {"fitted": 0, "needs_review": 1, "rejected": 2, "broke": 3}
_LOCAL = threading.local()                 # which job this thread is running
_CHILDREN: dict[str, list] = {}            # job_id -> live stage processes (for cancel)
_CHILD_LOCK = threading.Lock()
_EMIT: dict[str, Callable[[str], None]] = {}   # job_id -> live-progress hook, any thread
_LAST_NOTE: dict[str, float] = {}              # job_id -> when the card last heard real progress
_EMIT_LOCK = threading.Lock()


@dataclass
class Stage:
    name: str
    slots: tuple[int, ...]
    run: Callable[[dict], dict]
    qc: Callable[[dict], dict]
    apply: Callable[[dict, dict], dict] | None = None


@dataclass
class Workflow:
    name: str
    stages: list[Stage]


def _child(args: list[str], folder: Path | None = None) -> tuple[int, str]:
    """Run one worker CLI in its own process — VRAM is returned to the pool when it exits.

    The process is registered under the running job so `kill_children` can stop it the
    moment the user cancels."""
    import os

    env = os.environ | {"OMP_NUM_THREADS": str(min(16, os.cpu_count() or 2)),
                        "OPENBLAS_NUM_THREADS": str(min(16, os.cpu_count() or 2)),
                        "PYTHONPATH": os.pathsep.join(
                            [str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
    job_id = getattr(_LOCAL, "job_id", None)
    try:
        proc = subprocess.Popen([sys.executable, *args], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=env)
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"
    if job_id:
        with _CHILD_LOCK:
            _CHILDREN.setdefault(job_id, []).append(proc)
    # Stream the child's stdout: its `EVENT {…}` lines are the stage's own progress
    # ("rendering frame 12 of 180") and go straight onto the running job's card.
    lines: list[str] = []
    timed_out = threading.Event()
    killer = threading.Timer(LIMIT, lambda: (timed_out.set(), proc.kill()))
    killer.start()
    try:
        for line in proc.stdout:
            detail = _event_detail(line)
            if detail is not None:
                note(detail, job_id)
            else:
                lines.append(line)
        proc.wait()
        err = proc.stderr.read()
    except Exception as e:
        return 1, f"{type(e).__name__}: {e}"
    finally:
        killer.cancel()
        if job_id:
            with _CHILD_LOCK:
                try:
                    _CHILDREN.get(job_id, []).remove(proc)
                except ValueError:
                    pass
    from fitme.server.diagnostics import capture
    capture(folder, 'agent_diagnostics.log', ''.join(lines), err)
    if timed_out.is_set():
        return 1, f"the stage took longer than {LIMIT} seconds"
    out = "".join(lines)
    return proc.returncode, out or (err or "")[-1500:]


def kill_children(job_id: str) -> int:
    """Cancel path: stop whatever this job's stages are running right now."""
    with _CHILD_LOCK:
        procs = list(_CHILDREN.get(job_id, []))
    for p in procs:
        try:
            p.terminate()
        except Exception:
            pass
    return len(procs)


def note(detail: str, job_id: str | None = None) -> None:
    """Live progress from inside a stage: straight into the running job's log.

    Works from any thread: on the stage thread the hook comes from thread-local, and
    helper threads (the file watcher) pass `job_id` to find the hook the agent
    registered for their job."""
    emit = getattr(_LOCAL, "emit", None)
    job_id = job_id or getattr(_LOCAL, "job_id", None)
    if emit is None and job_id is not None:
        with _EMIT_LOCK:
            emit = _EMIT.get(job_id)
    if emit is not None:
        if job_id is not None:
            _LAST_NOTE[job_id] = time.time()
        emit(detail)


def _event_detail(line: str) -> str | None:
    """The detail of an `EVENT {…}` line printed by a template, else None."""
    if not line.startswith("EVENT "):
        return None
    try:
        return str(json.loads(line[6:]).get("detail") or "")[:200] or None
    except Exception:
        return None


def _outcome_from_exit(code: int, out: str) -> dict:
    if code == 0:
        return {"outcome": "fitted", "faults": []}
    if code == 3:
        return {"outcome": "needs_review", "faults": ["a person should look at this result"]}
    if code == 2:
        return {"outcome": "rejected", "faults": [out.strip()[-300:] or "refused"]}
    return {"outcome": "broke", "faults": [out.strip()[-300:] or f"exit {code}"]}


# ------------------------------------------------------------------ Workflow A: video → avatar

def run_video(req: dict) -> dict:
    folder = Path(req["out"]) / "video"
    folder.mkdir(parents=True, exist_ok=True)
    capture = {"video": req["video"], "height": req["height"],
               "height_unit": req.get("height_unit", "cm"),
               "body_base": req.get("body_base") or req.get("sex", "female")}
    if req.get("age") is not None:
        capture["age"] = float(req["age"])
    if req.get("weight") is not None:
        capture["weight"] = float(req["weight"])
    if req.get("user_id"):
        capture["user_id"] = req["user_id"]
    capture_file = folder / "capture.json"
    capture_file.write_text(json.dumps(capture, indent=1))
    args = ["-m", "fitme.video", str(capture_file), "--out", str(folder)]
    if req.get("expected"):
        args += ["--expected", str(req["expected"])]
    code, out = _child(args, folder)
    report_file = folder / "report.json"
    report = json.loads(report_file.read_text()) if report_file.exists() else {}
    if not report:
        report = _outcome_from_exit(code, out)
        report["outcome"] = "rejected" if code == 3 else report["outcome"]
    report.setdefault("outcome", "broke")
    if report.get("avatar", {}).get("folder"):
        report["inputs"] = {"avatar": report["avatar"]["folder"]}
    return report


def qc_video(report: dict) -> dict:
    """A rejected capture (blurry clip and friends) is a graceful stop with guidance —
    the same clip will not improve on a retry. A broke run may be transient."""
    if report.get("outcome") in ("fitted", "needs_review"):
        return {"passed": True, "repairable": False, "faults": report.get("faults") or [],
                "repair": {}}
    if report.get("outcome") == "rejected":
        return {"passed": False, "repairable": False,
                "faults": (report.get("faults") or ["the capture was rejected"])
                + [g.get("code", "") for g in report.get("guidance", [])],
                "repair": {}}
    return {"passed": False, "repairable": True, "faults": report.get("faults") or [],
            "repair": {}}


# ------------------------------------------------------------------ Workflow B: photo → asset

def run_photo(req: dict) -> dict:
    args = ["-m", "fitme.photo", req["front"], "--out", req["out"]]
    if req.get("back"):
        args += ["--back", req["back"]]
    for flag, key in (("--sex", "sex"), ("--group", "group"), ("--tier", "tier"),
                      ("--kind", "kind"), ("--fabric", "fabric"), ("--name", "name"),
                      ("--pixels", "pixels"), ("--samples", "samples"),
                      ("--cloth-substeps", "cloth_substeps"),
                      ("--collision-margin", "collision_margin")):
        if req.get(key) is not None:
            args += [flag, str(req[key])]
    code, out = _child(args, Path(req["out"]))
    try:
        report = json.loads(out)
    except Exception:
        report = _outcome_from_exit(code, out)
        if code == 3:
            report["outcome"] = "rejected"
        return report
    report.setdefault("outcome", _outcome_from_exit(code, out)["outcome"])
    if report.get("outcome") == "rejected" and not report.get("faults"):
        report["faults"] = [g.get("code", "REJECTED") for g in report.get("guidance", [])] \
            or ["the photo was rejected"]
    return report


def qc_photo(report: dict) -> dict:
    if report.get("outcome") == "rejected":
        return {"passed": False, "repairable": False,
                "faults": report.get("faults") or ["the photo was rejected"], "repair": {}}
    if report.get("outcome") == "broke":
        return {"passed": False, "repairable": True,
                "faults": report.get("faults") or ["the build broke"], "repair": {}}
    check = report.get("check") or {}
    verdict = qcpolicy.pre_render_fit_qc(
        {"faults": report.get("faults") or [],
         "manifold": check.get("manifold"), "attempts": check.get("attempts"),
         "used": check.get("used")}, report.get("sim") or {})
    return verdict


def apply_sim(req: dict, repair: dict) -> dict:
    out = dict(req)
    for key in ("cloth_substeps", "collision_margin", "collision_quality", "air", "ramp_scale", "samples"):
        if key in repair:
            out[key] = repair[key]
    if "ease_boost_cm" in repair:
        # a torn garment gets more room on every retry — the bumps compound
        out["ease_boost_cm"] = round(float(req.get("ease_boost_cm") or 0.0)
                                     + float(repair["ease_boost_cm"]), 2)
    return out


# ------------------------------------------------------------------ Workflow C: fit → walk

def _sim_flags(req: dict) -> list[str]:
    args = []
    if req.get("cloth_substeps") is not None:
        args += ["--cloth-substeps", str(req["cloth_substeps"])]
    if req.get("collision_margin") is not None:
        args += ["--collision-margin", str(req["collision_margin"])]
    return args


def _fit_target(req: dict) -> tuple[str, str] | None:
    """What the fitting CLI should take.

    A gallery row can name a catalogue outfit (fit by id, with the entry's size
    categories) or a photo-built outfit (fit from its spec). The catalogue wins when the
    id resolves there; otherwise the spec is written down and passed instead.
    """
    if req.get("outfit"):
        try:
            from fitme.fitting import find_outfit

            find_outfit(req["outfit"], req.get("variant", ""))
            return "outfit", req["outfit"]
        except Exception:
            pass  # not a catalogue outfit — a photo-built gallery asset
    if req.get("spec"):
        spec_file = Path(req["out"]) / "spec.json"
        spec_file.parent.mkdir(parents=True, exist_ok=True)
        spec_file.write_text(json.dumps(req["spec"]))
        # Carry the authored pattern-first draft (when the outfit has one)
        # into the fit job so stage 2 draws the sheet from validated source
        # geometry rather than Blender-flattened panels.
        if isinstance(req.get("pattern_first"), dict):
            try:
                (Path(req["out"]) / "pattern-first.json").write_text(
                    json.dumps(req["pattern_first"]))
            except Exception:
                pass
        return "spec", str(spec_file)
    return None


def run_fit(req: dict) -> dict:
    body_path = Path(req.get("avatar") or "") / "body.npz"
    if not body_path.is_file():
        # A clear fault beats a raw traceback deep inside the fitting child: the
        # avatar record points at a folder without its body (e.g. an old async
        # build registered to its job folder). serve()/agent_run resolve and
        # heal the folder first; reaching here means the body is truly absent.
        return {"outcome": "broke",
                "faults": [f"the avatar body was not found at {body_path} — rebuild "
                           "the avatar (POST /api/avatars) or check /api/avatars"]}
    args = ["-m", "fitme.fitting", "--avatar", req["avatar"], "--out", req["out"]]
    target = _fit_target(req)
    if target is None:
        return {"outcome": "broke",
                "faults": ["nothing to fit: give a catalogue --outfit or a gallery spec"]}
    kind, value = target
    if kind == "outfit":
        args += ["--outfit", value]
        if req.get("variant"):
            args += ["--variant", req["variant"]]
    else:
        args += ["--spec", value]
    args += ["--mode", req.get("mode", "auto_size_tier")]
    for part, cm in (req.get("ease") or {}).items():
        args += ["--ease", f"{part}={cm}"]
    if float(req.get("ease_boost_cm") or 0) > 0:
        # the tear repair: extra room on every part's cut (owner, 24 Dec)
        args += ["--ease-boost-cm", str(float(req["ease_boost_cm"]))]
    if req.get("look"):
        args += ["--look", json.dumps(req["look"])]
    args += _sim_flags(req)
    code, out = _child(args, Path(req["out"]))
    folder = Path(req["out"])
    report = _outcome_from_exit(code, out)
    check_file = folder / "check.json"
    check = json.loads(check_file.read_text()) if check_file.exists() else {}
    report.update(check=check, faults=list(check.get("faults") or []) or report["faults"])
    if check and not report["faults"] and code == 0:
        report["outcome"] = "fitted"
    elif check:
        report["outcome"] = "needs_review" if code in (0, 3) else "broke"
    # what the run actually used — the repair maths bumps these, so they must be truthful
    report["sim"] = {k: v for k, v in
                     (("cloth_substeps", req.get("cloth_substeps")),
                      ("collision_margin", req.get("collision_margin"))) if v is not None}
    spec = req.get("spec")
    if spec is None and kind == "outfit":
        try:
            from fitme.fitting import find_outfit

            _, spec = find_outfit(req["outfit"], req.get("variant", ""))
            spec = spec.model_dump(mode="json")
        except Exception:
            spec = None
    report["inputs"] = {"body": str(Path(req["avatar"]) / "body.npz"), "spec": spec,
                        "fit_folder": str(folder)}
    # The walk must wear the garment that was fitted: pass the fit's own cut frames,
    # ease and mode along, or the walk bake re-cuts the outfit tight on the bare body.
    plan_file = folder / "fit_plan" / "fit_plan.json"
    if plan_file.exists():
        try:
            fp = json.loads(plan_file.read_text())
            cut_files = [str(plan_file.parent / f) for f in fp.get("cut_files") or []]
            if cut_files and all(Path(c).exists() for c in cut_files):
                report["inputs"]["cut"] = cut_files
            if isinstance(fp.get("ease_m"), dict):
                report["inputs"]["fit_ease_m"] = fp["ease_m"]
            if fp.get("mode"):
                report["inputs"]["fit_mode"] = str(fp["mode"])
        except Exception:
            pass  # an unreadable plan only loses the shortcut, never the fit itself
    return report


def qc_fit(report: dict) -> dict:
    # The walk-swing test (owner, 24 Dec): a garment that would tear in the walk is
    # caught here, at the fit — and repaired right here with extra room, up to the
    # ceiling, instead of being discovered after a six-minute bake.
    swing = [f for f in (report.get("faults") or []) if "swing" in f or "would tear" in f]
    if swing:
        used = float((report.get("check") or {}).get("ease_boost_cm_used") or 0.0)
        faults = list(dict.fromkeys(report.get("faults") or []))
        if used < EASE_BOOST_CEIL_CM:
            return {"passed": False, "repairable": True, "faults": faults,
                    "repair": {"ease_boost_cm": EASE_BOOST_CM}}
        return {"passed": False, "repairable": False, "faults": faults, "repair": {}}
    if report.get("outcome") in ("fitted", "needs_review"):
        verdict = qcpolicy.pre_render_fit_qc(report.get("check") or {}, report.get("sim") or {})
        if verdict["passed"] and (report.get("outcome") != "fitted" or report.get("faults")):
            return {"passed": False, "repairable": False,
                    "faults": report.get("faults") or ["fit requires review"], "repair": {}}
        return verdict
    if report.get("outcome") == "rejected":
        return {"passed": False, "repairable": False,
                "faults": report.get("faults") or [], "repair": {}}
    return {"passed": False, "repairable": True,
            "faults": report.get("faults") or ["the fitting broke"], "repair": {}}


def _walk_job(req: dict, template: str) -> tuple[dict, Path]:
    folder = Path(req["out"]) / template
    folder.mkdir(parents=True, exist_ok=True)
    job = {"schema_version": "1.0",
           "identifiers": {"job_id": f"{req.get('job_id', 'agent')}-{template}",
                           "template": template},
           "geometry_inputs": {"body": req["body"], "cut": req.get("cut") or [],
                               "spec": req.get("spec"),
                               "ease": req.get("fit_ease_m"),
                               "fit_mode": req.get("fit_mode"),
                               "ease_boost_cm": float(req.get("ease_boost_cm") or 0.0)},
           "simulation_controls": {k: req[k] for k in
                                   ("cloth_substeps", "collision_margin", "collision_quality",
                                    "air", "ramp_scale", "max_retries")
                                   if req.get(k) is not None},
           "outputs_and_telemetry": {"folder": str(folder),
                                     "report": "check.json", "telemetry": "telemetry.json"}}
    if template == "walk_bake":
        # the stage's open-air breeze matters to the cloth sim, so it rides along
        # (the stage itself stays out of the bake controls)
        breeze = ((req.get("stage") or {}).get("params") or {}).get("breeze") or 0.0
        job["walk_controls"] = {"seconds": float(req.get("seconds", 60)),
                                "time_budget_s": float(req.get("time_budget_s") or 0),
                                "walk_type": req.get("walk_type"),
                                "walk_style": req.get("walk_style"),
                                "cloth_profile": req.get("cloth_profile"),
                                "breeze": float(breeze)}
    else:
        job["walk_controls"] = {"seconds": float(req.get("seconds", 60)),
                                "every": int(req.get("every", 2)),
                                "cache": req.get("cache"),
                                "repair": req.get("render_repair"),
                                "render_budget_s": float(req.get("render_budget_s") or 0),
                                "stage": req.get("stage"),
                                "walk_type": req.get("walk_type"),
                                "walk_style": req.get("walk_style")}
        job["render_controls"] = {"engine": req.get("engine", "auto"),
                                  "resolution": [int(req.get("render_width", 1920)),
                                                 int(req.get("render_height", 1080))],
                                  "samples": int(req.get("render_samples", 8))}
        job["outputs_and_telemetry"]["video"] = str(
            Path(req["out"]) / req.get("video_name", "output3.mp4"))
    (folder / "job.json").write_text(json.dumps(job, indent=1))
    return job, folder


def run_walk(req: dict, template: str) -> dict:
    job, folder = _walk_job(req, template)
    stop = threading.Event()
    job_id = req.get("job_id")

    def _watch():                       # the walk writes files as it goes — say so
        seen = -1
        while not stop.wait(15):
            if job_id and time.time() - _LAST_NOTE.get(job_id, 0.0) < 25:
                continue  # the stage is already reporting real progress — do not talk over it
            files = [p for p in folder.rglob("*") if p.is_file()]
            if len(files) == seen:
                continue
            seen = len(files)
            frames = folder / "frames"
            n_frames = sum(1 for p in frames.glob("*.png")) if frames.is_dir() else 0
            note(f"{template}: {seen} files written"
                 + (f", {n_frames} frames rendered" if n_frames else ""), job_id)

    threading.Thread(target=_watch, daemon=True).start()
    try:
        code, out = _child(["-m", "fitme.worker", str(folder / "job.json")], folder)
    finally:
        stop.set()
    report = _outcome_from_exit(code, out)
    check_file = folder / "check.json"
    check = json.loads(check_file.read_text()) if check_file.exists() else {}
    report.update(check=check, faults=list(check.get("faults") or []) or report["faults"])
    if code == 0:
        report["outcome"] = "needs_review" if report["faults"] else "fitted"
    elif code == 3:
        report["outcome"] = "needs_review"
    if report.get("outcome") == "broke" and _torn_faults(check):
        # a torn garment is a review, never a red break — whatever the exit code said
        # (owner, 24 Dec: the tear story must end amber, with its plain advice)
        report["outcome"] = "needs_review"
    if template == "walk_bake" and check.get("baked", {}).get("cache"):
        report["inputs"] = {"cache": check["baked"]["cache"],
                            "cloth_torn": bool(_torn_faults(check))}
    if template == "walk_render" and check.get("video"):
        report["inputs"] = {"video_out": check["video"]}
    report["frames_dir"] = str(folder / "frames")
    report["sim"] = {k: v for k, v in
                     ((k, _last_sim(check, job["simulation_controls"]).get(k)) for k in
                      ("cloth_substeps", "collision_margin", "collision_quality",
                       "air", "ramp_scale", "ease_boost_cm")) if v is not None}
    return report


def _last_sim(check: dict, fallback: dict) -> dict:
    """What the bake last actually tried. Repairs must compound from THIS — bumping the
    original request would rerun settings the in-job ladder already disproved."""
    attempts = ((check or {}).get("baked") or {}).get("attempts") or []
    if attempts and isinstance(attempts[-1].get("sim"), dict):
        return attempts[-1]["sim"]
    return fallback


EASE_BOOST_CM = 2.0  # the room added per part when cloth tears in the walk
EASE_BOOST_CEIL_CM = 6.0  # past this the garment is simply the wrong size — a person must choose


def _torn_faults(check: dict) -> list[str]:
    """Torn-cloth story from a bake check, if the measured stretch reads as tears."""
    from fitme.garment.check import TOO_TORN, torn_pieces

    torn = torn_pieces(check.get("cloth") or [])
    return [TOO_TORN.format(pieces=", ".join(torn))] if torn else []


def qc_walk_bake(report: dict) -> dict:
    check = report.get("check") or {}
    attempts = (check.get("baked") or {}).get("attempts") or []
    torn = _torn_faults(check)
    if torn and report.get("outcome") != "broke":
        # the bake finished but the cloth over-stretched into tears: retry with more
        # room; when the room is maxed out, stop with the plain story instead of
        # letting a torn garment reach the video
        faults = list(dict.fromkeys((report.get("faults") or []) + torn))
        used = float((report.get("sim") or {}).get("ease_boost_cm")
                     or check.get("ease_boost_cm_used") or 0.0)
        if used < EASE_BOOST_CEIL_CM:
            return {"passed": False, "repairable": True, "faults": faults,
                    "repair": {"ease_boost_cm": EASE_BOOST_CM}}
        return {"passed": False, "repairable": False, "faults": faults, "repair": {}}
    if report.get("outcome") == "broke" and attempts and attempts[-1].get("timed_out"):
        # a slower retry cannot beat a spent clock: stop with the story, not a re-run
        return {"passed": False, "repairable": False,
                "faults": report.get("faults") or ["the walk bake ran out of time"],
                "repair": {}}
    if report.get("outcome") == "broke":
        # an exploded bake knows a real repair (bigger margin, more substeps) — use it
        verdict = qcpolicy.pre_render_fit_qc(report.get("check") or {}, report.get("sim") or {})
        if verdict.get("repairable") and verdict.get("repair"):
            return verdict
        return {"passed": False, "repairable": True,
                "faults": report.get("faults") or [], "repair": {}}
    verdict = qcpolicy.pre_render_fit_qc(report.get("check") or {}, report.get("sim") or {})
    return verdict


def qc_walk_render(report: dict) -> dict:
    if report.get("skipped") or (report.get("check") or {}).get("render_skipped"):
        # nothing was rendered (no cache, or an incomplete one): a retry of the
        # same job cannot conjure the missing bake — stop with the story instead
        return {"passed": False, "repairable": False,
                "faults": report.get("faults") or ["the walk render was skipped"], "repair": {}}
    if report.get("outcome") == "broke":
        return {"passed": False, "repairable": True,
                "faults": report.get("faults") or [], "repair": {}}
    verdict = qcpolicy.post_render_video_qc(report.get("check") or {}, report.get("frames_dir"))
    return verdict


def run_fashion_check(req: dict) -> dict:
    """The fashion-designer gate as an agent stage body (Phase: publish gate).

    Validates a 2D pattern-first document — `req["pattern"]` may be a folder
    (with pattern-first.json), a document dict, or a path — against body
    measurements and garment geometry (see fitme.agent.fashion_designer).
    The report rides along so `qc_fashion` can hold the run: an inaccurate
    pattern is never published on screen or handed to fitting.
    """
    from fitme.agent.fashion_designer import publish_gate, validate_document

    pattern = req.get("pattern")
    folder = req.get("folder")
    if isinstance(pattern, dict):
        _allowed, report = publish_gate(pattern, folder, edna_connector=req.get("edna_connector"))
    else:
        path = Path(pattern) if pattern else Path(folder)
        if path.is_dir():
            doc = json.loads((path / "pattern-first.json").read_text(encoding="utf-8"))
            _allowed, report = publish_gate(doc, path, edna_connector=req.get("edna_connector"))
        else:
            doc = json.loads(path.read_text(encoding="utf-8"))
            _allowed, report = publish_gate(doc, folder or str(path.parent), edna_connector=req.get("edna_connector"))
    return {"outcome": "fitted" if report["published"] else "rejected",
            "faults": [f["message"] for f in report["faults"]],
            "fashion_check": report}


def qc_fashion(report: dict) -> dict:
    """Hold any run whose pattern the fashion-designer gate did not publish."""
    check = report.get("fashion_check") or {}
    if check.get("published"):
        return {"passed": True, "repairable": False, "faults": [], "repair": {}}
    return {"passed": False, "repairable": False,
            "faults": [f["message"] for f in check.get("faults") or []] or report.get("faults") or [],
            "repair": {}}


def apply_render_repair(req: dict, repair: dict) -> dict:
    out = dict(req)
    prev = out.get("render_repair") or {}
    spans = repair.get("frame_spans")
    if spans is None and "frame_span" in repair:
        spans = [repair["frame_span"]]
    hint = dict(prev)  # repairs compound: a fault that survives one bump gets a bigger one
    for key in ("distance_scale", "exposure_ev"):
        if key in repair:
            if key == "distance_scale":
                hint[key] = round(float(prev.get(key, 1.0)) * float(repair[key]), 3)
            else:
                hint[key] = round(float(prev.get(key, 0.0)) + float(repair[key]), 3)
    for key in ("samples",):
        if key in repair:
            hint[key] = repair[key]
    if spans:
        hint["frame_spans"] = spans
    out["render_repair"] = hint
    return out


# ------------------------------------------------------------------ routing and assembly

def route(request: dict) -> str:
    if str(request.get("workflow", "")).upper() in ("A", "B", "C"):
        return str(request["workflow"]).upper()
    if request.get("video") and not (request.get("front") or request.get("outfit")):
        return "A"
    if request.get("front") or request.get("photo"):
        return "B"
    return "C"


def run_walk_bake_guarded(req: dict) -> dict:
    """Bake only when the fit produced something to bake onto — a missing body means
    the fit failed, and re-baking would just fail again with a confusing traceback."""
    if not req.get("body"):
        return {"outcome": "needs_review", "skipped": True, "seconds": 0,
                "faults": ["the fit did not produce a dressed body, so the walk cannot be baked"]}
    return run_walk(req, "walk_bake")


def run_walk_render_guarded(req: dict) -> dict:
    """Render only when the bake delivered a cache — and only when the cloth came
    through the walk whole: a torn garment must never reach the video."""
    if req.get("edna_stage_blocked"):
        return {"outcome": "needs_review", "skipped": True, "seconds": 0,
                "faults": ["the Edna fashion-designer validation blocked the walk bake "
                           "(enterprise standards not met), so the runway video was "
                           "not rendered"]}
    if req.get("cloth_torn"):
        return {"outcome": "needs_review", "skipped": True, "seconds": 0,
                "faults": ["walk simulation tear risk exceeded the stretch safety limit; "
                           "the video was not rendered. Inspect fit, motion and simulation "
                           "settings before retrying"]}
    if not req.get("cache"):
        return {"outcome": "needs_review", "skipped": True, "seconds": 0,
                "faults": ["the walk bake did not produce a cloth cache, "
                           "so there is nothing to render the video from"]}
    return run_walk(req, "walk_render")


def wants_walk_bake(request: dict) -> bool:
    """The walk-cloth bake is opt-in (2027-01-01): it costs minutes of cloth
    simulation (20-minute budget, 1502 frames), so it must never run merely
    because a fit was requested — a garment+avatar selection with no walk
    opted in used to bake anyway and the owner had to cancel it. It runs
    for a video request or bake=True. walk_type/walk_style merely SELECT
    which walk a bake would use when one is requested (the UI preselects
    them ambiently -- its walk-type dropdown auto-matches the avatar --
    and the fit-job endpoint injects one for video runs), so their mere
    presence must never trigger a bake on its own.
    fit_only suppresses a bare bake opt-in; a video request still
    needs the bake for its render even when fit_only was also sent
    (legacy rule, preserved). Single source of truth for build_workflow,
    _workflow_tools and the joblog's included-steps mirror."""
    if request.get("video"):
        return True
    if request.get("fit_only"):
        return False
    return bool(request.get("bake"))


def build_workflow(name: str, request: dict) -> Workflow:
    name = name.upper()
    if name == "A":
        return Workflow("A", [Stage("video_to_avatar", (1, 2, 3), run_video, qc_video)])
    if name == "B":
        return Workflow("B", [Stage("photo_to_asset", (4,), run_photo, qc_photo, apply_sim)])
    if name == "C":
        stages = [Stage("fit_outfit", (3,), run_fit, qc_fit, apply_sim)]
        if wants_walk_bake(request):
            stages.append(Stage("walk_bake", (5,), run_walk_bake_guarded, qc_walk_bake,
                                apply_sim))
        if request.get("video"):
            stages.append(Stage("walk_render", (6, 7), run_walk_render_guarded,
                                qc_walk_render, apply_render_repair))
        return Workflow("C", stages)
    raise ValueError(f"no workflow {name!r} (A, B or C)")


def serve(db, request: dict, job_id: str, folder: str) -> dict:
    """Run one workflow for the server: events into job_events, outcome onto the job row.

    This is `POST /api/agent/run`'s thread body. The job row records the run, the events
    stream to the phone, and the artifacts land in the job's folder where
    `/api/jobs/<id>/artifacts/<name>` serves them.
    """
    folder_path = Path(folder)
    request = {**request, "out": str(folder_path), "job_id": job_id}
    # the owner's colour and fabric choice (owner, 24 Dec): applied to the garment spec
    # once, so the fitting, the walk bake and the render all wear the same look
    if request.get("look") and request.get("spec"):
        from fitme.garment.colourways import apply_look

        request["spec"] = apply_look(request["spec"], request["look"]).model_dump(mode="json")

    # The avatar may arrive as a bare avatar_id or as a stale folder path (older
    # async builds registered to their job folder). Resolve it to the folder
    # that actually holds body.npz — healing the avatar row when the canonical
    # avatars/<id> folder has the body — so no stage chases a missing path.
    _avatar_error: ValueError | None = None
    if isinstance(request.get("avatar"), str) and request["avatar"]:
        try:
            from fitme.server.storage import resolve_avatar_folder

            request["avatar"] = str(resolve_avatar_folder(
                folder_path.parent.parent, db, request["avatar"]))
        except ValueError as e:
            # Fail fast (raised into the try below): a body that exists nowhere
            # must end the run in seconds with the resolver's clear message —
            # not minutes later as a raw ENOENT inside the fitting child
            # (2027-01-01: agent run chased a hollow avatar row for 36 s).
            _avatar_error = e
        except Exception:
            pass  # unresolved for a plumbing reason: run_fit faults clearly

    def _sink(e: dict) -> None:
        # the phone's log reads "stage <name> <detail>" — the stage name must survive
        detail = str(e.get("detail", ""))[:200]
        if e.get("stage"):
            detail = f"stage {e['stage']} {detail}".strip()[:200]
        db.add_event(job_id, str(e.get("status", "RUNNING")), detail)
        try:  # same transition onto the unified /v1 stream (observability only)
            _get_bus().publish(_pipeline_job_event(
                job_id, str(e.get("status", "RUNNING")), detail,
                stage=str(e.get("stage") or "") or None))
        except Exception:
            pass

    cancelled = lambda: (db.job(job_id) or {}).get("status") == "CANCELLED"
    _LOCAL.job_id = job_id
    try:
        if _avatar_error is not None:
            raise _avatar_error
        # Default engine: the unified graph orchestrator (fitme.agent.graph)
        # driving these same stage runners as typed tools. The legacy
        # Orchestrator remains available verbatim via FITME_AGENT_ENGINE=machine
        # (rollback path); both produce the same report shape and share the
        # post-processing below (gallery registration, tear remap, mark_done).
        if os.environ.get("FITME_AGENT_ENGINE", "graph").strip().lower() == "machine":
            agent = Orchestrator(sink=_sink, cancelled=cancelled)
            report = agent.run(route(request), request)
        else:
            report = _serve_graph(db, request, job_id, folder_path, _sink, cancelled)
    except Exception as e:  # the run must end gracefully whatever happens
        report = {"outcome": "broke", "faults": [f"{type(e).__name__}: {e}"],
                  "seconds": 0}
        try:
            folder_path.mkdir(parents=True, exist_ok=True)
            (folder_path / "agent_log.json").write_text(json.dumps(report, indent=1))
        except Exception:
            pass
    finally:
        _LOCAL.job_id = None
    if report.get("outcome") == "cancelled":
        db.mark_cancelled(job_id, "stopped on request")   # sticky; never overwritten
        return report
    # A finished outfit build becomes a real gallery outfit, additively — every
    # build keeps its own id and folder, so a new build never replaces an old one
    # (owner, 24 Dec: every output stays until the user deletes it).
    try:
        from fitme.server.gallery import register_job_outfits

        register_job_outfits(db, job_id, folder_path)
    except Exception:
        pass  # registration is bookkeeping — it must never fail the run itself
    if report.get("outcome") == "broke":
        # The tear story must end amber, never red (owner, 24 Dec): if a torn garment
        # is anywhere in this run's faults, it is a review with plain advice — whatever
        # exit code or exception label the machinery produced along the way.
        torn = (_torn_faults(report.get("check") or {})
                or [f for f in (report.get("faults") or []) if "tore" in f or "tear" in f]
                or [f for st in (report.get("stages") or []) for f in (st.get("faults") or [])
                    if "tore" in f or "tear" in f])
        if torn:
            report["outcome"] = "needs_review"
            report["faults"] = report.get("faults") or torn
    code = {"fitted": 0, "needs_review": 3, "rejected": 3}.get(report.get("outcome"), 1)
    db.mark_done(job_id, code, "; ".join(report.get("faults") or [])[:200])
    return report

# ------------------------------------------------------------------ graph engine (default)
# The unified graph (fitme.agent.graph) drives the stage runners above as
# typed tools. Stage names stay legacy ("fit_outfit", ...) in reports and
# job-event lines so the phone log, diagnostics and agent_log.json readers
# see no change; tool names are the graph's vocabulary.

TOOL_STAGE = {"body.capture": "video_to_avatar", "photo.ingest": "photo_to_asset",
              "pattern.draft": "pattern_draft", "garment.fit": "fit_outfit",
              "video.bake": "walk_bake", "video.render": "walk_render",
              "blender.render": "walk_render"}
STAGE_TOOL = {stage: tool for tool, stage in TOOL_STAGE.items() if tool != "blender.render"}


def _workflow_tools(name: str, request: dict) -> list[str]:
    """Tool chain for a workflow letter — mirrors build_workflow's inclusion
    rules exactly (fit always; bake only when wants_walk_bake; render only
    with video)."""
    if name == "A":
        return ["body.capture"]
    if name == "B":
        return ["photo.ingest"]
    tools = ["garment.fit"]
    if wants_walk_bake(request):
        tools.append("video.bake")
    if request.get("video"):
        tools.append("video.render")
    return tools


def _graph_report(runs, workflow_name: str, started: float) -> dict:
    """Aggregate graph runs into the legacy Orchestrator report shape."""
    from fitme.agent.graph import RunStatus

    report = {"workflow": workflow_name, "stages": [], "escalations": [], "events": [],
              "agent": {"model": "graph", "engine": "graph", "max_retries": 2},
              "faults": []}
    outcome = "fitted"
    check: dict = {}
    for run in runs:
        stage_name = TOOL_STAGE.get(run.tool_name, run.tool_name)
        output = (run.result or {}).get("report") or {}
        if isinstance(output.get("check"), dict) and output["check"]:
            check = output["check"]
        entry = {"stage": stage_name, "attempts": run.attempt_records,
                 "seconds": round(sum(a.get("seconds") or 0
                                      for a in run.attempt_records), 1),
                 "outcome": output.get("outcome",
                                       "fitted" if run.status is RunStatus.COMPLETED else "broke"),
                 "faults": list((run.result or {}).get("faults") or []),
                 "passed": run.status is RunStatus.COMPLETED}
        report["stages"].append(entry)
        report["faults"].extend(entry["faults"])
        if run.status is RunStatus.CANCELLED:
            outcome = "cancelled"
            break
        if SEVERITY.get(entry["outcome"], 3) > SEVERITY.get(outcome, 0):
            outcome = entry["outcome"]
        if not entry["passed"] and run.status.value == "escalated":
            note = ("fit did not pass QC; walk withheld for review"
                    if stage_name == "fit_outfit"
                    else "exceeded the retry cap; a person should look")
            report["escalations"].append({"stage": stage_name, "attempts": run.attempts,
                                          "faults": entry["faults"], "note": note})
        if stage_name == "fit_outfit" and not entry["passed"]:
            if outcome == "fitted":
                outcome = "needs_review"
            break
    report["outcome"] = outcome
    report["seconds"] = round(time.time() - started, 1)
    if check:
        report["check"] = check
    if report["escalations"] and outcome == "fitted":
        report["outcome"] = "needs_review"
    return report


def _serve_graph(db, request: dict, job_id: str, folder_path: Path, sink, cancelled) -> dict:
    """Run one workflow on the graph orchestrator (serve()'s default engine).

    The request that reaches this function is already prepared by serve()
    (look applied, avatar folder resolved, out/job_id stamped) — exactly the
    dict the legacy stage runners consumed. A legacy Orchestrator instance
    is reused purely as the Edna outcome-validator helper (its
    _validate_outcome/_emit_attempt_event paths are the production parity
    implementation); stage *execution* is the graph's, over the same
    runners/QC/repairs bound as typed tools.
    """
    from types import SimpleNamespace

    from fitme.agent.graph import CheckpointStore, GraphOrchestrator
    from fitme.agent.memory import episodic_memory_for_env
    from fitme.contracts.tools import ToolRegistry, ToolSpec, default_registry

    started = time.time()
    routed = route(request)
    stage_for_tool = dict(TOOL_STAGE)
    if isinstance(routed, Workflow):
        # A caller-supplied workflow (tests/hosts embedding fake stages):
        # bind its stage callables as tools so patching seams keep working.
        registry = ToolRegistry()
        chain = []
        for st in routed.stages:
            tool = STAGE_TOOL.get(st.name, st.name)
            registry.register(ToolSpec(tool, st.name, run=st.run, validate=st.qc,
                                       repair=st.apply, slots=tuple(st.slots)))
            stage_for_tool[tool] = st.name
            chain.append(tool)
        workflow_name = routed.name
    else:
        registry = default_registry()
        workflow_name = str(routed).upper()
        chain = _workflow_tools(workflow_name, request)

    def _graph_sink(e: dict) -> None:
        e = dict(e)
        e["stage"] = stage_for_tool.get(str(e.get("stage")), e.get("stage"))
        sink(e)

    helper = Orchestrator(sink=_graph_sink, cancelled=cancelled)

    def _validator(tool_name, attempt, report, verdict, context, t0):
        stage = SimpleNamespace(name=stage_for_tool.get(tool_name, tool_name))
        qc_passed = bool((verdict or {}).get("passed"))
        if qc_passed:
            record = helper._validate_outcome(stage, attempt, report, context)
        else:
            record = helper._skipped_validation_record(stage, attempt, report, context)
        helper._emit_attempt_event(stage, attempt, report, verdict or {},
                                   record, context, t0, qc_passed)
        return record

    from fitme.contracts.audit import AuditLog as _AuditLog
    from fitme.contracts.governance import Policy as _Policy

    def _rag_stats() -> dict | None:
        try:
            from fitme.edna.local_corpus import corpus_stats

            return corpus_stats()
        except Exception:
            return None

    _audit_default = None
    try:
        _audit_default = Path(db.jobs_path).parent / "agent-audit.jsonl"
    except Exception:
        pass

    graph = GraphOrchestrator(
        checkpoints=CheckpointStore(db.jobs_conn), tools=registry,
        memory=episodic_memory_for_env(db.jobs_conn), bus=_get_bus(),
        lease=lease_service(), cancelled=cancelled, sink=_graph_sink,
        outcome_validator=_validator, max_repairs=2,
        policy=_Policy.from_env(), audit=_AuditLog.from_env(_audit_default),
        rag_stats=_rag_stats)
    # The POST /api/agent/run submission IS the human approval for this job;
    # HITL gates apply to direct /v1/agent/runs instead.
    runs = graph.run_chain(chain, dict(request), job_id=job_id, pre_approved=True)
    return _graph_report(runs, workflow_name, started)


@dataclass
class Orchestrator:
    """Runs one workflow request through its stages with bounded self-healing."""

    max_retries: int = 2
    llm: object = None
    gate: object = None
    sink: Callable[[dict], None] | None = None
    cancelled: Callable[[], bool] | None = None   # the user stopped this job
    validator: object = None   # Edna stage-outcome validator; None = resolve lazily

    def __post_init__(self):
        if self.llm is None:
            self.llm = pick()
        if self.gate is None:
            self.gate = lease_service()
        self.events: list[dict] = []
        self._validator_ready = self.validator is not None

    def _emit(self, **event) -> None:
        event = {"at": round(time.time(), 1)} | event
        self.events.append(event)
        if self.sink:
            self.sink(event)
        try:  # unified trace mirror (best-effort; never disturb the stage flow)
            from fitme.contracts.trace import emit as _trace_emit
            raw_status = str(event.get("status", ""))
            detail = str(event.get("detail", ""))[:200]
            if raw_status == "RESULT":
                status = "failed" if ("broke" in detail or "failed" in detail) else "passed"
            else:
                status = "started"
            _trace_emit("agent", "machine_stage_event", step=str(event.get("stage") or "") or None,
                        status=status, job_id=getattr(_LOCAL, "job_id", None),
                        metrics={"stage_status": raw_status, "detail": detail})
        except Exception:
            pass

    def _resolve_validator(self):
        if not self._validator_ready:
            self._validator_ready = True
            if self.validator is None:
                try:
                    self.validator = stage_validation.resolve_validator()
                except Exception:
                    self.validator = None
        return self.validator

    def _validate_outcome(self, stage, attempt, report, request) -> dict | None:
        """Edna fashion-designer validation of one produced outcome (business
        rule, stages 1–12): the call is appended to the job's event log, the
        record to edna_validation_log.jsonl and the attempt record. Returns the
        record, or None when the gate is disabled. Never raises."""
        validator = self._resolve_validator()
        if validator is None:
            return None
        numbers = stage_validation.pipeline_stages_for(stage.name)
        try:
            reachable = bool(validator.available())
        except Exception:
            reachable = False
        if reachable:
            self._emit(stage=stage.name, status="EDNA_VALIDATION",
                       detail=f"calling Edna fashion designer to validate the "
                              f"{stage.name} outcome (pipeline stages "
                              f"{', '.join(map(str, numbers)) or '?'}, attempt {attempt})")
        try:
            record = validator.validate(stage.name, attempt, report, request)
        except Exception as e:  # a broken validator must not break the run
            record = stage_validation.unavailable_record(
                stage.name, attempt, report, request,
                f"validator failed: {type(e).__name__}: {e}")
        if (record.get("edna") or {}).get("called"):
            self._emit(stage=stage.name, status="EDNA_VALIDATION",
                       detail=f"Edna fashion designer verdict: {record.get('verdict')} — "
                              f"{(record.get('edna') or {}).get('summary', '')}"[:300])
        record.setdefault("job_id", request.get("job_id"))
        return record  # file fan-out happens in _emit_attempt_event

    def _skipped_validation_record(self, stage, attempt, report, request) -> dict | None:
        """P0: deterministic QC already failed this attempt, so the Edna
        validator — a serial RAG+LLM call that can only downgrade passes
        — cannot change the outcome. Skip it (saves up to 45s/attempt and
        a GPU<->LLM thrash cycle: the advisor is about to call Edna anyway
        on a repairable failure). Recorded honestly; never blocks by
        itself (verdict unavailable). None when the gate is disabled."""
        if self._resolve_validator() is None:
            return None
        from datetime import datetime, timezone

        return {
            "kind": "edna_stage_validation", "v": 1,
            "at": datetime.now(timezone.utc).isoformat(),
            "job_id": request.get("job_id"),
            "machine_stage": stage.name, "attempt": attempt,
            "pipeline_stages": list(stage_validation.pipeline_stages_for(stage.name)),
            "machine_outcome": (report or {}).get("outcome"),
            "deterministic": {"verdict": "qc_failed",
                            "faults": (report or {}).get("faults") or [],
                            "fashion_check": None},
            "edna": {"called": False, "verdict": "skipped",
                     "summary": "validator skipped: deterministic QC already failed",
                     "ms": 0},
            "skipped": True, "skip_reason": "qc_failed",
            "verdict": "unavailable", "faults": [],
        }

    def _emit_attempt_event(self, stage, attempt, report, verdict, record,
                            request, t0, qc_passed) -> None:
        """One canonical AttemptEvent per attempt (unification): fan
        out to the structured log always, and to edna_validation_log.jsonl
        (event embedded on the record) when a validation record exists.
        The EDNA_VALIDATION job events keep flowing from _validate_outcome.
        Never raises."""
        try:
            from datetime import datetime, timezone

            if verdict.get("passed"):
                final = "pass"
            elif qc_passed:
                final = "held"  # the gate blocked a deterministic pass
            else:
                final = "fail"
            event = AttemptEvent(
                ts=datetime.now(timezone.utc).isoformat(),
                request_id=get_request_id(),
                job_id=request.get("job_id"),
                stage=stage.name,
                pipeline_stages=list(
                    stage_validation.pipeline_stages_for(stage.name)),
                attempt=attempt,
                outcome=(report or {}).get("outcome"),
                qc_passed=bool(qc_passed),
                verdict=final,
                edna_verdict=((record or {}).get("edna") or {}).get("verdict"),
                latency_ms=int((time.time() - t0) * 1000),
                faults=[str(f)[:200] for f in (verdict.get("faults") or [])][:10],
            )
            log_event("fitme-ai", "attempt", **event.model_dump())
            try:  # canonical attempt onto the unified /v1 stream
                from fitme.contracts.events import pipeline_attempt_event
                from fitme.server.eventbus import get_bus

                get_bus().publish(pipeline_attempt_event(event.model_dump()))
            except Exception:
                pass
            if record is not None:
                record["attempt_event"] = event.model_dump()
                stage_validation.append_record(request.get("out"), record)
        except Exception:
            pass  # observability must never fail a run

    def run(self, workflow: str | Workflow, request: dict) -> dict:
        wf = workflow if isinstance(workflow, Workflow) else build_workflow(workflow, request)
        request = dict(request)
        started = time.time()
        report = {"workflow": wf.name, "stages": [], "escalations": [], "events": self.events,
                  "agent": {"model": getattr(self.llm, "name", "?"),
                            "max_retries": self.max_retries}}
        outcome = "fitted"
        stopped = False
        for stage in wf.stages:
            entry = {"stage": stage.name, "attempts": []}
            stop_note = ""
            prev_sig, repeats = "", 0
            verdict, last = {}, {}
            for attempt in range(1 + self.max_retries):
                if self.cancelled and self.cancelled():
                    stopped = True
                    break
                self._emit(stage=stage.name, status="RUNNING",
                           detail=f"attempt {attempt + 1}")
                sig = json.dumps(request, sort_keys=True, default=str)
                t0 = time.time()
                emit_hook = lambda d, _s=stage.name: self._emit(
                    stage=_s, status="PROGRESS", detail=str(d)[:200])
                _LOCAL.emit = emit_hook
                jid = request.get("job_id")
                if jid is not None:   # helper threads (the file watcher) find it by id
                    with _EMIT_LOCK:
                        _EMIT[jid] = emit_hook
                    _LAST_NOTE.pop(jid, None)
                beat_stop = threading.Event()

                def _beat(_s=stage.name, _a=attempt + 1, _t0=t0, _stop=beat_stop):
                    while not _stop.wait(30):     # a long stage must still look alive
                        self._emit(stage=_s, status="PROGRESS",
                                   detail=f"attempt {_a} still working — "
                                          f"{round(time.time() - _t0)}s")

                threading.Thread(target=_beat, daemon=True).start()
                lease_entry = {}
                try:
                    with self.gate.hold(*stage.slots) as lease_entry:
                        last = stage.run(request)
                except Exception as e:  # a broken stage must not break the agent
                    last = {"outcome": "broke", "faults": [f"{type(e).__name__}: {e}"]}
                finally:
                    beat_stop.set()
                    _LOCAL.emit = None
                    if jid is not None:
                        with _EMIT_LOCK:
                            _EMIT.pop(jid, None)
                last.setdefault("seconds", round(time.time() - t0, 1))
                if self.cancelled and self.cancelled():
                    stopped = True      # the user stopped us mid-attempt
                    break
                verdict = stage.qc(last)
                qc_passed = bool(verdict.get("passed"))
                self._emit(stage=stage.name, status="RESULT",
                           detail=f"attempt {attempt + 1} {last.get('outcome', '?')} "
                                  f"in {last.get('seconds', '?')}s — "
                                  f"{'; '.join(verdict.get('faults') or last.get('faults') or []) or 'clean'}")
                attempt_record = {"attempt": attempt + 1, "outcome": last.get("outcome"),
                                  "seconds": last.get("seconds"),
                                  "faults": verdict.get("faults") or last.get("faults") or [],
                                  "repair": {}, "proposed_repair": verdict.get("repair") or {}}
                # Quality & Telemetry Contract: one record per attempt
                # (quality checks + VRAM/wall throughput) for memory,
                # downshifting and quality.jsonl evidence.
                attempt_record["quality"] = build_quality(
                    stage.name, verdict=verdict, outcome=last.get("outcome"),
                    faults=list(attempt_record["faults"]),
                    peak_vram_mb=(lease_entry or {}).get("vram_peak_mb"),
                    wall_s=last.get("seconds"), retries=attempt,
                    run_id=(str(request.get("job_id")) if request.get("job_id") else None),
                    has_evidence=bool(last.get("check") or last.get("outputs_and_telemetry"))).to_dict()
                _qfolder = request.get("out")
                if _qfolder:
                    try:
                        with open(Path(_qfolder) / "quality.jsonl", "a", encoding="utf-8") as _qf:
                            _qf.write(json.dumps(attempt_record["quality"]) + "\n")
                    except Exception:
                        pass
                if stage.name == "walk_bake" and isinstance(last.get("check"), dict):
                    check = last["check"]
                    attempt_record["walk_evidence"] = {"cut": check.get("cut"),
                        "cloth": check.get("cloth"), "ease_boost_cm_used": check.get("ease_boost_cm_used"),
                        "baked": {k: (check.get("baked") or {}).get(k) for k in
                                  ("frames", "complete", "timed_out", "torn_early", "stopped_at")}}
                entry["attempts"].append(attempt_record)
                # Enterprise gate (stages 1-12): deterministic PASSES are
                # validated by the Edna fashion designer (concerns/rejected
                # blocks the pass — needs review, no auto-repair). P0: on a
                # deterministic FAIL the validator is skipped entirely — it
                # can only downgrade passes, so calling it (a serial 45s
                # RAG+LLM round-trip, after which the advisor would call Edna
                # again on a repairable failure) cannot change the outcome
                # and just thrashes GPU<->LLM loads. The skip is recorded
                # honestly (see _skipped_validation_record).
                if qc_passed:
                    record = self._validate_outcome(stage, attempt + 1, last, request)
                else:
                    record = self._skipped_validation_record(
                        stage, attempt + 1, last, request)
                if record is not None:
                    attempt_record["edna_validation"] = {
                        "verdict": record.get("verdict"),
                        "pipeline_stages": record.get("pipeline_stages"),
                        "edna": record.get("edna"), "faults": record.get("faults")}
                    entry.setdefault("edna_validations", []).append(record)
                    if verdict.get("passed") and stage_validation.blocks_pass(record):
                        gate_faults = list(verdict.get("faults") or [])
                        gate_faults += [f for f in (last.get("faults") or [])
                                        if f not in gate_faults]
                        gate_faults += record.get("faults") or []
                        verdict = {**verdict, "passed": False, "repairable": False,
                                   "faults": gate_faults}
                        if last.get("outcome") == "fitted":
                            last["outcome"] = "needs_review"
                        if stage.name == "walk_bake":
                            last.setdefault("inputs", {})["edna_stage_blocked"] = True
                        self._emit(stage=stage.name, status="EDNA_VALIDATION",
                                   detail="Edna fashion-designer gate: outcome not "
                                          "accepted as-is — "
                                          + "; ".join(record.get("faults") or [])[:240])
                self._emit_attempt_event(stage, attempt + 1, last, verdict,
                                         record, request, t0, qc_passed)
                if verdict.get("passed") or not verdict.get("repairable"):
                    break
                if attempt >= self.max_retries:
                    break
                if sig == prev_sig:
                    repeats += 1
                    if repeats >= 1:    # the identical job already failed once
                        stop_note = "the same job failed twice"
                        self._emit(stage=stage.name, status="REPAIR",
                                   detail=f"{stop_note} — stopping retries")
                        break
                else:
                    prev_sig, repeats = sig, 0
                diagnosis = self.llm.diagnose(
                    verdict.get("faults") or last.get("faults") or [],
                    {"stage": stage.name, "repairable": True,
                     "fix": verdict.get("repair") or {}})
                entry["attempts"][-1]["diagnosis"] = diagnosis
                if diagnosis["decision"] in ("escalate", "pass"):
                    break
                repair = {**(verdict.get("repair") or {}), **(diagnosis.get("fix") or {})}
                if "frame_span" in repair and "frame_spans" not in repair:
                    repair["frame_spans"] = [repair.pop("frame_span")]
                _qpeak = (lease_entry or {}).get("vram_peak_mb")
                if suggest_profile(_qpeak) == "preview":
                    repair = downshift_fix(repair, _qpeak)
                    entry["attempts"][-1]["profile_downshift"] = "preview (VRAM)"
                if repair and stage.apply is None:
                    stop_note = "a repair is needed but nothing can apply it"
                    self._emit(stage=stage.name, status="REPAIR",
                               detail=f"{stop_note} — stopping retries")
                    break
                if repair:
                    new_request = stage.apply(request, repair)
                    if new_request == request:
                        # the repair changes nothing — rerunning would be the same job
                        stop_note = "the repair would change nothing"
                        self._emit(stage=stage.name, status="REPAIR",
                                   detail=f"{stop_note} — stopping retries")
                        break
                    request = new_request
                    entry["attempts"][-1]["repair"] = repair
                self._emit(stage=stage.name, status="REPAIR",
                           detail=json.dumps(repair, default=str)[:300])
            if stopped:
                entry.update(seconds=round(sum(a.get("seconds") or 0 for a in entry["attempts"]), 1),
                             outcome="cancelled", faults=[], passed=False)
                report["stages"].append(entry)
                self._emit(stage=stage.name, status="CANCELLED", detail="stopped on request")
                outcome = "cancelled"
                break
            request = {**request, **{k: v for k, v in (last.get("inputs") or {}).items()
                                     if v is not None}}
            entry.update(seconds=round(sum(a.get("seconds") or 0 for a in entry["attempts"]), 1),
                         outcome=last.get("outcome", "broke"),
                         faults=verdict.get("faults") or last.get("faults") or [],
                         passed=bool(verdict.get("passed")))
            report["stages"].append(entry)
            if (not entry["passed"] and verdict.get("repairable")
                    and (len(entry["attempts"]) >= 1 + self.max_retries or stop_note)):
                report["escalations"].append(
                    {"stage": stage.name, "attempts": len(entry["attempts"]),
                     "faults": entry["faults"],
                     "note": stop_note + "; a person should look" if stop_note
                     else "exceeded the retry cap; a person should look"})
                self._emit(stage=stage.name, status="ESCALATED",
                           detail="; ".join(entry["faults"])[:300])
            outcome = outcome if SEVERITY[last.get("outcome", "broke")] <= SEVERITY[outcome] \
                else last.get("outcome", "broke")
            # A body path or fit plan is not an approval: no downstream walk may
            # consume a failed fit, including non-repairable and exhausted verdicts.
            if stage.name == "fit_outfit" and not entry["passed"]:
                if not any(e["stage"] == stage.name for e in report["escalations"]):
                    report["escalations"].append({"stage": stage.name,
                        "attempts": len(entry["attempts"]), "faults": entry["faults"],
                        "note": "fit did not pass QC; walk withheld for review"})
                self._emit(stage=stage.name, status="ESCALATED",
                           detail="fit did not pass QC; walk bake and render withheld")
                if outcome == "fitted":
                    outcome = "needs_review"
                break
        report["outcome"] = outcome
        report["seconds"] = round(time.time() - started, 1)
        if report["escalations"] and report["outcome"] != "cancelled":
            report["outcome"] = "needs_review" if report["outcome"] == "fitted" else report["outcome"]
        folder = request.get("out")
        if folder:
            try:
                Path(folder).mkdir(parents=True, exist_ok=True)
                (Path(folder) / "agent_log.json").write_text(json.dumps(report, indent=1))
            except Exception:
                pass
        return report
