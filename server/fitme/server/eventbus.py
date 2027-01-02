"""Process-local canonical event bus (unified gateway Phase 1).

One publish/subscribe spine for the merged backend: the avatar WebSocket
loop, the agent machine's job sink and the graph orchestrator all publish
`fitme.contracts.events.CanonicalEvent`s here; `/v1/events` (SSE) and any
in-process consumer subscribe with optional type/session/job filters.

Semantics are deliberately boring and bounded (enterprise ops hygiene):
- thread-safe fan-out; a slow subscriber never blocks a publisher — its
  queue drops the oldest event rather than growing without bound;
- a bounded replay history (last N events) so a briefly-disconnected SSE
  client can resync from `snapshot()` instead of losing the run;
- publishing is observational only: exceptions are swallowed by callers'
  contract, and this module never raises into a producer.

Topology note (honest limitation): the bus is in-process. In the default
merged topology everything shares one process, so the stream is complete.
In the split topology the jobs runner is a separate process — its events
remain authoritative in `jobs.db` (per-job SSE still works there); the bus
carries only what the serving process itself emitted. Federating the bus
over the shared DB/queue is a documented follow-up, not faked here.
"""

from __future__ import annotations

import queue
import threading
from collections import deque
from typing import Iterable

from fitme.contracts.events import CanonicalEvent

_DEFAULT_HISTORY = 200
_DEFAULT_QUEUE = 512


class Subscription:
    """One subscriber's bounded view of the bus."""

    def __init__(self, bus: "EventBus", types: set[str] | None,
                 session_id: str | None, job_id: str | None, maxsize: int) -> None:
        self._bus = bus
        self.types = types
        self.session_id = session_id
        self.job_id = job_id
        self._queue: queue.Queue[CanonicalEvent] = queue.Queue(maxsize=maxsize)
        self._closed = False

    def _offer(self, event: CanonicalEvent) -> None:
        if self._closed or not event.matches(types=self.types,
                                             session_id=self.session_id,
                                             job_id=self.job_id):
            return
        try:
            self._queue.put_nowait(event)
        except queue.Full:
            try:  # drop-oldest: liveness of the stream beats completeness
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(event)
            except queue.Full:
                pass

    def get(self, timeout: float | None = None) -> CanonicalEvent | None:
        try:
            return self._queue.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        self._closed = True
        self._bus._remove(self)

    def __enter__(self) -> "Subscription":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class EventBus:
    def __init__(self, history: int = _DEFAULT_HISTORY, subscriber_queue: int = _DEFAULT_QUEUE) -> None:
        self._lock = threading.Lock()
        self._history: deque[CanonicalEvent] = deque(maxlen=history)
        self._subscribers: set[Subscription] = set()
        self._subscriber_queue = subscriber_queue

    def publish(self, event: CanonicalEvent) -> None:
        with self._lock:
            self._history.append(event)
            subscribers = list(self._subscribers)
        for sub in subscribers:
            sub._offer(event)

    def subscribe(self, *, types: Iterable[str] | None = None,
                  session_id: str | None = None,
                  job_id: str | None = None) -> Subscription:
        sub = Subscription(self, set(types) if types else None,
                           session_id, job_id, self._subscriber_queue)
        with self._lock:
            self._subscribers.add(sub)
        try:
            from fitme.contracts.trace import emit as _trace_emit
            _trace_emit('sse', 'subscribe', step='sse_connect', status='started',
                        job_id=job_id, metrics={'subscribers': len(self._subscribers),
                                                 'types': sorted(types) if types else []})
        except Exception:
            pass
        return sub

    def snapshot(self, *, types: Iterable[str] | None = None,
                 session_id: str | None = None,
                 job_id: str | None = None) -> list[CanonicalEvent]:
        """Replay buffer (oldest first), optionally filtered like a subscription."""
        wanted = set(types) if types else None
        with self._lock:
            return [e for e in self._history
                    if e.matches(types=wanted, session_id=session_id, job_id=job_id)]

    def _remove(self, sub: Subscription) -> None:
        with self._lock:
            self._subscribers.discard(sub)
        try:
            from fitme.contracts.trace import emit as _trace_emit
            _trace_emit('sse', 'unsubscribe', step='sse_disconnect', status='passed',
                        job_id=getattr(sub, 'job_id', None),
                        metrics={'subscribers': len(self._subscribers)})
        except Exception:
            pass

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)


_BUS: EventBus | None = None
_BUS_LOCK = threading.Lock()


def get_bus() -> EventBus:
    """The process-wide bus (merged topology: one backend, one stream)."""
    global _BUS
    if _BUS is None:
        with _BUS_LOCK:
            if _BUS is None:
                _BUS = EventBus()
    return _BUS


def reset_bus() -> EventBus:
    """Test seam: swap in a fresh process bus."""
    global _BUS
    with _BUS_LOCK:
        _BUS = EventBus()
    return _BUS
