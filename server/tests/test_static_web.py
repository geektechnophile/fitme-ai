"""Phase 8: static routes extracted to fitme.server.static + standalone web server."""

import http.client
import json
import threading

import pytest

from fitme.server import static as web


@pytest.fixture
def client_tree(tmp_path, monkeypatch):
    """A minimal client/ tree with every whitelisted file and one OBJ model."""
    (tmp_path / "index.html").write_text("<h1>app</h1>")
    (tmp_path / "brain.html").write_text("<h1>brain</h1>")
    (tmp_path / "app.js").write_text("console.log(1)")
    (tmp_path / "style.css").write_text("body{}")
    dist = tmp_path / "upgrade" / "built"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<script src="/upgrade/assets/index-Ab12Cd34.js"></script>')
    (dist / "assets" / "index-Ab12Cd34.js").write_bytes(b"export {};")
    models = tmp_path / "upgrade" / "assets-obj"
    models.mkdir(parents=True)
    (models / "penguin.obj").write_bytes(b"v 0 0 0\n")
    monkeypatch.setattr(web, "CLIENT", tmp_path)
    monkeypatch.setattr(web, "UPGRADE_ROOT", tmp_path / "upgrade")
    monkeypatch.setattr(web, "UPGRADE_DIST", dist)
    monkeypatch.setattr(web, "UPGRADE_MODELS", models)
    monkeypatch.delenv("FITME_STATIC_ORIGIN", raising=False)
    return tmp_path


def test_client_routes_and_whitelist(client_tree):
    assert web.static_response("GET", "/").headers["Location"] == "/app"
    assert web.static_response("GET", "/app").body == "<h1>app</h1>"
    assert web.static_response("GET", "/app/app.js").status == 200
    assert web.static_response("GET", "/brain").body == "<h1>brain</h1>"
    assert web.static_response("GET", "/app/secret.txt").status == 404
    assert web.static_response("GET", "/app/../static.py").status == 404
    assert web.static_response("POST", "/app") is None  # non-GET falls through to the API


def test_upgrade_routes_and_cache_policy(client_tree):
    page = web.static_response("GET", "/upgrade")
    assert page.status == 200 and "index-Ab12Cd34" in page.body
    asset = web.static_response("GET", "/upgrade/assets/index-Ab12Cd34.js")
    assert asset.status == 200
    assert asset.headers["Cache-Control"] == "public, max-age=31536000, immutable"
    manifest = web.static_response("GET", "/upgrade/models.json")
    assert json.loads(manifest.body) == {"models": ["penguin.obj"]}
    assert manifest.headers["Cache-Control"] == "no-cache"
    model = web.static_response("GET", "/upgrade/assets-obj/penguin.obj")
    assert model.body == b"v 0 0 0\n"
    assert model.headers["Cache-Control"] == "public, max-age=3600"
    for bad_path in ("/upgrade/assets-obj/../brain.html", "/upgrade/assets-obj/x.txt",
                     "/upgrade/assets/missing.js", "/upgrade/assets-obj/missing.obj"):
        assert web.static_response("GET", bad_path).status == 404, bad_path


def test_static_origin_redirects_every_static_route(client_tree, monkeypatch):
    monkeypatch.setenv("FITME_STATIC_ORIGIN", "https://cdn.example.test/")
    for path in ("/app", "/brain", "/upgrade", "/upgrade/models.json",
                 "/upgrade/assets/index-Ab12Cd34.js", "/upgrade/assets-obj/penguin.obj"):
        resp = web.static_response("GET", path)
        assert resp.status == 302, path
        assert resp.headers["Location"] == f"https://cdn.example.test{path}", path
    # the front door goes straight to the app on the static origin (one hop)
    assert web.static_response("GET", "/").headers["Location"] == "https://cdn.example.test/app"
    # /api is never ours to redirect
    assert web.static_response("GET", "/api/health") is None


# ---- the standalone server over a real socket -------------------------------

def _serve(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


def _request(port, method, path, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request(method, path, body=body)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, resp.getheaders(), data


def test_standalone_server_proxies_api_and_serves_static(client_tree, tmp_path):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    seen = {}

    class FakeApi(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _answer(self, method):
            length = int(self.headers.get("Content-Length") or 0)
            seen["body"] = self.rfile.read(length) if length else b""
            payload = json.dumps({"method": method, "path": self.path}).encode()
            self.send_response(201 if method == "POST" else 200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            self._answer("GET")

        def do_POST(self):
            self._answer("POST")

    upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeApi)
    _serve(upstream)
    origin = f"http://127.0.0.1:{upstream.server_address[1]}"
    server = web.make_web_server(client_tree, origin, "127.0.0.1", 0)
    _serve(server)
    port = server.server_address[1]
    try:
        status, headers, data = _request(port, "GET", "/app")
        assert status == 200 and data == b"<h1>app</h1>"
        assert ("Access-Control-Allow-Origin", "*") in headers
        status, _, data = _request(port, "POST", "/api/jobs", b'{"x": 1}')
        assert status == 201 and seen["body"] == b'{"x": 1}'
        assert json.loads(data)["path"] == "/api/jobs"
        status, _, _ = _request(port, "GET", "/page?embed=1")
        assert status == 200  # proxied like the API paths
        status, _, _ = _request(port, "GET", "/nope")
        assert status == 404
    finally:
        server.shutdown()
        upstream.shutdown()


def test_standalone_server_without_upstream_is_honest(client_tree):
    server = web.make_web_server(client_tree, "", "127.0.0.1", 0)
    _serve(server)
    try:
        status, _, data = _request(server.server_address[1], "GET", "/api/health")
        assert status == 503 and "FITME_API_ORIGIN" in json.loads(data)["error"]
        status, _, _ = _request(server.server_address[1], "GET", "/upgrade")
        assert status == 200
    finally:
        server.shutdown()
