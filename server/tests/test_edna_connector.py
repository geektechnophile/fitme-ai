"""Edna MCP connector: persistent session, heartbeat, reconnect, advisor wiring.

No Edna server exists in the sandbox (it runs on the Edna host, port 8766), so
the connector is exercised against a fake MCP session injected through the
session factory; the live check is opt-in via EDNA_MCP_URL + FITME_EDNA_LIVE=1.
"""

import asyncio
import json
import os
import subprocess
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from fitme.agent import edna
from fitme.agent import edna_remote


class FakeSession:
    def __init__(self, text_by_tool=None, fail_calls=0):
        self.calls = []
        self.pings = 0
        self._fail = fail_calls
        self._text = text_by_tool or {}

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        if self._fail > 0:
            self._fail -= 1
            raise ConnectionError("session dropped")
        payload = self._text.get(name, "{}")
        if name == "structured":
            return SimpleNamespace(content=[], structuredContent={"answer": 42})
        text = payload if isinstance(payload, str) else json.dumps(payload)
        return SimpleNamespace(content=[SimpleNamespace(text=text)], structuredContent=None)

    async def list_tools(self):
        return SimpleNamespace(tools=[SimpleNamespace(name="ask_edna", description="ask edna"),
                                      SimpleNamespace(name="search_corpus", description="search")])

    async def send_ping(self):
        self.pings += 1


def fake_connector(session, **kw):
    @asynccontextmanager
    async def open_session():
        yield session

    return edna_remote.RemoteEdnaConnector(url="http://edna.test:8766/mcp", token="t",
                              session_factory=lambda: open_session(), backoff_base=0, **kw)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    # Unit tests must not inherit the developer shell's Edna config. The
    # opt-in live test (FITME_EDNA_LIVE=1) needs it intact: stripping the
    # token here made it connect tokenless (401) and never become healthy,
    # even with Edna up — found by the live run on the Edna host.
    names = ["FITME_EDNA_ENABLED", "FITME_EDNA_ADVISORY"]
    if os.environ.get("FITME_EDNA_LIVE") != "1":
        names += ["EDNA_MCP_URL", "EDNA_MCP_TOKEN"]
    for var in names:
        monkeypatch.delenv(var, raising=False)


def test_module_imports_without_mcp_installed():
    server_root = str(Path(edna.__file__).resolve().parent.parent.parent)
    code = ("import sys\nimport fitme.agent.edna\n"
            "assert 'mcp' not in sys.modules\nprint('LIGHT-OK')\n")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "PYTHONPATH": server_root})
    assert proc.returncode == 0, proc.stderr
    assert "LIGHT-OK" in proc.stdout


def test_real_factory_produces_a_cm():
    """Regression: _real_factory must return a callable producing an async CM
    (the first live --check caught it returning the bare function)."""
    pytest.importorskip("mcp.client.streamable_http")
    conn = edna_remote.RemoteEdnaConnector(url="http://localhost:8766/mcp", token="t")
    cm = conn._real_factory()  # exactly what _connect enters
    assert hasattr(cm, "__aenter__")


def test_session_cm_entered_and_exited_by_same_task():
    """Regression (live host): anyio cancel scopes in the MCP transport may
    only be exited by the task that entered them. The connector's owner task
    must enter AND exit the session CM; a short-lived bootstrap entering it
    raised 'Attempted to exit cancel scope in a different task'."""
    entered, exited = [], []
    session = FakeSession({"search_corpus": {"hits": [1]}})

    @asynccontextmanager
    async def factory():
        entered.append(asyncio.current_task())
        try:
            yield session
        finally:
            exited.append(asyncio.current_task())

    conn = edna_remote.RemoteEdnaConnector(url="http://edna.test:8766/mcp", token="t",
                              session_factory=factory, backoff_base=0)
    try:
        assert conn.call_sync("search_corpus", {"query": "x"}) == {"hits": [1]}
    finally:
        conn.close()
    assert entered and exited and entered[-1] is exited[-1]


