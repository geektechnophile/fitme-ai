"""Edna MCP connector: fitme's persistent client to the Edna garment service.

Implements the connector pattern from `~/ai-space/Edna/mcp_server/examples/
edna_connector.py` (Phase 1 on the Edna side is already deployed: MCP server
on port 8766, token in Edna's `.env`):

    edna = EdnaConnector()                            # once, at startup
    edna.start()                                      # session + heartbeat task
    async for text in edna.chat_stream(question, history): ...
    hits = await edna.call("search_corpus", {"query": "hoodie GSM", "top_k": 5})

The connector runs `fitme.edna.EdnaService` in-process on its own
event-loop thread so the synchronous agent can use it without ceremony.
(The former remote-MCP session machinery now lives in
`fitme.agent.edna_remote` as an optional adapter.) A heartbeat task pings
the corpus DB every `interval` seconds (default 30): it tracks health for
`available()`; a transient failure clears the flag and the next call
recovers on its own — the calling agent never restarts.

How fitme uses it (availability is always optional — see fallback chain):

* **Agent advisor** (`EdnaAdvisor`, first choice in `llm.pick()` when
  `FITME_EDNA_ENABLED=1`): stage faults are asked to Edna for one bounded
  decision, clamped by the same `decide()`/`clamp_fix()` allowlist the Ollama
  advisor uses. Edna advises; the deterministic rules still bound every fix.
* **Fashion gate advisory** (`FITME_EDNA_ADVISORY=1`): after the deterministic
  fashion-designer verdict, Edna is asked for stitching/construction advice on
  the faults; the answer is attached to `fashion_check.json` as `edna_advice`.
  It never changes the publish verdict.

Configuration (`.env`, see `.env.example`): `SUPABASE_DB_URL`
(in-process corpus), `EDNA_MCP_URL`
(default `http://localhost:8766/mcp`; in Docker use
`http://host.docker.internal:8766/mcp`), `EDNA_MCP_TOKEN`,
`FITME_EDNA_ENABLED=1`, `SUPABASE_DB_URL`.

Unified backend (2026-12-31, docs/architecture/unified-architecture.md): Edna's brain is
vendored into fitme (`fitme.edna`) and internal paths call it
in-process only — one transport to secure, patch and test. The remote
MCP client survives as an optional adapter (`fitme.agent.edna_remote`,
CLI --remote) for external interop checks. Dependencies are the
optional `edna` extra (`mcp` for the adapter / MCP serving,
`psycopg2-binary` for the corpus DB); BGE-M3
embeddings are the opt-in `edna-embed` extra and degrade to keyword
retrieval when absent. Without either, everything degrades to the
existing Ollama/Rules advisor and nothing in generation blocks or fails
because of it.

CLI (the Phase 4 verification): `python -m fitme.agent.edna [--check]`
prints health + tools; `--agent` opens interactive streamed chat;
`--call TOOL JSON` makes one direct tool call.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import threading
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Callable

from fitme.edna.log import log_event

DEFAULT_URL = "http://localhost:8766/mcp"


def edna_enabled() -> bool:
    return os.environ.get("FITME_EDNA_ENABLED", "").strip().lower() in ("1", "true", "yes")


def edna_url() -> str:
    return (os.environ.get("EDNA_MCP_URL") or os.environ.get("FITME_EDNA_URL") or DEFAULT_URL).strip()


def edna_token() -> str:
    return (os.environ.get("EDNA_MCP_TOKEN") or os.environ.get("FITME_EDNA_TOKEN") or "").strip()



class EdnaUnavailable(RuntimeError):
    """Edna could not be reached (or the call failed after one reconnect)."""


def _parse_result(result) -> Any:
    """MCP tool result → python value: structured content wins, then JSON text."""
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return structured
    texts = []
    for block in getattr(result, "content", []) or []:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            texts.append(text)
    if not texts:
        return None
    joined = "\n".join(texts)
    try:
        return json.loads(joined)
    except (ValueError, TypeError):
        return joined


def _as_text(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("text", "answer", "response", "content", "message"):
            if isinstance(value.get(key), str):
                return value[key]
        return json.dumps(value, ensure_ascii=False)
    return "" if value is None else str(value)


class EdnaConnector:
    """In-process Edna client (unified backend): same public interface the
    remote-MCP era had — start / call / chat_stream / tools / health /
    ping / heartbeat_loop / available / wait_healthy plus the synchronous
    bridges — so advisors, the stage validator and fashion advice are
    untouched. Calls run `fitme.edna.EdnaService` on this connector's own
    loop thread (blocking corpus/Ollama work on worker threads, bounded by
    the same per-call timeouts); backend failures surface as
    EdnaUnavailable. Remote MCP wire interop lives in
    `fitme.agent.edna_remote` (CLI --remote); internal paths never use it
    (unification: one transport to secure, patch and test)."""

    mode = "inprocess"

    def __init__(self, url: str | None = None, token: str | None = None,
                 service=None):
        self.url = (url or edna_url()).rstrip("/")
        self.token = token if token is not None else edna_token()
        self._service = service
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._healthy = threading.Event()
        self._closed = False
        self._started = False
        self._ready_event: asyncio.Event | None = None
        self._drop_event: asyncio.Event | None = None
        log_event("edna", "connector.mode", mode=self.mode)

    def _svc(self):
        """The in-process Edna service (lazy: importing fitme.edna stays
        cheap and never pulls psycopg2/sentence-transformers here)."""
        if self._service is None:
            from fitme.edna.service import EdnaService

            self._service = EdnaService()
        return self._service

    def subsystem_health(self) -> dict:
        """Cheap, non-blocking Edna status for /readyz: mode + configuration
        + cached heartbeat state. Never performs I/O."""
        return {"mode": self.mode, "available": bool(self.available()),
                "configured": self._svc().configured()}

    # -- async interface -----------------------------------------------------

    async def call(self, tool: str, args: dict | None = None, timeout: float = 60.0):
        """One in-process tool call, bounded by `timeout`; backend failures
        surface as EdnaUnavailable (the contract remote mode had)."""
        from fitme.edna.rag_agent import EdnaBackendUnavailable

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(self._svc().call_tool, tool, args or {}),
                timeout)
        except EdnaBackendUnavailable as e:
            # DB/backend down: clear cached health NOW so pick()/advisors
            # fail fast to Ollama/Rules on the next attempt instead of
            # paying a connect timeout per stage (SUPABASE failure mode).
            self._healthy.clear()
            raise EdnaUnavailable(str(e)) from e
        except TimeoutError:
            self._healthy.clear()
            raise EdnaUnavailable(
                f"timed out after {timeout}s calling edna tool {tool}") from None
        except ValueError as e:
            raise EdnaUnavailable(str(e)) from e

    async def tools(self, connect_timeout: float = 10.0) -> list[dict]:
        return await asyncio.to_thread(self._svc().tools)

    async def health(self) -> dict:
        started = time.time()
        try:
            info = await asyncio.to_thread(self._svc().health)
            return {"ok": True, "mode": "inprocess", "url": self.url,
                    "tools": info["tools"], "tool_count": len(info["tools"]),
                    "ms": round((time.time() - started) * 1000)}
        except Exception as e:
            return {"ok": False, "mode": "inprocess", "url": self.url,
                    "error": f"{type(e).__name__}: {e}"}

    async def ping(self) -> None:
        # Bounded: a hung DB connect must clear availability fast,
        # not stall the heartbeat (SUPABASE_DB_URL failure mode).
        await asyncio.wait_for(asyncio.to_thread(self._svc().ping), timeout=10.0)

    async def heartbeat_loop(self, interval: float = 30.0) -> None:
        """Ping the corpus DB every `interval`s; tracks cached availability
        for `available()` (30s cadence: fresh enough to notice a restart,
        cheap enough to leave on)."""
        while not self._closed:
            try:
                await self.ping()
                self._healthy.set()
                await asyncio.sleep(interval)
            except Exception:
                self._healthy.clear()
                # Retry a dead DB sooner than the healthy cadence so the
                # cached-unhealthy window (and recovery) stays ~5s.
                await asyncio.sleep(min(interval, 5.0))

    async def chat_stream(self, question: str, history: list | None = None) -> AsyncIterator[str]:
        """Ask Edna one question; yields the answer text (complete, as the
        remote tool did — the agent advisor consumes complete answers)."""
        result = await self.call("ask_edna", {"question": question}, timeout=45.0)
        yield _as_text(result)

    # -- loop lifecycle + synchronous bridges --------------------------------

    def _loop_main(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _loop_events(self):
        if self._ready_event is None:
            self._ready_event = asyncio.Event()
            self._drop_event = asyncio.Event()
        return self._ready_event, self._drop_event

    def start(self, heartbeat_seconds: float = 30.0) -> None:
        """Start the loop + heartbeat task (idempotent, once at startup)."""
        if self._started or self._closed:
            return
        self._started = True
        # Create the loop here, before the thread starts, so a bridge call can
        # never race the thread into submitting to a missing loop.
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop_main, name="edna-connector", daemon=True)
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self._bootstrap(heartbeat_seconds), self._loop)

    async def _bootstrap(self, heartbeat_seconds: float):
        self._loop_events()
        asyncio.create_task(self.heartbeat_loop(heartbeat_seconds))

    def _submit(self, coro, timeout: float | None):
        if self._loop is None:
            raise EdnaUnavailable("connector not started")
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout)
        except TimeoutError:
            self._healthy.clear()
            raise EdnaUnavailable(
                f"timed out after {timeout}s waiting for Edna at {self.url}") from None
        except Exception as e:
            self._healthy.clear()
            if isinstance(e, EdnaUnavailable):
                raise  # already carries a clean message; don't double-wrap
            if isinstance(e, BaseExceptionGroup) and len(e.exceptions) == 1:
                e = e.exceptions[0]
            raise EdnaUnavailable(f"{type(e).__name__}: {e}") from e

    def call_sync(self, tool: str, args: dict | None = None, timeout: float = 30.0):
        self.start()
        return self._submit(self.call(tool, args, timeout=timeout), timeout)

    def chat_sync(self, question: str, history: list | None = None, timeout: float = 120.0) -> str:
        self.start()

        async def collect():
            return "".join([chunk async for chunk in self.chat_stream(question, history or [])])

        return self._submit(collect(), timeout)

    def tools_sync(self, timeout: float = 10.0) -> list[dict]:
        self.start()
        return self._submit(self.tools(), timeout)

    def health_sync(self, timeout: float = 10.0) -> dict:
        self.start()
        return self._submit(self.health(), timeout)

    def available(self) -> bool:
        """Cached heartbeat health — never blocks."""
        return self._healthy.is_set()

    def wait_healthy(self, timeout: float = 3.0) -> bool:
        self.start()
        return self._healthy.wait(timeout)

    def chat(self, question: str, history: list | None = None, timeout: float = 120.0) -> str:
        return self.chat_sync(question, history, timeout)

    async def _shutdown(self):
        self._closed = True
        _ready, drop = self._loop_events()
        drop.set()
        current = asyncio.current_task()
        others = [t for t in asyncio.all_tasks()
                  if t is not current and not t.done()]
        for task in others:
            task.cancel()
        if others:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*others, return_exceptions=True), timeout=2)
            except Exception:
                pass

    def close(self) -> None:
        self._closed = True
        if self._loop is not None and self._started:
            try:
                asyncio.run_coroutine_threadsafe(self._shutdown(), self._loop).result(15)
            except Exception:
                pass
            self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._started = False


_connector: EdnaConnector | None = None
_connector_lock = threading.Lock()


def get_connector() -> EdnaConnector:
    """The process-wide connector: created once, reused for every call."""
    global _connector
    with _connector_lock:
        if _connector is None:
            _connector = EdnaConnector()
        return _connector


class EdnaAdvisor:
    """The Edna-backed orchestrator advisor (same contract as LLM/Rules).

    Edna advises with garment knowledge (corpus + construction expertise);
    the decision is still bounded by `decide()`/`clamp_fix()` — the same
    allowlist the deterministic Rules backend uses — and any failure falls
    back to Rules, so generation never blocks on Edna.
    """

    name = "edna"

    def __init__(self, connector: EdnaConnector | None = None):
        self.connector = connector or get_connector()

    def available(self) -> bool:
        if not self.connector.available():
            return False
        try:
            from fitme.agent.llm_client import get_llm_client

            # Shared Ollama circuit breaker: when Ollama is known-down,
            # fail straight to Rules instead of burning a 45s Edna chat.
            return not get_llm_client().breaker.is_open()
        except Exception:
            return True

    def diagnose(self, faults: list[str], context: dict | None = None) -> dict:
        from fitme.agent.llm import Rules, decide

        fallback = Rules().diagnose(faults, context)
        if not faults or not self.available():
            return fallback | {"by": "rules"}
        question = (
            "You are the garment-construction advisor inside an autonomous fitting "
            f"pipeline. A stage reported faults: {list(faults)}. Context: "
            f"{json.dumps(context or {}, default=str)[:800]}. Answer as JSON with exactly "
            'two fields: "decision": one of pass, retry, repair, escalate; "fix": optional '
            "bounded adjustments with keys among cloth_substeps (4-40), collision_margin "
            "(0.001-0.02), distance_scale (0.6-1.5), exposure_ev (-2..2), frame_span "
            "[first,last), samples (1-64). Only suggest fix values that address the faults.")
        try:
            out = decide(self.connector.chat_sync(question, [], timeout=60), faults, fallback)
            if out.get("by") == "model":
                out["by"] = "edna"
            return out
        except Exception:
            return fallback | {"by": "rules"}

    def unload(self) -> None:
        pass  # the session stays warm via the heartbeat, by design


def fashion_advice(report: dict, connector: EdnaConnector | None = None) -> str:
    """Advisory stitching/construction opinion on a fashion-check report.

    Advisory only: the deterministic verdict in the report is unchanged.
    Returns the advice text, or an honest `unavailable: ...` note.
    """
    conn = connector or get_connector()
    faults = [f.get("message", "") for f in report.get("faults") or []]
    question = (
        "A 2D garment pattern was validated before publish. Outcome: "
        f"{report.get('outcome')}. Faults: {json.dumps(faults, ensure_ascii=False)[:1200]}. "
        "Give concise, specific advice on the construction/stitching causes and how the "
        "pattern should be corrected (seams, grain, darts, closures, allowances).")
    try:
        return conn.chat_sync(question, [], timeout=45)[:2000]
    except Exception as e:
        return f"unavailable: {type(e).__name__}: {e}"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.agent.edna",
                                description="Talk to Edna (in-process by default; --remote for an external MCP deployment).")
    p.add_argument("--check", action="store_true", help="print health + tools and stop (default action)")
    p.add_argument("--agent", action="store_true", help="interactive streamed chat; one question per line, Ctrl-D to exit")
    p.add_argument("--call", nargs=2, metavar=("TOOL", "JSON"), help="one direct tool call, e.g. --call search_corpus '{\"query\": \"hoodie GSM\", \"top_k\": 5}'")
    p.add_argument("--remote", action="store_true",
                   help="use the remote MCP adapter instead of the in-process service")
    p.add_argument("--url", help="MCP URL override, remote mode only (default: EDNA_MCP_URL or http://localhost:8766/mcp)")
    p.add_argument("--timeout", type=float, default=30.0, help="per-call timeout seconds")
    a = p.parse_args(argv)
    if a.remote and not (a.url or os.environ.get("EDNA_MCP_URL")
                         or os.environ.get("FITME_EDNA_URL")):
        print("error: --remote requires an explicit MCP URL (--url or "
              "EDNA_MCP_URL); refusing to guess (no silent fallback to "
              "in-process)", file=sys.stderr)
        return 2
    if a.remote and not edna_token():
        print("warning: no EDNA_MCP_TOKEN configured; proceeding without "
              "bearer auth (trusted-network mode only)", file=sys.stderr)
    if a.remote:
        from fitme.agent.edna_remote import RemoteEdnaConnector

        connector = RemoteEdnaConnector(url=a.url)
    else:
        connector = get_connector()
    connector.start()
    try:
        if a.call:
            tool, raw = a.call
            try:
                args = json.loads(raw)
            except ValueError:
                p.error("--call arguments must be a JSON object")
                return 2
            try:
                result = connector.call_sync(tool, args, timeout=a.timeout)
            except EdnaUnavailable as e:
                print(json.dumps({"ok": False, "error": str(e)}), file=sys.stderr)
                return 1
            print(json.dumps(result, indent=1, ensure_ascii=False, default=str))
            return 0
        if a.agent:
            history: list = []
            print(f"edna chat — {connector.url} (Ctrl-D to exit)", file=sys.stderr)
            for line in sys.stdin:
                question = line.strip()
                if not question:
                    continue
                try:
                    answer = connector.chat_sync(question, history, timeout=180)
                except EdnaUnavailable as e:
                    # Stay alive across an Edna restart: the owner task keeps
                    # reconnecting in the background; the next question works.
                    print(f"[edna unavailable: {e} — still reconnecting, ask again]",
                          file=sys.stderr, flush=True)
                    continue
                history.append({"role": "user", "content": question})
                history.append({"role": "assistant", "content": answer})
                print(answer, flush=True)
            return 0
        health = connector.health_sync(timeout=a.timeout)
        print(json.dumps(health, indent=1, ensure_ascii=False))
        return 0 if health.get("ok") else 1
    finally:
        connector.close()


if __name__ == "__main__":
    sys.exit(main())
