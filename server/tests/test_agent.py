"""Sprint 9: the bounded autonomous agent — LLM hand-off, slot locking, self-healing QC,
the state machine, and the escalation log."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme import job as jobmod  # noqa: E402
from fitme.agent import llm as llmmod, machine, qc, slots  # noqa: E402


# ------------------------------------------------------------------ the LLM hand-off

def test_the_llm_unloads_before_a_gpu_stage_and_keeps_alive_zero():
    calls = []

    def transport(method, url, payload):
        calls.append((method, url, payload))
        return {"models": [{"name": "qwen2.5:3b-instruct-q4_K_M"}], "response": "{}"}

    model = llmmod.LLM(transport=transport)
    assert model.available()
    order = []
    gate = slots.SlotGate(unload_llm=lambda: (order.append("unload"), model.unload()),
                          sampler=lambda: (0.0, 0.0))
    with gate.hold(3):
        order.append("hold")
    assert order == ["unload", "hold"]  # the model is off the card before the stage starts
    unloads = [c for c in calls if c[0] == "POST" and c[2].get("prompt") == ""]
    assert unloads and all(c[2]["keep_alive"] == 0 for c in calls if c[2] is not None)

    with slots.SlotGate(unload_llm=lambda: order.append("wrong"), sampler=lambda: (0, 0)).hold(0):
        pass
    assert "wrong" not in order  # slot 0 is the LLM itself; nothing to hand off


def test_the_advisor_never_invents_an_action():
    fix = llmmod.clamp_fix({"collision_margin": 99, "os.remove": 1, "cloth_substeps": "x",
                            "distance_scale": 5, "exposure_ev": -99, "frame_span": [3, 9]})
    assert fix == {"collision_margin": 0.02, "distance_scale": 1.5, "exposure_ev": -2.0,
                   "frame_span": [3, 9]}  # clamped to the job schema, unknown keys dropped

    decided = llmmod.decide('{"decision": "pass", "fix": {}}', ["the cloth exploded"],
                            {"decision": "repair", "fix": {}})
    assert decided["decision"] == "escalate"  # a failing QC can never be voted away
    decided = llmmod.decide('{"decision": "repair", "fix": {"collision_margin": 99}}',
                            ["boom"], {"decision": "escalate", "fix": {}})
    assert decided["decision"] == "repair" and decided["fix"]["collision_margin"] == 0.02
    assert llmmod.decide("not json", ["boom"], {"decision": "escalate"})["decision"] == "escalate"


def test_rules_diagnose_is_deterministic():
    rules = llmmod.Rules()
    assert rules.diagnose([])["decision"] == "pass"
    ok = rules.diagnose(["x"], {"repairable": True, "fix": {"cloth_substeps": 15}})
    assert ok["decision"] == "repair" and ok["fix"]["cloth_substeps"] == 15
    assert rules.diagnose(["x"], {"repairable": False})["decision"] == "escalate"


# ------------------------------------------------------------------ slot locking

def test_the_slot_gate_serialises_gpu_stages():
    gate = slots.SlotGate(sampler=lambda: (100.0, 200.0))
    inside = []
    overlap = []

    def worker():
        with gate.hold(3):
            if inside:
                overlap.append(True)
            inside.append(1)
            time.sleep(0.05)
            inside.pop()

    threads = [threading.Thread(target=worker) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not overlap  # never two GPU stages at once (NFR-01)
    assert gate.peak_report()["vram_peak_mb"] == 100.0
    assert gate.peak_report()["within_budget"] is True
    with pytest.raises(ValueError):
        with gate.hold(9):
            pass


# ------------------------------------------------------------------ pre-render fit QC (9.3)

def _settle_check(exploded: bool = False, pen: int = 0) -> dict:
    return {"attempts": [{"simulated": [{"piece": "front", "exploded": exploded,
                                         "penetration_count": pen,
                                         "layer_penetration_count": 0}],
                          "faults": []}], "used": 0}


def test_pre_render_fit_qc_bumps_the_sim_within_limits():
    v = qc.pre_render_fit_qc(_settle_check(exploded=True, pen=3),
                             {"cloth_substeps": 10, "collision_margin": 0.003})
    assert not v["passed"] and v["repairable"]
    assert v["repair"] == {"cloth_substeps": 12, "collision_margin": 0.0045,
                           "collision_quality": 4, "air": 3.5, "ramp_scale": 1.4}
    v = qc.pre_render_fit_qc(_settle_check(exploded=True),
                             {"cloth_substeps": 36, "collision_margin": 0.02})
    assert v["repair"]["cloth_substeps"] == 40      # the job schema's ceiling
    assert v["repair"]["collision_margin"] == 0.02  # never wider than the schema allows
    v = qc.pre_render_fit_qc(_settle_check())
    assert v["passed"] and not v["repairable"]
    # fault strings count as evidence when there is no structured data
    v = qc.pre_render_fit_qc({"faults": ["sleeve: the cloth exploded"]})
    assert v["repairable"] and v["repair"]["cloth_substeps"] == 12


# ------------------------------------------------------------------ post-render video QC (9.4)

def _frame(path: Path, figure_rows: tuple[int, int], colour: tuple[int, int, int],
           size=(80, 120)) -> None:
    from PIL import Image

    a = np.full((size[1], size[0], 3), 230, np.uint8)  # (w, h) for PIL size; rows are height
    a[figure_rows[0]:figure_rows[1], 20:60] = colour
    Image.fromarray(a).save(path)


def test_post_render_video_qc_finds_the_failing_cut_and_its_repair(tmp_path):
    for i in range(4):
        _frame(tmp_path / f"f_{i:06d}.png", (25, 95), (60, 60, 70))      # front: well framed
    # side: the figure fills the frame and the head is cut off at the top edge
    _frame(tmp_path / "f_000004.png", (0, 115), (10, 10, 10))
    _frame(tmp_path / "f_000005.png", (0, 115), (10, 10, 10))
    _frame(tmp_path / "f_000006.png", (0, 1), (0, 0, 0))                 # a black frame
    _frame(tmp_path / "f_000007.png", (0, 115), (10, 10, 10))
    report = {"cuts": [{"name": "front", "first": 0, "last": 3},
                       {"name": "side", "first": 4, "last": 7}],
              "blank_frames": [str(tmp_path / "f_000006.png")]}
    v = qc.post_render_video_qc(report, tmp_path)
    assert not v["passed"] and v["repairable"]
    assert [c["cut"] for c in v["per_cut"]] == ["side"]  # the affected cut only
    repair = v["repair"]
    # the camera is pulled back by the measured overshoot (adaptive, not a fixed guess)
    assert 1.0 < repair["distance_scale"] <= 2.5
    assert repair["exposure_ev"] == 0.75      # lift the exposure
    assert repair["frame_spans"] == [[4, 8]]  # re-render just that cut
    assert any("blank" in f for f in v["faults"])
    assert any("underexposed" in f for f in v["faults"])

    good = qc.post_render_video_qc(
        {"cuts": [{"name": "front", "first": 0, "last": 3}], "blank_frames": []}, tmp_path)
    assert good["passed"]  # the well-framed cut passes on its own


def test_framing_and_exposure_metrics():
    from PIL import Image

    a = np.full((120, 80, 3), 230, np.uint8)
    a[10:110, 30:50] = 80  # a tall figure: fills 83% of the frame height
    m = qc.framing_metrics(a)
    assert 0.8 < m["figure_height_fraction"] < 0.9 and not m["cut_off_top"]
    assert qc.exposure_mean(a) == 80.0
    a[:, 30:50] = 80      # a figure touching both top and bottom edges
    m = qc.framing_metrics(a)
    assert m["cut_off_top"] and m["cut_off_bottom"]
    assert qc.framing_metrics(np.full((10, 10, 3), 230, np.uint8))["figure_height_fraction"] == 0


# ------------------------------------------------------------------ the state machine

class FakeGate:
    def __init__(self):
        self.held = []

    def hold(self, *slots):
        gate = self

        class Ctx:
            def __enter__(self):
                gate.held.append(slots)

            def __exit__(self, *exc):
                return False
        return Ctx()


def healing_stage():
    """Fails once with a repairable fault, passes once the margin is bumped."""
    state = {"runs": [], "repaired": False}

    def run(request):
        state["runs"].append(dict(request))
        if not request.get("collision_margin"):
            return {"outcome": "needs_review", "faults": ["front: 4 points are up to 3 mm inside the skin"]}
        return {"outcome": "fitted", "faults": []}

    def check(report):
        if report["faults"]:
            # a sim-aware repair bumps what the run used — it must compound (qc.py does)
            return {"passed": False, "repairable": True, "faults": report["faults"],
                    "repair": {"collision_margin": round(0.003 * 1.5 ** len(state["runs"]), 5)}}
        return {"passed": True, "repairable": False, "faults": [], "repair": {}}

    def apply(request, repair):
        out = dict(request)
        out.update(repair)
        return out

    return machine.Stage("fit_outfit", (3,), run, check, apply), state


def test_the_machine_heals_a_repairable_failure_then_passes(tmp_path):
    stage, state = healing_stage()
    events = []
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate(), sink=events.append)
    report = agent.run(machine.Workflow("C", [stage]), {"out": str(tmp_path), "avatar": "a"})
    assert report["outcome"] == "fitted"
    assert len(report["stages"][0]["attempts"]) == 2       # one repair, then clean
    assert state["runs"][1]["collision_margin"] == 0.0045  # the repair reached the job
    assert [e["status"] for e in events if e.get("status")] == \
        ["RUNNING", "RESULT", "REPAIR", "RUNNING", "RESULT"]  # log per attempt
    assert not report["escalations"]
    log = json.loads((tmp_path / "agent_log.json").read_text())
    assert log["outcome"] == "fitted" and log["stages"][0]["passed"]


def test_the_machine_stops_after_two_retries_and_escalates(tmp_path):
    stage, state = healing_stage()

    def always(request):
        state["runs"].append(dict(request))
        return {"outcome": "needs_review", "faults": ["still penetrating"]}

    stage = machine.Stage("fit_outfit", (3,), always, stage.qc, stage.apply)
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate(), max_retries=2)
    report = agent.run(machine.Workflow("C", [stage]), {"out": str(tmp_path)})
    assert len(report["stages"][0]["attempts"]) == 3        # 1 + the hard cap of 2
    assert report["escalations"] and report["outcome"] == "needs_review"
    assert "retry cap" in report["escalations"][0]["note"]


def test_auto_engine_follows_the_probe_not_a_stuck_default(monkeypatch):
    """Regression: `auto` sent the walk video to Cycles/CPU for an hour even when the
    probe proved EEVEE works — the machine's GPU must be used."""
    from fitme.blender import render

    monkeypatch.delenv("FITME_EEVEE", raising=False)
    monkeypatch.delenv("FITME_CYCLES", raising=False)
    monkeypatch.setattr(render, "devices",
                        lambda: {"devices": [], "optix": True, "cuda": True})
    monkeypatch.setattr(render, "probe_eevee", lambda folder=None: True)
    name, device, _ = render.resolve("auto")
    assert name.startswith("BLENDER_EEVEE") and device == "GPU"

    monkeypatch.setattr(render, "probe_eevee", lambda folder=None: False)
    assert render.resolve("auto")[:2] == ("CYCLES", "OPTIX")     # GPU via OptiX

    monkeypatch.setattr(render, "devices",
                        lambda: {"devices": [], "optix": False, "cuda": True})
    assert render.resolve("auto")[:2] == ("CYCLES", "CUDA")      # CUDA is a real path
    assert render.resolve("cycles_optix")[:2] == ("CYCLES", "CUDA")  # OptiX → CUDA fallback

    monkeypatch.setattr(render, "devices",
                        lambda: {"devices": [], "optix": False, "cuda": False})
    assert render.resolve("auto")[:2] == ("CYCLES", "CPU")

    monkeypatch.setenv("FITME_CYCLES", "1")                      # a way back is kept
    assert render.resolve("auto")[0] == "CYCLES"
    monkeypatch.setattr(render, "devices",
                        lambda: {"devices": [], "optix": False, "cuda": True})
    assert render.resolve("auto")[:2] == ("CYCLES", "CUDA")      # forced Cycles → best card


