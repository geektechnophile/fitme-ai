"""Phase 6: the flock file lease backend (cross-process, single host)."""

import json
import threading

import pytest

from fitme.agent.slots import (FileLeaseBackend, SlotGate, _reset_lease_service,
                               default_gate, lease_service)


@pytest.fixture(autouse=True)
def _fresh_lease_service(monkeypatch):
    monkeypatch.delenv("FITME_SLOT_BACKEND", raising=False)
    monkeypatch.delenv("FITME_SLOT_LEASE_DIR", raising=False)
    _reset_lease_service()
    yield
    _reset_lease_service()


def _backend(path):
    return FileLeaseBackend(path, gate=SlotGate(sampler=lambda: (0.0, 0.0)))


def test_file_backend_blocks_until_the_holder_releases(tmp_path):
    lease_dir = tmp_path / "slots"
    first, second = _backend(lease_dir), _backend(lease_dir)
    acquired = threading.Event()

    def grab():
        with second.hold(3):
            acquired.set()

    with first.hold(3):
        held = json.loads((lease_dir / "lease.json").read_text())
        assert held["slots"] == [3] and held["pid"]
        waiter = threading.Thread(target=grab, daemon=True)
        waiter.start()
        assert not acquired.wait(0.3)  # flock serialises the two backends
    assert acquired.wait(5)
    waiter.join(5)
    assert not waiter.is_alive()
    assert not (lease_dir / "lease.json").exists()


def test_lease_service_file_backend_uses_the_shared_gate(tmp_path, monkeypatch):
    monkeypatch.setenv("FITME_SLOT_BACKEND", "file")
    monkeypatch.setenv("FITME_SLOT_LEASE_DIR", str(tmp_path / "slots"))
    service = lease_service()
    assert isinstance(service.backend, FileLeaseBackend)
    assert service.gate is default_gate()  # peaks/busy still land on the shared gate
    with service.lease(5):
        assert service.busy is True
    assert service.busy is False


def test_unknown_backend_is_refused(monkeypatch):
    monkeypatch.setenv("FITME_SLOT_BACKEND", "redis")
    with pytest.raises(ValueError, match="not implemented"):
        lease_service()
