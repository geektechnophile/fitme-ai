"""Consolidation: single-gateway live proxies — /mcp (HTTP forward) and
/v1/ws/avatar (WebSocket upgrade relay) exercised over real sockets with
fake loopback upstreams, exactly as browsers reach them on one port."""

import http.client
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from fitme.server.api import App, make_server
from fitme.server.db import Database
from fitme.server.storage import DataRoot


@pytest.fixture()
def live(tmp_path, monkeypatch):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    app = App(db, root, queue=None, builder=lambda *a, **k: {"ok": True},
              agent=lambda *a: None)
    server = make_server(app, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_address[1]
    server.shutdown()


def _fake_mcp_upstream():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = json.dumps({"upstream": "mcp", "path": self.path}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_mcp_is_proxied_on_the_gateway_port(live, monkeypatch):
    upstream = _fake_mcp_upstream()
    monkeypatch.setenv("FITME_EDNA_MCP_PORT", str(upstream.server_address[1]))
    try:
        conn = http.client.HTTPConnection("127.0.0.1", live, timeout=10)
        conn.request("GET", "/mcp/healthz")
        resp = conn.getresponse()
        body = json.loads(resp.read())
        conn.close()
        assert resp.status == 200 and body["upstream"] == "mcp"
        assert body["path"] == "/mcp/healthz"
    finally:
        upstream.shutdown()


def test_mcp_upstream_down_is_honest_502(live, monkeypatch):
    monkeypatch.setenv("FITME_EDNA_MCP_PORT", "9")  # nothing listens on discard
    conn = http.client.HTTPConnection("127.0.0.1", live, timeout=10)
    conn.request("GET", "/mcp")
    resp = conn.getresponse()
    body = json.loads(resp.read())
    conn.close()
    assert resp.status == 502 and "MCP upstream unavailable" in body["error"]


def test_ws_avatar_upgrade_is_relayed_verbatim(live, monkeypatch):
    seen = {}

    def upstream():
        with socket.socket() as srv:
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", 0))
            srv.listen(1)
            seen["port"] = srv.getsockname()[1]
            seen["ready"].set()
            conn, _ = srv.accept()
            with conn:
                data = b""
                while b"\r\n\r\n" not in data:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                seen["request"] = data.decode("latin1")
                conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n"
                             b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                             b"Sec-WebSocket-Accept: canned-accept\r\n\r\n")
                conn.recv(4096)  # hold briefly; proxy pumps frames

    seen["ready"] = threading.Event()
    t = threading.Thread(target=upstream, daemon=True)
    t.start()
    assert seen["ready"].wait(5)
    monkeypatch.setenv("EDNA_AVATAR_PORT", str(seen["port"]))

    with socket.create_connection(("127.0.0.1", live), timeout=10) as client:
        client.sendall(b"GET /v1/ws/avatar HTTP/1.1\r\nHost: example.test\r\n"
                       b"Upgrade: websocket\r\nConnection: Upgrade\r\n"
                       b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
                       b"Sec-WebSocket-Version: 13\r\n\r\n")
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = client.recv(4096)
            if not chunk:
                break
            data += chunk
    text = data.decode("latin1")
    assert "101 Switching Protocols" in text and "canned-accept" in text
    # upstream saw the avatar path (not the gateway path) and our key verbatim
    assert seen["request"].startswith("GET /avatar HTTP/1.1")
    assert "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==" in seen["request"]
    t.join(timeout=5)