def test_the_eevee_probe_rejects_software_rendering(monkeypatch, tmp_path):
    """EEVEE that renders on llvmpipe renders on the PROCESSOR — `auto` must never
    choose it. This is what sent a 4070 laptop's walk render to a 40-minute crawl."""
    from fitme.blender import render

    cache = tmp_path / "fitme_eevee_probe.json"
    monkeypatch.setattr(render.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(render, "_eevee_child", lambda folder=None: {
        "ok": True, "renderer": "llvmpipe (LLVM 20.1.2, 256 bits)", "seconds": 4.9})
    assert render.eevee_info()["ok"] is False          # it rendered, but not on the card
    assert render.probe_eevee() is False
    saved = json.loads(cache.read_text())
    assert saved["ok"] is False and saved["v"] == render.EEVEE_PROBE_VERSION
    assert "llvmpipe" in saved["renderer"]

    calls = []
    monkeypatch.setattr(render, "_eevee_child", lambda folder=None: (
        calls.append(1), {"ok": True, "renderer": "NVIDIA GeForce RTX 4070/PCIe/SSE2",
                          "seconds": 0.4})[1])
    cache.unlink()
    assert render.eevee_info()["ok"] is True           # a real graphics card passes
    assert render.probe_eevee() is True
    render.eevee_info()
    assert len(calls) == 1                             # the answer is cached on disk


def test_software_gl_names_are_recognised():
    from fitme.blender.render import software_gl

    assert software_gl("llvmpipe (LLVM 20.1.2, 256 bits)")
    assert software_gl("softpipe") and software_gl("Software Rasterizer")
    assert not software_gl("NVIDIA GeForce RTX 4070 Laptop GPU/PCIe/SSE2")
    assert not software_gl("AMD Radeon RX 7800 XT") and not software_gl("")


def test_template_event_lines_reach_the_job_card(monkeypatch):
    """Templates print `EVENT {…}` progress; the agent must put the detail on the card.
    This channel existed in prints but was never connected to anything."""
    seen = []
    monkeypatch.setattr(machine._LOCAL, "emit", lambda d: seen.append(d), raising=False)
    code, out = machine._child(["-c",
                                 "print('noise'); print('EVENT {\"status\": \"PROGRESS\", "
                                 "\"detail\": \"rendering frame 2 of 9 (front)\"}')"])
    assert code == 0
    assert seen == ["rendering frame 2 of 9 (front)"]
    assert "noise" in out and "EVENT" not in out       # events are progress, not output


def test_note_reaches_the_card_from_a_helper_thread():
    """The file watcher runs on its own thread and must still find the job's hook."""
    got = []
    machine._EMIT["job-7"] = got.append
    try:
        t = threading.Thread(target=lambda: machine.note("12 files written", "job-7"))
        t.start()
        t.join()
        assert got == ["12 files written"]
        assert "job-7" in machine._LAST_NOTE
    finally:
        machine._EMIT.pop("job-7", None)
        machine._LAST_NOTE.pop("job-7", None)


def test_stage_progress_flows_from_the_template_to_the_job_log(tmp_path):
    """End to end: a stage that notes and prints EVENT lines feeds the job's events."""
    def stage_run(request):
        machine.note("direct note")
        machine._child(["-c", "print('EVENT {\"detail\": \"rendering frame 1 of 3 (front)\"}')"])
        return {"outcome": "fitted", "faults": []}

    def check(report):
        return {"passed": True, "repairable": False, "faults": [], "repair": {}}

    stage = machine.Stage("walk_render", (6,), stage_run, check)
    events = []
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate(), sink=events.append)
    agent.run(machine.Workflow("C", [stage]), {"out": str(tmp_path), "job_id": "job-9"})
    progress = [e["detail"] for e in events if e["status"] == "PROGRESS"]
    assert any("direct note" in d for d in progress)
    assert any("rendering frame 1 of 3 (front)" in d for d in progress)
    assert "job-9" not in machine._EMIT                 # the hook is gone when the stage ends


