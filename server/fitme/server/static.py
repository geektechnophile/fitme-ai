"""Static web serving (single UI module): the S1 component.

Everything that is not API JSON lives here. There is exactly ONE served
frontend — the unified `avatar-ui` SPA at `/avatar/` (FitMe Core, Studio and
the Edna Dock/Watch views; see `src/ui/AppShell.tsx`). The legacy `client/`
surfaces are retired: `/app`, `/brain`, `/upgrade` and `/page` answer 302
redirects into the matching SPA view (`?view=core|studio&tab=…`), and `/` is
the front door to `/avatar/`. `src/ui/StudioView` owns the Pipeline/Brain/
Upgrade/Page screens; Three.js stays isolated in the Dock's Stage3D chunk.

The module is stdlib-only so it can run three ways: embedded in the API
process (`api.py` delegates here), as the standalone web server
(`python -m fitme.server.static`, proxying `/api/*`, `/v1/*`, `/mcp`, `/page`
and `/audio/*` to `FITME_API_ORIGIN`), and in the slim `Dockerfile.web`
image (package inits + this file + the prebuilt avatar-ui dist).

`FITME_STATIC_ORIGIN`: when set, the API 302-redirects every static GET to
that origin (external static hosting) instead of serving bytes.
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

_REPO_ROOT = Path(__file__).resolve().parents[3]
# Legacy standalone-server default root (the pre-unification client/ tree);
# kept only so old --root invocations still resolve to a sane dist parent.
_REPO_CLIENT = _REPO_ROOT / "avatar-ui"

# Upgrade bundle (moved out of the retired client/ tree): the prebuilt Vite
# app under avatar-ui/upgrade/built + its OBJ models. It is served at
# /upgrade/ (absolute asset URLs) and embedded by the SPA's Studio/Upgrade
# route in an iframe; /api/* calls inside keep working via the gateway.
_UPGRADE_ASSET_TYPES = {
    ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8", ".json": "application/json",
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml", ".woff2": "font/woff2", ".wasm": "application/wasm",
    ".glb": "model/gltf-binary", ".gltf": "model/gltf+json",
    ".obj": "text/plain; charset=utf-8",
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


def _upgrade_root() -> Path | None:
    """The upgrade bundle root (avatar-ui/upgrade), or None when absent.

    Resolution: FITME_UPGRADE_ROOT env; else sibling `upgrade/` of the
    avatar-ui dist dir (FITME_AVATAR_UI parent, or dist/upgrade); else the
    repo layout. Read per call so tests/deployments can inject it via env.
    """
    raw = (os.environ.get("FITME_UPGRADE_ROOT") or "").strip()
    if raw:
        return Path(raw)
    cands: list[Path] = []
    dist = _avatar_ui_root()
    if dist is not None:
        cands += [dist.parent / "upgrade", dist / "upgrade"]
    cands.append(_REPO_CLIENT / "upgrade")
    for cand in cands:
        if (cand / "built" / "index.html").is_file():
            return cand
    return None


def _upgrade_response(path: str) -> Response | None:
    """The legacy upgrade bundle at /upgrade/ (embedded by the SPA Studio
    route). None when no bundle root resolves (route falls through to the
    SPA redirect). Flat names only — no traversal, no symlinks out."""
    root = _upgrade_root()
    if root is None:
        return None
    if path in ("/upgrade", "/upgrade/"):
        index = (root / "built" / "index.html").resolve()
        if not index.is_file():
            return bad(503, "upgrade bundle is not built; run the build in "
                            "avatar-ui/upgrade (npm run build) or set FITME_UPGRADE_ROOT")
        return Response(200, index.read_bytes(), "text/html; charset=utf-8",
                        {"Cache-Control": "no-store"})
    if path == "/upgrade/models.json":
        models = (root / "assets-obj").resolve()
        if not models.is_relative_to(root.resolve()) or not models.is_dir():
            return bad(404, "upgrade models are unavailable")
        files = sorted(f.name for f in models.iterdir()
                       if f.suffix.lower() == ".obj" and f.is_file()
                       and f.resolve().is_relative_to(models))
        resp = ok({"models": files})
        resp.headers["Cache-Control"] = "no-cache"
        return resp
    if path.startswith("/upgrade/assets/"):
        asset = path[len("/upgrade/assets/"):]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", asset) or ".." in asset:
            return bad(404, "no such upgrade asset")
        ctype = _UPGRADE_ASSET_TYPES.get(Path(asset).suffix.lower())
        if ctype is None:
            return bad(404, "no such upgrade asset")
        built_root = (root / "built").resolve()
        asset_root = (built_root / "assets")
        # A symlinked assets/ dir resolving outside built/ is rejected, as
        # is any file symlink escaping the assets root (containment on the
        # fully resolved paths).
        if not asset_root.resolve().is_relative_to(built_root):
            return bad(404, "no such upgrade asset")
        target = (asset_root / asset).resolve()
        if not target.is_relative_to(asset_root.resolve()) or not target.is_file():
            return bad(404, "no such upgrade asset")
        return Response(200, target.read_bytes(), ctype,
                        {"Cache-Control": "public, max-age=31536000, immutable"})
    if path.startswith("/upgrade/assets-obj/"):
        name = path[len("/upgrade/assets-obj/"):]
        if (not name or "/" in name or "\\" in name or "\0" in name
                or Path(name).suffix.lower() != ".obj"):
            return bad(404, "no such upgrade model")
        models = (root / "assets-obj").resolve()
        if not models.is_relative_to(root.resolve()):
            return bad(404, "no such upgrade model")
        target = (models / name).resolve()
        if not target.is_relative_to(models) or not target.is_file():
            return bad(404, "no such upgrade model")
        return Response(200, target.read_bytes(), "text/plain; charset=utf-8",
                        {"Cache-Control": "public, max-age=3600"})
    return None


def _audio_dir() -> Path:
    """Avatar reply-audio dir — mirrors fitme.edna.avatar_server.audio_dir
    (this module is stdlib-only; keep the resolution in sync)."""
    return Path(os.environ.get("FITME_AUDIO_DIR")
                or os.environ.get("EDNA_AUDIO_DIR")
                or str(Path(tempfile.gettempdir()) / "edna-tts"))


def _avatar_config(host: str) -> Response:
    """Dynamic /avatar/config.json for the single-origin gateway: the avatar
    WebSocket is proxied by the API handler at /v1/ws/avatar (one port), so
    the browser needs only a relative URL. `gatewayToken` (FITME_GATEWAY_TOKEN)
    is presented by the SPA on /v1/* calls when set."""
    data = {"backend": "websocket",
            "url": "/v1/ws/avatar",
            "token": os.environ.get("EDNA_AVATAR_TOKEN", ""),
            "gatewayToken": os.environ.get("FITME_GATEWAY_TOKEN", ""),
            "assistantName": os.environ.get("FITME_AVATAR_NAME", "Edna"),
            "unifiedStream": True}
    response = ok(data)
    response.headers["Cache-Control"] = "no-cache"
    return response


def _avatar_response(path: str, host: str) -> Response | None:
    """Serve the Edna avatar UI dist under /avatar/ (merged topology).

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
    if target.name in ("sw.js", "config.json"):
        headers = {"Cache-Control": "no-cache"}
    elif rel.startswith("assets/"):
        # Vite content-hashed bundles: immutable — repeat loads cost ~0 bytes.
        headers = {"Cache-Control": "public, max-age=31536000, immutable"}
    else:  # stable-named tiers (models/*.glb, faces.webp): SW precache governs freshness
        headers = {"Cache-Control": "public, max-age=3600"}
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
    if method in ("GET", "HEAD") and path.startswith("/upgrade/"):
        if static_origin():
            return _redirect(path)  # external static hosting owns the bundle too
        upgrade = _upgrade_response(path)
        if upgrade is not None:
            return upgrade
    # Single UI module: every legacy surface redirects into the avatar-ui
    # SPA (FITME_STATIC_ORIGIN prefixes the target when configured).
    if method in ("GET", "HEAD"):
        if path == "/":
            return _redirect("/avatar/")
        if path == "/app" or path.startswith("/app/"):
            return _redirect("/avatar/?view=core&tab=library")
        if path == "/brain":
            return _redirect("/avatar/?view=studio&tab=brain")
        if path == "/upgrade":
            return _redirect("/avatar/?view=studio&tab=upgrade")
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


def make_web_server(api_origin: str = "",
                    host: str = "0.0.0.0", port: int = 8080) -> ThreadingHTTPServer:
    """Standalone static server: serves the avatar-ui dist (when
    FITME_AVATAR_UI points at it) + SPA redirects locally, and proxies the
    API-class paths (/api/, /v1/, /mcp, /page, /audio/) byte-for-byte to
    `api_origin` (split topology; empty origin = 503 for those paths)."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # quiet unless FITME_ACCESS_LOG=1
            if os.environ.get("FITME_ACCESS_LOG"):
                msg = (format % args) if args else str(format)
                msg = re.sub(r"([?&](?:token|access_token|api_key)=)[^&\s'\"]+",
                             r"\1REDACTED", msg, flags=re.IGNORECASE)
                print(msg, file=sys.stderr, flush=True)

        def _run(self, method: str):
            url = urlsplit(self.path)
            path = unquote(url.path)
            if (path.startswith("/api/") or path.startswith("/v1/")
                    or path.startswith("/mcp") or path == "/page"
                    or path.startswith("/audio/")):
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
                                description="Serve the unified avatar-ui SPA; proxy API paths to the API origin.")
    p.add_argument("--root", default=os.environ.get("FITME_CLIENT_ROOT"),
                   help="avatar-ui directory (its dist/ is served at /avatar/; default: repo layout)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--api-origin", default=os.environ.get("FITME_API_ORIGIN", ""),
                   help="API base URL for the /api+/v1+/mcp proxy, e.g. http://fitme-api:8080")
    a = p.parse_args(argv)
    if a.root and "FITME_AVATAR_UI" not in os.environ:
        root = Path(a.root)
        dist = root / "dist"
        os.environ["FITME_AVATAR_UI"] = str(dist if (dist / "index.html").is_file() else root)
    server = make_web_server(a.api_origin.rstrip("/"), a.host, a.port)
    print(f"fitme static web on {a.host}:{a.port}"
          f"{f', API paths -> {a.api_origin}' if a.api_origin else ', no API upstream'}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
