"""The five-step pipeline log of one job — what ran, for how long, what was created and
what came from the cache, and every error, in plain structured form.

The five steps are the product's own journey (owner, 24 Dec):

    1  Avatar          built, or used from the cache
    2  Outfit          built from photos, or used from the gallery cache
    3  Fit             Output 2: the outfit settled on the avatar
    4  Walk bake       the cloth simulation cache
    5  Walk render     Output 3: the ramp-walk video

Every step reports its status, its processing time, its sub-steps with a
created/cached source tag, and its errors — so a failure can be found fast and
precisely. Built from the job row, the agent's log file, the stage check files
and the event stream; pure Python, testable without Blender.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from fitme.pipeline_docs.pipeline_guide import stage_progress

STEP_TITLES = {1: ("avatar", "Avatar"), 2: ("outfit", "Outfit"), 3: ("fit", "Fit outfit on avatar"),
               4: ("walk_bake", "Bake the walk cloth"), 5: ("walk_render", "Render the ramp-walk video")}

# agent stage name -> step number
STAGE_STEP = {"video_to_avatar": 1, "photo_to_asset": 2, "fit_outfit": 3,
              "walk_bake": 4, "walk_render": 5}
# worker-queue template -> the one step it runs
TEMPLATE_STEP = {"avatar_build": 1, "agent_avatar": 1, "garment_validate": 2, "outfit_fit": 3,
                 "walk_bake": 4, "walk_render": 5}
# what a job's event stream calls each agent stage (for a still-running job)
EVENT_STAGE = {"video_to_avatar": 1, "photo_to_asset": 2, "fit_outfit": 3,
               "walk_bake": 4, "walk_render": 5}


def _load(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def _blank_steps() -> list[dict]:
    return [{"n": n, "key": STEP_TITLES[n][0], "title": STEP_TITLES[n][1], "status": "skipped",
             "seconds": None, "detail": "not part of this run", "items": [], "errors": []}
            for n in (1, 2, 3, 4, 5)]


def _backend_log(folder: Path, events: list[dict]) -> list[dict]:
    """The backend's own chronological record of the job: the agent's status
    events (stage updates with details) merged with the pipeline operations
    stream (pipeline_events.jsonl). Shown in the live log beside the UI steps
    so exactly where a process stopped or failed can be pinpointed."""
    from fitme.pipeline_events import OPERATIONS, read_all
    rows = []
    for e in events or []:
        status = str(e.get("status") or "")
        detail = str(e.get("detail") or "")
        at = e.get("at")
        rows.append({"at": at if isinstance(at, (int, float)) and not isinstance(at, bool) else None,
                     "kind": "job", "status": status, "text": detail or status})
    for op in read_all(folder / "pipeline_events.jsonl"):
        label = OPERATIONS.get(op["operation"], (None, op["operation"]))[1]
        rows.append({"at": op.get("at"), "kind": "operation", "status": op["status"],
                     "text": f"{label} — {op['detail']}" if op["detail"] else f"{label} {op['status']}"})
    rows.sort(key=lambda r: (r["at"] is None, r["at"] or 0))
    return rows


def _stage_map(agent_log: dict) -> dict[int, dict]:
    """The agent's own per-stage records, keyed by step number."""
    out = {}
    for st in agent_log.get("stages") or []:
        n = STAGE_STEP.get(str(st.get("stage")))
        if n:
            out[n] = st
    return out


def _errors_of(stage: dict) -> list[str]:
    """Only unresolved final faults; failed earlier attempts remain in attempt_history."""
    attempts = stage.get("attempts") or []
    faults = stage.get("faults")
    if not isinstance(faults, list):
        faults = (attempts[-1].get("faults") or []) if attempts and isinstance(attempts[-1], dict) else []
    out = list(dict.fromkeys(str(f) for f in faults if f))
    if stage.get("outcome") in ("broke", "rejected") and not out:
        out.append(f"the stage ended as {stage.get('outcome')}")
    return out


def _status_of(stage: dict) -> str:
    outcome = str(stage.get("outcome") or "")
    if stage.get("passed") and outcome in ("fitted", "done", ""):
        return "done"
    if outcome == "needs_review":
        return "review"
    if outcome in ("broke", "rejected", "cancelled") or not stage.get("passed", True):
        return "failed" if outcome != "cancelled" else "review"
    return "done"