def test_the_capture_contract_takes_a_weight():
    from fitme.video.contract import Capture

    cap = Capture(video="x.mp4", height=170, weight=72.5, body_base="male")
    assert cap.weight == 72.5
    with pytest.raises(Exception):
        Capture(video="x.mp4", height=170, weight=0, body_base="male")


def test_a_repair_that_changes_nothing_stops_the_retries(tmp_path):
    """A repair that cannot change the job must not be 'retried' — identical reruns."""
    runs = []

    def run(request):
        runs.append(dict(request))
        return {"outcome": "needs_review",
                "faults": ["64 vertices are inside the skin or another layer"]}

    def check(report):
        return {"passed": False, "repairable": True, "faults": report["faults"],
                "repair": {"collision_margin": 0.0039}}

    def apply(request, repair):
        return dict(request)          # pretends to apply, changes nothing

    stage = machine.Stage("fit_outfit", (3,), run, check, apply)
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate())
    report = agent.run(machine.Workflow("C", [stage]), {"out": str(tmp_path)})
    assert len(report["stages"][0]["attempts"]) == 1     # no identical rerun
    assert any("change nothing" in (e.get("detail") or "") for e in report["events"])
    assert report["escalations"]


def test_the_fit_repair_compounds_over_attempts(tmp_path):
    """qc.py bumps from what the run used — with run_fit now reporting it, the margin
    grows (0.0045 -> 0.00585) instead of repeating."""
    from fitme.agent import qc as qcpolicy

    v1 = qcpolicy.pre_render_fit_qc(
        {"attempts": [{"penetration_count": 64}]}, {"collision_margin": 0.003})
    assert v1["repair"]["collision_margin"] == 0.0045
    v2 = qcpolicy.pre_render_fit_qc(
        {"attempts": [{"penetration_count": 64}]}, {"collision_margin": 0.0045})
    assert v2["repair"]["collision_margin"] == 0.00675   # not the same fix again


