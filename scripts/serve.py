#!/usr/bin/env python3
"""
Dev server for the pattern-sheet viewer.

    python3 scripts/serve.py [--port 8000]

Serves the repository statically (so patterns/*.svg, *.dxf and the UI work)
and adds two tiny JSON endpoints used by the page:

    GET    /api/sheets        -> patterns/manifest.json (sheet + piece metadata)
    GET    /api/catalog       -> garment catalog + size runs (for the picker)
    GET    /api/flat/<stem>   -> front / back technical flat (?view=front|back),
                                 produced by the autonomous flat agent
    GET    /api/audit/<stem>  -> the agent's QA audit report (JSON)
    GET    /api/agent/<stem>  -> agent run summary (score, layers, retries)
    GET    /api/export/<stem> -> combined flat-front-back.svg
    GET    /api/targets       -> what /api/build can create
    POST   /api/build         -> runs the builders (body: {"target": "shirt"})
    DELETE /api/sheets/<stem> -> removes one sheet (svg + dxf + metadata)
    DELETE /api/sheets        -> removes every sheet

Standard library only.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = os.path.join(ROOT, "patterns")
MANIFEST = os.path.join(PATTERNS, "manifest.json")

sys.path.insert(0, os.path.join(ROOT, "scripts"))
from patterncad import catalog as catalog_mod      # noqa: E402
from patterncad import agent                      # noqa: E402
from patterncad import flat as flat_mod            # noqa: E402
from patterncad import manifest as manifest_mod    # noqa: E402
from patterncad import measure                     # noqa: E402

BUILD_TARGETS = ("all", "shirt", "jeans", "hoodie", "catalog")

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

    # -- front / back flats ------------------------------------------------
    def _serve_flat(self, stem, query):
        stem = os.path.basename(str(stem or "").strip().strip("/"))
        if stem.endswith(".svg"):
            stem = stem[:-len(".svg")]
        path = os.path.join(PATTERNS, stem + ".meta.json")
        if not stem or not os.path.exists(path):
            self._json({"ok": False, "error": f"no sheet named {stem!r}"}, 404)
            return
        view = (query.get("view") or ["front"])[0].lower()
        if view not in ("front", "back"):
            view = "front"
        try:
            with open(path) as fh:
                meta = json.load(fh)
            key = (stem, os.path.getmtime(path))
            svg = agent.render_view(meta, view, stem=stem, cache_key=key)
        except Exception as err:                       # noqa: BLE001
            self._json({"ok": False,
                        "error": f"{type(err).__name__}: {err}"}, 400)
            return
        body = svg.encode()
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _agent_meta(self, stem):
        stem = os.path.basename(str(stem or "").strip().strip("/"))
        if stem.endswith(".svg"):
            stem = stem[:-len(".svg")]
        path = os.path.join(PATTERNS, stem + ".meta.json")
        if not stem or not os.path.exists(path):
            return None, None, None
        with open(path) as fh:
            return stem, json.load(fh), (stem, os.path.getmtime(path))

    def _serve_research(self, stem, query=None):
        stem, meta, key = self._agent_meta(stem)
        if meta is None:
            self._json({"ok": False, "error": f"no sheet named {stem!r}"}, 404)
            return
        query = query or parse_qs(urlparse(self.path).query)
        force = str((query.get("force") or ["0"])[0]).lower() in ("1", "true", "yes")
        try:
            doc, _man = agent.research_only(meta, stem, force=force)
        except Exception as err:                       # noqa: BLE001
            self._json({"ok": False,
                        "error": f"{type(err).__name__}: {err}"}, 400)
            return
        self._json(dict(doc, ok=True))

    def _serve_audit(self, stem):
        stem, meta, key = self._agent_meta(stem)
        if meta is None:
            self._json({"ok": False, "error": f"no sheet named {stem!r}"}, 404)
            return
        try:
            report = agent.audit(meta, stem=stem, cache_key=key)
        except Exception as err:                       # noqa: BLE001
            self._json({"ok": False,
                        "error": f"{type(err).__name__}: {err}"}, 400)
            return
        self._json(report)

    def _serve_agent(self, stem):
        stem, meta, key = self._agent_meta(stem)
        if meta is None:
            self._json({"ok": False, "error": f"no sheet named {stem!r}"}, 404)
            return
        try:
            res = agent.run(meta, stem=stem, cache_key=key)
        except Exception as err:                       # noqa: BLE001
            self._json({"ok": False,
                        "error": f"{type(err).__name__}: {err}"}, 400)
            return
        rep = res["report"]
        self._json({
            "ok": True, "stem": stem, "garment": rep["garment"],
            "score": rep["score"], "pass": rep["pass"],
            "verdict": rep["verdict"], "retries": rep["retries_used"],
            "checks": [{"id": i["id"], "ok": i["ok"], "detail": i["detail"]}
                       for i in rep["items"]],
            "layers": [l["id"] for l in rep["layers"]],
            "metadata": rep["manifest"]["metadata_line"],
            "complete": rep.get("complete"),
            "accuracy": rep.get("accuracy"),
            "verified": rep.get("verified"),
            "verification": [
                {"id": r["id"], "kind": r["kind"], "ok": r["ok"],
                 "detail": r["detail"], "expected": r["expected"],
                 "measured": r["measured"], "unit": r["unit"]}
                for r in (rep.get("verification") or {}).get("rows") or []],
            "unverifiable": [u["id"] for u in
                             (rep.get("verification") or {}).get("unverifiable") or []],
            "research": rep.get("research"),
            "research_url": f"/api/research/{stem}",
            "front": f"/api/flat/{stem}?view=front",
            "back": f"/api/flat/{stem}?view=back",
            "export": f"/api/export/{stem}",
        })

    def _serve_export(self, stem):
        stem, meta, key = self._agent_meta(stem)
        if meta is None:
            self._json({"ok": False, "error": f"no sheet named {stem!r}"}, 404)
            return
        try:
            res = agent.run(meta, stem=stem, cache_key=key)
        except Exception as err:                       # noqa: BLE001
            self._json({"ok": False,
                        "error": f"{type(err).__name__}: {err}"}, 400)
            return
        rep = res["report"]
        if not rep.get("complete") and "force=1" not in (self.path or ""):
            self._json({
                "ok": False, "complete": False, "verdict": rep["verdict"],
                "score": rep["score"], "accuracy": rep.get("accuracy"),
                "error": ("run is not verified to 95%: "
                          + (rep.get("verdict") or "INCOMPLETE")),
                "unverified": [f["id"] for f in
                               (rep.get("verification") or {}).get("failures") or []],
                "defects": [d["id"] for d in rep.get("defects") or []],
                "hint": "add ?force=1 to download an unverified draft",
            }, 409)
            return
        body = res["both"].encode()
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Disposition",
                         f'inline; filename="{stem}.flat-front-back.svg"')
        self.end_headers()
        self.wfile.write(body)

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

    @staticmethod
    def _slug(text):
        import re
        return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-") or "sheet"

    def _run_catalog(self, payload):
        started = time.time()
        aud = str(payload.get("audience") or "men").lower()
        cat = str(payload.get("category") or "outerwear").lower()
        garment = str(payload.get("garment") or "").strip()
        size = payload.get("size")
        if aud not in catalog_mod.DATA:
            return {"ok": False, "error": f"unknown audience {aud!r}",
                    "audiences": catalog_mod.audiences()}
        if cat not in catalog_mod.categories(aud):
            return {"ok": False, "error": f"unknown category {cat!r}",
                    "categories": catalog_mod.categories(aud)}
        if not catalog_mod.has(aud, cat, garment):
            return {"ok": False, "error": f"{garment!r} is not in {aud}/{cat}"}
        size_label = measure.nearest_size(aud, size)
        args = [sys.executable, os.path.join(ROOT, "scripts", "build_catalog.py"),
                "--audience", aud, "--category", cat,
                "--garment", garment, "--size", str(size_label)]
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
        ok = proc.returncode == 0
        log = ((proc.stdout or "") + (proc.stderr or "")).strip()
        stem = f"cat_{aud}_{cat}_{self._slug(garment)}_{size_label}"
        data = {"sheets": [], "sheet_count": 0, "piece_count": 0}
        if os.path.exists(MANIFEST):
            try:
                with open(MANIFEST) as fh:
                    data = json.load(fh)
            except ValueError:
                pass
        return {"ok": ok, "target": "catalog", "stem": stem if ok else "",
                "garment": garment, "audience": aud, "category": cat,
                "size": size_label, "log": log,
                "seconds": round(time.time() - started, 2),
                "sheet_count": data.get("sheet_count", 0),
                "piece_count": data.get("piece_count", 0),
                "sheets": data.get("sheets", [])}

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
        if route == "/api/catalog":
            payload = catalog_mod.menu()
            payload["sizes"] = {a: measure.sizes(a)
                                for a in catalog_mod.audiences()}
            payload["default_size"] = measure.DEFAULT_SIZE
            self._json(payload)
            return
        if route.startswith("/api/audit/"):
            self._serve_audit(route[len("/api/audit/"):])
            return
        if route.startswith("/api/research/"):
            self._serve_research(route[len("/api/research/"):],
                                 parse_qs(urlparse(self.path).query))
            return
        if route.startswith("/api/agent/"):
            self._serve_agent(route[len("/api/agent/"):])
            return
        if route.startswith("/api/export/"):
            self._serve_export(route[len("/api/export/"):])
            return
        if route.startswith("/api/flat/"):
            self._serve_flat(route[len("/api/flat/"):],
                             parse_qs(urlparse(self.path).query))
            return
        if route == "/api/targets":
            self._json({"targets": [
                {"id": "all", "label": "All sheets"},
                {"id": "shirt", "label": "Men's Oxford Shirt"},
                {"id": "jeans", "label": "Men's 5-Pocket Jeans"},
                {"id": "hoodie", "label": "Men's Pullover Hoodie"},
                {"id": "catalog", "label": "Any garment (catalog)"},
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
        if target == "catalog":
            result = self._run_catalog(payload)
            self._json(result, 200 if result.get("ok") else 400)
            return
        self._json(self._run_build(target))

    def do_DELETE(self):
        route = unquote(urlparse(self.path).path)
        if route in ("/api/sheets", "/api/sheets/"):
            removed = manifest_mod.delete_all(PATTERNS)
            _, data = manifest_mod.write(PATTERNS)
            self._json({"ok": True, "deleted": removed, "count": len(removed),
                        "sheet_count": data["sheet_count"],
                        "piece_count": data["piece_count"],
                        "sheets": data["sheets"]})
            return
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
    print("  POST /api/build {\"target\": \"all|shirt|jeans|hoodie|catalog\"}"
          " · GET /api/catalog · DELETE /api/sheets/<stem>")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