def test_submit_timeout_does_not_cancel_session():
    """A sync-bridge timeout must not cancel the loop coroutine (that tore
    anyio scopes live); the session stays usable afterwards."""
    session = FakeSession({"search_corpus": {"hits": []}})
    conn = fake_connector(session)
    try:
        conn.start()
        assert conn.wait_healthy(timeout=3) is True

        async def slow():
            await asyncio.sleep(5)
            return "late"

        with pytest.raises(edna.EdnaUnavailable, match="timed out"):
            conn._submit(slow(), timeout=0.05)
        assert conn.call_sync("search_corpus", {}) == {"hits": []}
    finally:
        conn.close()


def test_env_configuration(monkeypatch):
    assert edna.edna_enabled() is False
    assert edna.edna_url() == "http://localhost:8766/mcp"
    monkeypatch.setenv("FITME_EDNA_ENABLED", "1")
    monkeypatch.setenv("EDNA_MCP_URL", "http://mcp:8766/mcp")
    assert edna.edna_enabled() is True
    assert edna.edna_url() == "http://mcp:8766/mcp"


def test_call_parses_json_and_structured_content():
    session = FakeSession({"search_corpus": {"hits": [1, 2]}, "plain": "just text"})
    conn = fake_connector(session)
    try:
        assert conn.call_sync("search_corpus", {"query": "hoodie GSM", "top_k": 5}) == {"hits": [1, 2]}
        assert session.calls[-1] == ("search_corpus", {"query": "hoodie GSM", "top_k": 5})
        assert conn.call_sync("structured", {}) == {"answer": 42}
        assert conn.call_sync("plain", {}) == "just text"
        health = conn.health_sync()
        assert health["ok"] is True and health["tool_count"] == 2
    finally:
        conn.close()


def test_chat_stream_passes_history():
    session = FakeSession({"ask_edna": {"answer": "use a 12 mm allowance at the side seam"}})
    conn = fake_connector(session)
    try:
        history = [{"role": "user", "content": "hi"}]
        answer = conn.chat_sync("how much allowance?", history)
        assert answer == "use a 12 mm allowance at the side seam"
        tool, args = session.calls[-1]
        assert tool == "ask_edna" and args["history"] == history
    finally:
        conn.close()


def test_reconnect_after_dropped_session():
    session = FakeSession({"search_corpus": {"hits": []}}, fail_calls=1)
    conn = fake_connector(session)
    try:
        assert conn.call_sync("search_corpus", {"query": "x"}) == {"hits": []}
        assert len(session.calls) == 2  # first attempt dropped, retry after reconnect
        assert conn.available() is True
    finally:
        conn.close()


def test_hung_call_times_out_per_attempt_instead_of_hanging():
    """Regression (live host): a tool call on the stale pre-restart session
    hung inside the SDK until the outer 180s sync timeout. The per-attempt
    wait_for must cut it off and fail via the reconnect path, quickly."""
    class HangSession(FakeSession):
        async def call_tool(self, name, args):
            await asyncio.sleep(10)
            return await super().call_tool(name, args)

    conn = fake_connector(HangSession())
    try:
        started = time.time()
        with pytest.raises(edna.EdnaUnavailable):
            conn.call_sync("ask_edna", {}, timeout=1)
        assert time.time() - started < 6  # 2 attempts x 1s bound, not 10s+
    finally:
        conn.close()


def test_heartbeat_pings_and_marks_healthy():
    session = FakeSession()
    conn = fake_connector(session)
    try:
        conn.start(heartbeat_seconds=0.05)
        assert conn.wait_healthy(timeout=3) is True
        deadline = time.time() + 2
        while session.pings < 2 and time.time() < deadline:
            time.sleep(0.02)
        assert session.pings >= 2
    finally:
        conn.close()