def test_two_identical_failures_stop_the_retries(tmp_path):
    """Regression: a bare 'retry' with an empty repair reran the identical job three
    times ('REPAIR {}' loops). One transient retry at most."""
    runs = []

    def run(request):
        runs.append(dict(request))
        return {"outcome": "broke", "faults": ["still penetrating"]}

    def check(report):
        return {"passed": False, "repairable": True, "faults": report["faults"],
                "repair": {}}

    stage = machine.Stage("walk_bake", (5,), run, check, None)
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate())
    report = agent.run(machine.Workflow("C", [stage]), {"out": str(tmp_path)})
    assert len(runs) == 2                    # one transient retry, then stop
    assert report["escalations"]
    assert "failed twice" in report["escalations"][0]["note"]


def test_qc_walk_bake_owns_the_explosion_repair():
    """An exploded bake must yield the ladder's bumps, not a blind retry."""
    report = {"outcome": "broke",
              "faults": ["the walk bake did not complete every frame "
                         "(stopped at frame 215 of 1502: the cloth exploded — Left Leg)"],
              "check": {"faults": ["the walk bake did not complete every frame "
                                   "(stopped at frame 215 of 1502: the cloth exploded — Left Leg)"]},
              "sim": {"collision_margin": 0.003}}
    verdict = machine.qc_walk_bake(report)
    assert verdict["repairable"] and not verdict["passed"]
    assert verdict["repair"]["collision_margin"] == 0.0045
    assert verdict["repair"]["cloth_substeps"] == 12
    assert verdict["repair"]["collision_quality"] == 4   # cheap stabilisers come too
    assert verdict["repair"]["air"] == 3.5
    assert verdict["repair"]["ramp_scale"] == 1.4


def test_walk_stages_skip_when_their_inputs_never_arrived(tmp_path):
    """agent-dde956d36b: the bake crashed, the render ran anyway and crashed on the
    missing cache, and the job died BROKE with two tracebacks. A stage whose input
    never arrived must skip with the story, not crash."""
    wf = machine.build_workflow("C", {"video": True, "out": str(tmp_path)})
    bake = next(s for s in wf.stages if s.name == "walk_bake")
    render = next(s for s in wf.stages if s.name == "walk_render")
    report = bake.run({"out": str(tmp_path)})          # no body: the fit failed
    assert report["skipped"] and report["outcome"] == "needs_review"
    assert "dressed body" in report["faults"][0]
    report = render.run({"out": str(tmp_path)})        # no cache: the bake failed
    assert report["skipped"] and report["outcome"] == "needs_review"
    assert "cloth cache" in report["faults"][0]
    verdict = machine.qc_walk_render(report)
    assert not verdict["passed"] and not verdict["repairable"]   # no pointless retry
    verdict = machine.qc_walk_render({"outcome": "needs_review",
                                      "check": {"render_skipped": "incomplete walk cache"}})
    assert not verdict["passed"] and not verdict["repairable"]   # refused render is terminal


def test_a_failed_bake_skips_the_render_and_ends_needs_review(tmp_path):
    """The agent-dde956d36b story end to end: when the bake cannot produce a cache,
    the render must not run at all and the job ends with the real fault — not BROKE."""
    wf = machine.build_workflow("C", {"video": True, "out": str(tmp_path), "job_id": "j1"})
    fit, bake, render = wf.stages

    def fit_run(request):
        return {"outcome": "fitted", "faults": [],
                "inputs": {"body": "b.npz", "spec": None, "fit_folder": str(tmp_path)}}

    bake_calls = []

    def bake_run(request):
        bake_calls.append(dict(request))
        fault = ("the walk bake did not complete every frame "
                 "(stopped at frame 0 of 1502: the cloth exploded — 00 Top, 01 Leggings)")
        return {"outcome": "needs_review", "faults": [fault], "check": {"faults": [fault]},
                "sim": {"cloth_substeps": 10, "collision_margin": 0.003}}

    stages = [machine.Stage("fit_outfit", (3,), fit_run,
                            lambda r: {"passed": True, "repairable": False, "faults": [],
                                       "repair": {}}),
              machine.Stage("walk_bake", (5,), bake_run, bake.qc, bake.apply),
              machine.Stage("walk_render", (6, 7), render.run, render.qc, render.apply)]
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate())
    report = agent.run(machine.Workflow("C", stages),
                       {"out": str(tmp_path), "job_id": "j1", "video": True})
    render_entry = report["stages"][2]
    assert render_entry["outcome"] == "needs_review" and not render_entry["passed"]
    assert "cloth cache" in " ".join(render_entry["faults"])
    assert report["outcome"] == "needs_review"     # the real story, not BROKE
    assert len(bake_calls) >= 2                    # the explosion ladder was tried


def test_explosion_faults_name_the_pieces_not_the_sentence():
    from fitme.agent import qc as qcpolicy

    v = qcpolicy.pre_render_fit_qc({"faults": [
        "the walk bake did not complete every frame (stopped at frame 0 of 422:"
        " the cloth exploded — 00 Sports top, 01 Leggings)"]})
    assert v["faults"][-1] == "the cloth exploded: 00 Sports top, 01 Leggings"
    v = qcpolicy.pre_render_fit_qc({"faults": ["sleeve: the cloth exploded"]})
    assert v["faults"][-1] == "the cloth exploded: sleeve"


