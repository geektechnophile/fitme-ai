"""Merged avatar topology (§9): Edna's avatar backend inside fitme.

Covers the ported protocol helpers, the Connection state machine with
an injected fake EdnaService, the visuals pipeline degradation paths,
the service.analyze_image tool, fitme's static hosting of the avatar
UI (/avatar/ + dynamic config.json + /audio/), and a real loopback
WebSocket round-trip through serve_avatar_thread (skipped without the
websockets stack, which the [edna] extra provides).
"""

import asyncio
import base64
import json
import socket
import sys

import pytest

from fitme.edna import avatar_server as av
from fitme.edna import rag_agent, visuals


class FakeService:
    def __init__(self, answer="Hoodies at 320 GSM drape well.", lang="en"):
        self._answer = {"answer": answer, "lang": lang,
                        "sources": ["https://example.test/hoodie"],
                        "retrieved": [("hoodie-basics", "Fabric", 0.9)]}
        self.questions = []

    def ask(self, question, lang=None):
        self.questions.append(question)
        return dict(self._answer)


@pytest.fixture(autouse=True)
def _tts_off(monkeypatch):
    monkeypatch.setenv("EDNA_TTS", "off")  # captions-only: no network in tests


# ---------------------------------------------------------- pure helpers

def test_split_sentences_protects_abbreviations_and_strips_markdown():
    text = "Dr. Aldrich recommends **320 GSM** fleece.\n\nSee https://x.test/doc for details!"
    parts = av.split_sentences(text)
    assert parts[0].startswith("Dr. Aldrich recommends 320 GSM fleece")
    assert "https://" not in parts[1]


def test_build_segments_caps_and_marks_truncation():
    long_text = " ".join(f"Sentence number {i} about hoodies." for i in range(60))
    segs = av.build_segments(long_text, "r1", max_chars=200)
    assert segs[0]["replyId"] == "r1" and segs[0]["index"] == 0
    assert "gesture" in segs[0]
    assert segs[-1]["text"].startswith("The full answer")
    assert all(s["duration"] >= 0.9 for s in segs)
    assert all(len(s["words"]) >= 1 for s in segs)


def test_decode_image_validation():
    good = base64.b64encode(b"\xff\xd8fake").decode()
    assert av.decode_image({"mime": "image/jpeg", "base64": good}) == b"\xff\xd8fake"
    with pytest.raises(ValueError, match="unsupported image type"):
        av.decode_image({"mime": "image/tiff", "base64": good})
    with pytest.raises(ValueError, match="empty"):
        av.decode_image({"mime": "image/png", "base64": ""})
    with pytest.raises(ValueError, match="no image"):
        av.decode_image(None)


def test_unavailable_text_redacts_database_url():
    text = av._unavailable_text(RuntimeError("boom postgresql://u:S3CRET@db/x"))
    assert "S3CRET" not in text and "[database url hidden]" in text


# ------------------------------------------------------------- Connection

class FakeWS:
    def __init__(self):
        self.sent = []
        self.closed = None

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def close(self, code=1000, reason=""):
        self.closed = (code, reason)

    def types(self):
        return [m["type"] for m in self.sent]

    def payloads(self, type_):
        return [m["payload"] for m in self.sent if m["type"] == type_]


def test_connection_hello_and_text_answer(monkeypatch):
    fake = FakeService()
    monkeypatch.setattr(av, "_SERVICE", fake)
    ws = FakeWS()

    async def run():
        conn = av.Connection(ws, token="")
        assert await conn.handle(json.dumps({"type": "hello"})) is True
        assert ws.payloads("session")[0]["brain"].startswith("fitme backend")
        await conn.handle(json.dumps({"type": "userText", "text": "hoodie gsm?"}))
        for _ in range(100):  # let the spawned answer task finish
            if "replyEnd" in ws.types():
                break
            await asyncio.sleep(0.05)
        await asyncio.gather(*list(conn.tasks), return_exceptions=True)

    asyncio.run(run())
    assert fake.questions == ["hoodie gsm?"]          # brain is fitme's service
    assert "thinking" in [p["state"] for p in ws.payloads("conversation")]
    speech = ws.payloads("speech")
    assert speech and "320 GSM" in speech[0]["text"]
    assert speech[0]["audioUrl"] is None              # TTS off -> captions only
    assert ws.payloads("replyEnd")[0]["cancelled"] is False