def pattern_gate_report(folder: Path | str) -> dict | None:
    """The fashion gate's report (fashion_check.json) for this job, if the
    2D pattern gate ran: job root first, then one level of subfolders
    (authored-pattern jobs keep it beside the outfit/avatar folder)."""
    folder = Path(folder)
    direct = _load(folder / "fashion_check.json")
    if direct:
        return direct
    if folder.is_dir():
        for sub in sorted(q for q in folder.iterdir() if q.is_dir()):
            got = _load(sub / "fashion_check.json")
            if got:
                return got
    return None


def _pattern_gate_view(report: dict) -> dict:
    """Plain-words stage-2 pattern-gate story for the copied log: items
    (what happened), errors (what is wrong), recommendations (fix fast).
    Mirrors fashion_designer.publish_gate incl. the Edna approval layer."""
    items: list[dict] = []
    errors: list[str] = []
    recommendations: list[str] = []
    if not isinstance(report, dict):
        return {"items": items, "errors": errors, "recommendations": recommendations}
    category = str(report.get("category") or "").strip()
    prefix = f"2D pattern{f' ({category})' if category else ''} (stage 2)"
    published = bool(report.get("published"))
    gate_word = "published" if published else "held by the fashion-designer gate"
    approval = report.get("edna_approval")
    if not isinstance(approval, dict):
        # Gate ran before stage-2 Edna approval existed (or wrote no record):
        # say so honestly instead of implying Edna judged this pattern.
        items.append({"label": f"{prefix}: deterministic gate {gate_word}; Edna approval "
                               "not recorded (pre-approval gate run — re-run to record it)",
                      "source": "cached", "seconds": None})
        return {"items": items, "errors": errors, "recommendations": recommendations}
    verdict = str(approval.get("verdict") or "unavailable")
    summary = str(approval.get("summary") or "").strip()
    faults = report.get("faults") or []
    if verdict == "validated":
        label = f"{prefix}: Edna approved this pattern"
        if summary:
            label += f" — {summary}"
        items.append({"label": label + "; deterministic gate published",
                      "source": "created", "seconds": None})
    elif verdict == "skipped" and "FITME_PATTERN_EDNA_APPROVAL=0" in summary:
        items.append({"label": f"{prefix}: Edna approval skipped "
                               "(FITME_PATTERN_EDNA_APPROVAL=0); deterministic gate " + gate_word,
                      "source": "cached", "seconds": None})
    elif verdict == "skipped":
        errors.append(f"{prefix} held by the deterministic fashion gate "
                      f"({len(faults)} fault(s)):")
        for f in faults[:5]:
            if isinstance(f, dict):
                errors.append(f"  [{f.get('role')}/{f.get('check')}] {f.get('message')}")
        recommendations.append(
            "Fast fix: correct the pattern faults above (full detail + guidance: "
            "fashion_check.json in the job folder), then re-run — Edna approval "
            "is requested automatically once the deterministic gate passes.")
    elif verdict == "unavailable":
        errors.append(f"{prefix}: Edna has NOT approved this pattern — "
                      f"{summary or 'Edna unreachable'}")
        recommendations.append(
            "Fast fix: make Edna reachable — start/repair its LLM backend "
            "(Ollama at FITME_LLM_URL; check /api/health and /api/runtime), then "
            "re-run this job. Emergency bypass (deterministic checks only): set "
            "FITME_PATTERN_EDNA_APPROVAL=0 and re-run. Evidence: fashion_check.json "
            "-> edna_approval in the job folder.")
    else:  # concerns / rejected
        errors.append(f"{prefix}: Edna {verdict} this pattern"
                      + (f" — {summary}" if summary else ""))
        recommendations.append(
            "Fast fix: revise the 2D pattern per Edna's summary above (every fault "
            "with fix guidance: fashion_check.json in the job folder), then re-run "
            "the gate/job — the pattern publishes only with Edna approval.")
    return {"items": items, "errors": errors, "recommendations": recommendations}