def test_a_walk_bake_timeout_ends_the_stage_instead_of_rerunning():
    """Regression: jobs ground 30+ minutes re-running bakes. A spent budget must stop
    the stage with the story, not trigger another attempt."""
    report = {"outcome": "broke",
              "faults": ["the walk bake ran out of its 6-minute budget "
                         "(stopped at frame 401 of 422; 372 s spent across retries)"],
              "check": {"baked": {"stage_seconds": 372.0, "attempts": [
                  {"try": 1, "complete": False, "timed_out": True, "stopped_at": 401,
                   "sim": {"cloth_substeps": 10, "collision_margin": 0.003}}]}}}
    verdict = machine.qc_walk_bake(report)
    assert not verdict["passed"] and not verdict["repairable"]
    assert not verdict["repair"]
    assert "budget" in verdict["faults"][0]


def test_repairs_compound_from_the_last_baked_sim_not_the_request():
    """The in-job ladder already disproved its first settings — the agent's repair must
    grow from the LAST try, or the retry repeats a known failure."""
    check = {"baked": {"attempts": [
        {"sim": {"cloth_substeps": 10, "collision_margin": 0.003}},
        {"sim": {"cloth_substeps": 22, "collision_margin": 0.00585}}]}}
    last = machine._last_sim(check, {"cloth_substeps": 10, "collision_margin": 0.003})
    assert last == {"cloth_substeps": 22, "collision_margin": 0.00585}
    assert machine._last_sim({}, {"cloth_substeps": 10}) == {"cloth_substeps": 10}


def test_a_cancelled_run_stops_at_the_next_checkpoint(tmp_path):
    """A user cancel ends the run at once — no stage starts, the report says so."""
    calls = []

    def run(request):
        calls.append(1)
        return {"outcome": "fitted", "faults": []}

    stage = machine.Stage("fit_outfit", (3,), run,
                          lambda r: {"passed": True, "faults": []}, None)
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate(),
                                 cancelled=lambda: True)
    report = agent.run(machine.Workflow("C", [stage]), {"out": str(tmp_path)})
    assert report["outcome"] == "cancelled"
    assert calls == []                       # not one stage ran
    assert report["stages"][0]["outcome"] == "cancelled"
    assert (tmp_path / "agent_log.json").exists()   # the log still lands


def test_serve_keeps_a_cancelled_job_cancelled(tmp_path):
    """serve() ends a cancelled job as cancelled, with the stage name in the log lines."""
    from fitme.server.db import Database

    db = Database(tmp_path / "app.db")
    db.submit_job("jx", "agent_C", {"workflow": "C"}, str(tmp_path / "jx"))
    db.mark_running("jx")
    db.mark_cancelled("jx", "user stopped it")

    def run(request):
        return {"outcome": "fitted", "faults": []}

    stage = machine.Stage("fit_outfit", (3,), run,
                          lambda r: {"passed": True, "faults": []}, None)

    monkey_workflow = machine.Workflow("C", [stage])
    old = machine.route
    machine.route = lambda request: monkey_workflow
    try:
        report = machine.serve(db, {"workflow": "C"}, "jx", str(tmp_path / "jx"))
    finally:
        machine.route = old
    assert report["outcome"] == "cancelled"
    assert db.job("jx")["status"] == "CANCELLED"          # mark_done never overwrote it
    details = [e["detail"] for e in db.events("jx")]
    assert any(d.startswith("stage fit_outfit") for d in details)  # the log names the stage


def test_a_rejected_capture_fails_gracefully_without_retries(tmp_path):
    def reject(request):
        return {"outcome": "rejected", "faults": ["BLURRY"],
                "guidance": [{"code": "BLURRY", "instruction": "hold still"}]}

    def check(report):
        return {"passed": False, "repairable": False, "faults": report["faults"], "repair": {}}

    stage = machine.Stage("video_to_avatar", (1, 2, 3), reject, check)
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate())
    report = agent.run(machine.Workflow("A", [stage]), {"out": str(tmp_path)})
    assert report["outcome"] == "rejected"
    assert len(report["stages"][0]["attempts"]) == 1  # the same clip will not improve
    assert not report["escalations"]                  # graceful stop, not an escalation
    assert (tmp_path / "agent_log.json").exists()


def test_a_broken_stage_is_contained_and_escalated(tmp_path):
    def explode(request):
        raise RuntimeError("cuda out of memory")

    def check(report):
        return {"passed": False, "repairable": True, "faults": report["faults"], "repair": {}}

    stage = machine.Stage("walk_bake", (5,), explode, check)
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate())
    report = agent.run(machine.Workflow("C", [stage]), {"out": str(tmp_path)})
    assert report["outcome"] == "broke"
    assert "cuda out of memory" in report["stages"][0]["faults"][0]
    assert report["escalations"]  # the failure is logged for a person, not crashed on


# ------------------------------------------------------------------ routing

def test_routing_picks_a_b_and_c():
    assert machine.route({"video": "v.mp4", "height": 170}) == "A"
    assert machine.route({"front": "shirt.jpg"}) == "B"
    assert machine.route({"avatar": "a1", "outfit": "polo"}) == "C"
    assert machine.route({"workflow": "B", "video": "v.mp4"}) == "B"
    c = machine.build_workflow("C", {})
    assert [s.name for s in c.stages] == ["fit_outfit"]      # Output 2 only: bake is opt-in (2027-01-01)
    c = machine.build_workflow("C", {"walk_type": "confident"})
    assert [s.name for s in c.stages] == ["fit_outfit"]      # type selects, never triggers
    c = machine.build_workflow("C", {"bake": True})
    assert [s.name for s in c.stages] == ["fit_outfit", "walk_bake"]
    c = machine.build_workflow("C", {"video": "yes"})
    assert [s.name for s in c.stages] == ["fit_outfit", "walk_bake", "walk_render"]
    assert machine.build_workflow("B", {}).stages[0].slots == (4,)
    with pytest.raises(ValueError):
        machine.build_workflow("Z", {})


