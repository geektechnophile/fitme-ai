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
CEILING_MB = 8192  # the whole card's VRAM (RTX 4070 8 GB), all slots combined
USABLE_BUDGET_MB = 7400  # broker budget: usable cap kept below the card ceiling

# Estimated peak VRAM per slot (MB) — the broker's planning numbers. The
# profile report (fitme.agent profile) replaces these with measured peaks
# on the target PC; until then they only drive eviction/wait decisions.
SLOT_ESTIMATES_MB = {0: 5500, 1: 1200, 2: 1800, 3: 1500,
                     4: 2500, 5: 3500, 6: 4500, 7: 1200}


def usable_budget_mb() -> float:
    """Broker budget in MB: FITME_VRAM_BUDGET_MB or the 7400 MB usable cap."""
    try:
        return float(os.environ.get("FITME_VRAM_BUDGET_MB") or USABLE_BUDGET_MB)
    except ValueError:
        return float(USABLE_BUDGET_MB)


def estimate_mb(slots) -> float:
    """Planned VRAM (MB) for a set of slots, from SLOT_ESTIMATES_MB."""
    return float(sum(SLOT_ESTIMATES_MB.get(int(slot), 0) for slot in slots))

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


def probe_vram_free_mb() -> float:
    """Free VRAM in MB (first GPU via nvidia-smi); 0.0 when unavailable."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return 0.0
    try:
        run = subprocess.run([smi, "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5)
        if run.returncode == 0:
            vals = [float(line.strip()) for line in run.stdout.splitlines() if line.strip()]
            return vals[0] if vals else 0.0
    except Exception:
        pass
    return 0.0


class GpuLeaseManager:
    """VRAM-aware lease broker (integration layer).

    The slot gate serialises *our* stages; this broker additionally arbitrates
    VRAM against residents the gate doesn't own — chiefly Ollama holding
    4–6 GB. Before any GPU lease is granted it (1) evicts the LLM
    (`keep_alive=0` hand-off via the injected callback), then (2) polls free
    VRAM (nvidia-smi) until the stage's estimated footprint fits under the
    usable budget or the wait budget expires, recording an honest warning
    when it still doesn't. Estimates are planning numbers; measured peaks
    still land in SlotGate.holds/peak_report. CPU-only boxes (free probe 0)
    skip waiting entirely.
    """

    def __init__(self, evict_llm=None, budget_mb=None, free_probe=None,
                 wait_s: float | None = None, poll_s: float = 0.25):
        self.evict_llm = evict_llm
        self.budget_mb = budget_mb
        self.free_probe = free_probe or probe_vram_free_mb
        if wait_s is None:
            try:
                wait_s = float(os.environ.get("FITME_VRAM_WAIT_S") or 10.0)
            except ValueError:
                wait_s = 10.0
        self.wait_s = max(0.0, float(wait_s))
        self.poll_s = max(0.01, float(poll_s))
        from collections import deque
        self.history: deque = deque(maxlen=200)
        self._lock = threading.Lock()
        self._active: dict | None = None

    def budget(self) -> float:
        return float(self.budget_mb) if self.budget_mb else usable_budget_mb()

    @property
    def active(self) -> dict | None:
        return self._active

    def acquire(self, slots) -> dict:
        slots = tuple(int(s) for s in slots)
        gpu = any(s in GPU_SLOTS for s in slots)
        est = estimate_mb(slots) if gpu else 0.0
        rec: dict = {"slots": list(slots), "est_mb": est,
                     "budget_mb": self.budget(), "gpu": gpu}
        if gpu:
            free = float(self.free_probe() or 0.0)
            rec["free_before_mb"] = free
            if self.evict_llm is not None:
                try:
                    self.evict_llm()  # Slot 0 hands off: LLM evicted first
                    rec["evicted_llm"] = True
                except Exception as e:  # eviction is best-effort, recorded honestly
                    rec["evict_error"] = f"{type(e).__name__}: {e}"
            waited = 0.0
            if free > 0:
                while free < est and waited < self.wait_s:
                    time.sleep(self.poll_s)
                    waited += self.poll_s
                    free = float(self.free_probe() or 0.0)
            rec["free_after_mb"] = free
            rec["waited_s"] = round(waited, 2)
            if free > 0 and free < est:
                rec["warning"] = (f"free VRAM {free:.0f} MB < estimated {est:.0f} MB "
                                  f"after LLM eviction wait ({waited:.1f}s)")
        with self._lock:
            self.history.append(rec)
            self._active = rec
        try:
            from fitme.contracts.trace import emit as _trace_emit
            _trace_emit('vram_broker', 'slot_acquire', step='vram_lease',
                        status='held' if rec.get('warning') else 'passed',
                        level='WARN' if rec.get('warning') else 'INFO',
                        metrics={'slots': rec['slots'], 'est_mb': rec['est_mb'],
                                 'budget_mb': rec['budget_mb'],
                                 'free_before_mb': rec.get('free_before_mb'),
                                 'free_after_mb': rec.get('free_after_mb'),
                                 'waited_s': rec.get('waited_s'),
                                 'evicted_llm': rec.get('evicted_llm', False),
                                 'warning': rec.get('warning')})
        except Exception:
            pass
        return rec

    def release(self, rec: dict | None = None) -> None:
        with self._lock:
            if rec is None or self._active is rec:
                self._active = None
        try:
            from fitme.contracts.trace import emit as _trace_emit
            _trace_emit('vram_broker', 'slot_release', step='vram_release', status='passed',
                        metrics={'slots': (rec or {}).get('slots')})
        except Exception:
            pass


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

    def __init__(self, unload_llm=None, sampler=None, vram_broker=None):
        self._lock = threading.RLock()
        self._busy = False
        self.unload_llm = unload_llm
        # VRAM broker: evicts the LLM + waits for headroom before GPU leases.
        # Injected unload_llm doubles as the eviction callback (one hand-off).
        self.vram = vram_broker or GpuLeaseManager(evict_llm=unload_llm)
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
            lease = self.vram.acquire(slots)  # evict LLM + wait for VRAM headroom
            before = self.sampler()
            self.held = slots
            self._busy = True
            entry = {"slots": list(slots), "started": time.time(),
                     "vram_before_mb": before[0], "ram_before_mb": before[1],
                     "vram_lease": lease}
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
                self.vram.release(lease)
                self.held = None
                self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    def peak_report(self) -> dict:
        """The 8 GB verdict: worst VRAM seen on the card while any slot was held."""
        worst = max((p["vram_peak_mb"] for p in self.peaks.values()), default=0.0)
        return {"ceiling_mb": CEILING_MB, "vram_budget_mb": usable_budget_mb(),
                "vram_peak_mb": worst,
                "within_budget": worst <= CEILING_MB,
                "within_usable_budget": worst <= usable_budget_mb(),
                "vram_leases": list(self.vram.history)[-20:],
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
