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
    GET    /api/brain/<stem>  -> dual-engine verdict: deterministic score,
                                 pre-check score and the Brain's rubric JSON
    GET    /api/log/<stem>    -> the full, copyable validation log for one
                                 garment creation (both gates, all attempts)
    GET    /api/agent/<stem>  -> agent run summary (score, layers, retries)
    GET    /api/export/<stem> -> combined flat-front-back.svg
    GET    /api/targets       -> what /api/build can create
    POST   /api/generate      -> on-demand run: Step 2 gate (>=95) then Step 3
                                 gate (>=95); body {audience, category, garment,
                                 size, fabric}. Nothing is cached or automatic.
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


def _fmt_defect(d):
    """One log line for either engine's defect shape."""
    d = d or {}
    if d.get("id"):
        return "defect %s: %s" % (d["id"], d.get("detail") or "")
    return "%s %s: %s" % (str(d.get("severity") or "note").upper(),
                          d.get("piece_or_view") or "sheet",
                          d.get("issue") or "")


ARTIFACTS = (".svg", ".dxf", ".meta.json", ".flat-front-back.svg",
             ".qa-audit.json", ".pattern-validation-report.json",
             ".flat-validation-report.json", ".brain-step2.png",
             ".brain-step3.png")


def icon_ledger():
    """The plate cache the icon agent writes: which pictograms exist, and how."""
    try:
        with open(ICON_CACHE) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"plates": {}, "budget": ICON_BUDGET, "generated_at": None}
    data.setdefault("plates", {})
    data.setdefault("budget", ICON_BUDGET)
    return data


def icon_status():
    """What the viewer needs to know about the pictogram set."""
    data = icon_ledger()
    cached, missing, total = [], [], 0
    for key, rec in sorted(data["plates"].items()):
        path = os.path.join(ICON_DIR, str(rec.get("file") or ""))
        if rec.get("status") == "ok" and os.path.exists(path):
            size = os.path.getsize(path)
            total += size
            cached.append({"key": key, "file": rec.get("file"), "bytes": size,
                           "source": rec.get("source"),
                           "model": rec.get("model"),
                           "created": rec.get("created")})
        else:
            missing.append({"key": key, "reason": rec.get("reason")})
    return {
        "ok": True,
        "budget": int(data.get("budget") or ICON_BUDGET),
        "cached": cached,
        "missing": missing,
        "count": len(cached),
        "bytes": total,
        "generated_at": data.get("generated_at"),
        "backends": {
            "images": bool(os.environ.get("FITME_ICON_IMAGE")
                           or os.environ.get("FITME_IMAGE_ENDPOINT")),
            "llm": bool(os.environ.get("FITME_ICON_LLM")
                        or os.environ.get("FITME_LLM_ENDPOINT")),
            "sketch": True,
        },
    }


def run_icon_agent(keys=None, backend="auto", force=False, limit=0):
    """Let the viewer fill a missing pictogram by itself."""
    cmd = [sys.executable, ICON_AGENT, "--json", "--backend", backend]
    if keys:
        cmd += ["--keys", ",".join(str(k) for k in keys)]
    if force:
        cmd += ["--force"]
    if limit:
        cmd += ["--limit", str(int(limit))]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300,
                              cwd=ROOT)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "the icon agent ran past its 5 minute budget"}
    try:
        report = json.loads(proc.stdout or "{}")
    except ValueError:
        tail = (proc.stderr or proc.stdout or "").strip()[-400:]
        return {"ok": False, "error": tail or "the icon agent said nothing"}
    report["exit"] = proc.returncode
    return report