# ------------------------------------------------------------------ fit routing (gallery rows)

def test_fit_target_prefers_the_catalogue_and_falls_back_to_the_spec(tmp_path):
    from fitme.garment.catalogue import entries

    entry = entries()[0]
    _, spec = entry.variants[0]
    dump = spec.model_dump(mode="json")
    # a seeded catalogue row: id resolves in the catalogue → fit by id
    assert machine._fit_target({"outfit": entry.id, "spec": dump,
                                "out": str(tmp_path)}) == ("outfit", entry.id)
    # a photo-built row: unknown id → fit from the row's spec, written to disk
    kind, path = machine._fit_target({"outfit": "photo-female-demo", "spec": dump,
                                      "out": str(tmp_path)})
    assert kind == "spec" and json.loads(Path(path).read_text())["name"] == dump["name"]
    # nothing usable at all → the stage will refuse cleanly
    assert machine._fit_target({"outfit": "photo-female-demo", "out": str(tmp_path)}) is None


# ------------------------------------------------------------------ the VRAM profile (10.4)

def test_profile_reports_peaks_against_the_ceiling(tmp_path, monkeypatch):
    from fitme.agent import profile as prof

    monkeypatch.setattr(prof, "_run_job",
                        lambda job, folder: {"exit_code": 0, "telemetry": {"seconds": 1}})
    monkeypatch.setattr(prof, "probe_vram_mb", lambda: 0.0)
    monkeypatch.setattr(prof, "probe_ram_mb", lambda: 100.0)
    report = prof.profile(tmp_path, [3, 4])
    assert report["within_budget"] and report["ceiling_mb"] == 8192
    assert {r["slot"] for r in report["slots"]} == {3, 4}
    assert (tmp_path / "jobs" / "profile-report.json").exists()


def test_walk_jobs_carry_the_cached_stage_and_walk_type_from_the_request(tmp_path):
    """stage_id/walk_type from the client arrive in the template job, so the render
    reuses the cached stage and the bake replays the cached walk."""
    req = {"out": str(tmp_path), "job_id": "j1", "body": "b.npz",
           "stage": {"stage_id": "default", "name": "Default ramp stage", "params": {}},
           "walk_type": "female_young_adults_ramp_walk",
           "walk_style": {"sway": 1.22}}
    job, _ = machine._walk_job(req, "walk_render")
    assert job["walk_controls"]["stage"]["stage_id"] == "default"
    assert job["walk_controls"]["walk_type"] == "female_young_adults_ramp_walk"
    assert job["walk_controls"]["walk_style"] == {"sway": 1.22}
    job, _ = machine._walk_job(req, "walk_bake")
    assert job["walk_controls"]["walk_type"] == "female_young_adults_ramp_walk"
    assert "stage" not in job["walk_controls"]      # the bake needs the walk, not the stage


def test_walk_bake_jobs_carry_the_cloth_profile_from_the_request(tmp_path):
    """cloth_profile resolved by the API arrives in the bake job's walk controls."""
    req = {"out": str(tmp_path), "job_id": "j2", "body": "b.npz",
           "walk_type": "adult_male", "walk_style": {"step": 0.42},
           "cloth_profile": {"mass": 1.32, "damping": 1.55}}
    job, _ = machine._walk_job(req, "walk_bake")
    assert job["walk_controls"]["cloth_profile"]["mass"] == 1.32
    job, _ = machine._walk_job(req, "walk_render")
    assert "cloth_profile" not in job["walk_controls"] or \
        job["walk_controls"].get("cloth_profile") is None


def test_walk_bake_jobs_carry_the_stage_breeze_from_the_request(tmp_path):
    """The outdoor stage's breeze rides along to the bake; the stage itself does not."""
    req = {"out": str(tmp_path), "job_id": "j3", "body": "b.npz",
           "stage": {"stage_id": "outdoor_water", "name": "Outdoor Reflective Water Stage",
                     "params": {"breeze": 0.5, "camera_style": "low_angle"}}}
    job, _ = machine._walk_job(req, "walk_bake")
    assert job["walk_controls"]["breeze"] == 0.5
    assert "stage" not in job["walk_controls"]
    req["stage"]["params"]["breeze"] = None
    job, _ = machine._walk_job(req, "walk_bake")
    assert job["walk_controls"]["breeze"] == 0.0


# ---------------------------------------------------------------- the walk wears the fitted garment


def test_walk_bake_jobs_carry_the_fitted_cut_ease_and_mode(tmp_path):
    """The fit's cut bodies, ease and mode reach the bake job, so the walk re-assembles
    the garment that was fitted instead of cutting a tight one on the bare body."""
    cut = tmp_path / "cut_0.npz"
    cut.write_bytes(b"x")
    req = {"out": str(tmp_path), "job_id": "j4", "body": "b.npz", "spec": {"name": "s", "pieces": []},
           "cut": [str(cut)], "fit_ease_m": {"chest": 0.02}, "fit_mode": "custom_tailored",
           "ease_boost_cm": 2.0}
    job, _ = machine._walk_job(req, "walk_bake")
    g = job["geometry_inputs"]
    assert g["cut"] == [str(cut)]
    assert g["ease"] == {"chest": 0.02}
    assert g["fit_mode"] == "custom_tailored"
    assert g["ease_boost_cm"] == 2.0
    j = jobmod.Job.model_validate(job)          # and the worker's schema accepts it
    _, legacy = jobmod.split(j)
    assert legacy["ease"] == {"chest": 0.02} and legacy["fit_mode"] == "custom_tailored"
    assert legacy["ease_boost_cm"] == 2.0


