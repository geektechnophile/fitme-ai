"""Static web serving (decomposition Phase 8): the S1 component.

Everything that is not `/api/*` and not the DB-backed `/page` lives here: the
thin mobile client (`/app`, `/brain`), the upgrade prototype (`/upgrade`,
its built assets, `models.json`, `assets-obj/*.obj`) and the `/` front-door
redirect. The module is stdlib-only so it can run three ways:

* embedded in the API process (`api.py` delegates these routes here),
* as the standalone web server (`python -m fitme.server.static`), which
  serves the same trees from disk and proxies `/api/*` + `/page` to
  `FITME_API_ORIGIN` when one is configured,
* in the slim `Dockerfile.web` image (package inits + this file + `client/`).

`FITME_STATIC_ORIGIN` (e.g. `https://cdn.example.com`): when set, the API
302-redirects every static GET to that origin instead of serving bytes, so an
external static host can own the assets without touching API code. The
shipped upgrade bundle bakes its `BASE_URL` in at build time, which is why
the redirect lives server-side. Note the cross-origin fetch needs the static
host to send `Access-Control-Allow-Origin: *` (the standalone server does);
a redirect loop is possible if the origin points back at this API.

Cache policy: built upgrade assets are content-hashed by Vite -> immutable;
OBJ models may be swapped in place -> 1h; `models.json` is generated ->
no-cache; client files get no-store (added by the serving handler, matching
the monolith's existing behaviour).
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

_REPO_CLIENT = Path(__file__).resolve().parents[3] / "client"

CLIENT = Path(os.environ.get("FITME_CLIENT_ROOT") or _REPO_CLIENT)
CLIENT_FILES = {"index.html", "app.js", "style.css", "brain.html", "plm-dashboard.js", "plm-dashboard.css"}
UPGRADE_ROOT = CLIENT / "upgrade"
UPGRADE_DIST = UPGRADE_ROOT / "built"
UPGRADE_MODELS = UPGRADE_ROOT / "assets-obj"
UPGRADE_ASSET_TYPES = {
    ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".obj": "text/plain; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp", ".svg": "image/svg+xml",
    ".woff": "font/woff", ".woff2": "font/woff2", ".wasm": "application/wasm",
}


class Response:
    def __init__(self, status: int, body, ctype: str = "application/json",
                 headers: dict[str, str] | None = None):
        self.status, self.body, self.ctype = status, body, ctype
        self.headers = headers or {}


def ok(data) -> Response:
    return Response(200, json.dumps(data, indent=1) + "\n")


def bad(status: int, message: str) -> Response:
    return Response(status, json.dumps({"error": message}) + "\n")


def static_origin() -> str:
    """The configured external static origin ('' = serve from this process)."""
    return (os.environ.get("FITME_STATIC_ORIGIN") or "").rstrip("/")


def client_file(name: str) -> Response:
    """One thin-client file by whitelisted name (nothing else leaves disk)."""
    if name not in CLIENT_FILES:
        return bad(404, "no such client file")
    path = CLIENT / name
    if not path.is_file():
        return bad(404, "the thin client is not installed")
    ctype = {"html": "text/html; charset=utf-8", "js": "text/javascript; charset=utf-8",
             "css": "text/css; charset=utf-8"}[path.suffix.lstrip(".")]
    return Response(200, path.read_text(), ctype)


def upgrade_index() -> Response:
    """The built upgrade page (503 with restore guidance when files are missing)."""
    dist_root = UPGRADE_DIST.resolve()
    page = UPGRADE_DIST / "index.html"
    if (not dist_root.is_relative_to(UPGRADE_ROOT.resolve()) or
            not page.resolve().is_relative_to(dist_root) or not page.is_file()):
        return Response(503, "<!doctype html><title>Upgrade unavailable</title>"
                        "<h1>Upgrade page files are missing</h1>"
                        "<p>Restore the supplied <code>client/upgrade/built</code> "
                        "files and reload.</p>",
                        "text/html; charset=utf-8")
    return Response(200, page.read_text(encoding="utf-8"), "text/html; charset=utf-8")


def upgrade_asset(asset: str) -> Response:
    """One flat built asset (content-hashed filename -> immutable cache)."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", asset) or ".." in asset:
        return bad(404, "no such upgrade asset")
    ctype = UPGRADE_ASSET_TYPES.get(Path(asset).suffix.lower())
    if ctype is None:
        return bad(404, "no such upgrade asset")
    dist_root = UPGRADE_DIST.resolve()
    if not dist_root.is_relative_to(UPGRADE_ROOT.resolve()):
        return bad(404, "no such upgrade asset")
    asset_root = (dist_root / "assets").resolve()
    path = (asset_root / asset).resolve()
    if (not asset_root.is_relative_to(dist_root) or
            not path.is_relative_to(asset_root) or not path.is_file()):
        return bad(404, "no such upgrade asset")
    return Response(200, path.read_bytes(), ctype,
                    {"Cache-Control": "public, max-age=31536000, immutable"})


