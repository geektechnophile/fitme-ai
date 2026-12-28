"""
Node V — Technical Designer Brain (multimodal critic)
=====================================================

The second half of the dual-engine gate. The deterministic engine (`precheck.py`,
`pattern_validator.py`, `flat_validator.py`) proves the *numbers*; the Brain looks
at the drawing the way a senior technical designer would and scores four 25-point
rubrics:

    piece_completeness                 25  are structural pieces missing?
    geometric_and_visual_accuracy      25  smooth, symmetrical, true proportions?
    stitching_and_construction_fidelity 25 grain/fold/notch/SA (Step 2) or J-stitch,
                                            twin-needle hem, yoke/pocket topstitch,
                                            bar tacks, rivets, buttonholes (Step 3)
    clo3d_and_enterprise_compliance    25  could a tailor cut from Step 2 alone, and
                                            does Step 3 match it 1:1?

Two engines produce that document:

* ``engine="llm"`` — a real multimodal model (any OpenAI-compatible endpoint,
  configured through ``FITME_LLM_ENDPOINT`` / ``FITME_LLM_API_KEY`` /
  ``FITME_LLM_MODEL``). It receives the rendered PNG, the structured manifest and
  the web-grounded standards document, and may call ``web_search`` /
  ``fetch_reference`` tools before answering with strict JSON.
* ``engine="local-vision"`` — when no model is configured (or the call fails):
  the same rubric is scored from measured image + vector evidence
  (:mod:`snapshot`) and the deterministic findings. It is explicitly labelled a
  fallback in the report so nobody mistakes it for a model verdict.

Both produce identical structure, so the gate and the repair loop are engine
agnostic: `score >= 95` and no critical defect left standing.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request

from . import research, snapshot, standards as standards_mod
from . import pattern_validator as _pv

SCHEMA = "fitme.brain-critique/1"
PASS_MARK = 95.0
RUBRIC = {
    "piece_completeness": 25,
    "geometric_and_visual_accuracy": 25,
    "stitching_and_construction_fidelity": 25,
    "clo3d_and_enterprise_compliance": 25,
}
SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2}

SYSTEM_PROMPT = """You are the Senior Technical Designer Brain of a pattern-CAD \
system. You inspect one drawing and score it against enterprise apparel standards.

You always answer with STRICT JSON only — no prose, no markdown fence:

{"total_score": <0-100>,
 "subscores": {"piece_completeness": <0-25>,
               "geometric_and_visual_accuracy": <0-25>,
               "stitching_and_construction_fidelity": <0-25>,
               "clo3d_and_enterprise_compliance": <0-25>},
 "passed": <true only when total_score >= 95>,
 "defects": [{"severity": "critical|major|minor",
              "piece_or_view": "<piece or front_view/back_view/sheet>",
              "issue": "<what is wrong, concretely>",
              "fix_instruction": "<the drafting change that fixes it>"}],
 "web_sources_used": [{"title": "...", "url": "..."}]}

Rules:
* Step 2 (2D master pattern sheet): judge piece completeness with cut quantities,
  grainline vectors, fold lines, notch pairs and 1.0 cm seam allowances, arc-length
  parity (shoulder/side/inseam, sleeve cap vs armhole + ease) and whether a
  production tailor could cut the garment from this sheet alone.
* Step 3 (front/back technical flat): judge visible stitch marks (J-stitch, twin
  needle hem, double-row yoke/pocket topstitching), bar tacks, rivets, buttons,
  buttonholes, zipper stops, silhouette smoothness, and 1:1 feature parity with
  the Step 2 manifest it was rendered from.
* Never invent a measurement that the manifest or the drawing does not show.
* Use the web_search tool when an enterprise standard for this garment type, size
  or regional construction would change your judgement, and cite what you used.