def test_walk_render_jobs_carry_the_spec_for_old_caches(tmp_path):
    """The render job carries the garment spec, so a cache baked before colours can
    still be rendered in the garment's own colour."""
    req = {"out": str(tmp_path), "job_id": "j5", "body": "b.npz",
           "spec": {"name": "red shirt", "pieces": []}}
    job, _ = machine._walk_job(req, "walk_render")
    assert job["geometry_inputs"]["spec"] == {"name": "red shirt", "pieces": []}
    _, legacy = jobmod.split(jobmod.Job.model_validate(job))
    assert legacy["spec"] == {"name": "red shirt", "pieces": []}


def test_the_fit_hands_its_plan_to_the_walk(tmp_path, monkeypatch):
    """run_fit reads the fit's saved plan and passes cut/ease/mode on as inputs —
    this is the hand-off whose absence tore the cloth in the walk."""
    import json

    out = tmp_path / "job"
    out.mkdir()
    spec = {"name": "tee", "pieces": [{"kind": "top", "name": "t"}]}

    def fake_child(args, folder=None):
        folder = Path(folder)
        (folder / "check.json").write_text(json.dumps(
            {"attempts": [{"faults": []}], "used": None, "seconds": 1.0}))
        plan_dir = folder / "fit_plan"
        plan_dir.mkdir(parents=True, exist_ok=True)
        (plan_dir / "cut_0.npz").write_bytes(b"x")
        (plan_dir / "fit_plan.json").write_text(json.dumps(
            {"mode": "custom_tailored", "ease_m": {"chest": 0.03}, "cut_files": ["cut_0.npz"]}))
        return 0, ""

    monkeypatch.setattr(machine, "_child", fake_child)
    avatar_folder = tmp_path / "avatars" / "ada"
    avatar_folder.mkdir(parents=True)
    (avatar_folder / "body.npz").write_bytes(b"x")  # a real avatar folder has its body
    req = {"out": str(out), "avatar": str(avatar_folder),
           "spec": spec, "mode": "custom_tailored"}
    report = machine.run_fit(req)
    inputs = report["inputs"]
    assert inputs["cut"] == [str(out / "fit_plan" / "cut_0.npz")]
    assert inputs["fit_ease_m"] == {"chest": 0.03}
    assert inputs["fit_mode"] == "custom_tailored"


def test_qc_walk_bake_repairs_torn_cloth_with_more_room():
    """A bake whose cloth over-stretched into tears retries with more ease; when the
    room is maxed out it stops with the plain story instead of rendering tears."""
    torn = {"outcome": "needs_review", "faults": [],
            "check": {"cloth": [{"piece": "00 shirt", "stretch_p95": 1.9, "stretch_max": 2.9}],
                      "baked": {"cache": "c", "attempts": []}},
            "sim": {"cloth_substeps": 10, "collision_margin": 0.003}}
    verdict = machine.qc_walk_bake(torn)
    assert not verdict["passed"] and verdict["repairable"]
    assert verdict["repair"] == {"ease_boost_cm": machine.EASE_BOOST_CM}
    assert any("tore" in f for f in verdict["faults"])
    # the room is maxed out: no more retries, the story says why
    torn["sim"]["ease_boost_cm"] = machine.EASE_BOOST_CEIL_CM
    verdict = machine.qc_walk_bake(torn)
    assert not verdict["passed"] and not verdict["repairable"]
    assert any("too tight for this avatar" in f for f in verdict["faults"])
    # healthy cloth passes untouched — even with the scary single-edge maxima real
    # garments always show (measured on healthy bakes: max 3.6-8, p95 under 1.41)
    ok = {"outcome": "fitted", "faults": [],
          "check": {"cloth": [{"piece": "00 shirt", "stretch_median": 1.03,
                              "stretch_p95": 1.39, "stretch_max": 7.4}],
                    "baked": {"cache": "c", "attempts": []}},
          "sim": {}}
    assert machine.qc_walk_bake(ok)["passed"]


def test_ease_boosts_compound_across_repairs():
    req = {"ease_boost_cm": 2.0}
    out = machine.apply_sim(req, {"ease_boost_cm": 2.0})
    assert out["ease_boost_cm"] == 4.0
    assert machine.apply_sim({}, {"ease_boost_cm": 2.0})["ease_boost_cm"] == 2.0


def test_a_torn_garment_never_reaches_the_render():
    """A torn bake must stop before the video: plain story, no render."""
    out = machine.run_walk_render_guarded({"cloth_torn": True, "cache": "c", "body": "b"})
    assert out["outcome"] == "needs_review" and out["skipped"]
    assert any("too tight for this avatar" in f for f in out["faults"])
    assert any("not rendered" in f for f in out["faults"])


def test_geometry_framing_ignores_stage_shadows_and_detects_clipping(tmp_path):
    for i in range(3):
        # A dark stage shadow touches the bottom edge; the subject itself does not.
        _frame(tmp_path / f"f_{i:06d}.png", (20, 120), (100, 100, 100))
    bounds = {"left": -0.25, "right": 0.25, "bottom": -0.7, "top": 0.7}
    report = {"cuts": [{"name": "rear", "first": 0, "last": 2}],
              "geometry_framing": {str(i): dict(bounds) for i in range(3)}}
    assert qc.post_render_video_qc(report, tmp_path)["passed"]
    report["geometry_framing"]["2"]["top"] = 1.1
    verdict = qc.post_render_video_qc(report, tmp_path)
    assert not verdict["passed"]
    assert verdict["repair"]["frame_spans"] == [[0, 3]]
    assert 1.0 < verdict["repair"]["distance_scale"] <= 2.5   # measured pull-back (frac / TARGET_FRAC)