def build_job_log(job: dict, folder: Path | str, events: list[dict] | None = None) -> dict:
    """The structured five-step log of one job. `job` is the jobs row (payload already
    parsed or still JSON), `folder` its folder, `events` its event stream."""
    folder = Path(folder)
    events = events or []
    payload = job.get("payload")
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except Exception:
            payload = {}
    request = payload if isinstance(payload, dict) else {}
    status = str(job.get("status") or "")
    agent_log = _load(folder / "agent_log.json")
    stages = _stage_map(agent_log)
    steps = _blank_steps()
    row_errors: list[str] = []

    template = str(job.get("template") or "")
    workflow = str(request.get("workflow") or "").upper()
    if workflow not in ("A", "B", "C"):
        workflow = ""

    # which steps does this run actually contain?
    if workflow == "A" or request.get("video") and not request.get("avatar"):
        included = {1}
        workflow = workflow or "A"
    elif workflow == "B" or (request.get("front") or request.get("photo")):
        included = {2}
        workflow = workflow or "B"
    elif workflow == "C" or request.get("avatar") or request.get("outfit") or request.get("spec"):
        from fitme.agent.machine import wants_walk_bake

        included = {1, 2, 3} | ({4} if wants_walk_bake(request) else set()) | ({5} if request.get("video") else set())
        workflow = workflow or "C"
    else:
        included = {TEMPLATE_STEP.get(template, 0)} - {0}

    root_check = _load(folder / "check.json")   # the fit stage, or a direct worker job's own check
    fit_check = root_check
    # agent runs keep each walk stage in its own subfolder; direct worker jobs
    # write their check at the job root instead
    bake_check = _load(folder / "walk_bake" / "check.json") \
        or (root_check if template == "walk_bake" else {})
    render_check = _load(folder / "walk_render" / "check.json") \
        or (root_check if template == "walk_render" else {})
    telemetry = _load(folder / "telemetry.json")

    # ---------------- 1 avatar
    if 1 in included:
        s = steps[0]
        if 1 in stages:                      # workflow A: the avatar was built here
            st = stages[1]
            s.update(status=_status_of(st), seconds=st.get("seconds"),
                     detail="built from the 360° capture")
            s["items"].append({"label": "body model + measurements from the capture",
                               "source": "created", "seconds": st.get("seconds")})
            s["errors"] = _errors_of(st)
        elif template in ("avatar_build", "agent_avatar"):  # typed-measurement build
            secs = telemetry.get("seconds") or (fit_check.get("seconds") if fit_check else None)
            step_status = ("done" if status == "DONE" else "failed" if status in ("BROKE", "REFUSED")
                           else "review" if status in ("CANCELLED", "NEEDS_REVIEW")
                           else "running" if status == "RUNNING" else "pending")
            s.update(status=step_status, seconds=secs,
                     detail="building from typed measurements" if step_status in ("running", "pending")
                     else "built from typed measurements" if step_status == "done"
                     else "avatar creation did not complete")
            if step_status == "done":
                s["items"].append({"label": "avatar.glb + body.npz + measurements.json",
                                   "source": "created", "seconds": secs})
            if job.get("error"):
                s["errors"].append(str(job["error"]))
        else:                                # workflow C: read from the avatar cache
            avatar_id = Path(str(request.get("avatar") or "")).name or "?"
            s.update(status="cached", seconds=0.0,
                     detail=f"using avatar '{avatar_id}' — built earlier, read from the cache")
            s["items"].append({"label": f"body + measurements of '{avatar_id}'",
                               "source": "cached", "seconds": None})

    # ---------------- 2 outfit
    if 2 in included:
        s = steps[1]
        if 2 in stages:                      # workflow B: the garment was built here
            st = stages[2]
            s.update(status=_status_of(st), seconds=st.get("seconds"),
                     detail="built from the outfit photos")
            s["items"].append({"label": "3D garment + pictures + pattern from the photos",
                               "source": "created", "seconds": st.get("seconds")})
            for sub in sorted(p for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []:
                if (sub / "outfit.json").is_file() and (sub / "outfit.glb").is_file():
                    s["items"].append({"label": f"gallery outfit '{sub.name}' registered",
                                       "source": "created", "seconds": None})
            s["errors"] = _errors_of(st)
        elif template == "garment_validate":
            secs = telemetry.get("seconds")
            s.update(status="done" if status == "DONE" else
                     ("failed" if status in ("BROKE", "REFUSED") else "running"
                      if status == "RUNNING" else "pending"),
                     seconds=secs, detail="garment built and photographed")
            s["items"].append({"label": "garment asset (picture + 3D + pattern)",
                               "source": "created", "seconds": secs})
        else:                                # workflow C: the gallery cache answered
            name = request.get("name") or request.get("outfit") or "the supplied specification"
            s.update(status="cached", seconds=0.0,
                     detail=f"using outfit '{name}' from the gallery cache")
            s["items"].append({"label": f"outfit '{name}' (picture, 3D, pattern, spec)",
                               "source": "cached", "seconds": None})

    # ---------------- 3 fit
    if 3 in included:
        s = steps[2]
        st = stages.get(3)
        plan_saved = (folder / "fit_plan" / "fit_plan.json").is_file()
        if st:
            s.update(status=_status_of(st), seconds=st.get("seconds"),
                     detail="garment cut and settled on the avatar")
            s["items"].append({"label": "garment cut and cloth settled on the avatar",
                               "source": "created", "seconds": st.get("seconds")})
            tries = len(st.get("attempts") or [])
            if tries > 1:
                s["items"].append({"label": f"{tries} attempts (automatic self-repair)",
                                   "source": "created", "seconds": None})
            for a in (st.get("attempts") or [])[:-1]:
                rep = a.get("repair") or {}
                if rep.get("ease_boost_cm"):
                    s["items"].append({
                        "label": f"repair: added {rep['ease_boost_cm']:g} cm room and retried",
                        "source": "created", "seconds": None})
            s["errors"] = _errors_of(st)
        elif template in ("outfit_fit",) and fit_check:
            secs = fit_check.get("seconds")
            s.update(status="done" if not (fit_check.get("faults") or []) else "review",
                     seconds=secs, detail="garment cut and settled on the avatar")
            s["items"].append({"label": "output2.glb + fit report", "source": "created",
                               "seconds": secs})
            s["errors"] = [str(f) for f in fit_check.get("faults") or []]
        elif fit_check and fit_check.get("attempts"):
            # Agent (graph) runs may leave no stage record for the fit; the
            # fit's own check.json is the evidence. Read the used attempt
            # (agent-3a5427c195 showed this step 'skipped' under a BROKE job
            # while its swing test and fit plan were right there as items).
            used = fit_check["attempts"][fit_check.get("used")
                                           if fit_check.get("used") is not None else -1]
            rows = used.get("finished") or used.get("simulated") or []
            pen = sum(int(r.get("penetration_count", 0)) + int(r.get("layer_penetration_count", 0))
                      for r in rows if isinstance(r, dict))
            errs = [str(f) for f in (used.get("faults") or [])]
            if pen:
                errs.append(f"{pen} vertices are inside the skin or another layer")
            s.update(status="failed" if errs else "done",
                     seconds=fit_check.get("seconds"),
                     detail="garment cut and settled on the avatar")
            s["items"].append({"label": "output2.glb + fit report", "source": "created",
                               "seconds": fit_check.get("seconds")})
            s["errors"] = errs
        if st or fit_check:
            s["items"].insert(0, {"label": "outfit pattern + sizes", "source": "cached",
                                  "seconds": None})
            s["items"].insert(0, {"label": "avatar body", "source": "cached", "seconds": None})
        swing = (fit_check.get("swing") or {}) if fit_check else {}
        if swing:
            s["items"].append({
                "label": ("walk swing tested — would tear at " + ", ".join(swing["torn"]))
                         if swing.get("torn") else "walk swing tested — holds clean",
                "source": "created", "seconds": swing.get("seconds")})
        if plan_saved:
            s["items"].append({"label": "fit plan saved (sizes + ease) for the walk",
                               "source": "created", "seconds": None})
        if s["status"] == "skipped" and status in ("QUEUED", "RUNNING"):
            s.update(status="pending", detail="waiting for its turn")

    # ---------------- 4 walk bake
    if 4 in included:
        s = steps[3]
        st = stages.get(4)
        baked = bake_check.get("baked") or {}
        cut = bake_check.get("cut") or {}
        walk_type = bake_check.get("walk_type") or {}
        if st:
            s.update(status=_status_of(st),
                     seconds=st.get("seconds") or baked.get("stage_seconds"),
                     detail="the walk's cloth simulation")
            s["errors"] = _errors_of(st)
        elif template == "walk_bake" and bake_check:
            s.update(status="review" if bake_check.get("faults") else "done",
                     seconds=baked.get("stage_seconds"), detail="the walk's cloth simulation")
            s["errors"] = [str(f) for f in bake_check.get("faults") or []]
        for a in ((st.get("attempts") or [])[:-1] if st else []):
            rep = a.get("repair") or {}
            if rep.get("ease_boost_cm"):
                s["items"].append({
                    "label": f"repair: added {rep['ease_boost_cm']:g} cm room and retried",
                    "source": "created", "seconds": None})
        if walk_type:
            s["items"].append({
                "label": f"walk style '{walk_type.get('type_id', '?')}'",
                "source": "cached" if walk_type.get("reused") else "created",
                "seconds": None})
        if cut:
            src = str(cut.get("source") or "")
            s["items"].append({
                "label": "garment cut — the saved fit plan reused" if src == "fit"
                         else f"garment cut — {src or 'rebuilt'}",
                "source": "cached" if src == "fit" else "created", "seconds": None})
        if baked.get("frames"):
            s["items"].append({"label": f"cloth simulation cache — {baked['frames']} frames",
                               "source": "created", "seconds": baked.get("stage_seconds")})
        if bake_check.get("torn_aborted_at") is not None:
            s["items"].append({
                "label": f"tear caught at frame {bake_check['torn_aborted_at']} of "
                         f"{baked.get('frames', '?')} — the bake stopped early to save time",
                "source": "created", "seconds": None})
        boost = bake_check.get("ease_boost_cm_used") or 0
        if boost:
            s["items"].append({"label": f"extra room added before baking: {boost:g} cm",
                               "source": "created", "seconds": None})
        if (folder / "walk_bake" / "cache" / "looks.json").is_file():
            s["items"].append({"label": "garment colours saved with the cache",
                               "source": "created", "seconds": None})
        cloth = bake_check.get("cloth") or []
        torn = [r.get("piece") for r in cloth
                if r.get("measured", True) and float(r.get("stretch_p95") or 0) > 1.55]
        if cloth and not torn:
            s["items"].append({"label": "cloth health measured — no tears", "source": "created",
                               "seconds": None})
        if torn:
            for f in bake_check.get("faults") or []:
                if f and str(f) not in s["errors"]:
                    s["errors"].append(str(f))
        if s["status"] == "skipped" and status in ("QUEUED", "RUNNING"):
            s.update(status="pending", detail="waiting for its turn")

    # ---------------- 5 walk render
    if 5 in included:
        s = steps[4]
        st = stages.get(5)
        stage_info = render_check.get("stage") or {}
        if st:
            s.update(status=_status_of(st),
                     seconds=st.get("seconds") or render_check.get("seconds_taken"),
                     detail="the ramp-walk video")
            s["errors"] = _errors_of(st)
        elif template == "walk_render" and render_check:
            s.update(status="review" if render_check.get("faults") else "done",
                     seconds=render_check.get("seconds_taken"), detail="the ramp-walk video")
            s["errors"] = [str(f) for f in render_check.get("faults") or []]
        if stage_info:
            s["items"].append({
                "label": f"ramp stage '{stage_info.get('name', stage_info.get('stage_id'))}'",
                "source": "cached" if stage_info.get("reused") else "created", "seconds": None})
        elif st or render_check:
            s["items"].append({"label": "classic grey ramp (no stage selected)",
                               "source": "cached", "seconds": None})
        if render_check.get("frames"):
            s["items"].append({"label": f"{render_check['frames']} video frames rendered",
                               "source": "created", "seconds": render_check.get("seconds_taken")})
        if render_check.get("video") or (folder / "output3.mp4").is_file():
            s["items"].append({"label": "output3.mp4 stitched", "source": "created",
                               "seconds": None})
        if s["status"] == "skipped" and status in ("QUEUED", "RUNNING"):
            s.update(status="pending", detail="waiting for its turn")
    elif 5 not in included and workflow == "C":
        steps[4]["detail"] = "video not requested in this run"

    # ---------------- a still-running job: light up the step the events name
    if status in ("QUEUED", "RUNNING"):
        current = None
        for e in events:
            detail = str(e.get("detail") or "")
            if e.get("status") in ("RUNNING", "PROGRESS"):
                for name, n in EVENT_STAGE.items():
                    if f"stage {name}" in detail:
                        current = (n, detail)
        if current:
            n, detail = current
            for s in steps:
                if s["n"] == n and s["status"] in ("pending", "skipped", "running"):
                    s.update(status="running", detail=detail[:200])
        elif status == "RUNNING":
            for s in steps:
                if s["status"] == "pending":
                    s.update(status="running", detail="working…")
                    break

    # Retain all retry faults as history rather than reporting repaired faults as current failures.
    for number, stage in stages.items():
        recorded = [a for a in (stage.get("attempts") or []) if isinstance(a, dict)]
        history = []
        for index, attempt in enumerate(recorded):
            item = {key: attempt.get(key) for key in ("attempt", "outcome", "seconds", "faults", "repair", "proposed_repair", "walk_evidence") if key in attempt}
            # Historical logs stored a suggested repair even when the retry cap was reached.
            if index == len(recorded) - 1 and item.get("repair"):
                item["proposed_repair"] = item.pop("repair")
                item["repair"] = {}
            history.append(item)
        steps[number - 1]["attempt_history"] = history

    # ---------------- 2D pattern gate (stage 2): fashion check + Edna approval
    gate_view = {"items": [], "errors": [], "recommendations": []}
    gate_report = pattern_gate_report(folder)
    if gate_report:
        gate_view = _pattern_gate_view(gate_report)
        gate_step = steps[1] if 2 in included else steps[2] if 3 in included else None
        if gate_step is not None:
            gate_step["items"].extend(gate_view["items"])
            for e in gate_view["errors"]:
                if e not in gate_step["errors"]:
                    gate_step["errors"].append(e)
            if gate_view["errors"] and gate_step.get("status") in ("done", "cached"):
                gate_step["status"] = "review"
                if "2D pattern" not in str(gate_step.get("detail") or ""):
                    gate_step["detail"] = (f"{gate_step.get('detail') or gate_step['title']}"
                                           " — 2D pattern needs attention (see errors)")

    # ---------------- job-level errors
    if job.get("error"):
        row_errors.append(str(job["error"]))
    if agent_log.get("outcome") in ("broke", "rejected"):
        for st_name in (agent_log.get("escalations") or []):
            for f in st_name.get("faults") or []:
                if f and str(f) not in row_errors:
                    row_errors.append(str(f))
    for s in steps:
        for f in s["errors"]:
            row_errors.append(f"step {s['n']} ({s['title']}): {f}")

    started, finished = job.get("started_at") or job.get("created_at"), job.get("finished_at")
    total = agent_log.get("seconds")
    if total is None and started and finished:
        total = round(float(finished) - float(started), 1)

    # End-to-end wall time is submission-to-finish, including queue time. Keep
    # `seconds` above unchanged for clients that use the agent's execution time.
    import math
    def timestamp(value):
        try:
            number = float(value)
            return number if math.isfinite(number) and number > 0 else None
        except (TypeError, ValueError):
            return None
    created_at = timestamp(job.get("created_at"))
    started_at = timestamp(job.get("started_at"))
    finished_at = timestamp(job.get("finished_at"))
    total_seconds = (round(finished_at - created_at, 3)
                     if created_at is not None and finished_at is not None and finished_at >= created_at
                     else None)
    timing = {"created_at": created_at, "started_at": started_at,
              "finished_at": finished_at, "total_seconds": total_seconds,
              "includes_queue": True}

    # Older avatar jobs wrapped the underlying error as JSON text. Preserve the
    # original evidence while adding actionable advice for missing dependencies.
    recommendations = []
    combined = "\n".join(row_errors)
    missing = sorted(set(re.findall(r"No module named [\"']([^\"']+)[\"']", combined)))
    for module in missing:
        package = {"warp": "warp-lang==1.20.1", "scipy": "scipy==1.17.1"}.get(module, module)
        recommendations.append(f"Missing module {module} (package {package}). In the server's "
                               "Python environment run `python -m pip install -e .`, restart "
                               "the server and submit a new job.")
    recommendations.extend(gate_view["recommendations"])

    return {"schema_version": "1.0", "job_id": job.get("job_id"), "template": template,
            "workflow": workflow or None, "status": status, "seconds": total, "timing": timing,
            "steps": steps, "stage_guide": stage_progress(steps, request, folder, status),
            "backend_log": _backend_log(folder, events),
            "errors": row_errors, "recommendations": recommendations}
