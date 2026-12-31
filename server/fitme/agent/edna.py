"""Edna MCP connector: fitme's persistent client to the Edna garment service.

Implements the connector pattern from `~/ai-space/Edna/mcp_server/examples/
edna_connector.py` (Phase 1 on the Edna side is already deployed: MCP server
on port 8766, token in Edna's `.env`):

    edna = EdnaConnector()                            # once, at startup
    edna.start()                                      # session + heartbeat task
    async for text in edna.chat_stream(question, history): ...
    hits = await edna.call("search_corpus", {"query": "hoodie GSM", "top_k": 5})

One persistent MCP session (streamable HTTP, `Authorization: Bearer <token>`)
is reused for everything, on its own event-loop thread so the synchronous
agent can use it without ceremony. A heartbeat task pings Edna every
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

Configuration (`.env`, see `.env.example`): `EDNA_MCP_URL`
(default `http://localhost:8766/mcp`; in Docker use
`http://host.docker.internal:8766/mcp`), `EDNA_MCP_TOKEN`,
`FITME_EDNA_ENABLED=1`. Dependencies are the optional `edna` extra
(`mcp` is what this module needs; `langchain-mcp-adapters`/`langchain-ollama`
are included per the Edna integration instructions). Without the extra or
without a reachable Edna, everything degrades to the existing Ollama/Rules
advisor and nothing in generation blocks or fails because of it.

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
    """One persistent MCP session to Edna, with heartbeat and auto-reconnect.

    Synchronous bridges (`call_sync`, `chat_sync`, `health_sync`, `available`)
    run on the connector's own loop thread; the async methods are the primary
    interface (same shape as the Edna example connector).
    """

    def __init__(self, url: str | None = None, token: str | None = None,
                 session_factory: Callable | None = None, backoff_base: float = 1.0):
        self.url = (url or edna_url()).rstrip("/")
        self.token = token if token is not None else edna_token()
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
            async with streamable_http_client(self.url, **kwargs) as streams:
                async with ClientSession(streams[0], streams[1]) as session:
                    await session.initialize()
                    yield session

        # _connect calls the factory once and enters the result: hand it the CM.
        return open_session()

    async def _connect(self):
        if self._session is not None:
            return self._session
        factory = self._session_factory or self._real_factory
        cm = factory()
        session = await cm.__aenter__()
        self._session_cm, self._session = cm, session
        self._connect_failures = 0
        self._healthy.set()
        try:
            self._tools_cache = await self._fetch_tools(session)
        except Exception:
            self._tools_cache = None
        return session

    async def _disconnect(self):
        self._healthy.clear()
        cm, self._session_cm, self._session = self._session_cm, None, None
        if cm is not None:
            try:
                await cm.__aexit__(None, None, None)
            except Exception:
                pass

    async def _fetch_tools(self, session) -> list[dict]:
        listed = await session.list_tools()
        tools = []
        for tool in getattr(listed, "tools", []) or []:
            tools.append({"name": getattr(tool, "name", ""),
                          "description": getattr(tool, "description", "") or ""})
        return tools

    async def _with_reconnect(self, fn):
        try:
            return await fn(await self._connect())
        except EdnaUnavailable:
            raise
        except Exception:
            await self._disconnect()
            delay = min(self._backoff_base * (2 ** self._connect_failures), 30.0)
            self._connect_failures += 1
            if delay:
                await asyncio.sleep(delay)
            try:
                return await fn(await self._connect())
            except Exception as e:
                if isinstance(e, BaseExceptionGroup) and len(e.exceptions) == 1:
                    e = e.exceptions[0]  # anyio wraps connect failures; surface the cause
                raise EdnaUnavailable(f"{self.url}: {type(e).__name__}: {e}") from e

    # -- async primary interface ------------------------------------------------

    async def call(self, tool: str, args: dict | None = None):
        """One tool call on the persistent session (auto-reconnects once)."""
        result = await self._with_reconnect(lambda s: s.call_tool(tool, args or {}))
        return _parse_result(result)

    async def tools(self) -> list[dict]:
        if self._tools_cache is not None:
            return self._tools_cache
        return await self._with_reconnect(self._fetch_tools)

    async def health(self) -> dict:
        started = time.time()
        try:
            tools = await self.tools()
            return {"ok": True, "url": self.url, "tools": [t["name"] for t in tools],
                    "tool_count": len(tools), "ms": round((time.time() - started) * 1000)}
        except Exception as e:
            return {"ok": False, "url": self.url, "error": f"{type(e).__name__}: {e}"}

    async def ping(self) -> None:
        session = await self._connect()
        ping = getattr(session, "send_ping", None)
        if ping is not None:
            await ping()
        else:
            await self._fetch_tools(session)

    async def heartbeat_loop(self, interval: float = 60.0) -> None:
        """Ping every `interval`s: keeps the session warm, tracks health, reconnects."""
        failures = 0
        while not self._closed:
            try:
                await self.ping()
                failures = 0
                self._connect_failures = 0
                self._healthy.set()
            except Exception:
                self._healthy.clear()
                await self._disconnect()
                delay = min(self._backoff_base * (2 ** failures), 30.0)
                failures += 1
                if delay:
                    await asyncio.sleep(delay)
                continue
            await asyncio.sleep(interval)

    async def chat_stream(self, question: str, history: list | None = None) -> AsyncIterator[str]:
        """Ask Edna one question; yields the answer text.

        Edna's chat tool returns complete text (token streaming depends on the
        server tool), so this yields the answer once it arrives — the agent
        advisor consumes complete answers anyway.
        """
        result = await self.call("chat", {"question": question, "history": history or []})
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
        try:
            await self._connect()
        except Exception:
            pass  # the heartbeat keeps retrying; availability stays false meanwhile
        asyncio.create_task(self.heartbeat_loop(heartbeat_seconds))

    def _submit(self, coro, timeout: float | None):
        if self._loop is None:
            raise EdnaUnavailable("connector not started")
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout)
        except Exception as e:
            raise EdnaUnavailable(f"{type(e).__name__}: {e}") from e

    def call_sync(self, tool: str, args: dict | None = None, timeout: float = 30.0):
        self.start()
        return self._submit(self.call(tool, args), timeout)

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
        await self._disconnect()
        current = asyncio.current_task()
        for task in asyncio.all_tasks():
            if task is not current:
                task.cancel()

    def close(self) -> None:
        self._closed = True
        if self._loop is not None and self._started:
            try:
                asyncio.run_coroutine_threadsafe(self._shutdown(), self._loop).result(5)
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
                answer = connector.chat_sync(question, history, timeout=180)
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
