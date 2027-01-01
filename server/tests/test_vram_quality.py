"""Consolidation: VRAM lease broker (GpuLeaseManager) + Quality & Telemetry
Contract. Pure-unit: probes and eviction are injected fakes."""

import pytest

from fitme.agent.slots import (
    USABLE_BUDGET_MB, GpuLeaseManager, SlotGate, estimate_mb, usable_budget_mb,
)
from fitme.contracts.quality import (
    PREVIEW_SAMPLES_CAP, build_quality, downshift_fix, suggest_profile,
)


def test_usable_budget_default_and_env_override(monkeypatch):
    monkeypatch.delenv("FITME_VRAM_BUDGET_MB", raising=False)
    assert usable_budget_mb() == USABLE_BUDGET_MB == 7400
    monkeypatch.setenv("FITME_VRAM_BUDGET_MB", "6000")
    assert usable_budget_mb() == 6000
    monkeypatch.setenv("FITME_VRAM_BUDGET_MB", "bogus")
    assert usable_budget_mb() == 7400


def test_broker_evicts_llm_and_waits_for_headroom():
    evicted = []
    free_seq = iter([1000.0, 2000.0, 9000.0])
    broker = GpuLeaseManager(
        evict_llm=lambda: evicted.append(True),
        free_probe=lambda: next(free_seq, 9000.0),
        wait_s=5.0, poll_s=0.01)
    rec = broker.acquire((5,))  # walk_bake slot, est 3500 MB
    assert evicted == [True]
    assert rec["evicted_llm"] is True
    assert rec["free_before_mb"] == 1000.0
    assert rec["free_after_mb"] == 9000.0
    assert rec["est_mb"] == estimate_mb((5,)) == 3500
    assert "warning" not in rec
    broker.release(rec)
    assert broker.active is None
    assert len(broker.history) == 1


def test_broker_warns_when_headroom_never_arrives():
    broker = GpuLeaseManager(free_probe=lambda: 500.0, wait_s=0.05, poll_s=0.01)
    rec = broker.acquire((6,))  # walk_render, est 4500 > free 500
    assert rec["warning"] and "estimated 4500" in rec["warning"]
    assert rec["free_after_mb"] == 500.0


def test_broker_cpu_only_and_cpu_slots_skip_waiting():
    calls = []
    broker = GpuLeaseManager(free_probe=lambda: calls.append(1) or 0.0,
                             wait_s=5.0, poll_s=0.01)
    rec = broker.acquire((0,))  # orchestrator LLM slot is not a GPU slot
    assert rec["gpu"] is False and rec["est_mb"] == 0
    rec2 = broker.acquire((5,))  # free probe 0.0 = no GPU info: no waiting
    assert rec2["waited_s"] == 0.0 and "warning" not in rec2


def test_slot_gate_brokers_through_the_manager():
    evicted = []
    gate = SlotGate(unload_llm=lambda: evicted.append(True),
                    vram_broker=GpuLeaseManager(
                        evict_llm=lambda: evicted.append(True),
                        free_probe=lambda: 9000.0, wait_s=0.0))
    with gate.hold(5) as entry:
        assert entry["vram_lease"]["slots"] == [5]
    assert evicted == [True]
    report = gate.peak_report()
    assert report["vram_budget_mb"] == 7400
    assert report["vram_leases"] and report["vram_leases"][-1]["slots"] == [5]
    assert "within_usable_budget" in report


def test_quality_record_shape_and_checks():
    rec = build_quality("video.bake", verdict={"passed": True}, outcome="fitted",
                        faults=[], peak_vram_mb=3000.0, wall_s=12.5, retries=1)
    d = rec.to_dict()
    assert d["schema_version"] == "1.0" and d["stage"] == "video.bake"
    assert d["passed"] is True
    assert d["checks"] == {"qc_passed": True, "stage_completed": True,
                           "fault_free": True, "evidence_present": True}
    assert d["peak_vram_mb"] == 3000.0 and d["wall_s"] == 12.5 and d["retries"] == 1
    assert d["duration_ms"] == 12500  # observability alias of wall_s
    assert d["run_id"] is None
    assert d["profile"] == "final"


def test_quality_run_id_threads_through():
    d = build_quality("video.bake", verdict={"passed": True}, outcome="fitted",
                      wall_s=2.0, run_id="run-abc").to_dict()
    assert d["run_id"] == "run-abc" and d["duration_ms"] == 2000


def test_quality_failed_attempt_is_honest():
    d = build_quality("body.fit", verdict={"passed": False, "faults": ["seam off"]},
                      outcome="broke", retries=2).to_dict()
    assert d["passed"] is False
    assert d["checks"]["qc_passed"] is False
    assert d["checks"]["stage_completed"] is False
    assert d["checks"]["fault_free"] is False
    assert d["faults"] == ["seam off"]


def test_profile_downshift_threshold_and_fix_cap(monkeypatch):
    monkeypatch.delenv("FITME_VRAM_BUDGET_MB", raising=False)
    assert suggest_profile(None) == "final"
    assert suggest_profile(0.5 * USABLE_BUDGET_MB) == "final"
    assert suggest_profile(0.95 * USABLE_BUDGET_MB) == "preview"
    fix = {"samples": 64, "exposure_ev": 1.0}
    assert downshift_fix(fix, 0.95 * USABLE_BUDGET_MB)["samples"] == PREVIEW_SAMPLES_CAP
    assert downshift_fix(fix, 1000.0)["samples"] == 64  # untouched when headroom is fine
    assert downshift_fix(fix, 0.95 * USABLE_BUDGET_MB)["exposure_ev"] == 1.0
    with pytest.raises(Exception):
        suggest_profile("not-a-number")