def detail_log(stem, p_rep=None, f_rep=None, meta=None, state=None,
               seconds=None):
    """The full, copyable validation log for one garment creation.

    Every number a reviewer would ask about is in here: both gates, all three
    engines, the rubric, every attempt with its defects, the blocking
    pre-check rows, the cited sources and the files that were written.
    """
    p_rep = p_rep or {}
    f_rep = f_rep or {}
    meta = meta or {}
    out = ["FITME AI · 2D PATTERN CAD — DETAILED VALIDATION LOG", "=" * 66]

    def row(label, value):
        out.append("  %-14s%s" % (label, value))

    garment = (meta.get("garment") or p_rep.get("garment") or "—")
    aud = meta.get("audience") or p_rep.get("audience") or ""
    cat = meta.get("category") or p_rep.get("category") or ""
    if aud or cat:
        garment += " · %s / %s" % (aud or "?", cat or "?")
    row("stem", stem or "—")
    row("garment", garment)
    row("size", str(meta.get("size") or p_rep.get("size") or "—"))
    row("fabric", str(meta.get("fabric") or p_rep.get("fabric") or "—"))
    row("style id", str(meta.get("style_id") or p_rep.get("style_id") or "—"))
    if state:
        row("verdict", state + (" · %s S" % seconds if seconds else ""))
    out.append("")

    brain_engine = ""
    for tag, rep in (("STEP 2", p_rep), ("STEP 3", f_rep)):
        if not rep:
            if tag == "STEP 3":
                out.append("STEP 3  stitched flats     NOT RUN — step 2 did not "
                           "reach 95")
                out.append("")
            continue
        eng = rep.get("engines") or {}
        verdict = "PASS" if rep.get("pass") else "REJECTED"
        out.append("%s  %s   %s/100  %s  ·  %s retries"
                   % (tag, "master 2D sheet" if tag == "STEP 2"
                      else "stitched flats", rep.get("score"), verdict,
                      rep.get("retries_used", 0)))
        row("engines", "deterministic %s · pre-check %s · brain %s"
            % (eng.get("deterministic"), eng.get("precheck"), eng.get("brain")))
        b = rep.get("brain") or {}
        if b:
            brain_engine = b.get("engine") or brain_engine
            row("brain critic", "%s/100 %s · engine %s%s"
                % (b.get("total_score"), "PASS" if b.get("passed")
                   else "REJECTED", b.get("engine") or "—",
                   " (%s)" % b.get("model") if b.get("model") else ""))
            subs = b.get("subscores") or {}
            if subs:
                row("rubric", " · ".join("%s %s/25" % (k.replace("_", " "), v)
                                         for k, v in subs.items()))
            if b.get("snapshot"):
                row("snapshot", b["snapshot"])
        def num(v):
            return "—" if v is None else v

        for att in rep.get("attempts") or []:
            out.append("  attempt %-3s det %-6s pre %-6s brain %-6s gate %-6s "
                       "%-4s %s"
                       % (att.get("attempt"), num(att.get("deterministic")),
                          num(att.get("precheck")), num(att.get("brain")),
                          num(att.get("score")), "PASS" if att.get("pass")
                          else "FAIL", att.get("engine") or ""))
            ids = [d for d in (att.get("defects") or []) if d]
            if ids:
                out.append("      · %s" % " · ".join(str(i) for i in ids[:8]))
        open_defects, seen = [], set()
        for d in rep.get("defects") or []:
            key = str(d.get("id") or d.get("piece_or_view")
                      or d.get("issue") or "").strip().lower()
            if key and key in seen:                 # same defect, second shape
                continue
            seen.add(key)
            open_defects.append(d)
        if open_defects:
            out.append("  open defects  (%d — the points still deducted)"
                       % len(open_defects))
            for d in open_defects[:10]:
                out.append("    " + _fmt_defect(d))
                if d.get("fix_instruction"):
                    out.append("      fix: %s" % d["fix_instruction"])
        for c in (rep.get("blocking") or [])[:10]:
            out.append("  blocked %s: %s" % (c.get("id"), c.get("detail")))
        srcs = rep.get("sources") or []
        if srcs:
            out.append("  sources %s (%s)"
                       % (len(srcs), "live" if rep.get("web_validated")
                          else "cited"))
            for src in srcs[:8]:
                out.append("    - %s — %s%s"
                           % (src.get("title") or src.get("id") or "source",
                              src.get("url") or "no url",
                              " (used for %s)" % src["used_for"]
                              if src.get("used_for") else ""))
        out.append("")

    files = []
    for suffix in ARTIFACTS:
        path = os.path.join(PATTERNS, stem + suffix)
        if stem and os.path.exists(path):
            files.append("%s%s (%d B)" % (stem, suffix,
                                          os.path.getsize(path)))
    if files:
        out.append("FILES WRITTEN")
        out.extend("  " + f for f in files)
        out.append("")
    out.append("engines: deterministic maths + multimodal brain · every gate "
               "must reach 95/100")
    out.append("brain engine on this run: %s" % (brain_engine or "not run"))
    out.append("END OF LOG")
    return "\n".join(out)



