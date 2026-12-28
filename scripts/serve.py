#!/usr/bin/env python3
"""
Dev server for the pattern-sheet viewer.

    python3 scripts/serve.py [--port 8000]

Serves the repository statically (so patterns/*.svg, *.dxf and the UI work)
and adds two tiny JSON endpoints used by the page:

    GET  /api/sheets   -> patterns/manifest.json (sheet + piece metadata)
    POST /api/build    -> runs scripts/build_all.py, returns the build log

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
        if route == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        super().do_GET()

    def do_POST(self):
        route = unquote(urlparse(self.path).path)
        if route != "/api/build":
            self._json({"ok": False, "error": "unknown endpoint"}, 404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        started = time.time()
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "build_all.py")],
            cwd=ROOT, capture_output=True, text=True)
        ok = proc.returncode == 0
        log = (proc.stdout or "") + (proc.stderr or "")
        sheets = []
        if ok and os.path.exists(MANIFEST):
            with open(MANIFEST) as fh:
                sheets = json.load(fh).get("sheets", [])
        self._json({"ok": ok, "log": log.strip(),
                    "seconds": round(time.time() - started, 2),
                    "sheets": sheets})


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
    print(f"  POST /api/build regenerates every sheet")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
