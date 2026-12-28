#!/usr/bin/env python3
"""
Dev server for the pattern-sheet viewer.

    python3 scripts/serve.py [--port 8000]

Serves the repository statically (so patterns/*.svg, *.dxf and the UI work)
and adds two tiny JSON endpoints used by the page:

    GET    /api/sheets        -> patterns/manifest.json (sheet + piece metadata)
    GET    /api/targets       -> what /api/build can create
    POST   /api/build         -> runs the builders (body: {"target": "shirt"})
    DELETE /api/sheets/<stem> -> removes one sheet (svg + dxf + metadata)

Standard library only.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = os.path.join(ROOT, "patterns")
MANIFEST = os.path.join(PATTERNS, "manifest.json")

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from patterncad import manifest as manifest_mod  # noqa: E402

BUILD_TARGETS = ("all", "shirt", "jeans", "hoodie")

MIME_EXTRA = {
    ".svg": "image/svg+xml",
    ".dxf": "application/dxf",
    ".json": "application/json",
    ".js": "text/javascript",
    ".css": "text/css",
    ".html": "text/html",
    ".md": "text/markdown",
}


class Handler(SimpleHTTPRequestHandler):
    server_version = "FitmePatternCAD/1.0"

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    # -- helpers ----------------------------------------------------------
    def _json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _body_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return {}
        if not length:
            return {}
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
            return payload if isinstance(payload, dict) else {}
        except ValueError:
            return {}

    def _run_build(self, target):
        started = time.time()
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "build_all.py"),
             "--target", target],
            cwd=ROOT, capture_output=True, text=True)
        ok = proc.returncode == 0
        log = ((proc.stdout or "") + (proc.stderr or "")).strip()
        data = {"sheets": [], "sheet_count": 0, "piece_count": 0}
        if os.path.exists(MANIFEST):
            try:
                with open(MANIFEST) as fh:
                    data = json.load(fh)
            except ValueError:
                pass
        return {"ok": ok, "target": target, "log": log,
                "seconds": round(time.time() - started, 2),
                "sheet_count": data.get("sheet_count", 0),
                "piece_count": data.get("piece_count", 0),
                "sheets": data.get("sheets", [])}

    def guess_type(self, path):
        ext = os.path.splitext(str(path))[1].lower()
        if ext in MIME_EXTRA:
            return MIME_EXTRA[ext]
        return super().guess_type(path)

    def end_headers(self):
        # always re-fetch patterns: they are regenerated in place
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("  %s\n" % (fmt % args))

    # -- routes -----------------------------------------------------------
    def do_GET(self):
        route = unquote(urlparse(self.path).path)
        if route in ("/", "/index.html"):
            self.send_response(302)
            self.send_header("Location", "/patterns/index.html")
            self.end_headers()
            return
        if route == "/api/sheets":
            if not os.path.exists(MANIFEST):
                self._json({"error": "no manifest — run python3 "
                                     "scripts/build_all.py", "sheets": []}, 404)
                return
            with open(MANIFEST) as fh:
                self._json(json.load(fh))
            return
        if route == "/api/health":
            self._json({"ok": True, "root": ROOT})
            return
        if route == "/api/targets":
            self._json({"targets": [
                {"id": "all", "label": "All sheets"},
                {"id": "shirt", "label": "Men's Oxford Shirt"},
                {"id": "jeans", "label": "Men's 5-Pocket Jeans"},
                {"id": "hoodie", "label": "Men's Pullover Hoodie"},
            ]})
            return
        if route == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def do_POST(self):
        route = unquote(urlparse(self.path).path)
        if route not in ("/api/build", "/api/create"):
            self._json({"ok": False, "error": "unknown endpoint"}, 404)
            return
        payload = self._body_json()
        target = str(payload.get("target") or "all").strip().lower()
        if target not in BUILD_TARGETS:
            self._json({"ok": False, "error": f"unknown target {target!r}",
                        "targets": list(BUILD_TARGETS)}, 400)
            return
        self._json(self._run_build(target))

    def do_DELETE(self):
        route = unquote(urlparse(self.path).path)
        if not route.startswith("/api/sheets/"):
            self._json({"ok": False, "error": "unknown endpoint"}, 404)
            return
        stem = route[len("/api/sheets/"):].strip("/")
        try:
            removed = manifest_mod.delete_sheet(PATTERNS, stem)
        except ValueError as err:
            self._json({"ok": False, "error": str(err)}, 400)
            return
        if not removed:
            self._json({"ok": False, "error": f"no sheet named {stem!r}"}, 404)
            return
        _, data = manifest_mod.write(PATTERNS)
        self._json({"ok": True, "deleted": removed, "stem": stem,
                    "sheet_count": data["sheet_count"],
                    "piece_count": data["piece_count"],
                    "sheets": data["sheets"]})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="0.0.0.0")
    args = ap.parse_args()
    try:
        srv = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as err:
        if err.errno in (48, 98):        # EADDRINUSE (mac / linux)
            print(f"port {args.port} is already in use — the viewer is "
                  f"probably already running.\n"
                  f"  open   http://localhost:{args.port}/\n"
                  f"  or pick another port:  python3 scripts/serve.py --port "
                  f"{args.port + 1}")
            return
        raise
    print(f"Pattern CAD viewer  ->  http://localhost:{args.port}/")
    print(f"  serving {ROOT}")
    print("  POST /api/build {\"target\": \"all|shirt|jeans|hoodie\"}"
          " · DELETE /api/sheets/<stem>")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