def test_connection_bad_token_closes(monkeypatch):
    monkeypatch.setattr(av, "_SERVICE", FakeService())
    ws = FakeWS()

    async def run():
        conn = av.Connection(ws, token="sekret")
        return await conn.handle(json.dumps({"type": "hello", "token": "nope"}))

    assert asyncio.run(run()) is False
    assert ws.closed == (1008, "bad token")


def test_connection_answer_failure_speaks_unavailable(monkeypatch):
    class Boom:
        def ask(self, question, lang=None):
            raise RuntimeError("database connection failed (OperationalError)")

    monkeypatch.setattr(av, "_SERVICE", Boom())
    ws = FakeWS()

    async def run():
        conn = av.Connection(ws, token="")
        await conn.handle(json.dumps({"type": "userText", "text": "hi"}))
        for _ in range(100):
            if "replyEnd" in ws.types():
                break
            await asyncio.sleep(0.05)
        await asyncio.gather(*list(conn.tasks), return_exceptions=True)

    asyncio.run(run())
    text = " ".join(p["text"] for p in ws.payloads("speech"))
    assert "can't reach the corpus" in text


# ----------------------------------------------------------------- visuals

def test_analyze_image_sync_degrades_without_vision_backends(monkeypatch):
    """No VLM, no OCR, no CLIP: corpus evidence alone still answers."""
    monkeypatch.setattr(visuals.rag_agent, "retrieve_rows",
                        lambda q, lang=None, k=6, **kw: ([("s", "en", "H", "ctx", 0.0)], "en"))
    monkeypatch.setattr(visuals.rag_agent, "ollama_chat",
                        lambda q, ctx: f"ANSWER[{ctx[:30]}]")
    text, lang = visuals.analyze_image_sync(
        b"\xff\xd8img", "what is this?",
        connect=lambda: None,  # configured-DB seam; retrieve is stubbed anyway
        embed=lambda data: None,
        ocr=lambda data: "",
        describe=lambda data, q="": "")
    assert lang == "en" and text.startswith("ANSWER[Retrieved corpus context:")


def test_analyze_image_sync_raises_without_any_evidence(monkeypatch):
    monkeypatch.setattr(visuals.rag_agent, "retrieve_rows",
                        lambda q, lang=None, k=6, **kw: ([], "en"))
    with pytest.raises(RuntimeError, match="no image description"):
        visuals.analyze_image_sync(
            b"\xff\xd8img", "?", connect=lambda: None,
            embed=lambda data: None, ocr=lambda data: "",
            describe=lambda data, q="": "")


def test_analyze_image_sync_requires_configured_db(monkeypatch):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    with pytest.raises(RuntimeError, match="SUPABASE_DB_URL is not set"):
        visuals.analyze_image_sync(b"\xff\xd8img", "?")


def test_service_analyze_image_tool(monkeypatch):
    from fitme.edna.service import EdnaService

    seen = {}
    monkeypatch.setattr(visuals.rag_agent, "retrieve_rows",
                        lambda q, lang=None, k=6, **kw: ([("s", "en", "H", "ctx", 0.0)], "en"))
    monkeypatch.setattr(visuals.rag_agent, "ollama_chat",
                        lambda q, ctx: seen.update(ctx=ctx) or "grounded answer")
    svc = EdnaService(connect=lambda: None)
    out = svc.call_tool("analyze_image", {
        "image_base64": base64.b64encode(b"\xff\xd8img").decode(),
        "mime": "image/jpeg", "question": "analyse this"})
    assert out["answer"] == "grounded answer" and out["lang"] == "en"
    assert "Retrieved corpus context" in seen["ctx"]
    with pytest.raises(ValueError, match="empty"):
        svc.analyze_image("")


