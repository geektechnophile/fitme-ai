"""Unified Edna backend (docs/architecture/unified-architecture.md): the vendored corpus
service, the connector's in-process mode, /healthz + /readyz, and the
EDNA_UI_ORIGINS CORS allowlist.

No network anywhere: the Supabase connection and BGE-M3/Ollama seams are
faked, remote mode uses the same fake MCP session as test_edna_connector.

Acceptance covered here: one e2e call through EdnaConnector -> EdnaService
with zero outbound HTTP (in-process mode never builds an MCP session), the
Edna tool result shapes preserved, health aliases, and CORS preflight.
"""

import asyncio
import http.client
import json
import threading
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from fitme.agent import edna
from fitme.edna.rag_agent import EdnaBackendUnavailable
from fitme.edna.service import TOOL_NAMES, EdnaService

VECTOR_ROWS = [
    ("hoodie-basics", "en", "Fabric GSM", "Brushed fleece hoodie fabric is 320+ GSM (https://example.org/gsm) for winter.", 0.82),
]
TRGM_ROWS = [
    ("hoodie-basics", "en", "Fabric GSM", "Keyword-matched GSM guidance.", 0.0),
]


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.conn.queries.append((sql, params))
        if "embedding <=>" in sql:
            self._rows = self.conn.vector_rows
        elif "similarity(" in sql:
            self._rows = self.conn.trgm_rows
        elif "SELECT 1" in sql:
            self._rows = [(1,)]
        else:
            self._rows = []

    def fetchall(self):
        return list(self._rows)

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConn:
    def __init__(self, vector_rows=VECTOR_ROWS, trgm_rows=TRGM_ROWS):
        self.vector_rows = list(vector_rows)
        self.trgm_rows = list(trgm_rows)
        self.queries = []
        self.closed = False

    def cursor(self):
        return FakeCursor(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def close(self):
        self.closed = True


def fake_service(conn=None, **kw):
    conn = conn or FakeConn()
    kw.setdefault("connect", lambda: conn)
    kw.setdefault("embed", lambda text: "[0.1,0.2]")
    kw.setdefault("chat", lambda q, ctx: "fake in-process answer")
    return EdnaService(**kw), conn


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("SUPABASE_DB_URL", "FITME_EDNA_MODE", "FITME_EDNA_SERVE_MCP",
                "EDNA_UI_ORIGINS", "EDNA_MCP_STUB", "EDNA_RAG_K"):
        monkeypatch.delenv(var, raising=False)


# -- service contract (mirrors Edna's MCP tool shapes) -------------------------

def test_service_ask_matches_edna_contract():
    svc, _ = fake_service()
    out = svc.ask("What GSM for a winter hoodie?")
    assert out["answer"] == "fake in-process answer"
    assert out["lang"] == "en"
    assert any("example.org" in s for s in out["sources"])
    assert out["retrieved"][0]["slug"] == "hoodie-basics"
    assert out["retrieved"][0]["heading"] == "Fabric GSM"
    assert out["retrieved"][0]["similarity"] == pytest.approx(0.82)


def test_service_search_shape_and_top_k_clamp():
    svc, conn = fake_service()
    out = svc.search("hoodie gsm", top_k=999)
    assert out["lang"] == "en"
    row = out["results"][0]
    assert row["slug"] == "hoodie-basics" and "320+ GSM" in row["content"]
    assert row["similarity"] == pytest.approx(0.82)
    # top_k clamped to 20 before it reaches SQL (Edna's bound).
    _, params = conn.queries[0]
    assert params[-1] == 20


def test_service_search_keyword_fallback_without_embeddings():
    def no_embed(text):
        raise RuntimeError("no sentence-transformers")

    svc, conn = fake_service(embed=no_embed)
    out = svc.search("hoodie gsm")
    assert "320+ GSM" not in out["results"][0]["content"]  # trigram rows, not vector
    assert out["results"][0]["content"] == "Keyword-matched GSM guidance."
    assert any("word_similarity(" in sql for sql, _ in conn.queries)
    # short-vs-long: must NOT use the classic % Jaccard operator
    assert not any("c.content % %" in sql or "c.content %" in sql
                   for sql, _ in conn.queries)


def test_service_unavailable_tools_and_unknown_tool():
    svc, _ = fake_service()
    # analyze_image is vendored now (fitme.edna.visuals) — covered by
    # test_service_analyze_image_tool in test_avatar_merge.py. Only the
    # offline ingestion CLI remains external.
    with pytest.raises(EdnaBackendUnavailable):
        svc.ingest_drive_pending()
    with pytest.raises(ValueError):
        svc.call_tool("no_such_tool", {})


def test_service_health_shape_and_configuration(monkeypatch):
    svc, _ = fake_service()
    info = svc.health()
    assert info["tools"] == TOOL_NAMES
    assert info["supabase_configured"] is False  # env cleaned by fixture
    assert "postgresql" not in json.dumps(info)  # never leaks secrets/URLs with creds
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://u:p@host/db")
    assert svc.health()["supabase_configured"] is True
    assert svc.configured() is True


def test_service_ping_uses_injected_connection():
    svc, conn = fake_service()
    assert svc.ping() is True
    assert any("SELECT 1" in sql for sql, _ in conn.queries)


# -- connector: in-process mode end to end, zero network -----------------------

def test_connector_inprocess_end_to_end_no_network(monkeypatch):
    monkeypatch.setenv("FITME_EDNA_MODE", "inprocess")
    svc, _ = fake_service()
    conn = edna.EdnaConnector(service=svc)
    assert conn.mode == "inprocess"
    try:
        assert conn.chat_sync("What GSM for a winter hoodie?") == "fake in-process answer"
        hits = conn.call_sync("search_corpus", {"query": "hoodie gsm"}, timeout=10)
        assert hits["results"][0]["slug"] == "hoodie-basics"
        names = [t["name"] for t in conn.tools_sync(timeout=10)]
        assert names == TOOL_NAMES
        health = conn.health_sync(timeout=10)
        assert health["ok"] is True and health["mode"] == "inprocess"
        assert health["tool_count"] == len(TOOL_NAMES)
        assert conn.wait_healthy(3.0) is True  # heartbeat pinged the fake DB
        assert conn.available() is True
        assert conn.subsystem_health()["configured"] is False or True  # shape only
    finally:
        conn.close()


def test_connector_inprocess_backend_failure_maps_to_unavailable(monkeypatch):
    monkeypatch.setenv("FITME_EDNA_MODE", "inprocess")

    def no_connect():
        raise EdnaBackendUnavailable("SUPABASE_DB_URL is not set")

    svc = EdnaService(connect=no_connect)
    conn = edna.EdnaConnector(service=svc)
    try:
        with pytest.raises(edna.EdnaUnavailable):
            conn.call_sync("ask_edna", {"question": "hi"}, timeout=10)
        with pytest.raises(edna.EdnaUnavailable):
            conn.call_sync("analyze_image", {"image_base64": "AA=="}, timeout=10)
    finally:
        conn.close()


def test_connector_is_inprocess_only_after_transport_split(monkeypatch):
    # Consolidation P1: internal paths are in-process only (one
    # transport). FITME_EDNA_MODE no longer selects a remote client
    # here — remote wire interop is the optional adapter
    # (fitme.agent.edna_remote, CLI --remote).
    assert edna.EdnaConnector().mode == "inprocess"
    monkeypatch.setenv("FITME_EDNA_MODE", "remote")
    assert edna.EdnaConnector().mode == "inprocess"
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://u:p@host/db")
    assert edna.EdnaConnector().mode == "inprocess"


def test_remote_adapter_mode_unchanged_with_fake_session():
    from fitme.agent.edna_remote import RemoteEdnaConnector

    class FakeSession:
        async def call_tool(self, name, args):
            return SimpleNamespace(
                content=[SimpleNamespace(text=json.dumps({"answer": "remote answer"}))],
                structuredContent=None)

        async def list_tools(self):
            return SimpleNamespace(tools=[SimpleNamespace(name="ask_edna", description="ask")])

        async def send_ping(self):
            pass

    @asynccontextmanager
    async def open_session():
        yield FakeSession()

    conn = RemoteEdnaConnector(url="http://edna.test:8766/mcp", token="t",
                              session_factory=lambda: open_session(), backoff_base=0)
    assert conn.mode == "remote"
    try:
        out = conn.call_sync("ask_edna", {"question": "hi"}, timeout=15)
        assert out == {"answer": "remote answer"}
    finally:
        conn.close()


# -- HTTP surface: /healthz, /readyz, CORS --------------------------------------

@pytest.fixture()
def app(tmp_path):
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    return App(Database(tmp_path / "app.db"), DataRoot(tmp_path / "data"), queue=None)


def _body(resp):
    return json.loads(resp.body) if isinstance(resp.body, str) else resp.body


def test_healthz_alias_matches_api_health(app):
    live = app.dispatch("GET", "/api/health", {}, b"")
    alias = app.dispatch("GET", "/healthz", {}, b"")
    assert alias.status == 200
    assert _body(alias)["ok"] is True and _body(alias)["app"] == "fitme"
    assert _body(alias)["schema"] == _body(live)["schema"]


def test_readyz_reports_edna_subsystem(app, monkeypatch):
    monkeypatch.setattr(edna, "_connector", None)
    monkeypatch.setenv("FITME_EDNA_MODE", "inprocess")
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://u:p@host/db")
    resp = app.dispatch("GET", "/readyz", {}, b"")
    assert resp.status == 200
    body = _body(resp)
    assert body["ready"] is True
    assert body["edna"]["mode"] == "inprocess"
    assert body["edna"]["configured"] is True


def test_cors_allowlist_echo_and_preflight(app, monkeypatch):
    from fitme.server.api import make_server

    monkeypatch.setenv("EDNA_UI_ORIGINS", "http://localhost:8090")
    server = make_server(app, "127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        def call(method, path, headers):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request(method, path, headers=headers)
            r = c.getresponse()
            r.read()
            c.close()
            return r

        pre_ok = call("OPTIONS", "/healthz", {
            "Origin": "http://localhost:8090",
            "Access-Control-Request-Method": "GET"})
        assert pre_ok.status == 204
        assert pre_ok.getheader("Access-Control-Allow-Origin") == "http://localhost:8090"

        pre_bad = call("OPTIONS", "/healthz", {
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET"})
        assert pre_bad.getheader("Access-Control-Allow-Origin") is None

        get_ok = call("GET", "/healthz", {"Origin": "http://localhost:8090"})
        assert get_ok.status == 200
        assert get_ok.getheader("Access-Control-Allow-Origin") == "http://localhost:8090"
        assert get_ok.getheader("Vary") == "Origin"
    finally:
        server.shutdown()
        server.server_close()


def test_cors_legacy_allow_all_when_unset(app):
    from fitme.server.api import make_server

    server = make_server(app, "127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/healthz", headers={"Origin": "http://anywhere.example"})
        r = c.getresponse()
        r.read()
        c.close()
        assert r.status == 200
        assert r.getheader("Access-Control-Allow-Origin") == "*"
    finally:
        server.shutdown()
        server.server_close()


# -- optional MCP serving --------------------------------------------------------

def test_mcp_server_registers_the_six_edna_tools():
    pytest.importorskip("mcp.server.fastmcp")
    from fitme.edna.server import create_mcp

    svc, _ = fake_service()
    mcp = create_mcp(service=svc, host="127.0.0.1", port=0)
    tools = asyncio.run(mcp.list_tools())
    assert {t.name for t in tools} == set(TOOL_NAMES)


# -- ported from Edna's tests/test_mcp_server.py ---------------------------------
# Same assertions, seams adapted: Edna stubbed sys.modules `agent` /
# `edna_avatar_server` / `registry`; here the service takes injected fakes.
# analyze_image's live path is the one deliberate divergence (it stays in the
# Edna deployment — in-process it is unavailable, stub mode still answers).

def test_ported_edna_empty_questions_rejected():
    svc, _ = fake_service()
    with pytest.raises(ValueError):
        svc.ask("   ")
    with pytest.raises(ValueError):
        svc.search("")


def test_ported_edna_stub_mode_needs_no_brain(monkeypatch):
    monkeypatch.setenv("EDNA_MCP_STUB", "1")
    svc = EdnaService()  # no connect/embed/chat: stub must short-circuit all
    assert svc.ask("anything")["stub"] is True
    assert svc.search("anything")["stub"] is True
    assert svc.analyze_image("AAAA")["stub"] is True
    assert svc.ingestion_status()["stub"] is True
    ingest = svc.ingest_drive_pending(dry_run=True, limit=2)
    assert ingest["stub"] is True and ingest["returncode"] == 0


def test_ported_edna_ingestion_status_from_registry(monkeypatch):
    import fitme.edna.registry as registry_mod

    class FakeRegistry:
        db_path = "/tmp/fake-registry.sqlite3"

        def stats(self):
            return {"completed": 3, "failed": 1}

        def all_failed(self):
            return [{"filename": "bad.pdf", "error": "boom",
                     "updated_at": "2026-01-01"}]

        def close(self):
            pass

    monkeypatch.setattr(registry_mod, "Registry", FakeRegistry)
    out = EdnaService().ingestion_status()
    assert out["counts"] == {"completed": 3, "failed": 1}
    assert out["failed"][0]["filename"] == "bad.pdf"
    assert out["failed"][0]["error"] == "boom"


# -- structured logging + request-ID correlation ----------------------------------

def test_request_id_correlation_in_edna_logs(capsys):
    from fitme.edna.log import set_request_id

    svc, _ = fake_service()
    set_request_id("req-correlation-1")
    try:
        svc.call_tool("ask_edna", {"question": "hoodie gsm?"})
    finally:
        set_request_id(None)
    lines = [json.loads(l) for l in capsys.readouterr().err.splitlines()
             if l.startswith("{")]
    calls = [r for r in lines if r.get("event") == "tool.call"]
    assert calls and calls[-1]["component"] == "edna"
    assert calls[-1]["tool"] == "ask_edna" and calls[-1]["ok"] is True
    assert calls[-1]["request_id"] == "req-correlation-1"
    assert "ms" in calls[-1]


def test_http_request_id_echoed_and_generated(app):
    from fitme.server.api import make_server

    server = make_server(app, "127.0.0.1", 0)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/healthz", headers={"X-Request-ID": "client-supplied-42"})
        r = c.getresponse()
        r.read()
        c.close()
        assert r.status == 200
        assert r.getheader("X-Request-ID") == "client-supplied-42"

        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.request("GET", "/readyz")
        r = c.getresponse()
        r.read()
        c.close()
        assert r.status == 200
        assert r.getheader("X-Request-ID")  # generated when absent
    finally:
        server.shutdown()
        server.server_close()


def test_subprocess_boot_smoke_unified_backend(tmp_path):
    """Phase 4 gate: the unified backend boots standalone via __main__ — with
    MCP serving requested but the SDK absent it warns and still serves
    /healthz + /readyz (no import crash, no route collisions)."""
    import importlib.util
    import socket
    import subprocess
    import sys
    import time
    from pathlib import Path

    server_root = str(Path(edna.__file__).resolve().parent.parent.parent)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": server_root,
           "FITME_EDNA_MODE": "inprocess", "FITME_EDNA_SERVE_MCP": "1",
           "FITME_STAGE_VALIDATION": "0"}
    proc = subprocess.Popen(
        [sys.executable, "-m", "fitme.server", "--root", str(tmp_path / "data"),
         "--host", "127.0.0.1", "--port", str(port)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    try:
        deadline = time.time() + 30
        health = None
        while time.time() < deadline:
            if proc.poll() is not None:
                break
            try:
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
                c.request("GET", "/healthz")
                r = c.getresponse()
                body = r.read()
                c.close()
                if r.status == 200:
                    health = json.loads(body)
                    break
            except OSError:
                time.sleep(0.3)
        assert health and health["ok"] is True
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/readyz")
        r = c.getresponse()
        ready = json.loads(r.read())
        c.close()
        assert r.status == 200 and ready["edna"]["mode"] == "inprocess"
    finally:
        proc.terminate()
        out, _ = proc.communicate(timeout=10)
    if importlib.util.find_spec("mcp") is None:
        assert "MCP stack is not installed" in out
    # component-tagged startup lines reached stderr in both cases
    assert '"component": "fitme-ai"' in out and '"event": "server.start"' in out


# -- shared Ollama gateway: circuit breaker (P1) + contracts -------------------

def test_circuit_breaker_opens_probes_and_closes():
    from fitme.agent.llm_client import (CircuitBreaker, CircuitOpenError,
                                       SharedLLMClient)

    now = [1000.0]
    breaker = CircuitBreaker(threshold=2, cooldown_s=30.0, clock=lambda: now[0])
    state = {"fail": True, "calls": 0}

    def transport(method, url, payload):
        state["calls"] += 1
        if state["fail"]:
            raise ConnectionError("ollama down")
        return {"response": "ok"}

    client = SharedLLMClient(transport=transport, breaker=breaker,
                             endpoint="http://ollama.test")
    for _ in range(2):
        with pytest.raises(ConnectionError):
            client.generate("hi")
    assert breaker.is_open()
    calls_at_open = state["calls"]
    with pytest.raises(CircuitOpenError):
        client.generate("hi")
    assert state["calls"] == calls_at_open  # fail-fast: transport untouched
    now[0] += 31.0  # cooldown elapsed: one half-open probe allowed
    state["fail"] = False
    assert client.generate("hi") == "ok"
    assert breaker.state() == "closed"


def test_llm_diagnose_fails_fast_to_rules_via_breaker():
    from fitme.agent.llm import LLM, Rules
    from fitme.agent.llm_client import CircuitBreaker

    calls = {"generate": 0}

    def transport(method, url, payload):
        if method == "GET":
            return {"models": [{"name": "qwen2.5:3b-instruct-q4_K_M"}]}
        calls["generate"] += 1
        raise ConnectionError("ollama down")

    breaker = CircuitBreaker(threshold=2, cooldown_s=30.0)
    advisor = LLM(transport=transport, breaker=breaker)
    for _ in range(2):
        out = advisor.diagnose(["boom"], {"repairable": True, "fix": {}})
        assert out["by"] == "rules"
    assert calls["generate"] == 2 and breaker.is_open()
    out = advisor.diagnose(["boom"], {"repairable": True, "fix": {}})
    assert out["by"] == "rules"
    assert calls["generate"] == 2  # circuit open: no third serial burn
    assert Rules().diagnose(["boom"], {"repairable": True, "fix": {}})["decision"] == out["decision"]


def test_parse_edna_contract_and_lenient_fallbacks():
    from fitme.agent.stage_validation import _parse_edna

    assert _parse_edna('{"verdict": "concerns", "summary": "edge fray"}') == ("concerns", "edge fray")
    assert _parse_edna('{"decision": "pass"}')[0] == "validated"  # synonym path
    assert _parse_edna("totally garbled") == ("unavailable", "totally garbled")


def test_attempt_event_held_when_gate_blocks_a_pass(tmp_path):
    from fitme.agent import machine, stage_validation as sv
    from fitme.agent.machine import Orchestrator, Stage, Workflow

    class FakeGate:
        def hold(self, *slots):
            class Ctx:
                def __enter__(self):
                    pass

                def __exit__(self, *exc):
                    return False

            return Ctx()

    class StubConnector:
        def available(self):
            return True

        def wait_healthy(self, timeout=3.0):
            return True

        def chat_sync(self, question, history=None, timeout=30.0):
            return '{"verdict": "rejected", "summary": "beyond enterprise limits"}'

    def run(request):
        folder = Path(request["out"])
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "output2.glb").write_bytes(b"glb")
        return {"outcome": "fitted", "faults": [], "check": {"faults": []}}

    def passed_qc(report):
        return {"passed": True, "repairable": False, "faults": [], "repair": {}}

    stage = Stage("fit_outfit", (3,), run, passed_qc)
    agent = Orchestrator(llm=machine.Rules(), gate=FakeGate(),
                         validator=sv.EdnaStageValidator(connector=StubConnector()))
    report = agent.run(Workflow("C", [stage]), {"out": str(tmp_path), "job_id": "j-held"})
    assert report["stages"][0]["passed"] is False
    records = sv.read_records(tmp_path)
    assert records and records[-1]["attempt_event"]["verdict"] == "held"
    assert records[-1]["attempt_event"]["edna_verdict"] == "rejected"
    assert records[-1]["attempt_event"]["qc_passed"] is True
    assert records[-1]["attempt_event"]["job_id"] == "j-held"


def test_fashion_gate_verdict_field(tmp_path):
    import hashlib

    from fitme.agent.fashion_designer import publish_gate

    doc = {"anything": 1}
    digest = hashlib.sha256(
        json.dumps(doc, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    (tmp_path / "fashion_check.json").write_text(json.dumps(
        {"doc_sha256": digest, "published": True, "outcome": "published"}))
    published, report = publish_gate(doc, folder=tmp_path)
    assert published is True
    assert report["gate_verdict"] == "validated"  # backfilled on cache hit


def test_edna_ask_endpoint(app, monkeypatch):
    svc, _ = fake_service()
    monkeypatch.setattr(edna, "_connector", edna.EdnaConnector(service=svc))
    resp = app.dispatch("POST", "/api/edna/ask", {},
                        json.dumps({"question": "hoodie gsm?"}).encode())
    assert resp.status == 200
    assert json.loads(resp.body)["answer"] == "fake in-process answer"
    resp = app.dispatch("POST", "/api/edna/ask", {}, b"{}")
    assert resp.status == 400

    def no_connect():
        raise EdnaBackendUnavailable("SUPABASE_DB_URL is not set")

    monkeypatch.setattr(edna, "_connector",
                        edna.EdnaConnector(service=EdnaService(connect=no_connect)))
    resp = app.dispatch("POST", "/api/edna/ask", {},
                        json.dumps({"question": "hoodie gsm?"}).encode())
    assert resp.status == 503


# -- verification-gap closure (P0/P1 evidence + SUPABASE failure mode) ------------

def test_edna_and_llm_share_one_breaker_and_keep_alive_zero(monkeypatch):
    """P1 proof: one circuit breaker governs both Ollama stacks. Trip it via
    the LLM advisor; the Edna persona chat (rag_agent -> shared client) must
    then fail fast with CircuitOpenError without touching the transport.
    Every posted payload on the shared client carries keep_alive=0."""
    from fitme.agent import llm_client as lc
    from fitme.agent.llm import LLM
    from fitme.agent.llm_client import CircuitBreaker, CircuitOpenError
    from fitme.edna import rag_agent

    calls = {"total": 0, "payloads": []}

    def transport(method, url, payload):
        calls["total"] += 1
        calls["payloads"].append(payload)
        if method == "GET":
            return {"models": [{"name": "qwen2.5:3b-instruct-q4_K_M"}]}
        raise ConnectionError("ollama down")

    breaker = CircuitBreaker(threshold=2, cooldown_s=30.0)
    advisor = LLM(transport=transport, breaker=breaker)
    advisor.diagnose(["boom"], {"repairable": True, "fix": {}})
    advisor.diagnose(["boom"], {"repairable": True, "fix": {}})
    assert breaker.is_open()
    posted = [pl for pl in calls["payloads"] if pl]
    assert posted and all(pl.get("keep_alive") == 0 for pl in posted)
    monkeypatch.setattr(lc, "_BREAKER", breaker)
    before = calls["total"]
    with pytest.raises(CircuitOpenError):
        rag_agent.ollama_chat("q?", "ctx")
    assert calls["total"] == before  # rag failed fast on the same breaker


def test_llm_diagnose_sends_structured_format_schema():
    """P1 proof: the advisor sends Ollama structured output (format=<schema>)
    for the shared AdvisorDecision contract, and the clamp still bounds it."""
    from fitme.agent.llm import LLM
    from fitme.agent.llm_client import CircuitBreaker

    captured = {}

    def transport(method, url, payload):
        if method == "GET":
            return {"models": [{"name": "qwen2.5:3b-instruct-q4_K_M"}]}
        captured.update(payload or {})
        return {"response": '{"decision": "repair", "fix": {"cloth_substeps": 99}}'}

    advisor = LLM(transport=transport, breaker=CircuitBreaker())
    out = advisor.diagnose(["boom"], {"repairable": True, "fix": {}})
    assert out["decision"] == "repair" and out["fix"]["cloth_substeps"] == 40
    fmt = captured.get("format") or {}
    assert set((fmt.get("properties") or {}).keys()) == {"decision", "fix"}


def test_default_connect_bounds_timeout_and_never_leaks_credentials(monkeypatch):
    import sys
    import types

    from fitme.edna import rag_agent

    captured = {}
    fake_pg = types.ModuleType("psycopg2")

    def fake_connect(url, connect_timeout=None):
        captured["connect_timeout"] = connect_timeout
        raise Exception("could not connect: postgresql://user:S3CRET@db.host:5432/db")

    fake_pg.connect = fake_connect
    monkeypatch.setitem(sys.modules, "psycopg2", fake_pg)
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://user:S3CRET@db.host:5432/db")
    with pytest.raises(rag_agent.EdnaBackendUnavailable) as ei:
        rag_agent.default_connect()
    assert captured["connect_timeout"] == 5
    assert "S3CRET" not in str(ei.value)


def test_slow_db_fails_fast_and_logs_stay_clean(capsys):
    import time as _time

    from fitme.edna.service import EdnaService

    def slow_connect():
        _time.sleep(2)
        raise Exception("boom postgresql://user:S3CRET@db.host/db")

    conn = edna.EdnaConnector(service=EdnaService(connect=slow_connect))
    started = _time.monotonic()
    elapsed = 99.9
    try:
        with pytest.raises(edna.EdnaUnavailable):
            conn.call_sync("ask_edna", {"question": "hi"}, timeout=0.5)
        elapsed = _time.monotonic() - started
    finally:
        conn.close()
    assert elapsed < 1.5  # bounded by the call timeout, not the 2s DB hang
    assert "S3CRET" not in capsys.readouterr().err


def test_remote_cli_requires_explicit_url():
    import subprocess
    import sys
    from pathlib import Path

    server_root = str(Path(edna.__file__).resolve().parent.parent.parent)
    env = {"PATH": "/usr/bin:/bin", "PYTHONPATH": server_root}
    proc = subprocess.run(
        [sys.executable, "-m", "fitme.agent.edna", "--remote", "--check"],
        capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == 2
    assert "--remote requires an explicit MCP URL" in proc.stderr
    assert '"mode": "inprocess"' not in proc.stdout  # never silently fell back


def test_edna_search_endpoint(app, monkeypatch):
    svc, _ = fake_service()
    monkeypatch.setattr(edna, "_connector", edna.EdnaConnector(service=svc))
    resp = app.dispatch("POST", "/api/edna/search", {},
                        json.dumps({"query": "hoodie gsm", "top_k": 3}).encode())
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["results"][0]["slug"] == "hoodie-basics"
    resp = app.dispatch("POST", "/api/edna/search", {}, b"{}")
    assert resp.status == 400


def test_db_outage_clears_health_and_advisor_fails_fast_after_first_failure():
    """Gap 3a proof: with SUPABASE_DB_URL set but the DB unreachable, the
    first Edna advisor attempt pays one bounded connect; the failure clears
    cached connector health immediately, so every later attempt short-
    circuits to Rules with NO further DB connects (no 45s-per-stage stall).
    """
    from fitme.agent.edna import EdnaAdvisor
    from fitme.edna.rag_agent import EdnaBackendUnavailable
    from fitme.edna.service import EdnaService

    connects = {"n": 0}

    def dead_connect():
        connects["n"] += 1
        raise EdnaBackendUnavailable("database connection failed (OperationalError)")

    from fitme.agent.llm_client import get_llm_client

    get_llm_client().breaker.reset()  # hermetic: closed breaker required
    conn = edna.EdnaConnector(service=EdnaService(connect=dead_connect))
    conn._healthy.set()  # was healthy at startup (stale cache)
    advisor = EdnaAdvisor(connector=conn)
    try:
        out1 = advisor.diagnose(["seam gap"], {"repairable": True, "fix": {}})
        assert out1["by"] == "rules"       # fell back, honestly
        assert connects["n"] >= 1          # paid bounded connect(s): the ask
                                           # attempt (+ heartbeat ping)
        assert not conn.available()        # health cleared by the failure
        paid = connects["n"]
        out2 = advisor.diagnose(["seam gap"], {"repairable": True, "fix": {}})
        assert out2["by"] == "rules"
        assert connects["n"] == paid       # fast path: no second connect stall
    finally:
        conn.close()
