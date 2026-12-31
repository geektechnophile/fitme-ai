"""Sequential slot locking for the 8 GB VRAM budget (NFR-01, HLD §4/§6, Slot 0).

Slots 0–7 are the pipeline's memory stages:

    0  orchestrator LLM   (must be off the card before any of 1–7 starts)
    1  pose QC            2  segmentation        3  body fit / avatar build
    4  photo build        5  walk bake           6  walk render / studio render
    7  video assembly

One gate, one GPU stage at a time — the queue and the agent share it, so a queued Blender
job and an agent stage can never hold the card together. Before any GPU slot is acquired
the gate fires the LLM hand-off (`keep_alive=0`: the model is evicted, Slot 0 releases).
Each hold records a peak sample (nvidia-smi on the target PC, zero on a CPU-only box) and
lets the stage go, so `peak_report()` answers "did the 8 GB ceiling hold?" per slot.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

SLOTS = {0: "orchestrator_llm", 1: "pose_qc", 2: "segmentation", 3: "body_fit",
         4: "photo_build", 5: "walk_bake", 6: "walk_render", 7: "video_assemble"}
GPU_SLOTS = frozenset(range(1, 8))
CEILING_MB = 8192  # the whole machine's VRAM budget, all slots combined

# which slot a worker template occupies (standalone jobs, outside the agent)
TEMPLATE_SLOT = {"avatar_build": 3, "outfit_fit": 3, "garment_validate": 4,
                 "walk_bake": 5, "walk_render": 6, "studio_render": 6}


def probe_vram_mb() -> float:
    """Whole-card VRAM in use, in MB — the number that must stay under 8 GB.

    nvidia-smi sees child processes too, which matters: the workers are subprocesses.
    On a CPU-only machine this is simply 0.
    """
    smi = shutil.which("nvidia-smi")
    if not smi:
        return 0.0
    try:
        run = subprocess.run([smi, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10)
        if run.returncode == 0:
            return max(float(line.strip()) for line in run.stdout.splitlines() if line.strip())
    except Exception:
        pass
    return 0.0


def probe_ram_mb() -> float:
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, _, rest = line.partition(":")
                info[key] = int(rest.strip().split()[0])
        return round((info["MemTotal"] - info["MemAvailable"]) / 1024, 1)
    except Exception:
        return 0.0


class SlotGate:
    """One lock across every GPU stage. Tests inject their own sampler and hand-off."""

    def __init__(self, unload_llm=None, sampler=None):
        self._lock = threading.RLock()
        self._busy = False
        self.unload_llm = unload_llm
        self.sampler = sampler or (lambda: (probe_vram_mb(), probe_ram_mb()))
        self.held: tuple[int, ...] | None = None
        self.holds: list[dict] = []      # every hold, with its peaks
        self.peaks: dict[int, dict] = {}  # slot -> worst vram/ram seen while it was held

    @contextmanager
    def hold(self, *slots: int):
        slots = tuple(slots)
        for s in slots:
            if s not in SLOTS:
                raise ValueError(f"no such slot {s}")
        with self._lock:  # sequential: another stage waits here (NFR-01)
            if any(s in GPU_SLOTS for s in slots) and self.unload_llm:
                self.unload_llm()  # Slot 0 hands off: the LLM is evicted first
            before = self.sampler()
            self.held = slots
            self._busy = True
            entry = {"slots": list(slots), "started": time.time(),
                     "vram_before_mb": before[0], "ram_before_mb": before[1]}
            try:
                yield entry
            finally:
                after = self.sampler()
                entry.update(seconds=round(time.time() - entry["started"], 2),
                             vram_peak_mb = max(before[0], after[0]),
                             ram_peak_mb = max(before[1], after[1]))
                self.holds.append(entry)
                for s in slots:
                    worst = self.peaks.get(s, {"vram_peak_mb": 0.0, "ram_peak_mb": 0.0})
                    self.peaks[s] = {"vram_peak_mb": max(worst["vram_peak_mb"],
                                                         entry["vram_peak_mb"]),
                                     "ram_peak_mb": max(worst["ram_peak_mb"],
                                                        entry["ram_peak_mb"])}
                self.held = None
                self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    def peak_report(self) -> dict:
        """The 8 GB verdict: worst VRAM seen on the card while any slot was held."""
        worst = max((p["vram_peak_mb"] for p in self.peaks.values()), default=0.0)
        return {"ceiling_mb": CEILING_MB, "vram_peak_mb": worst,
                "within_budget": worst <= CEILING_MB,
                "slots": {SLOTS[s]: self.peaks.get(s, {}) for s in sorted(self.peaks)}}


_default: SlotGate | None = None
_default_lock = threading.Lock()


def default_gate() -> SlotGate:
    """The process-wide gate the queue and the agent share."""
    global _default
    with _default_lock:
        if _default is None:
            def unload():
                from fitme.agent.llm import LLM

                LLM().unload()
            _default = SlotGate(unload_llm=unload)
        return _default


# ---------------------------------------------------------------------------
# Lease interface (decomposition Phase 3).
#
# SlotGate above is the in-process implementation; everything new should talk to
# SlotLease instead. The interface is deliberately tiny — lease(*slots) as a
# context manager, or acquire()/release() via a LeaseHandle — because the
# distributed backend (Phase 6, with the jobs service) must be able to offer
# exactly the same surface over a TTL/heartbeat lease store. Until then the
# only backend is in-process, backed by the very same default_gate() singleton
# the queue and the agent already share, so mixing hold() and lease() callers
# in one process still serialises on one lock.
# ---------------------------------------------------------------------------

class LeaseBackend:
    """Backend contract: hold(*slots) -> context manager yielding the lease entry."""

    def hold(self, *slots: int):  # pragma: no cover - interface
        raise NotImplementedError

    @property
    def busy(self) -> bool:  # pragma: no cover - interface
        return False

    def peak_report(self) -> dict:  # pragma: no cover - interface
        return {}


class InProcessLeaseBackend(LeaseBackend):
    """The current behaviour: one threading.RLock per process (see SlotGate)."""

    def __init__(self, gate: SlotGate | None = None, unload_llm=None, sampler=None):
        self.gate = gate if gate is not None else SlotGate(unload_llm=unload_llm, sampler=sampler)

    def hold(self, *slots: int):
        return self.gate.hold(*slots)

    @property
    def busy(self) -> bool:
        return self.gate.busy

    def peak_report(self) -> dict:
        return self.gate.peak_report()


class LeaseHandle:
    """An acquired lease. release() is idempotent; also usable as a context manager.

    With the in-process backend the release must happen in the acquiring thread
    (threading.RLock ownership) — the context-manager form guarantees that.
    """

    def __init__(self, lease: "SlotLease", slots: tuple[int, ...]):
        self.lease = lease
        self.slots = slots
        self.entry: dict | None = None
        self._stack = ExitStack()
        self._released = False

    def release(self) -> None:
        if not self._released:
            self._released = True
            self._stack.close()

    @property
    def released(self) -> bool:
        return self._released

    def __enter__(self) -> "LeaseHandle":
        return self

    def __exit__(self, *exc) -> bool:
        self.release()
        return False


class SlotLease:
    """Process-wide slot leasing facade over a LeaseBackend (see module notes)."""

    def __init__(self, backend: LeaseBackend | None = None):
        self.backend = backend if backend is not None else InProcessLeaseBackend()

    @contextmanager
    def lease(self, *slots: int):
        with self.backend.hold(*slots) as entry:
            yield entry

    def hold(self, *slots: int):
        """Alias for lease(), so a SlotLease can stand in for a SlotGate."""
        return self.lease(*slots)

    def acquire(self, *slots: int) -> LeaseHandle:
        handle = LeaseHandle(self, tuple(slots))
        handle.entry = handle._stack.enter_context(self.backend.hold(*slots))
        return handle

    @property
    def busy(self) -> bool:
        return self.backend.busy

    def peak_report(self) -> dict:
        return self.backend.peak_report()

    @property
    def gate(self) -> SlotGate | None:
        """The backing gate, when the backend has one (in-process only)."""
        return getattr(self.backend, "gate", None)



class FileLeaseBackend(LeaseBackend):
    """Cross-process lease via flock on a shared volume (single host only).

    The lock file lives on the shared data volume, so the API, jobs runner and
    orchestrator processes on one host serialise against each other — the
    kernel releases the lock if a holder dies, which is exactly the failure
    mode a TTL lease exists for. NOT safe over NFS or across hosts (flock
    semantics vary); multi-host needs a real lease store (Postgres/Redis),
    which is the documented Phase 6 follow-up, not something to fake here.
    Peak recording still happens through the wrapped in-process gate.
    """

    def __init__(self, lease_dir, gate: SlotGate | None = None, unload_llm=None, sampler=None):
        self.dir = Path(lease_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.gate = gate if gate is not None else SlotGate(unload_llm=unload_llm, sampler=sampler)
        self.lock_path = self.dir / "slots.lock"
        self.lease_path = self.dir / "lease.json"

    @property
    def busy(self) -> bool:
        return self.gate.busy

    def peak_report(self) -> dict:
        return self.gate.peak_report()

    @contextmanager
    def hold(self, *slots: int):
        import fcntl

        lock_file = self.lock_path.open("a+")
        acquired = False
        try:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            acquired = True
            try:
                self.lease_path.write_text(json.dumps(
                    {"slots": list(slots), "pid": os.getpid(),
                     "acquired_at": time.time()}) + "\n", encoding="utf-8")
            except OSError:
                pass
            with self.gate.hold(*slots) as entry:
                yield entry
        finally:
            if acquired:
                try:
                    self.lease_path.unlink(missing_ok=True)
                except OSError:
                    pass
                try:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            lock_file.close()


def slot_backend_name() -> str:
    return os.environ.get("FITME_SLOT_BACKEND", "inprocess").strip().lower() or "inprocess"


_default_lease: SlotLease | None = None


def lease_service() -> SlotLease:
    """The shared lease service for this process (backend from FITME_SLOT_BACKEND)."""
    global _default_lease
    name = slot_backend_name()
    if name not in ("inprocess", "file"):
        raise ValueError(
            f"slot backend {name!r} is not implemented: supported backends are "
            "'inprocess' (default) and 'file' (flock on a shared volume, "
            "single host). Multi-host lease stores are a documented follow-up.")
    # default_gate() takes _default_lock itself, so resolve the gate BEFORE
    # taking it here — calling it inside would self-deadlock on the plain Lock.
    gate = default_gate()
    with _default_lock:
        if _default_lease is None:
            if name == "file":
                backend: LeaseBackend = FileLeaseBackend(
                    os.environ.get("FITME_SLOT_LEASE_DIR", ".fitme-slots"), gate=gate)
            else:
                backend = InProcessLeaseBackend(gate=gate)
            _default_lease = SlotLease(backend)
        return _default_lease


def _reset_lease_service() -> None:
    """Test hook: forget the shared lease service (never touches the gate itself)."""
    global _default_lease
    with _default_lock:
        _default_lease = None