class StubConnector:
    """Minimal stand-in with the sync surface EdnaAdvisor/fashion advice use."""

    def __init__(self, answer=None, error=None):
        self.answer, self.error, self.questions = answer, error, []

    def available(self):
        return self.error is None

    def wait_healthy(self, timeout=3.0):
        return self.error is None

    def chat_sync(self, question, history, timeout=120):
        self.questions.append(question)
        if self.error:
            raise self.error
        return self.answer


def test_edna_advisor_bounds_decisions(monkeypatch):
    from fitme.agent.edna import EdnaAdvisor

    good = EdnaAdvisor(StubConnector('{"decision": "repair", "fix": {"collision_margin": 0.05, "bogus": 1}}'))
    out = good.diagnose(["cloth tore at the hem"], {"stage": "fit_outfit"})
    assert out["decision"] == "repair" and out["by"] == "edna"
    assert out["fix"] == {"collision_margin": 0.02}  # clamped, unknown keys dropped

    reckless = EdnaAdvisor(StubConnector('{"decision": "pass"}'))
    out = reckless.diagnose(["cloth tore at the hem"], {})
    assert out["decision"] == "escalate"  # a model may never pass a failing stage

    down = EdnaAdvisor(StubConnector(error=edna.EdnaUnavailable("down")))
    assert down.diagnose(["fault"], {})["by"] == "rules"  # graceful fallback


def test_pick_prefers_edna_only_when_enabled(monkeypatch):
    from fitme.agent import llm

    # Hermetic: on a machine where Ollama is actually running, pick() would
    # otherwise (correctly) fall through to the LLM instead of Rules.
    monkeypatch.setattr(llm.LLM, "available", lambda self: False)
    stub = StubConnector('{"decision": "escalate"}')
    monkeypatch.setattr(edna, "get_connector", lambda: stub)
    assert llm.pick().name == "rules"  # disabled by default: existing chain
    monkeypatch.setenv("FITME_EDNA_ENABLED", "1")
    advisor = llm.pick()
    assert advisor.name == "edna" and advisor.connector is stub
    monkeypatch.setattr(edna, "get_connector", lambda: StubConnector(error=edna.EdnaUnavailable("down")))
    assert llm.pick().name == "rules"  # Edna down → fall through, never block


def test_fashion_gate_advisory_never_changes_verdict(tmp_path, monkeypatch):
    sys.path.insert(0, str(Path(__file__).parent))
    from test_fashion_designer import valid_doc

    from fitme.agent import fashion_designer as fd

    folder = tmp_path / "job"
    folder.mkdir()
    monkeypatch.setenv("FITME_EDNA_ADVISORY", "1")
    monkeypatch.setattr(edna, "get_connector",
                        lambda: StubConnector("Add 12 mm at the side seam; notch the armhole."))
    allowed, report = fd.publish_gate(valid_doc(), folder)
    assert allowed is True  # deterministic verdict untouched
    assert "side seam" in report["edna_advice"]

    monkeypatch.setattr(edna, "get_connector",
                        lambda: StubConnector(error=edna.EdnaUnavailable("down")))
    allowed, report = fd.publish_gate(valid_doc(), tmp_path / "job2")
    assert allowed is True and report["edna_advice"].startswith("unavailable")


@pytest.mark.skipif(not (os.environ.get("EDNA_MCP_URL") and os.environ.get("FITME_EDNA_LIVE") == "1"),
                    reason="live Edna check is opt-in (set EDNA_MCP_URL + FITME_EDNA_LIVE=1 on the Edna host)")
def test_live_edna_health():
    assert edna.edna_token(), "EDNA_MCP_TOKEN is not set — source ../.env first"
    conn = edna_remote.RemoteEdnaConnector()
    conn.start()
    try:
        assert conn.wait_healthy(timeout=30)
        health = conn.health_sync(timeout=30)
        assert health["ok"] and health["tool_count"] >= 1
    finally:
        conn.close()