def models_manifest() -> Response:
    """The OBJ model list, discovered live so new models need no rebuild."""
    root = UPGRADE_ROOT.resolve()
    models = UPGRADE_MODELS.resolve()
    if not models.is_relative_to(root) or not models.is_dir():
        return bad(404, "upgrade models are unavailable")
    files = sorted(path.name for path in models.iterdir()
                   if path.suffix.lower() == ".obj" and path.is_file()
                   and path.resolve().is_relative_to(models))
    response = ok({"models": files})
    response.headers["Cache-Control"] = "no-cache"
    return response


def model_file(name: str) -> Response:
    """One OBJ model by flat name (no directories, no symlinks out)."""
    root = UPGRADE_ROOT.resolve()
    models = UPGRADE_MODELS.resolve()
    if not models.is_relative_to(root) or not models.is_dir():
        return bad(404, "upgrade models are unavailable")
    if (not name or "/" in name or "\\" in name or "\0" in name or
            Path(name).suffix.lower() != ".obj"):
        return bad(404, "no such upgrade model")
    path = (models / name).resolve()
    if not path.is_relative_to(models) or not path.is_file():
        return bad(404, "no such upgrade model")
    return Response(200, path.read_bytes(), "text/plain; charset=utf-8",
                    {"Cache-Control": "public, max-age=3600"})


def _redirect(path: str) -> Response:
    return Response(302, "moved\n", "text/plain; charset=utf-8",
                    {"Location": f"{static_origin()}{path}"})


def _avatar_enabled() -> bool:
    return os.environ.get("FITME_AVATAR", "").strip().lower() in ("1", "true", "yes")


def _avatar_ui_root() -> Path | None:
    """The Edna avatar UI dist tree (FITME_AVATAR_UI), or None when unset.
    Read per call so tests/deployments can inject it via env."""
    raw = (os.environ.get("FITME_AVATAR_UI") or "").strip()
    return Path(raw) if raw else None


def _audio_dir() -> Path:
    """Avatar reply-audio dir — mirrors fitme.edna.avatar_server.audio_dir
    (this module is stdlib-only; keep the resolution in sync)."""
    return Path(os.environ.get("FITME_AUDIO_DIR")
                or os.environ.get("EDNA_AUDIO_DIR")
                or str(Path(tempfile.gettempdir()) / "edna-tts"))


def _avatar_config(host: str) -> Response:
    """Dynamic /avatar/config.json: point the UI at this backend's avatar
    WebSocket (same host the page was served from, avatar port). The dist
    ships a /avatar-ws relative config for nginx-proxied deployments;
    served from fitme, the WS lives on its own port instead."""
    ws_port = (os.environ.get("EDNA_AVATAR_PORT") or "8765").strip()
    hostname = (host or os.environ.get("FITME_AVATAR_PUBLIC_HOST") or "").strip()
    if hostname.startswith("["):  # IPv6 literal in Host header
        hostname = hostname[:hostname.find("]") + 1] if "]" in hostname else hostname
    else:
        hostname = hostname.split(":")[0]
    hostname = hostname or "127.0.0.1"
    data = {"backend": "websocket",
            "url": f"ws://{hostname}:{ws_port}/avatar",
            "token": os.environ.get("EDNA_AVATAR_TOKEN", ""),
            "assistantName": os.environ.get("FITME_AVATAR_NAME", "Edna")}
    response = ok(data)
    response.headers["Cache-Control"] = "no-cache"
    return response


