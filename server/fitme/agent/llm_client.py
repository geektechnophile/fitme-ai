"""The ONE Ollama gateway for the unified backend (unification).

Before: two divergent Ollama stacks — `agent/llm.py` (advisor, /api/generate,
keep_alive=0, 30s) and `edna/rag_agent.py` (persona chat, /api/chat, 120s,
no keep_alive) — with different timeouts, models and failure handling, so
an Ollama outage burned two serial timeout cycles (Edna advisor, then LLM
advisor) before Rules ever ran.

Now both call sites go through `SharedLLMClient`:
- one endpoint/model resolution (`FITME_LLM_URL`/`OLLAMA_HOST`,
  `FITME_LLM_MODEL`/`OLLAMA_MODEL`),
- one transport seam (`transport(method, url, payload) -> dict`, injectable
  for tests exactly as `LLM(transport=...)` always was),
- `keep_alive=0` on every call (the model never sits on the GPU),
- one circuit breaker (3 failures -> 30s open -> half-open probe): callers
  fail fast to their deterministic fallback in milliseconds instead of
  stacking timeouts,
- structured JSON via Ollama `format=<pydantic schema>` (`chat_json`),
- failure/circuit telemetry as component-tagged structured log lines.

Edna (persona + RAG) and the LLM advisor now differ only in whether RAG
context is injected into the messages — the client code is one.
"""

from __future__ import annotations

import json
import os
import threading
import time
import urllib.request
from typing import Any, Callable

from fitme.agent.contracts import extract_json_obj
from fitme.edna.log import log_event


class CircuitOpenError(RuntimeError):
    """The Ollama circuit is open; callers should use their fallback now."""


def resolve_endpoint() -> str:
    raw = os.environ.get("FITME_LLM_URL") or os.environ.get("OLLAMA_HOST") \
        or "http://127.0.0.1:11434"
    raw = raw.strip()
    return raw if "://" in raw else f"http://{raw}"


def resolve_model(default: str = "qwen2.5:7b-instruct") -> str:
    return (os.environ.get("FITME_LLM_MODEL") or os.environ.get("OLLAMA_MODEL")
            or default).strip()