# -------------------------------------------------------- static hosting

def _make_dist(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>avatar app</html>")
    (dist / "assets" / "index-abc.js").write_text("console.log(1)")
    (dist / "config.json").write_text('{"backend": "websocket", "url": "/avatar-ws"}')
    return dist


def test_avatar_static_routes(tmp_path, monkeypatch):
    from fitme.server import static as web

    monkeypatch.setenv("FITME_AVATAR_UI", str(_make_dist(tmp_path)))
    monkeypatch.setenv("EDNA_AVATAR_PORT", "8765")

    resp = web.static_response("GET", "/avatar/")
    assert resp.status == 200 and "avatar app" in resp.body
    resp = web.static_response("GET", "/avatar/assets/index-abc.js")
    assert resp.status == 200 and b"console.log" in resp.body

    cfg = web.static_response("GET", "/avatar/config.json", host="myhost.test:18080")
    body = json.loads(cfg.body)
    assert body["backend"] == "websocket"
    assert body["url"] == "ws://myhost.test:8765/avatar"   # dynamic, not the dist file

    assert web.static_response("GET", "/avatar/../pyproject.toml").status == 404
    assert web.static_response("GET", "/avatar/nope.js").status == 404
    assert web.static_response("GET", "/avatar/some/route").status == 200  # SPA fallback


def test_avatar_static_unset_falls_through(monkeypatch):
    from fitme.server import static as web

    monkeypatch.delenv("FITME_AVATAR_UI", raising=False)
    assert web.static_response("GET", "/avatar/") is None


def test_avatar_static_missing_dist_is_503(tmp_path, monkeypatch):
    from fitme.server import static as web

    monkeypatch.setenv("FITME_AVATAR_UI", str(tmp_path / "nope"))
    resp = web.static_response("GET", "/avatar/")
    assert resp.status == 503 and "not installed" in resp.body


def test_audio_route_served_by_main_handler(tmp_path, monkeypatch):
    from fitme.server import static as web

    monkeypatch.setenv("FITME_AVATAR", "1")
    monkeypatch.setenv("FITME_AUDIO_DIR", str(tmp_path))
    (tmp_path / "r1-0.mp3").write_bytes(b"ID3fake")
    resp = web.static_response("GET", "/audio/r1-0.mp3")
    assert resp.status == 200 and resp.ctype == "audio/mpeg"
    assert web.static_response("GET", "/audio/missing.mp3").status == 404
    assert web.static_response("GET", "/audio/../etc.mp3").status == 404

    monkeypatch.setenv("FITME_AVATAR", "0")
    assert web.static_response("GET", "/audio/r1-0.mp3") is None


# ------------------------------------------------------- live WS round-trip

def _free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.mark.skipif(sys.version_info < (3, 11), reason="websockets async API")
def test_avatar_ws_round_trip(monkeypatch):
    pytest.importorskip("websockets")
    fake = FakeService("Live answer about hoodies.")
    monkeypatch.setattr(av, "_SERVICE", fake)
    port = _free_port()
    av.serve_avatar_thread("127.0.0.1", port)  # no audio server in embedded mode

    async def round_trip():
        from websockets.asyncio.client import connect

        async with connect(f"ws://127.0.0.1:{port}/avatar") as ws:
            await ws.send(json.dumps({"type": "hello"}))
            first = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            assert first["type"] == "session"
            await ws.send(json.dumps({"type": "userText", "text": "hoodie gsm?"}))
            seen = []
            while True:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=15))
                seen.append(msg["type"])
                if msg["type"] == "replyEnd":
                    break
            return seen

    seen = asyncio.run(round_trip())
    assert "speech" in seen and seen[-1] == "replyEnd"
    assert fake.questions == ["hoodie gsm?"]