def _avatar_response(path: str, host: str) -> Response | None:
    """Serve the Edna avatar UI dist under /avatar/ (merged topology, §9).

    None when FITME_AVATAR_UI is unset (route not ours). The dist is a
    Vite build with base './', so relative assets resolve under /avatar/.
    """
    root = _avatar_ui_root()
    if root is None:
        return None
    resolved_root = root.resolve()
    page = resolved_root / "index.html"
    if path in ("/avatar", "/avatar/"):
        rel = "index.html"
    elif path == "/avatar/config.json":
        return _avatar_config(host)
    else:
        rel = path[len("/avatar/"):]
    if not page.is_file():
        return Response(503, "<!doctype html><title>Avatar unavailable</title>"
                        "<h1>Edna avatar UI is not installed</h1>"
                        "<p>Build the avatar UI in the Edna repo "
                        "(<code>cd avatar-ui &amp;&amp; npm install &amp;&amp; "
                        "npm run build</code>) and point FITME_AVATAR_UI at its "
                        "<code>dist/</code> folder, then reload.</p>",
                        "text/html; charset=utf-8")
    if rel == "index.html":
        return Response(200, page.read_text(encoding="utf-8"),
                        "text/html; charset=utf-8", {"Cache-Control": "no-cache"})
    target = (resolved_root / rel).resolve()
    if not target.is_relative_to(resolved_root) or not target.is_file():
        # SPA fallback for extensionless paths; real missing files 404.
        if "." not in Path(rel).name:
            return Response(200, page.read_text(encoding="utf-8"),
                            "text/html; charset=utf-8", {"Cache-Control": "no-cache"})
        return bad(404, "no such avatar asset")
    ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    headers = {"Cache-Control": "no-cache"} if target.name in ("sw.js", "config.json")         else {"Cache-Control": "public, max-age=3600"}
    return Response(200, target.read_bytes(), ctype, headers)


def _audio_response(path: str) -> Response | None:
    """Avatar reply audio (/audio/<file>.mp3) served by the main handler
    when the avatar backend is embedded (FITME_AVATAR=1) — same files the
    standalone :8766 audio server serves, so the UI needs no proxy."""
    if not _avatar_enabled():
        return None
    name = path[len("/audio/"):]
    if "/" in name or "\\" in name or not name.endswith(".mp3"):
        return bad(404, "no such audio file")
    target = (_audio_dir() / name).resolve()
    if not target.is_relative_to(_audio_dir().resolve()) or not target.is_file():
        return bad(404, "no such audio file")
    return Response(200, target.read_bytes(), "audio/mpeg",
                    {"Cache-Control": "public, max-age=3600"})


def static_response(method: str, path: str, host: str = "") -> Response | None:
    """The route table for everything static; None means 'not mine' (API owns it).

    With FITME_STATIC_ORIGIN set, every static GET/HEAD 302s to that origin
    (the `/` front door included: straight to `{origin}/app`).
    """
    if method in ("GET", "HEAD") and path.startswith("/audio/"):
        audio = _audio_response(path)
        if audio is not None:
            return audio
    if method in ("GET", "HEAD") and (path == "/avatar" or path.startswith("/avatar/")):
        avatar = _avatar_response(path, host)
        if avatar is not None:
            return avatar
    redirect = static_origin() if method in ("GET", "HEAD") else ""
    if method == "GET" and path == "/":
        # `/` is only a front door: the app itself lives at `/app` (owner, 24 Dec).
        if redirect:
            return _redirect("/app")
        return Response(302, "moved to /app\n", "text/plain; charset=utf-8",
                        {"Location": "/app"})
    if method in ("GET", "HEAD") and path in ("/upgrade", "/upgrade/"):
        return _redirect(path) if redirect else upgrade_index()
    if method in ("GET", "HEAD") and path == "/upgrade/models.json":
        return _redirect(path) if redirect else models_manifest()
    if method in ("GET", "HEAD") and path.startswith("/upgrade/assets-obj/"):
        name = path[len("/upgrade/assets-obj/"):]
        return _redirect(path) if redirect else model_file(name)
    if method in ("GET", "HEAD") and path.startswith("/upgrade/assets/"):
        name = path[len("/upgrade/assets/"):]
        return _redirect(path) if redirect else upgrade_asset(name)
    if method == "GET" and (path == "/app" or path.startswith("/app/")):
        if redirect:
            return _redirect(path)
        name = "index.html" if path == "/app" else path[len("/app/"):]
        return client_file(name)
    if method == "GET" and path == "/brain":
        return _redirect(path) if redirect else client_file("brain.html")
    return None