* Be strict: 95 means production-ready, not "looks fine"."""

TOOLS = [
    {"type": "function", "function": {
        "name": "web_search",
        "description": "Look up enterprise garment standards, size charts and "
                       "construction conventions for a garment type.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "fetch_reference",
        "description": "Confirm a cited reference URL is reachable and read its title.",
        "parameters": {"type": "object", "properties": {
            "url": {"type": "string"}}, "required": ["url"]}}},
]


# --------------------------------------------------------------------------
# web tools (shared by both engines)
# --------------------------------------------------------------------------
def _pname(p):
    """Piece name from a dict manifest entry or a live Piece object."""
    if isinstance(p, dict):
        return p.get("name")
    return getattr(p, "name", None)


def _tokens(text):
    return {t for t in re.split(r"[^a-z0-9]+", str(text).lower()) if len(t) > 2}


def tool_web_search(query, family=None, limit=4):
    """Search the live provider, then the cited corpus; report which answered."""
    query = str(query or "").strip()
    hits, live = [], False
    try:
        man = {"garment": query, "family": family}
        got = research._from_web(query.lower(), man, research.plan_queries(man))
        if got and got.get("sources"):
            live = True
            hits += [{"title": s.get("title"), "url": s.get("url"),
                      "snippet": s.get("snippet") or ""}
                     for s in got["sources"]]
    except Exception:                                   # noqa: BLE001
        pass
    if not hits:
        want = _tokens(query) | _tokens(family or "")
        for e in (research.load_corpus().get("entries") or []):
            blob = " ".join([str(e.get("title") or ""),
                             " ".join(e.get("groups") or []),
                             " ".join(e.get("garments") or [])])
            score = len(want & _tokens(blob))
            if score:
                hits.append({"title": e.get("title"), "url": e.get("url"),
                             "snippet": " ".join(e.get("groups") or []),
                             "match": score})
        hits.sort(key=lambda h: -h.get("match", 0))
    hits = hits[:limit]
    probes = standards_mod.probe([h.get("url") for h in hits], timeout=4, limit=2)
    live = live or any(p.get("live") for p in probes)
    return {"query": query, "results": hits, "live": bool(live),
            "probes": probes}


def tool_fetch_reference(url):
    probe = standards_mod.probe([url], timeout=5, limit=1)
    row = probe[0] if probe else {"url": url, "live": False, "status": "skipped"}
    entry = next((e for e in (research.load_corpus().get("entries") or [])
                  if str(e.get("url")) == str(url)), None)
    return {"url": url, "live": bool(row.get("live")),
            "status": row.get("status"), "title": (entry or {}).get("title"),
            "groups": (entry or {}).get("groups") or []}


# --------------------------------------------------------------------------
# the brain
# --------------------------------------------------------------------------
class Brain:
    """Multimodal critic with a real LLM when configured, local vision otherwise."""

    def __init__(self, endpoint=None, api_key=None, model=None, timeout=90,
                 max_rounds=3, allow_local=True):
        self.endpoint = (endpoint or os.environ.get("FITME_LLM_ENDPOINT")
                         or "").rstrip("/")
        self.api_key = api_key or os.environ.get("FITME_LLM_API_KEY") or ""
        self.model = model or os.environ.get("FITME_LLM_MODEL") or "gpt-4o"
        self.timeout = timeout
        self.max_rounds = max_rounds
        self.allow_local = allow_local
        self.last_error = None

    @property
    def available(self):
        return bool(self.endpoint and self.api_key)

    def describe(self):
        if self.available:
            return {"engine": "llm", "model": self.model,
                    "endpoint": self.endpoint, "vision": True,
                    "tools": [t["function"]["name"] for t in TOOLS]}
        return {"engine": "local-vision", "model": "fitme-local-critic",
                "vision": True, "tools": ["web_search", "fetch_reference"],
                "fallback": "set FITME_LLM_ENDPOINT + FITME_LLM_API_KEY for a "
                            "model verdict"}

    # ------------------------------------------------ public entry point
    def critique(self, kind, *, svg, png_path, manifest, standard=None, spec=None,
                 deterministic=None, det_score=None, snap=None, step2=None,
                 attempt=1):
        """-> strict critique document for one drawing."""
        snap = snap or snapshot.snapshot(svg, png_path)
        det_score = (det_score if det_score is not None
                     else (deterministic or {}).get("score"))
        if self.available:
            try:
                doc = self._llm(kind, svg=svg, png_path=png_path,
                                manifest=manifest, standard=standard, spec=spec,
                                deterministic=deterministic, snap=snap,
                                step2=step2, attempt=attempt)
                doc["engine"] = "llm"
                return doc
            except Exception as err:                    # noqa: BLE001
                self.last_error = f"{type(err).__name__}: {err}"
        doc = self._local(kind, svg=svg, manifest=manifest, standard=standard,
                          spec=spec, deterministic=deterministic,
                          det_score=det_score, snap=snap, step2=step2,
                          attempt=attempt)
        if self.last_error:
            doc["llm_error"] = self.last_error
        return doc

    # ---------------------------------------------------------- LLM engine
    def _context(self, kind, manifest, standard, spec, deterministic, snap,
                 step2):
        pieces = (manifest or {}).get("pieces") or []
        ctx = {
            "step": 2 if kind == "pattern" else 3,
            "drawing": "2D master pattern sheet (cut-ready)" if kind == "pattern"
                       else "front/back technical flat (stitched)",
            "garment": (spec or {}).get("garment") or (manifest or {}).get("garment"),
            "audience": (spec or {}).get("audience"),
            "size": str((spec or {}).get("size") or ""),
            "fabric": (spec or {}).get("fabric"),
            "style_id": (spec or {}).get("style_id") or (manifest or {}).get("style_id"),
            "manifest": {
                "piece_count": len(pieces),
                "pieces": [{"name": _pname(p), "cut": p.get("spec"),
                            "material": p.get("material")} for p in pieces[:40]],
            },
            "web_standards": {
                "provider": (standard or {}).get("provider"),
                "family": (standard or {}).get("family"),
                "required_pieces": [p.get("name") for p in
                                    (standard or {}).get("pieces") or []],
                "stitching": (standard or {}).get("stitching"),
                "hardware": (standard or {}).get("hardware"),
                "construction": (standard or {}).get("construction"),
                "sources": (standard or {}).get("sources"),
                "web": (standard or {}).get("web"),
            },
            "deterministic_findings": {
                "score": (deterministic or {}).get("score"),
                "mark": (deterministic or {}).get("mark"),
                "checks": [{"id": c.get("id"), "ok": c.get("ok"),
                            "detail": c.get("detail")}
                           for c in (deterministic or {}).get("checks") or []
                           if c.get("ok") is False][:24],
            },
            "image_state": {"vector": snap.get("vector"),
                            "pixels": snap.get("pixels"),
                            "engine": snap.get("engine")},
        }
        if step2:
            ctx["step2_manifest"] = {
                "stem": step2.get("stem"),
                "piece_count": len((step2.get("pieces") or [])),
                "pieces": [_pname(p) for p in (step2.get("pieces") or [])],
                "score": (step2.get("report") or {}).get("score"),
            }
        return ctx

    def _llm(self, kind, *, svg, png_path, manifest, standard, spec,
             deterministic, snap, step2, attempt):
        ctx = self._context(kind, manifest, standard, spec, deterministic, snap,
                            step2)
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [
                {"type": "text",
                 "text": "Inspect this drawing and score it.\n\n" +
                         json.dumps(ctx, indent=1)[:12000]},
                {"type": "image_url",
                 "image_url": {"url": snapshot.data_url(png_path),
                               "detail": "high"}},
            ]},
        ]
        rounds, sources = [], []
        for i in range(self.max_rounds + 1):
            payload = {"model": self.model, "temperature": 0,
                       "max_tokens": 1500, "messages": messages,
                       "tools": TOOLS, "tool_choice": "auto"}
            data = self._post(payload)
            msg = (data.get("choices") or [{}])[0].get("message") or {}
            calls = msg.get("tool_calls") or []
            if calls:
                messages.append({"role": "assistant", "content": msg.get("content") or "",
                                 "tool_calls": calls})
                for call in calls:
                    fn = (call.get("function") or {})
                    name = fn.get("name")
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except ValueError:
                        args = {}
                    if name == "web_search":
                        result = tool_web_search(args.get("query"),
                                                 ctx.get("web_standards", {})
                                                 .get("family"))
                        sources += [{"title": r.get("title"), "url": r.get("url")}
                                    for r in result.get("results") or []]
                    elif name == "fetch_reference":
                        result = tool_fetch_reference(args.get("url"))
                    else:
                        result = {"error": f"unknown tool {name}"}
                    rounds.append({"tool": name, "args": args,
                                   "live": bool(result.get("live"))})
                    messages.append({"role": "tool",
                                     "tool_call_id": call.get("id"),
                                     "name": name,
                                     "content": json.dumps(result)[:4000]})
                continue
            raw = msg.get("content") or ""
            doc = _parse(raw)
            doc["rounds"] = rounds
            if not doc.get("web_sources_used"):
                doc["web_sources_used"] = _dedupe(sources)
            doc.update({"schema": SCHEMA, "step": 2 if kind == "pattern" else 3,
                        "model": self.model, "attempt": attempt,
                        "usage": data.get("usage") or {},
                        "checked": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                 time.gmtime())})
            return doc
        raise RuntimeError("the model never returned a final answer")

    def _post(self, payload):
        req = urllib.request.Request(
            self.endpoint + "/chat/completions",
            data=json.dumps(payload).encode("utf8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.api_key}"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf8"))
        except urllib.error.HTTPError as err:
            body = err.read().decode("utf8", "replace")[:400]
            raise RuntimeError(f"HTTP {err.code}: {body}") from None

    # -------------------------------------------------------- local engine
    def _local(self, kind, *, svg, manifest, standard, spec, deterministic,
               det_score, snap, step2, attempt):
        vec = snap.get("vector") or {}
        pix = snap.get("pixels") or {}
        checks = (deterministic or {}).get("checks") or []
        defects = []

        def add(severity, where, issue, fix):
            defects.append({"severity": severity, "piece_or_view": where,
                            "issue": issue, "fix_instruction": fix})

        # ---- 1. piece completeness (25) -----------------------------------
        want = [p.get("name") for p in (standard or {}).get("pieces") or []]
        have = [str(p.get("name") or "").upper()
                for p in (manifest or {}).get("pieces") or []]
        missing = [w for w in want if not _pv.name_present(w, have)]
        for name in missing[:8]:
            add("critical", str(name), f"{name} is not on the drawing",
                f"Draft {name} from the body chart with its cut quantity, "
                f"1.0 cm seam allowance, grainline and match notches")
        base = 25.0 if not want else 25.0 * (len(want) - len(missing)) / len(want)
        if vec.get("paths", 0) < 3 and kind == "pattern":
            add("critical", "sheet", "the sheet has almost no drafted geometry",
                "Re-draft the block: one closed cut outline per piece")
            base = min(base, 6.0)

        # ---- 2. geometric + visual accuracy (25) --------------------------
        geo = 25.0
        if not vec.get("well_formed", False):
            add("critical", "sheet", "the SVG is not well-formed",
                "Re-emit the SVG from the sheet model")
            geo = 0.0
        mesh = int(vec.get("mesh_like_paths") or 0)
        if mesh:
            add("critical", "sheet",
                f"{mesh} path(s) are long straight chains — a projected mesh, "
                f"not a drafted curve",
                "Replace the polyline projection with smooth cubic curves")
            geo -= min(15.0, 5.0 * mesh)
        if float(vec.get("hair_ratio") or 0) > 0.5:
            add("major", "sheet",
                "the drawing is made of hair-length segments (unstable geometry)",
                "Re-fit the outlines with cubic curve segments")
            geo -= 4.0
        cov = float(pix.get("ink_coverage") or 0)
        if cov and cov < 0.004:
            add("critical", "sheet", "the rendered page is nearly empty",
                "Check the sheet frame, scale and piece placement")
            geo -= 10.0
        parity = vec.get("silhouette_parity")
        if parity is None:
            parity = pix.get("panel_scale_parity")
        if kind != "pattern" and parity is not None and parity < 0.9:
            add("major", "front_view/back_view",
                f"front and back are drawn at different scales ({parity})",
                "Render both views from the same size chart scale")
            geo -= 6.0
        dim = next((c for c in (deterministic or {}).get("families", {}).values()
                    if isinstance(c, dict)), None)
        if dim and (deterministic or {}).get("families"):
            fams = (deterministic or {}).get("families") or {}
            dim_cov = (fams.get("dimensions") or {}).get("coverage")
            if isinstance(dim_cov, float) and dim_cov < 1.0:
                add("major", "sheet",
                    f"seam-length parity coverage {round(dim_cov * 100)}%",
                    "Match the paired edges exactly (front/back shoulder, side "
                    "seams, inseam, sleeve cap = armhole + ease)")
                geo -= 6.0 * (1.0 - dim_cov)
        geo = max(0.0, geo)

        # ---- 3. stitching + construction fidelity (25) --------------------
        stitch = 25.0
        sched = (standard or {}).get("stitching") or {}
        dashes = int(vec.get("dashed_runs") or 0)
        if kind == "pattern":
            grains = int(vec.get("grain_arrows") or 0)
            notches = int(vec.get("notches") or 0)
            if grains < max(1, len(have) // 2):
                add("major", "sheet",
                    f"only {grains} grain vectors for {len(have)} pieces",
                    "Add a straight-grain arrow to every piece")
                stitch -= 6.0
            if notches < 2:
                add("major", "sheet", "no match notches are drawn",
                    "Add matching notch pairs on every seam, coded A/B/C…")
                stitch -= 6.0
        else:
            if dashes < 4:
                add("critical", "front_view/back_view",
                    "no stitch runs are visible on the flat",
                    "Draw the structural seams and the stitch schedule as dashed "
                    "runs (J-stitch, twin-needle hem, double-row topstitch)")
                stitch -= 12.0
            if sched.get("bar_tacks") and not _has(svg, "bar"):
                add("major", "front_view/back_view",
                    "bar tacks are in the stitch schedule but not drawn",
                    "Add bar tacks at pocket mouths and fly stops")
                stitch -= 4.0
        stitch = max(0.0, stitch)

        # ---- 4. CLO3D / enterprise compliance (25) ------------------------
        comp = 25.0
        style_id = (spec or {}).get("style_id") or (manifest or {}).get("style_id")
        for key, val in (("size", (spec or {}).get("size")),
                         ("fabric", (spec or {}).get("fabric")),
                         ("style id", style_id)):
            if val and not _has(svg, str(val)):
                add("major", "sheet", f"{key} {val!r} is not printed on the sheet",
                    f"Print {key.upper()} {str(val).upper()} in the title block")
                comp -= 3.0
        if kind != "pattern" and step2:
            tot = len((step2.get("pieces") or []))
            rep = len((manifest or {}).get("pieces") or [])
            if tot and rep < tot:
                add("critical", "front_view/back_view",
                    f"flat shows {rep} of {tot} pieces drafted in Step 2",
                    "Carry every Step 2 piece and feature onto the flat (1:1)")
                comp -= 10.0 * (1.0 - rep / tot)
        if not (standard or {}).get("sources"):
            add("minor", "sheet", "no web reference is attached to the run",
                "Re-run the standards lookup with network access so the report "
                "can cite its sources")
            comp -= 2.0
        comp = max(0.0, comp)

        subs = {"piece_completeness": round(base, 2),
                "geometric_and_visual_accuracy": round(geo, 2),
                "stitching_and_construction_fidelity": round(stitch, 2),
                "clo3d_and_enterprise_compliance": round(comp, 2)}
        total = round(sum(subs.values()), 2)
        # deterministic rejections are surfaced through the same channel
        for c in checks:
            if c.get("ok") is False:
                defects.append({
                    "severity": "major",
                    "piece_or_view": str(c.get("id") or "sheet"),
                    "issue": str(c.get("detail") or c.get("id")),
                    "fix_instruction": _fix_hint(c.get("fix") or {}),
                })
        passed = total >= PASS_MARK and not any(
            d["severity"] == "critical" for d in defects)
        defects.sort(key=lambda d: SEVERITY_ORDER.get(d["severity"], 3))
        return {
            "schema": SCHEMA,
            "step": 2 if kind == "pattern" else 3,
            "engine": "local-vision",
            "model": "fitme-local-critic",
            "model_note": "no FITME_LLM_ENDPOINT/FITME_LLM_API_KEY configured — "
                          "rubric scored from measured image + vector evidence",
            "total_score": total,
            "subscores": subs,
            "passed": bool(passed),
            "mark": PASS_MARK,
            "defects": defects,
            "web_sources_used": [{"title": s.get("title"), "url": s.get("url")}
                                 for s in (standard or {}).get("sources") or []],
            "image_state": {"engine": snap.get("engine"),
                            "vector": vec, "pixels": pix},
            "attempt": attempt,
            "checked": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _has(text, token):
    return str(token).lower() in str(text or "").lower()


def _dedupe(rows):
    seen, out = set(), []
    for r in rows:
        key = (r.get("url") or "") + "|" + str(r.get("title"))
        if key in seen:
            continue
        seen.add(key)
        out.append({"title": r.get("title"), "url": r.get("url")})
    return out


def _fix_hint(fix):
    kind = (fix or {}).get("kind")
    if not kind:
        return "Correct the finding and re-validate"
    if kind == "add_piece":
        return f"Draft the missing piece {fix.get('name')} (cut {fix.get('cut')})"
    if kind == "cut_qty":
        return f"Set the cut quantity of {fix.get('name')} to {fix.get('cut')}"
    if kind in ("grain", "notch", "seam_allowance"):
        return f"Add the {kind.replace('_', ' ')} to {fix.get('name')}"
    if kind == "callout":
        return f"Print the callout {fix.get('token')} on the sheet"
    if kind == "seam_parity":
        return f"Match {fix.get('label')} across the paired edges"
    if kind == "label":
        return f"Print {fix.get('text')} on the drawing"
    return f"Apply the {kind} fix"


def _normalise(raw):
    """Force any model answer into the rubric shape."""
    subs = {}
    given = raw.get("subscores") or {}
    for key, cap in RUBRIC.items():
        try:
            val = float(given.get(key, raw.get(key, 0)) or 0)
        except (TypeError, ValueError):
            val = 0.0
        subs[key] = round(max(0.0, min(float(cap), val)), 2)
    total = round(sum(subs.values()), 2)
    defects = []
    for d in raw.get("defects") or []:
        if not isinstance(d, dict):
            continue
        sev = str(d.get("severity") or "major").lower()
        defects.append({
            "severity": sev if sev in SEVERITY_ORDER else "major",
            "piece_or_view": str(d.get("piece_or_view") or "sheet"),
            "issue": str(d.get("issue") or "").strip(),
            "fix_instruction": str(d.get("fix_instruction") or "").strip(),
        })
    defects.sort(key=lambda d: SEVERITY_ORDER.get(d["severity"], 3))
    passed = bool(total >= PASS_MARK and
                  not any(d["severity"] == "critical" for d in defects))
    return {
        "schema": SCHEMA,
        "total_score": total,
        "claimed_total": raw.get("total_score"),
        "subscores": subs,
        "passed": passed,
        "mark": PASS_MARK,
        "defects": defects,
        "web_sources_used": _dedupe(raw.get("web_sources_used") or []),
    }


def _parse(text):
    """Pull strict JSON out of a model answer."""
    body = str(text or "").strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", body, re.S)
    if fence:
        body = fence.group(1)
    if not body.startswith("{"):
        start = body.find("{")
        end = body.rfind("}")
        if start >= 0 and end > start:
            body = body[start:end + 1]
    try:
        raw = json.loads(body)
    except ValueError as err:
        raise RuntimeError(f"model did not return JSON: {err}") from None
    if not isinstance(raw, dict):
        raise RuntimeError("model returned JSON that is not an object")
    return _normalise(raw)


# --------------------------------------------------------------------------
# turning the critique into drafting actions
# --------------------------------------------------------------------------
_SEAM_ALLOWANCE = re.compile(r"seam\s*allowance|sa\b|1\.0\s*cm", re.I)
_NOTCH = re.compile(r"notch", re.I)
_GRAIN = re.compile(r"grain", re.I)
_LABEL = re.compile(r"size|fabric|style\s*id|title block|header|footer", re.I)
_STITCH = re.compile(r"stitch|topstitch|twin|j\s*-?stitch|bartack|bar\s*tack", re.I)
_HARDWARE = re.compile(r"rivet|button|buttonhole|zipper|zip|snap|hook|tack", re.I)
_CALLOUT = re.compile(r"callout|note|schedule", re.I)


def fixes(doc, *, standards=None, pieces=None, kind="pattern"):
    """Map critique defects onto the fix schema the drafting patch understands."""
    want = [str(p.get("name") or "") for p in (standards or {}).get("pieces") or []]
    have = [getattr(p, "name", "") for p in (pieces or [])]
    out, seen = [], set()

    def push(fix):
        key = json.dumps(fix, sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(fix)

    for d in doc.get("defects") or []:
        where = str(d.get("piece_or_view") or "")
        blob = f"{where} {d.get('issue') or ''} {d.get('fix_instruction') or ''}"
        up = blob.upper()

        named = [w for w in want if w and w.upper() in up]
        if not named:
            named = [h for h in have if h and h.upper() in up]
        missing = [w for w in named
                   if not any(w.upper() in h.upper() or
                              all(t in h.upper() for t in w.upper().split())
                              for h in have)]
        for name in missing:
            push({"kind": "add_piece", "name": name.upper(), "cut": 1})

        if _SEAM_ALLOWANCE.search(blob):
            for name in (named or [""])[:2]:
                push({"kind": "seam_allowance", "name": name.upper(), "mm": 10.0})
        if _GRAIN.search(blob):
            for name in (named or [""])[:2]:
                push({"kind": "grain", "name": name.upper()})
        if _NOTCH.search(blob):
            if len(named) >= 2:
                push({"kind": "seam_notch", "a": named[0].upper(),
                      "b": named[1].upper(), "code": "A"})
            else:
                push({"kind": "notch", "name": (named or [""])[0].upper(),
                      "need": 2})
        if kind == "pattern" and _CALLOUT.search(blob):
            for tok in re.findall(r"\b[A-Z][A-Z ]{3,}\b", blob):
                push({"kind": "callout", "token": tok.strip()})
        if _HARDWARE.search(blob) and kind != "pattern":
            for tok in ("rivet", "button", "buttonhole", "zip", "bar tack"):
                if tok.split()[0] in blob.lower():
                    push({"kind": "hardware", "token": tok})
        if _STITCH.search(blob):
            tok = "twin" if "twin" in blob.lower() else (
                "topstitch" if "topstitch" in blob.lower() else "stitch")
            push({"kind": "stitch", "token": tok})
        if _LABEL.search(blob):
            for m in re.finditer(r"(SIZE|FABRIC|STYLE ID)\s+([A-Z0-9 .\-]+)", blob,
                                 re.I):
                push({"kind": "label",
                      "text": f"{m.group(1).upper()} {m.group(2).strip().upper()}"})
    return out


def critique(kind, **kw):
    """Module-level convenience: one call, one critique document."""
    return Brain().critique(kind, **kw)