def test_walk_repair_propagates_all_simulation_controls(tmp_path):
    req = machine.apply_sim({}, {'cloth_substeps': 12, 'collision_margin': 0.0045,
                                 'collision_quality': 4, 'air': 3.5, 'ramp_scale': 1.4})
    assert req['collision_quality'] == 4 and req['air'] == 3.5 and req['ramp_scale'] == 1.4
    req.update(body='body.npz', out=str(tmp_path), job_id='repair')
    assert all(machine._walk_job(req, 'walk_bake')[0]['simulation_controls'][k] == req[k]
               for k in ('cloth_substeps', 'collision_margin', 'collision_quality', 'air', 'ramp_scale'))



def test_fit_qc_checks_finished_geometry_and_unknown_faults():
    check = {"used": 0, "attempts": [{"simulated": [{"penetration_count": 0}],
              "finished": [{"penetration_count": 117, "penetration_mm": 8.2}],
              "faults": ["shorts: 117 points are up to 8.2 mm inside the skin"]}]}
    verdict = qc.pre_render_fit_qc(check)
    assert not verdict["passed"] and verdict["repairable"]
    assert any("117 vertices" in fault for fault in verdict["faults"])
    verdict = machine.qc_fit({"outcome": "needs_review", "check": {"faults": ["skin shows through"]},
                              "faults": ["skin shows through"]})
    assert not verdict["passed"] and not verdict["repairable"]


def test_pre_render_fit_qc_judges_finished_geometry_not_raw_simulation():
    """agent-3a5427c195: cleanup lifted every raw penetration clear and the
    swing test passed, yet QC broke the job on the raw simulated count.
    The verdict follows the finished (exported) geometry when present."""
    check = {"used": 0, "attempts": [{
        "simulated": [{"piece": "jacket", "exploded": False, "penetration_count": 7,
                       "layer_penetration_count": 0}],
        "finished": [{"penetration_count": 0, "layer_penetration_count": 0}],
        "faults": []}]}
    v = qc.pre_render_fit_qc(check, {"collision_margin": 0.003})
    assert v["passed"] and not v["repairable"], v
    check["attempts"][0]["finished"] = [{"penetration_count": 3, "layer_penetration_count": 0}]
    v = qc.pre_render_fit_qc(check, {"collision_margin": 0.003})
    assert not v["passed"] and v["repairable"]
    # no finished report (walk frames / exploded settle): raw still judges
    raw_only = {"used": 0, "attempts": [{"simulated": [{"penetration_count": 5}], "faults": []}]}
    assert not qc.pre_render_fit_qc(raw_only)["passed"]


def test_tidy_lifts_deep_points_clear_of_the_skin():
    """agent-3a5427c195: points buried deeper than the old -45mm band were
    never lifted, so the finished mesh kept real penetrations. Deep points
    now walk out in capped steps."""
    import numpy as np

    from fitme.garment.check import Checker
    from fitme.garment.mesh import Cloth, vertex_normals

    r, n_lat, n_lon = 0.5, 16, 24
    verts = []
    for i in range(n_lat + 1):
        theta = np.pi * i / n_lat
        for j in range(n_lon):
            phi = 2 * np.pi * j / n_lon
            verts.append([r * np.sin(theta) * np.cos(phi), r * np.sin(theta) * np.sin(phi),
                          r * np.cos(theta)])
    skin = np.array(verts)
    faces = []
    for i in range(n_lat):
        for j in range(n_lon):
            a, b = i * n_lon + j, i * n_lon + (j + 1) % n_lon
            c, d = (i + 1) * n_lon + (j + 1) % n_lon, (i + 1) * n_lon + j
            faces.append([a, b, c, d])  # quads, like Body.faces (vertex_normals is quad-only)
    faces = np.array(faces)
    if float(np.einsum("ij,ij->i", vertex_normals(skin, faces), skin).mean()) < 0:
        faces = faces[:, ::-1].copy()

    n = 5
    xs = np.linspace(-0.08, 0.08, n)
    pts = np.array([[x, y, 0.56] for y in xs for x in xs], dtype=float)
    cfaces = []
    for row in range(n - 1):
        for col in range(n - 1):
            a = row * n + col
            cfaces.append([a, a + 1, a + n + 1, a + n])
    cfaces = np.array(cfaces)
    pts[2 * n + 2] = [0.0, 0.0, 0.452]  # centre buried ~48mm deep (old band was 45mm)
    cloth = Cloth("patch", cfaces, np.zeros(len(cfaces), dtype=int), ["main"],
                  np.zeros((len(cfaces), 4, 2)), pts.copy(), pts.copy(),
                  np.zeros(len(pts)))
    checker = Checker([cloth], faces, 1.7)
    before = checker.measure([pts], skin)[0]
    assert before["penetration_count"] >= 1, before
    after = checker.measure(checker.tidy([pts], skin), skin)[0]
    assert after["penetration_count"] == 0, after


def test_failed_fit_never_reaches_bake_or_render(tmp_path):
    calls = []
    def fit(req):
        return {"outcome": "needs_review", "faults": ["skin shows through"],
                "inputs": {"body": "body.npz"}, "check": {"faults": ["skin shows through"]}}
    def walk(req):
        calls.append("walk")
        return {"outcome": "fitted"}
    stages = [machine.Stage("fit_outfit", (3,), fit, machine.qc_fit),
              machine.Stage("walk_bake", (5,), walk, lambda r: {"passed": True}),
              machine.Stage("walk_render", (6,), walk, lambda r: {"passed": True})]
    agent = machine.Orchestrator(llm=llmmod.Rules(), gate=FakeGate())
    report = agent.run(machine.Workflow("C", stages), {"out": str(tmp_path)})
    assert report["outcome"] == "needs_review"
    assert not calls and report["escalations"]
    assert not report["stages"][0]["passed"]