# ---- the standalone web server (S1) -----------------------------------------

_HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "te", "trailer",
               "upgrade", "proxy-authorization", "proxy-authenticate"}


def _proxy(handler: BaseHTTPRequestHandler, method: str, origin: str, body: bytes) -> None:
    """Forward one API request to `origin`, streaming the response back.

    Request bodies arrive already buffered by the caller (the static handler
    reads Content-Length; chunked uploads are not supported — browsers send a
    length for form/fetch bodies). Responses stream chunk-by-chunk so SSE and
    long agent runs are never buffered whole, and no socket timeout is set:
    an agent run may legitimately take minutes.
    """
    import http.client

    parts = urlsplit(origin)
    conn = http.client.HTTPConnection(parts.hostname, parts.port or 80, timeout=None)
    headers = {k: v for k, v in handler.headers.items()
               if k.lower() not in _HOP_BY_HOP | {"host", "content-length"}}
    headers["Host"] = parts.netloc
    if body:
        headers["Content-Length"] = str(len(body))
    try:
        conn.request(method, handler.path, body=body or None, headers=headers)
        upstream = conn.getresponse()
    except OSError as e:
        payload = (json.dumps({"error": f"the API upstream is unreachable: {e}"}) + "\n").encode()
        handler.send_response(502)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(payload)))
        handler.end_headers()
        if method != "HEAD":
            handler.wfile.write(payload)
        return
    handler.send_response(upstream.status, upstream.reason)
    for key, value in upstream.getheaders():
        if key.lower() not in _HOP_BY_HOP:
            handler.send_header(key, value)
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.end_headers()
    try:
        while True:
            chunk = upstream.read1(65536)
            if not chunk:
                break
            handler.wfile.write(chunk)
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        pass
    finally:
        conn.close()


def make_web_server(client_root: Path, api_origin: str = "",
                    host: str = "0.0.0.0", port: int = 8080) -> ThreadingHTTPServer:
    def configure(root: Path) -> None:
        global CLIENT, UPGRADE_ROOT, UPGRADE_DIST, UPGRADE_MODELS
        CLIENT = Path(root)
        UPGRADE_ROOT = CLIENT / "upgrade"
        UPGRADE_DIST = UPGRADE_ROOT / "built"
        UPGRADE_MODELS = UPGRADE_ROOT / "assets-obj"

    configure(client_root)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet
            pass

        def _run(self, method: str):
            url = urlsplit(self.path)
            path = unquote(url.path)
            if path.startswith("/api/") or path == "/page":
                if not api_origin:
                    payload = (json.dumps({"error": "this static server has no API upstream; "
                                            "set FITME_API_ORIGIN or use the API origin"}) + "\n").encode()
                    self.send_response(503)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    if method != "HEAD":
                        self.wfile.write(payload)
                    return
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                _proxy(self, method, api_origin, body)
                return
            response = static_response(method, path, self.headers.get("Host", ""))
            if response is None:
                response = bad(404, "no such path")
            payload = response.body.encode() if isinstance(response.body, str) else response.body
            self.send_response(response.status)
            self.send_header("Content-Type", response.ctype)
            self.send_header("Access-Control-Allow-Origin", "*")
            for key, value in response.headers.items():
                self.send_header(key, value)
            if "Cache-Control" not in response.headers:
                self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(payload)

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_DELETE(self):
            self._run("DELETE")

        def do_HEAD(self):
            self._run("HEAD")

    return ThreadingHTTPServer((host, port), Handler)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.server.static",
                                description="Serve the static web trees; proxy /api to the API origin.")
    p.add_argument("--root", default=os.environ.get("FITME_CLIENT_ROOT"),
                   help="client/ directory (default: FITME_CLIENT_ROOT or the repo layout)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--api-origin", default=os.environ.get("FITME_API_ORIGIN", ""),
                   help="API base URL for the /api proxy, e.g. http://fitme-api:8080")
    a = p.parse_args(argv)
    root = Path(a.root) if a.root else _REPO_CLIENT
    server = make_web_server(root, a.api_origin.rstrip("/"), a.host, a.port)
    print(f"fitme static web — {Path(root).resolve()} on {a.host}:{a.port}"
          f"{f', /api -> {a.api_origin}' if a.api_origin else ', no API upstream'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