class CircuitBreaker:
    """3 consecutive failures open the circuit for a cooldown; then exactly
    one half-open probe is allowed through. Success closes it again.
    `clock` is injectable for tests."""

    def __init__(self, threshold: int = 3, cooldown_s: float = 30.0,
                 clock: Callable[[], float] = time.monotonic):
        self.threshold = max(1, int(threshold))
        self.cooldown_s = float(cooldown_s)
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_at: float | None = None
        self._probing = False

    def state(self) -> str:
        with self._lock:
            if self._opened_at is None:
                return "closed"
            if self._clock() - self._opened_at >= self.cooldown_s:
                return "half_open"
            return "open"

    def is_open(self) -> bool:
        return self.state() == "open"

    def allow(self) -> bool:
        with self._lock:
            if self._opened_at is None:
                return True
            if self._clock() - self._opened_at >= self.cooldown_s \
                    and not self._probing:
                self._probing = True
                return True
            return False

    def reset(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None
            self._probing = False

    def record_success(self) -> None:
        with self._lock:
            was_open = self._opened_at is not None
            self._failures = 0
            self._opened_at = None
            self._probing = False
        if was_open:
            log_event("fitme-ai", "llm.circuit", state="closed")

    def record_failure(self) -> None:
        opened = False
        with self._lock:
            self._failures += 1
            self._probing = False
            if self._failures >= self.threshold and self._opened_at is None:
                self._opened_at = self._clock()
                opened = True
            elif self._opened_at is not None:
                self._opened_at = self._clock()  # failed probe: restart cooldown
        if opened:
            log_event("fitme-ai", "llm.circuit", state="open",
                      failures=self._failures, cooldown_s=self.cooldown_s)


_BREAKER = CircuitBreaker(
    threshold=int(os.environ.get("FITME_LLM_CIRCUIT_THRESHOLD", "3")),
    cooldown_s=float(os.environ.get("FITME_LLM_CIRCUIT_COOLDOWN_S", "30")))


def _num_ctx() -> int:
    """Bounded context window (VRAM safety): FITME_LLM_NUM_CTX, default 4096."""
    try:
        return max(256, int(os.environ.get("FITME_LLM_NUM_CTX") or 4096))
    except ValueError:
        return 4096


class SharedLLMClient:
    """Ollama chat/generate with breaker, keep_alive=0 and structured JSON.

    `transport(method, url, payload) -> dict` replaces the HTTP layer in
    tests (the seam `LLM(transport=...)` has always exposed); the default
    transport is urllib with the per-call timeout.
    """

    def __init__(self, model: str | None = None, endpoint: str | None = None,
                 transport: Callable | None = None,
                 breaker: CircuitBreaker | None = None,
                 default_timeout: float = 30.0):
        self.model = (model or resolve_model()).strip()
        self.endpoint = (endpoint or resolve_endpoint()).rstrip("/")
        self._transport = transport
        self.breaker = breaker or _BREAKER
        self._timeout = float(default_timeout)
        self._tags_cache: tuple[bool, float] | None = None

    # -- transport ------------------------------------------------------------

    def _http(self, method: str, url: str, payload: dict | None,
              timeout: float) -> dict:
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(
            url, data=data, method=method,
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode() or "{}")

    def request(self, method: str, path: str, payload: dict | None,
                timeout: float | None = None) -> dict:
        """One breaker-guarded Ollama call. Raises CircuitOpenError fast when
        open; transport errors are recorded and re-raised."""
        if not self.breaker.allow():
            raise CircuitOpenError(
                f"Ollama circuit open for {self.endpoint} "
                f"(cooldown {self.breaker.cooldown_s}s) — use fallback")
        url = f"{self.endpoint}{path}"
        try:
            if self._transport is not None:
                resp = self._transport(method, url, payload)
            else:
                resp = self._http(method, url, payload,
                                  timeout or self._timeout)
        except Exception as e:
            self.breaker.record_failure()
            log_event("fitme-ai", "llm.call", ok=False, method=method, path=path,
                      error=f"{type(e).__name__}: {e}")
            raise
        self.breaker.record_success()
        return resp or {}

    # -- probes / lifecycle -----------------------------------------------------

    def available(self) -> bool:
        """Model present? Instant False while the circuit is open; otherwise
        a live /api/tags probe cached for 5s per client instance."""
        if self.breaker.is_open():
            return False
        now = time.monotonic()
        if self._tags_cache is not None and now - self._tags_cache[1] < 5.0:
            return self._tags_cache[0]
        try:
            tags = self.request("GET", "/api/tags", None, timeout=5.0)
        except Exception:
            result = False
        else:
            names = [m.get("name", "") for m in tags.get("models", [])]
            result = any(self.model.split(":")[0] in n for n in names) \
                or bool(names)
        self._tags_cache = (result, now)
        return result

    def unload(self, model: str | None = None) -> None:
        """Evict the model (keep_alive=0 generate of nothing). Best-effort and
        breaker-neutral: the slot gate fires this before GPU work and it must
        never fail (or pollute failure accounting)."""
        payload = {"model": model or self.model, "prompt": "",
                   "keep_alive": 0, "stream": False}
        try:
            if self._transport is not None:
                self._transport("POST", f"{self.endpoint}/api/generate", payload)
            else:
                self._http("POST", f"{self.endpoint}/api/generate", payload,
                           timeout=10.0)
        except Exception:
            pass  # already gone / never loaded — the gate must not fail

    # -- calls --------------------------------------------------------------------

    def chat(self, messages: list[dict], *, model: str | None = None,
             timeout: float | None = None, temperature: float | None = None,
             format_schema: dict | None = None) -> str:
        payload: dict[str, Any] = {
            "model": model or self.model, "messages": messages,
            "stream": False, "keep_alive": 0}
        # Bounded context (VRAM safety): num_ctx capped via FITME_LLM_NUM_CTX
        # (default 4096) so the Slot-0 KV cache footprint is predictable on
        # the 8 GB card; the VRAM broker evicts (keep_alive=0) before GPU work.
        options: dict[str, Any] = {"num_ctx": _num_ctx()}
        if temperature is not None:
            options["temperature"] = temperature
        payload["options"] = options
        if format_schema is not None:
            payload["format"] = format_schema
        resp = self.request("POST", "/api/chat", payload, timeout=timeout)
        return str((resp.get("message") or {}).get("content", ""))

    def generate(self, prompt: str, *, model: str | None = None,
                 format_json: bool = False,
                 format_schema: dict | None = None,
                 timeout: float | None = None) -> str:
        payload: dict[str, Any] = {
            "model": model or self.model, "prompt": prompt,
            "keep_alive": 0, "stream": False,
            "options": {"num_ctx": _num_ctx()}}
        if format_schema is not None:
            payload["format"] = format_schema
        elif format_json:
            payload["format"] = "json"
        resp = self.request("POST", "/api/generate", payload, timeout=timeout)
        return str(resp.get("response", ""))

    def generate_json(self, prompt: str, schema: type, **kw) -> Any:
        """Generate with Ollama structured output (`format=<schema>`),
        validated into the pydantic model; ValueError when unusable."""
        text = self.generate(prompt, format_schema=schema.model_json_schema(), **kw)
        data = extract_json_obj(text)
        if data is None:
            raise ValueError(f"no JSON object in Ollama reply: {text[:120]!r}")
        return schema.model_validate(data)

    def chat_json(self, messages: list[dict], schema: type, **kw) -> Any:
        """Chat with Ollama structured output (`format=<schema>`), validated
        into the pydantic model. Raises ValueError on unusable output."""
        text = self.chat(messages, format_schema=schema.model_json_schema(), **kw)
        data = extract_json_obj(text)
        if data is None:
            raise ValueError(f"no JSON object in Ollama reply: {text[:120]!r}")
        return schema.model_validate(data)


def get_llm_client(**kw) -> SharedLLMClient:
    """A client sharing the process-wide circuit breaker. Construction is
    I/O-free (env resolved per instance), so callers may build freely."""
    return SharedLLMClient(**kw)
