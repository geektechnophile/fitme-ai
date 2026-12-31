"""Edna MCP connector: fitme's persistent client to the Edna garment service.

Implements the connector pattern from `~/ai-space/Edna/mcp_server/examples/
edna_connector.py` (Phase 1 on the Edna side is already deployed: MCP server
on port 8766, token in Edna's `.env`):

    edna = EdnaConnector()                            # once, at startup
    edna.start()                                      # session + heartbeat task
    async for text in edna.chat_stream(question, history): ...
    hits = await edna.call("search_corpus", {"query": "hoodie GSM", "top_k": 5})

Remote mode keeps one persistent MCP session (streamable HTTP,
`Authorization: Bearer <token>`) reused for everything on its own
event-loop thread so the synchronous agent can use it without ceremony;
in-process mode calls `fitme.edna.EdnaService` on the same loop thread.
Both modes expose the identical interface and failure contract, so
callers never branch on which one ran. A heartbeat task pings Edna every
`interval` seconds (default 60): it keeps the session warm, tracks health for
`available()`, and reconnects with backoff when Edna restarts — the next call
after a restart recovers on its own; the calling agent never restarts.

How fitme uses it (availability is always optional — see fallback chain):

* **Agent advisor** (`EdnaAdvisor`, first choice in `llm.pick()` when
  `FITME_EDNA_ENABLED=1`): stage faults are asked to Edna for one bounded
  decision, clamped by the same `decide()`/`clamp_fix()` allowlist the Ollama
  advisor uses. Edna advises; the deterministic rules still bound every fix.
* **Fashion gate advisory** (`FITME_EDNA_ADVISORY=1`): after the deterministic
  fashion-designer verdict, Edna is asked for stitching/construction advice on
  the faults; the answer is attached to `fashion_check.json` as `edna_advice`.
  It never changes the publish verdict.

Configuration (`.env`, see `.env.example`): `FITME_EDNA_MODE`
(`auto`|`inprocess`|`remote`, default `auto`), `EDNA_MCP_URL`
(default `http://localhost:8766/mcp`; in Docker use
`http://host.docker.internal:8766/mcp`), `EDNA_MCP_TOKEN`,
`FITME_EDNA_ENABLED=1`, `SUPABASE_DB_URL`.

Unified backend (2026-12-31, docs/edna-consolidation.md): Edna's brain is
vendored into fitme (`fitme.edna`), so `auto` picks in-process when
`SUPABASE_DB_URL` is set (or a service is injected) and remote MCP
otherwise. Dependencies are the optional `edna` extra (`mcp` for remote
mode / MCP serving, `psycopg2-binary` for the corpus DB); BGE-M3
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


def _resolve_mode(service=None) -> str:
    """FITME_EDNA_MODE: inprocess | remote | auto (default).

    `auto` picks in-process when a service is injected or the corpus DB
    is configured (SUPABASE_DB_URL), else remote MCP — so an existing
    deployment keeps working untouched until the corpus env appears.
    """
    mode = os.environ.get("FITME_EDNA_MODE", "auto").strip().lower()
    if mode in ("inprocess", "in-process", "local"):
        return "inprocess"
    if mode == "remote":
        return "remote"
    if service is not None or os.environ.get("SUPABASE_DB_URL"):
        return "inprocess"
    return "remote"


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
    """One persistent MCP session to Edna, with heartbeat and auto-reconnect.

    Synchronous bridges (`call_sync`, `chat_sync`, `health_sync`, `available`)
    run on the connector's own loop thread; the async methods are the primary
    interface (same shape as the Edna example connector).
    """

    def __init__(self, url: str | None = None, token: str | None = None,
                 session_factory: Callable | None = None, backoff_base: float = 1.0,
                 service=None):
        self.url = (url or edna_url()).rstrip("/")
        self.token = token if token is not None else edna_token()
        self.mode = _resolve_mode(service)
        log_event("edna", "connector.mode", mode=self.mode)
        self._service = service
        self._session_factory = session_factory  # () -> async CM yielding a session
        self._backoff_base = float(backoff_base)
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._session = None
        self._session_cm = None
        self._healthy = threading.Event()
        self._tools_cache: list[dict] | None = None
        self._connect_failures = 0
        self._closed = False
        self._started = False
        # Session ownership: the MCP transport's anyio cancel scopes may only
        # be entered/exited by ONE task (the owner). _session_owner enters the
        # session CM, holds it, and exits it; every other task (heartbeat,
        # callers) merely waits for/uses the ready session. Entering the CM
        # in a short-lived task and exiting it from another raised
        # "Attempted to exit cancel scope in a different task" on the live
        # host — this split is the fix.
        self._owner_task: asyncio.Task | None = None
        self._session_entered_by: asyncio.Task | None = None
        self._ready_event: asyncio.Event | None = None
        self._drop_event: asyncio.Event | None = None

    def _svc(self):
        """The in-process Edna service (lazy: importing fitme.edna stays
        cheap and never pulls psycopg2/sentence-transformers into light
        images)."""
        if self._service is None:
            from fitme.edna.service import EdnaService

            self._service = EdnaService()
        return self._service

    def subsystem_health(self) -> dict:
        """Cheap, non-blocking Edna status for /readyz: mode +
        configuration + cached heartbeat state. Never performs I/O."""
        info = {"mode": self.mode, "available": bool(self.available())}
        if self.mode == "inprocess":
            info["configured"] = self._svc().configured()
        else:
            info["url"] = self.url
        return info

    # -- session lifecycle (runs on the connector loop) ------------------------

    def _real_factory(self):
        import inspect

        from mcp import ClientSession
        try:
            from mcp.client.streamable_http import streamable_http_client
        except ImportError:  # older SDKs named it streamablehttp_client(url, headers=...)
            from mcp.client.streamable_http import streamablehttp_client as streamable_http_client

        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        params = inspect.signature(streamable_http_client).parameters

        @asynccontextmanager
        async def open_session():
            kwargs: dict = {}
            if "headers" in params:
                kwargs["headers"] = headers
            elif "http_client" in params and headers:
                # mcp>=1.10: auth travels on a pre-configured httpx client.
                from mcp.client.streamable_http import create_mcp_http_client

                kwargs["http_client"] = create_mcp_http_client(headers=headers)
            if "terminate_on_close" in params:
                # Don't DELETE the session on exit: after an Edna restart the
                # old session id just 404s ("Session termination failed: 404"
                # log noise). Server-side sessions expire on their own anyway.
                kwargs["terminate_on_close"] = False
            async with streamable_http_client(self.url, **kwargs) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
                    yield session

        # _connect calls the factory once and enters the result: hand it the CM.
        return open_session()

    def _loop_events(self):
        """(ready, drop) events, created on the connector loop thread."""
        if self._ready_event is None:
            self._ready_event = asyncio.Event()
        if self._drop_event is None:
            self._drop_event = asyncio.Event()
        return self._ready_event, self._drop_event

    def _session_ready_now(self) -> bool:
        return (self._session is not None
                and not (self._drop_event is not None and self._drop_event.is_set()))

    async def _ensure_session(self, timeout: float = 10.0):
        """Return the live session, waiting for the owner to (re)connect.

        Never enters/exits the session CM here when the owner task exists —
        that keeps anyio cancel scopes task-consistent. Without an owner
        (async use without start()), falls back to entering the CM in the
        calling task, which then also exits it (same-task rule).
        """
        ready, _drop = self._loop_events()
        if self._session_ready_now():
            return self._session
        owner = self._owner_task
        if owner is not None and not owner.done():
            try:
                await asyncio.wait_for(ready.wait(), timeout)
            except TimeoutError:
                raise EdnaUnavailable(
                    f"{self.url}: timed out after {timeout}s waiting for Edna session") from None
            if self._session is None:
                raise EdnaUnavailable(f"{self.url}: Edna session dropped while waiting")
            return self._session
        # Direct mode (no owner): enter here, in the calling task.
        factory = self._session_factory or self._real_factory
        cm = factory()
        session = await cm.__aenter__()
        self._session_cm, self._session = cm, session
        self._session_entered_by = asyncio.current_task()
        self._connect_failures = 0
        self._healthy.set()
        ready.set()
        try:
            self._tools_cache = await asyncio.wait_for(self._fetch_tools(session), 10.0)
        except Exception:
            self._tools_cache = None
        return session

    # Back-compat name: _connect used to enter the CM in the calling task.
    async def _connect(self, timeout: float = 10.0):
        return await self._ensure_session(timeout)

    async def _disconnect(self):
        """Drop the current session. With an owner, only SIGNAL it — the
        owner exits the CM in its own task. Direct mode exits here."""
        self._healthy.clear()
        current = asyncio.current_task()
        if self._session_cm is not None and self._session_entered_by is current:
            cm, self._session_cm, self._session = self._session_cm, None, None
            self._session_entered_by = None
            if self._ready_event is not None:
                self._ready_event.clear()
            self._tools_cache = None
            try:
                await cm.__aexit__(None, None, None)
            except Exception:
                pass
            return
        ready, drop = self._loop_events()
        ready.clear()  # waiters must not grab the about-to-be-dropped session
        drop.set()

    async def _sleep_or_drop(self, delay: float):
        if delay <= 0:
            await asyncio.sleep(0)
            return
        _ready, drop = self._loop_events()
        try:
            await asyncio.wait_for(drop.wait(), delay)
        except TimeoutError:
            pass

    async def _session_owner(self):
        """The sole task that enters/exits the MCP session CM (anyio rule)."""
        failures = 0
        ready, drop = self._loop_events()
        while not self._closed:
            factory = self._session_factory or self._real_factory
            cm = factory()
            try:
                session = await cm.__aenter__()
            except Exception:
                self._healthy.clear()
                delay = min(self._backoff_base * (2 ** failures), 30.0)
                failures += 1
                await self._sleep_or_drop(delay)
                drop.clear()
                continue
            failures = 0
            self._session_cm, self._session = cm, session
            self._session_entered_by = asyncio.current_task()
            self._connect_failures = 0
            self._healthy.set()
            ready.set()
            try:
                self._tools_cache = await asyncio.wait_for(self._fetch_tools(session), 10.0)
            except Exception:
                self._tools_cache = None
            drop.clear()
            # Hold the session until a drop is signalled (failed call, ping
            # failure, or shutdown). Poll so _closed is seen promptly.
            while not self._closed and not drop.is_set():
                await asyncio.sleep(0.2)
            self._session, self._session_cm = None, None
            self._session_entered_by = None
            ready.clear()
            self._healthy.clear()
            self._tools_cache = None
            try:
                await cm.__aexit__(None, None, None)  # same task that entered
            except Exception:
                pass
            if self._closed:
                break
            await self._sleep_or_drop(min(self._backoff_base, 30.0))
            drop.clear()

    async def _fetch_tools(self, session) -> list[dict]:
        listed = await session.list_tools()
        tools = []
        for tool in getattr(listed, "tools", []) or []:
            tools.append({"name": getattr(tool, "name", ""),
                          "description": getattr(tool, "description", "") or ""})
        return tools

    async def _with_reconnect(self, fn, connect_timeout: float = 10.0, call_timeout: float = 60.0):
        last: Exception | None = None
        for attempt in range(2):
            try:
                # Bound the call itself: on a stale session (Edna restarted
                # mid-flight) the SDK call can hang in stream resumption
                # instead of failing — wait_for cancels only this inner
                # call task, never the session owner, so scopes stay intact
                # and the retry below runs on a fresh session.
                return await asyncio.wait_for(
                    fn(await self._ensure_session(connect_timeout)), call_timeout)
            except Exception as e:
                if isinstance(e, TimeoutError):
                    e = EdnaUnavailable(f"{self.url}: call timed out after {call_timeout}s")
                last = e
                if attempt == 0:
                    # Signal the owner to drop + reconnect the session (it
                    # exits the CM in its own task), then wait for ready.
                    await self._disconnect()
                    self._connect_failures += 1
                    await self._sleep_or_drop(
                        min(self._backoff_base * (2 ** self._connect_failures), 30.0))
        e = last
        if isinstance(e, EdnaUnavailable):
            raise e
        if isinstance(e, BaseExceptionGroup) and len(e.exceptions) == 1:
            e = e.exceptions[0]  # anyio wraps connect failures; surface the cause
        raise EdnaUnavailable(f"{self.url}: {type(e).__name__}: {e}") from e

    # -- async primary interface ------------------------------------------------

    async def call(self, tool: str, args: dict | None = None, timeout: float = 60.0):
        """One tool call (auto-reconnects once in remote mode).

        `timeout` bounds each attempt; a hung call on a stale session fails
        fast into the reconnect/retry path instead of hanging indefinitely.
        In-process mode runs the same tool contract on a worker thread with
        the same bound; backend failures surface as EdnaUnavailable.
        """
        if self.mode == "inprocess":
            from fitme.edna.rag_agent import EdnaBackendUnavailable

            try:
                return await asyncio.wait_for(
                    asyncio.to_thread(self._svc().call_tool, tool, args or {}),
                    timeout)
            except EdnaBackendUnavailable as e:
                raise EdnaUnavailable(str(e)) from e
            except ValueError as e:
                raise EdnaUnavailable(str(e)) from e
        result = await self._with_reconnect(lambda s: s.call_tool(tool, args or {}),
                                             call_timeout=timeout)
        return _parse_result(result)

    async def tools(self, connect_timeout: float = 10.0) -> list[dict]:
        if self.mode == "inprocess":
            return await asyncio.to_thread(self._svc().tools)
        if self._tools_cache is not None:
            return self._tools_cache
        return await self._with_reconnect(self._fetch_tools, connect_timeout)

    async def health(self) -> dict:
        started = time.time()
        if self.mode == "inprocess":
            try:
                info = await asyncio.to_thread(self._svc().health)
                return {"ok": True, "mode": "inprocess", "url": self.url,
                        "tools": info["tools"], "tool_count": len(info["tools"]),
                        "ms": round((time.time() - started) * 1000)}
            except Exception as e:
                return {"ok": False, "mode": "inprocess", "url": self.url,
                        "error": f"{type(e).__name__}: {e}"}
        try:
            tools = await self.tools(connect_timeout=4.0)
            return {"ok": True, "url": self.url, "tools": [t["name"] for t in tools],
                    "tool_count": len(tools), "ms": round((time.time() - started) * 1000)}
        except Exception as e:
            return {"ok": False, "url": self.url, "error": f"{type(e).__name__}: {e}"}

    async def ping(self) -> None:
        if self.mode == "inprocess":
            await asyncio.to_thread(self._svc().ping)
            return
        session = await self._ensure_session(10.0)
        ping = getattr(session, "send_ping", None)
        if ping is not None:
            await asyncio.wait_for(ping(), 10.0)
        else:
            await asyncio.wait_for(self._fetch_tools(session), 10.0)

    async def heartbeat_loop(self, interval: float = 60.0) -> None:
        """Ping every `interval`s: keeps the session warm, tracks health, reconnects."""
        if self.mode == "inprocess":
            while not self._closed:
                try:
                    await asyncio.to_thread(self._svc().ping)
                    self._healthy.set()
                except Exception:
                    self._healthy.clear()
                await asyncio.sleep(interval)
            return
        failures = 0
        while not self._closed:
            try:
                await self.ping()
                failures = 0
                self._connect_failures = 0
                self._healthy.set()
            except Exception:
                self._healthy.clear()
                await self._disconnect()  # signals the owner; it exits/reconnects
                if self._closed:
                    break
                delay = min(self._backoff_base * (2 ** failures), 30.0)
                failures += 1
                if delay:
                    await asyncio.sleep(delay)
                continue
            await asyncio.sleep(interval)

    async def chat_stream(self, question: str, history: list | None = None) -> AsyncIterator[str]:
        """Ask Edna one question; yields the answer text.

        Edna's chat tool is `ask_edna` (verified live: extra `history` arg is
        tolerated by the server; the answer dict carries it under "answer").
        It returns complete text (token streaming depends on the server
        tool), so this yields the answer once it arrives — the agent advisor
        consumes complete answers anyway.
        """
        if self.mode == "inprocess":
            result = await self.call("ask_edna", {"question": question}, timeout=45.0)
        else:
            result = await self.call("ask_edna", {"question": question, "history": history or []},
                                     timeout=45.0)
        yield _as_text(result)

    # -- background loop + synchronous bridges ----------------------------------

    def _loop_main(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def start(self, heartbeat_seconds: float = 60.0) -> None:
        """Start the session loop + heartbeat task (idempotent, once at startup)."""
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
        if self.mode == "inprocess":
            # No MCP session to own: just run the heartbeat against the
            # in-process service (SELECT 1 ping + cached availability).
            self._loop_events()
            asyncio.create_task(self.heartbeat_loop(heartbeat_seconds))
            return
        # NOTE: bootstrap must NOT enter the session CM itself — this task
        # ends immediately, and an anyio scope entered here could never be
        # exited by another task. The owner task owns the session lifecycle;
        # the heartbeat keeps retrying via _ensure_session meanwhile.
        self._loop_events()
        self._owner_task = asyncio.create_task(self._session_owner())
        asyncio.create_task(self.heartbeat_loop(heartbeat_seconds))

    def _submit(self, coro, timeout: float | None):
        if self._loop is None:
            raise EdnaUnavailable("connector not started")
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout)
        except TimeoutError:
            # Do NOT cancel the future: the coroutine may sit alongside
            # anyio-managed MCP transport scopes, and cancelling it tore
            # those scopes apart on the live host. The abandoned call just
            # finishes (or times out internally) against the owner's session.
            raise EdnaUnavailable(
                f"timed out after {timeout}s waiting for Edna at {self.url}") from None
        except Exception as e:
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
        """Cached health from the heartbeat/probe — never blocks."""
        return self._healthy.is_set()

    def wait_healthy(self, timeout: float = 3.0) -> bool:
        self.start()
        return self._healthy.wait(timeout)

    def chat(self, question: str, history: list | None = None, timeout: float = 120.0) -> str:
        return self.chat_sync(question, history, timeout)

    async def _shutdown(self):
        self._closed = True
        _ready, drop = self._loop_events()
        drop.set()  # owner wakes, exits the CM in its own task, and returns
        current = asyncio.current_task()
        owner = self._owner_task
        if owner is not None and owner is not current and not owner.done():
            try:
                await asyncio.wait_for(asyncio.shield(owner), timeout=10)
            except Exception:
                pass  # owner stuck entering a dead transport; loop stops anyway
        others = [t for t in asyncio.all_tasks()
                  if t is not current and t is not owner and not t.done()]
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
        return self.connector.available()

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
                                description="Talk to the Edna MCP garment service (persistent connector).")
    p.add_argument("--check", action="store_true", help="print health + tools and stop (default action)")
    p.add_argument("--agent", action="store_true", help="interactive streamed chat; one question per line, Ctrl-D to exit")
    p.add_argument("--call", nargs=2, metavar=("TOOL", "JSON"), help="one direct tool call, e.g. --call search_corpus '{\"query\": \"hoodie GSM\", \"top_k\": 5}'")
    p.add_argument("--url", help="MCP URL override (default: EDNA_MCP_URL or http://localhost:8766/mcp)")
    p.add_argument("--timeout", type=float, default=30.0, help="per-call timeout seconds")
    a = p.parse_args(argv)
    connector = EdnaConnector(url=a.url) if a.url else get_connector()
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
