"""Phase 3: the slot-lease interface over the in-process gate."""

import pytest

from fitme.agent import slots as slots_mod
from fitme.agent.slots import (InProcessLeaseBackend, SlotGate, SlotLease,
                               _reset_lease_service, default_gate, lease_service,
                               slot_backend_name)


@pytest.fixture(autouse=True)
def _fresh_lease_service(monkeypatch):
    monkeypatch.delenv("FITME_SLOT_BACKEND", raising=False)
    _reset_lease_service()
    yield
    _reset_lease_service()


def make_lease(unloaded):
    gate = SlotGate(unload_llm=lambda: unloaded.append(True), sampler=lambda: (128.0, 256.0))
    return SlotLease(InProcessLeaseBackend(gate=gate)), gate


def test_lease_context_manager_unloads_llm_and_records_peaks():
    unloaded = []
    lease, _gate = make_lease(unloaded)
    with lease.lease(5) as entry:
        assert lease.busy is True
        assert entry["slots"] == [5]
    assert not lease.busy
    assert unloaded == [True]  # Slot 0 handed off before the GPU slot
    report = lease.peak_report()
    assert report["slots"]["walk_bake"]["vram_peak_mb"] == 128.0
    assert report["within_budget"] is True


def test_handle_acquire_release_and_idempotent_release():
    unloaded = []
    lease, _gate = make_lease(unloaded)
    handle = lease.acquire(6, 7)
    assert handle.slots == (6, 7) and lease.busy is True
    handle.release()
    handle.release()  # second release is a no-op, not an error
    assert handle.released is True and lease.busy is False


def test_handle_as_context_manager():
    lease, _gate = make_lease([])
    with lease.acquire(3) as handle:
        assert handle.entry["slots"] == [3]
        assert lease.busy is True
    assert handle.released is True


def test_invalid_slot_is_refused_before_any_lease():
    lease, _gate = make_lease([])
    with pytest.raises(ValueError, match="no such slot"):
        lease.acquire(99)
    assert lease.busy is False


def test_shared_lease_service_backs_onto_the_default_gate():
    # Decomposition safety property: old hold() callers (queue/agent) and new
    # lease() callers must serialise on the SAME lock in one process.
    service = lease_service()
    assert service.gate is default_gate()
    assert lease_service() is service


def test_distributed_backend_is_honest_until_phase_6(monkeypatch):
    monkeypatch.setenv("FITME_SLOT_BACKEND", "redis")
    assert slot_backend_name() == "redis"
    with pytest.raises(ValueError, match="not implemented yet"):
        lease_service()