sys.path.insert(0, os.path.join(ROOT, "scripts"))
from patterncad import catalog as catalog_mod      # noqa: E402
from patterncad import agent                      # noqa: E402
from patterncad import flat as flat_mod            # noqa: E402
from patterncad import manifest as manifest_mod    # noqa: E402
from patterncad import measure                     # noqa: E402

BUILD_TARGETS = ("all", "shirt", "jeans", "hoodie", "catalog")
# on-demand generation goes through /api/generate only
GENERATE_ROUTE = "/api/generate"
ICON_DIR = os.path.join(PATTERNS, "icons")
ICON_CACHE = os.path.join(ICON_DIR, "_cache.json")
ICON_AGENT = os.path.join(ROOT, "scripts", "icon_agent.py")
ICON_BUDGET = 5 * 1024

# what a user can choose as the fabric for an on-demand run (label -> sheet)
FABRICS = (
    "Denim 12 oz", "Cotton poplin 120 g/m²", "Wool worsted 280 g/m²",
    "Linen 190 g/m²", "Jersey 180 g/m²", "Brushed flannel 180 g/m²",
    "Technical shell 2.5L", "Satin 19 mm", "Power mesh + microfibre",
    "Cotton drill 220 g/m²", "Seersucker cotton", "Quilted shell + wadding",
)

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
                "defects": [d.get("id") for d in rep.get("defects") or []
                            if d.get("id")],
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

    def _serve_brain(self, stem):
        """Dual-engine critique of one sheet: both steps, both engines."""
        stem = unquote(stem).strip("/")
        out = {"ok": False, "stem": stem}
        for step, suffix in ((2, ".pattern-validation-report.json"),
                             (3, ".flat-validation-report.json")):
            path = os.path.join(PATTERNS, stem + suffix)
            if not os.path.exists(path):
                continue
            try:
                with open(path) as fh:
                    rep = json.load(fh)
            except ValueError:
                continue
            out["ok"] = True
            out[f"step{step}"] = {
                "score": rep.get("score"),
                "state": rep.get("state"),
                "engines": rep.get("engines"),
                "deterministic": rep.get("deterministic_score"),
                "precheck": rep.get("precheck_score"),
                "brain": rep.get("brain"),
                "attempts": rep.get("attempts"),
                "retries_used": rep.get("retries_used"),
                "sources": rep.get("sources"),
            }
        self._json(out, 200 if out["ok"] else 404)

    def _serve_log(self, stem):
        """The detailed validation log of one garment creation, as text."""
        out = {"ok": False, "stem": stem, "text": ""}
        reports, meta = {}, {}
        meta_path = os.path.join(PATTERNS, stem + ".meta.json")
        if os.path.exists(meta_path):
            try:
                with open(meta_path) as fh:
                    meta = json.load(fh)
            except ValueError:
                meta = {}
        for step, suffix in ((2, ".pattern-validation-report.json"),
                             (3, ".flat-validation-report.json")):
            path = os.path.join(PATTERNS, stem + suffix)
            if not os.path.exists(path):
                continue
            try:
                with open(path) as fh:
                    reports[step] = json.load(fh)
            except ValueError:
                continue
        if not reports:
            self._json({"ok": False, "stem": stem,
                        "error": "no validation reports for this sheet"}, 404)
            return
        p_rep, f_rep = reports.get(2) or {}, reports.get(3) or {}
        state = (f_rep or p_rep).get("state")
        text = detail_log(stem, p_rep, f_rep, meta, state=state)
        out.update({"ok": True, "text": text, "lines": len(text.splitlines()),
                    "state": state,
                    "step2_score": p_rep.get("score"),
                    "step3_score": f_rep.get("score")})
        self._json(out, 200)

    def _run_generate(self, payload):
        """On-demand run: Step 2 gate -> Step 3 gate. Nothing is cached."""
        started = time.time()
        aud = str(payload.get("audience") or "men").lower()
        cat = str(payload.get("category") or "outerwear").lower()
        garment = str(payload.get("garment") or "").strip()
        if not garment:
            return {"ok": False, "state": "IDLE — AWAITING GARMENT SELECTION",
                    "error": "select a garment, a size and a fabric first"}
        if aud not in catalog_mod.DATA:
            return {"ok": False, "error": f"unknown audience {aud!r}",
                    "audiences": catalog_mod.audiences()}
        if cat not in catalog_mod.categories(aud):
            return {"ok": False, "error": f"unknown category {cat!r}",
                    "categories": catalog_mod.categories(aud)}
        if not catalog_mod.has(aud, cat, garment):
            return {"ok": False, "error": f"{garment!r} is not in {aud}/{cat}"}
        size_label = measure.nearest_size(aud, payload.get("size"))
        fabric = payload.get("fabric")
        try:
            from patterncad.agent import master as master_mod
            res = master_mod.generate(aud, cat, garment, size_label,
                                      fabric=fabric,
                                      force_research=bool(payload.get("research")))
        except Exception as err:                        # noqa: BLE001
            return {"ok": False, "state": "FAILED VALIDATION",
                    "error": f"{type(err).__name__}: {err}",
                    "seconds": round(time.time() - started, 2)}

        state = res.get("state")
        ok = state == "PASSED (>=95%)"
        p_rep = res.get("pattern_report") or {}
        f_rep = res.get("flat_report") or {}
        b2 = p_rep.get("brain") or {}
        b3 = f_rep.get("brain") or {}
        stem = res.get("stem") or ""
        meta_path = os.path.join(PATTERNS, stem + ".meta.json")
        meta = {}
        if os.path.exists(meta_path):
            try:
                with open(meta_path) as fh:
                    meta = json.load(fh)
            except ValueError:
                meta = {}
        detail = detail_log(stem, p_rep, f_rep, meta, state=state,
                            seconds=round(time.time() - started, 2))
        lines = detail.split("\n")

        data = {"sheets": [], "sheet_count": 0, "piece_count": 0}
        if os.path.exists(MANIFEST):
            try:
                with open(MANIFEST) as fh:
                    data = json.load(fh)
            except ValueError:
                pass
        return {"ok": ok, "target": "generate", "state": state, "step": res.get("step"),
                "stem": stem if ok else "", "garment": garment, "audience": aud,
                "category": cat, "size": size_label, "fabric": fabric,
                "score": f_rep.get("score") if f_rep else p_rep.get("score"),
                "deterministic_score": (f_rep or p_rep).get("deterministic_score"),
                "precheck_score": (f_rep or p_rep).get("precheck_score"),
                "brain_score": (f_rep or p_rep).get("brain_score"),
                "brain_engine": (b3 or b2).get("engine"),
                "brain_model": (b3 or b2).get("model"),
                "brain_subscores": (b3 or b2).get("subscores"),
                "brain_defects": ((b3 or b2).get("defects") or [])[:8],
                "brain_snapshot": (b3 or b2).get("snapshot"),
                "blocked": res.get("blocked"),
                "step2_score": p_rep.get("score"), "step3_score": f_rep.get("score"),
                "retries": {"step2": p_rep.get("retries_used", 0),
                            "step3": f_rep.get("retries_used", 0)},
                "pattern_report": (f"patterns/{stem}.pattern-validation-report.json"
                                   if stem else None),
                "flat_report": (f"patterns/{stem}.flat-validation-report.json"
                                if (stem and f_rep) else None),
                "flat": res.get("flat"), "sheet": res.get("sheet"),
                "defects": [d.get("id") for d in (f_rep.get("defects")
                                                  or p_rep.get("defects") or [])
                            if d.get("id")][:12],
                "log": "\n".join(lines),
                "detail_log": detail,
                "log_endpoint": ("/api/log/" + stem) if stem else None,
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
                data = json.load(fh)
            # the manifest is a snapshot of patterns/: drop rows whose sheet is
            # not on disk (a fresh clone, or a gen_* sheet that was cleaned up)
            # and add sidecars that were written after the snapshot was taken —
            # a garment generated a minute ago belongs in the list right away
            sheets = [row for row in data.get("sheets") or []
                      if os.path.exists(os.path.join(PATTERNS,
                                                     row.get("file") or ""))]
            known = {str(r.get("stem") or "") for r in sheets}
            for rec in manifest_mod.collect(PATTERNS).get("sheets") or []:
                if str(rec.get("stem") or "") not in known:
                    sheets.append(rec)
            sheets.sort(key=lambda r: str(r.get("stem") or ""))
            if len(sheets) != len(data.get("sheets") or []):
                data["sheets"] = sheets
                data["sheet_count"] = len(sheets)
                data["piece_count"] = sum(len(r.get("pieces") or [])
                                          for r in sheets)
            self._json(data)
            return
        if route == "/api/health":
            self._json({"ok": True, "root": ROOT})
            return
        if route == "/api/icons":
            self._json(icon_status())
            return
        if route == "/api/catalog":
            payload = catalog_mod.menu()
            payload["sizes"] = {a: measure.sizes(a)
                                for a in catalog_mod.audiences()}
            payload["default_size"] = measure.DEFAULT_SIZE
            payload["fabrics"] = FABRICS
            payload["blocked"] = ["no sheet is drafted until you generate one"]
            self._json(payload)
            return
        if route.startswith("/api/brain/"):
            self._serve_brain(route[len("/api/brain/"):])
            return
        if route.startswith("/api/log/"):
            self._serve_log(unquote(route[len("/api/log/"):]).strip("/"))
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
        if route in ("/api/icons", "/api/icons/run"):
            payload = self._body_json()
            keys = payload.get("keys") or []
            if isinstance(keys, str):
                keys = [k.strip() for k in keys.split(",") if k.strip()]
            keys = [str(k) for k in keys if str(k).strip()][:32]
            report = run_icon_agent(keys=keys,
                                    backend=str(payload.get("backend") or "auto"),
                                    force=bool(payload.get("force")),
                                    limit=int(payload.get("limit") or 0))
            self._json(report, 200 if report.get("ok") else 400)
            return
        if route not in ("/api/build", "/api/create", GENERATE_ROUTE):
            self._json({"ok": False, "error": "unknown endpoint"}, 404)
            return
        payload = self._body_json()
        if route == GENERATE_ROUTE:
            result = self._run_generate(payload)
            self._json(result, 200 if result.get("ok") else 400)
            return
        target = str(payload.get("target") or "all").strip().lower()
        if target not in BUILD_TARGETS:
            self._json({"ok": False, "error": f"unknown target {target!r}",
                        "targets": list(BUILD_TARGETS)}, 400)
            return
        if target == "catalog":
            # legacy path: the same gated, strictly on-demand run
            result = self._run_generate(payload)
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
