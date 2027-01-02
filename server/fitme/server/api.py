"""The REST API and a small HTML client on top of it.

The contract (all JSON unless said otherwise):

    GET  /api/health                          liveness and queue depth
    GET  /api/ready                           readiness: database + data root (light, probe-free)
    GET  /api/runtime                         the runtime probe (GPU, Blender, FFmpeg, ...), cached
    GET  /api/avatars                         every avatar
    POST /api/avatars                         typed measurements in, avatar built (409 exists)
    GET  /api/avatars/<id>                    one avatar with its artifact list
    GET  /api/avatars/<id>/artifacts/<name>   body.npz, measurements.json, ...
    POST /api/jobs                            a Sprint 4 job spec, validated, enqueued (201)
    GET  /api/jobs?status=                    the queue, newest first
    GET  /api/jobs/<id>                       one job with its full event log
    GET  /api/jobs/<id>/events                SSE: one event per status change
    GET  /api/jobs/<id>/log                   the five-step pipeline log (time, created/cached, errors)
    GET  /api/jobs/<id>/artifacts/<name>      frame.png, telemetry.json, output3.mp4, ...
    GET  /api/gallery?category&gender&age_group&wave&built&q     browse and filter
    GET  /api/gallery/<id>                    select: metadata, spec, artifact list
    GET  /api/gallery/<id>/artifacts/<name>   outfit.glb (3D preview), thumbnail.jpg, ...
    POST /api/gallery/<id>/preview            draw an unbuilt garment's picture (background)
    GET  /api/gallery/<id>/preview            ready / building / failed / none
    GET  /api/outputs                         every output ever made, newest first
    GET  /api/palette                         the colour palette and the fabric chart
    GET  /page                                the outfit gallery page (embedded in the Assets tab)
    GET  /app                                 the thin mobile client (the app itself)
    GET  /brain                               the brain-cells neural cylinder page
    GET  /upgrade                             particle-based upgrade prototype
    POST /api/agent/run                       one agent workflow run (A/B/C) → 202 + job_id

The thin mobile client lives at `/app` (Sprint 10, extended 24 Dec): screens for capture
upload, base confirmation, fit mode, outfit upload, the asset gallery, job progress and the
four output viewers. It only calls this API — zero ML/3D compute happens on the device.

Statuses are QUEUED → RUNNING → DONE | NEEDS_REVIEW | REFUSED | BROKE. Artifacts under
`/api/.../artifacts/` are served by name out of the record's own folder (or its
recorded subfolder), never elsewhere.
`/` is only a front door: it redirects to `/app`.
"""

from __future__ import annotations

import copy
import hashlib
import hmac
import html
import importlib.util
import uuid
import json
import io
import os
import re
import shutil
import struct
import sys
import threading
import tempfile
import time
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from fitme.server import APP_SCHEMA, TERMINAL
from fitme.server.db import Database
from fitme.server.queue import JobQueue
from fitme.server.runtime import probe, probe_cached
from fitme.server.static import (Response, bad, ok, static_response)
from fitme.server.storage import DataRoot

MAX_BODY = 20 * 1024 * 1024  # measurements and job specs, not video

# Static serving lives in fitme.server.static (Phase 8; single UI module).
AVATAR_DEPENDENCIES = {
    "scipy": "scipy==1.17.1", "warp": "warp-lang==1.20.1", "anny": "anny==0.6.2",
    "torch": "torch==2.16.0", "bpy": "bpy==4.5.18", "numpy": "numpy==1.26.4",
    "PIL": "pillow==13.0.0", "pydantic": "pydantic==2.14.4",
}

# the artifact segment is optional so old links without /artifacts/ keep working
AVATAR_ROUTE = re.compile(r"^/api/avatars/([A-Za-z0-9_-]+)(/(?:artifacts/)?([A-Za-z0-9._-]+))?$")
JOB_ROUTE = re.compile(
    r"^/api/jobs/([A-Za-z0-9_-]+)(/artifacts/([A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*)|/events|/cancel|/log|/pipeline|/diagnostics)?$")
PIPELINE_STAGE2_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/stage2/(blueprint\.svg|blueprint\.json|blueprint\.dxf|blueprint\.pdf|overview\.svg|dimensioned\.svg|measurements\.json|panel-preview\.svg|reference-base\.dxf|component-matrix\.csv|grading\.csv|knit-spec\.json|swatch\.json|assembly\.json|drafting\.json|markings\.json|grading\.json)$")
PIPELINE_STAGE7_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/stage7/(layering\.svg|structure\.html|interlining\.json|construction\.json)$")
PIPELINE_STAGE6_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/stage6/(master\.svg|marker\.svg|knit\.html|yarn\.json|review\.html|cache-manifest\.json|simulation-cache\.zip)$")
PIPELINE_MATERIAL_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/materials/(swatches\.svg|care\.html|care\.json|material-preview\.glb)$")
PIPELINE_DEFAULTS_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/material-defaults$")
PIPELINE_DERIVED_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/derived/(component-list\.csv|zone-stretch\.svg)$")
PIPELINE_STAGE_INVENTORY_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/stages/(1[0-2]|[1-9])/inventory\.(json|pdf|html)$")
PIPELINE_WORKBOOK_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/stages/(1[0-2]|[1-9])/workbook\.html$")
PIPELINE_DRAFT_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/drafts/(bom\.json|bom\.csv|bom\.xlsx|bom\.html|development-summary\.html|fabric-physics\.json|colorway\.json|development-summary\.pdf)$")
PIPELINE_REPORT_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/reports/(body-measurements|fit-inspection|runway-diagnostics)\.pdf$")
PIPELINE_OBSERVATION_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/observations/(fit-pom|fit-feedback|runway-feedback)$")
PIPELINE_RECORD_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/records/(physical-tests|lab-dip)$")
PIPELINE_REVIEW_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/review/(physical-tests|lab-dip|fit-sample|pp-approval)$")
REVIEW_SLOTS = {
    'physical-tests': (5, 'Physical test evidence'),
    'lab-dip': (10, 'Lab dip evidence'),
    'fit-sample': (9, 'Fit sample sign-off evidence'),
    'pp-approval': (11, 'Pre-production approval evidence'),
}
PIPELINE_EVIDENCE_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/evidence/(body-measurements|placement-observations|simulation-diagnostics|runway-diagnostics)$")
PIPELINE_ATTACHMENT_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)/pipeline/attachments/(construction-spec|material-bom|lab-dip)$")
GALLERY_ROUTE = re.compile(
    r"^/api/gallery/([A-Za-z0-9_-]+)(/artifacts/([A-Za-z0-9._-]+)|/preview)?$")
STAGE_ROUTE = re.compile(r"^/api/stages/([A-Za-z0-9_-]+)(/artifacts/([A-Za-z0-9._-]+))?$")
WALK_ROUTE = re.compile(r"^/api/walks/([A-Za-z0-9_-]+)(/(build|artifacts/([A-Za-z0-9._-]+)))?$")


def clean(row: dict, *fields: str) -> dict:
    out = dict(row)
    for f in fields:
        if isinstance(out.get(f), str):
            try:
                out[f] = json.loads(out[f])
            except Exception:
                pass
    return out


def enrich_outfit_spec(db, request: dict) -> None:
    """A gallery outfit id rides along with its stored spec.

    The wardrobe sends the gallery/build id (entry + variant + tier, e.g.
    'young-adults-female-trousers-m'), which the catalogue lookup in the
    fitting stage cannot resolve (no entry id starts with the longer build
    id) — so an agent run naming a gallery outfit carries the row's spec
    and the fit takes the spec path, exactly like upgrade_fit_job does. A
    client-supplied spec always wins; an unknown outfit id is left alone
    for the fit stage to resolve (catalogue entry id) or fault clearly.
    """
    outfit_id = request.get("outfit")
    if not isinstance(outfit_id, str) or not outfit_id or request.get("spec"):
        return
    row = db.outfit(outfit_id)
    if not row:
        return
    spec = clean(dict(row), "spec").get("spec")
    if spec:
        request["spec"] = spec
    # Authored source draft rides along too (when the outfit folder has one):
    # the fit job then draws its 2D pattern sheet from the validated draft
    # instead of the Blender-flattened panels. Absent = flattened fallback.
    try:
        from pathlib import Path as _P

        folder = _P(str(dict(row).get("folder") or ""))
        draft_path = folder / "pattern-first.json"
        if folder.is_dir() and draft_path.is_file() and draft_path.stat().st_size <= 4_000_000:
            request["pattern_first"] = json.loads(draft_path.read_text(encoding="utf-8"))
    except Exception:
        pass


# /v1 -> /api alias prefixes (single-gateway migration; auth gate above
# applies to the /v1 spelling). Longest/leading segment wins by prefix+"/".
_V1_ALIASES = (
    ("/v1/gallery/cache/reset", "/api/gallery/cache/reset"),
    ("/v1/gallery", "/api/gallery"),
    ("/v1/jobs", "/api/jobs"),
    ("/v1/avatars", "/api/avatars"),
    ("/v1/agent/run", "/api/agent/run"),
    ("/v1/edna", "/api/edna"),
    ("/v1/upgrade", "/api/upgrade"),
    ("/v1/walks", "/api/walks"),
    ("/v1/stages", "/api/stages"),
    ("/v1/outputs", "/api/outputs"),
    ("/v1/palette", "/api/palette"),
    ("/v1/wardrobe", "/api/wardrobe"),
    ("/v1/health", "/api/health"),
    ("/v1/ready", "/api/ready"),
    ("/v1/runtime", "/api/runtime"),
)


class App:
    """Routes against (db, root, queue). The avatar builder is injectable for tests."""

    def __init__(self, db: Database, root: DataRoot, queue: JobQueue | None = None,
                 builder=None, agent=None, preview_builder=None, bus=None, graph=None):
        self.db, self.root, self.queue = db, root, queue
        self._attachment_lock = threading.Lock()
        self._default_avatar_builder = builder is None
        if builder is None:
            from fitme import avatar as av
            builder = av.build_avatar
        self.builder = builder
        if agent is None:
            from fitme.agent.machine import serve as agent_serve

            def run_agent(request, job_id, folder):
                # the thread convention is (request, job_id, folder); bind the db here
                try:
                    agent_serve(db, request, job_id, folder)
                except Exception as e:  # a thread must never die silently
                    db.mark_done(job_id, 1, f"{type(e).__name__}: {e}")
            agent = run_agent
        self.agent = agent  # (request, job_id, folder) — the Sprint 9 state machine
        # (outfit_id) — builds one catalogue garment's gallery preview; injectable for tests
        self.preview_builder = preview_builder or self._build_outfit_preview
        # Unified /v1 gateway (docs/architecture/unified-architecture.md): canonical event
        # bus + graph orchestrator, injectable for tests. The graph itself is
        # built lazily on first /v1/agent use so light images pay nothing.
        from fitme.server.eventbus import get_bus

        self.bus = bus or get_bus()
        self._graph_instance = graph
        self._graph_injected = graph is not None
        self._preview_started: set[str] = set()  # one preview render per asset per run
        self._preview_failed: dict[str, str] = {}  # outfit_id -> why the picture never came
        self._asset_reset_lock = threading.RLock()
        self._asset_generation = 0
        self._asset_threads: list[threading.Thread] = []
        self._outfit_preview_lock = threading.Lock()
        self._outfit_preview_inflight: set[str] = set()

    # ---- dispatch

    def dispatch(self, method: str, path: str, query: dict, body: bytes,
                 host: str = "", headers: dict | None = None) -> Response:
        try:
            # Serialize asset creation, job submission and reset, but leave ordinary
            # read-only status/health requests responsive during synchronous builds.
            guarded = (path == '/api/gallery/cache/reset' or path.startswith(('/api/stages', '/api/walks'))
                       or (method == 'DELETE' and path.startswith(('/api/avatars/', '/api/gallery/', '/api/jobs/', '/api/outputs')))
                       or (method == 'POST' and (path in ('/api/avatars', '/api/jobs', '/api/agent/run',
                                                           '/api/upgrade/avatar-job', '/api/upgrade/fit-job')
                                                or (path.startswith('/api/gallery/') and path.endswith('/preview')))))
            if guarded:
                generation = self._asset_generation
                with self._asset_reset_lock:
                    if (method == 'POST' and path.startswith('/api/gallery/') and path.endswith('/preview')
                            and generation != self._asset_generation):
                        return bad(409, 'Asset cache was reset; select the outfit again to rebuild its preview.')
                    return self._dispatch(method, path, query, body, host, headers)
            return self._dispatch(method, path, query, body, host, headers)
        except ValueError as e:
            return bad(400, str(e))

    def _edna_tool(self, body: bytes, tool: str, key: str,
                   timeout: float = 90) -> Response:
        """Shared plumbing for the /api/edna/* contract endpoints."""
        try:
            payload = json.loads(body.decode() or "{}")
        except Exception:
            return bad(400, "body must be JSON")
        text = str(payload.get(key) or "").strip()
        if not text:
            return bad(400, f"{key} is required")
        from fitme.agent.edna import EdnaUnavailable, get_connector

        args = {key: text, "lang": payload.get("lang")}
        if tool == "search_corpus":
            args["top_k"] = payload.get("top_k", 6)
        try:
            out = get_connector().call_sync(tool, args, timeout=timeout)
        except EdnaUnavailable as e:
            return bad(503, f"edna unavailable: {e}")
        return ok(out)

    def edna_ask(self, body: bytes) -> Response:
        """POST {question, lang?} -> Edna ask_edna result (unified backend).

        The single versioned endpoint the Edna voice deployment should
        call instead of maintaining a copy of the RAG brain (persona,
        BGE-M3, retrieval fallbacks live here once). Same trust posture
        as the rest of this API: trusted network only, no auth.
        """
        return self._edna_tool(body, "ask_edna", "question")

    def edna_search(self, body: bytes) -> Response:
        """POST {query, top_k?, lang?} -> Edna search_corpus result
        (retrieval only, no LLM call) — the search half of the same
        shared contract."""
        return self._edna_tool(body, "search_corpus", "query")

    def _dispatch(self, method: str, path: str, query: dict, body: bytes,
                  host: str = "", headers: dict | None = None) -> Response:
        if method == "GET" and path == "/page":
            # Single UI module: /page redirects into the avatar-ui
            # Studio/Page route; ?embed=1 still renders the DB-backed gallery
            # document that route iframes (no second frontend).
            if query.get("embed"):
                return Response(200, self.page(query), "text/html; charset=utf-8")
            return Response(302, "moved\n", "text/plain; charset=utf-8",
                            {"Location": "/avatar/?view=studio&tab=page"})
        static = static_response(method, path, host)
        if static is not None:
            return static
        if path.startswith("/v1/") and not self._v1_authorized(query, headers):
            return bad(401, "unauthorized: gateway token required (FITME_GATEWAY_TOKEN)")
        if path == "/v1/events" and method == "GET":
            return self._v1_events(query)
        if path == "/v1/agent/runs" and method == "POST":
            return self._v1_agent_create(body)
        _v1_run = re.match(r"^/v1/agent/runs/([A-Za-z0-9_-]+)(/decision|/cancel)?$", path or "")
        if _v1_run and method == "GET" and not _v1_run.group(2):
            return self._v1_agent_get(_v1_run.group(1))
        if _v1_run and method == "POST" and _v1_run.group(2) == "/decision":
            return self._v1_agent_decision(_v1_run.group(1), body)
        if _v1_run and method == "POST" and _v1_run.group(2) == "/cancel":
            return self._v1_agent_cancel(_v1_run.group(1))
        # /v1 aliases of the legacy /api surface (single-gateway migration):
        # the unified SPA calls /v1/*; /api/* keeps working as a compat alias.
        for _src, _dst in _V1_ALIASES:
            if path == _src or path.startswith(_src + "/"):
                path = _dst + path[len(_src):]
                break
        if method == "GET" and path == "/api/palette":
            from fitme.garment.colourways import catalogue

            return ok(catalogue())
        if method == "GET" and path == "/api/wardrobe/matches":
            # Edna-asked wardrobe matches for one avatar (age + sex/gender):
            # catalogue-valid garments ranked, with RAG sources when present.
            from fitme.garment.wardrobe import wardrobe_matches

            def _one(key):
                vals = query.get(key) or []
                return vals[0] if vals else None
            try:
                return ok(wardrobe_matches(age=_one("age"), sex=_one("sex")))
            except ValueError as exc:
                return bad(400, str(exc))
        if method == "GET" and path in ("/api/health", "/healthz"):
            queued = self.db.count_jobs("QUEUED")
            running = self.db.count_jobs("RUNNING")
            return ok({"ok": True, "app": "fitme", "schema": APP_SCHEMA,
                       "queued": queued, "running": running})
        if method == "GET" and path in ("/api/ready", "/readyz"):
            # Readiness stays light: one DB ping + the data root. The heavy bpy/torch
            # probe lives behind /api/runtime (cached) and must never gate traffic.
            try:
                self.db.conn.execute("SELECT 1").fetchone()
                root_ok = self.root.root.is_dir()
            except Exception as e:
                return bad(503, f"not ready: {type(e).__name__}: {e}")
            if not root_ok:
                return bad(503, "not ready: data root missing")
            return ok({"ok": True, "ready": True, "app": "fitme", "schema": APP_SCHEMA,
                       "database": "ok", "data_root": str(self.root.root),
                       "edna": _edna_ready()})
        if method == "GET" and path == "/api/runtime":
            data = probe_cached(self.root.root)
            try:
                from fitme.server.monitoring import agent_metrics

                if isinstance(data, dict):
                    data = {**data, "agent_metrics": agent_metrics(self.root.root)}
            except Exception:
                pass  # monitoring is observability; never break the probe
            return ok(data)
        if path == "/api/outputs":
            if method == "DELETE":
                return self.delete_outputs()
            if method == "GET":
                return self.outputs()
            return bad(405, "GET or DELETE outputs here")
        if method == "POST" and path == "/api/agent/run":
            return self.agent_run(body)
        if path == "/api/edna/ask":
            if method != "POST":
                return bad(405, "POST Edna questions here")
            return self.edna_ask(body)
        if path == "/api/edna/search":
            if method != "POST":
                return bad(405, "POST Edna searches here")
            return self.edna_search(body)
        if path == "/api/upgrade/diagnostics":
            if method != "GET":
                return bad(405, "GET diagnostics here")
            return ok(self.upgrade_diagnostics())
        if path == "/api/upgrade/avatar-job":
            return self.upgrade_avatar_job(method, body)
        if path == "/api/upgrade/walk-styles":
            if method != "GET":
                return bad(405, "GET walk styles here")
            from fitme.rampwalk import WALK_CATEGORIES
            return ok([{"id": entry["type_id"], "name": entry["name"]} for entry in WALK_CATEGORIES])
        if path == "/api/upgrade/fit-job":
            return self.upgrade_fit_job(method, body)
        if path == "/api/avatars":
            return self.avatars(method, body)
        if path == "/api/jobs":
            return self.jobs(method, body, query)
        if path == "/api/gallery/cache/reset":
            return self.reset_gallery_cache(method)
        if path == "/api/gallery":
            return self.gallery(method, path, query)
        if path == "/api/stages":
            return self.stages(method, body)
        if path == "/api/walks":
            return self.walks_list(method)
        m = AVATAR_ROUTE.match(path)
        if m:
            return self.avatar_one(method, m.group(1), m.group(3))
        m = PIPELINE_STAGE2_ROUTE.match(path)
        if m:
            return self.pipeline_stage2(method, m.group(1), m.group(2))
        m = PIPELINE_STAGE7_ROUTE.match(path)
        if m:
            return self.pipeline_stage7(method, m.group(1), m.group(2))
        m = PIPELINE_STAGE6_ROUTE.match(path)
        if m:
            return self.pipeline_stage6(method, m.group(1), m.group(2))
        m = PIPELINE_MATERIAL_ROUTE.match(path)
        if m:
            return self.pipeline_material(method, m.group(1), m.group(2))
        m = PIPELINE_DEFAULTS_ROUTE.match(path)
        if m:
            return self.pipeline_material_defaults(method, m.group(1), body)
        m = PIPELINE_DERIVED_ROUTE.match(path)
        if m:
            return self.pipeline_derived(method, m.group(1), m.group(2))
        m = PIPELINE_STAGE_INVENTORY_ROUTE.match(path)
        if m:
            return self.pipeline_stage_inventory(method, m.group(1), int(m.group(2)), m.group(3))
        m = PIPELINE_WORKBOOK_ROUTE.match(path)
        if m:
            return self.pipeline_stage_workbook(method, m.group(1), int(m.group(2)))
        m = PIPELINE_DRAFT_ROUTE.match(path)
        if m:
            return self.pipeline_draft(method, m.group(1), m.group(2))
        m = PIPELINE_REPORT_ROUTE.match(path)
        if m:
            return self.pipeline_report(method, m.group(1), m.group(2))
        m = PIPELINE_OBSERVATION_ROUTE.match(path)
        if m:
            return self.pipeline_observation(method, m.group(1), m.group(2), body)
        m = PIPELINE_RECORD_ROUTE.match(path)
        if m:
            return self.pipeline_record(method, m.group(1), m.group(2), body)
        m = PIPELINE_REVIEW_ROUTE.match(path)
        if m:
            return self.pipeline_review(method, m.group(1), m.group(2), body)
        m = PIPELINE_EVIDENCE_ROUTE.match(path)
        if m:
            return self.pipeline_evidence(method, m.group(1), m.group(2))
        m = PIPELINE_ATTACHMENT_ROUTE.match(path)
        if m:
            return self.pipeline_attachment(method, m.group(1), m.group(2), body)
        m = JOB_ROUTE.match(path)
        if m:
            return self.job_one(method, m.group(1), m.group(2), m.group(3))
        m = GALLERY_ROUTE.match(path)
        if m:
            return self.outfit_one(method, m.group(1),
                                   "/preview" if m.group(2) == "/preview" else m.group(3))
        m = STAGE_ROUTE.match(path)
        if m:
            return self.stage_one(method, m.group(1), m.group(3))
        m = WALK_ROUTE.match(path)
        if m:
            return self.walk_one(method, m.group(1), m.group(3), m.group(4))
        return bad(404, "no such route")

    # ---- avatars

    def avatars(self, method: str, body: bytes) -> Response:
        if method == "GET":
            # Discover canonical avatar folders that have a body on disk but
            # no row (a lost/stale registry must never hide a built avatar
            # from the picker after a refresh): register them from their
            # own measurements.json, which is the build's truth file.
            try:
                avatars_dir = self.root.root / "avatars"
                for folder in sorted(q for q in avatars_dir.iterdir()
                                     if q.is_dir() and not q.name.startswith(".")):
                    if self.db.avatar(folder.name) is not None \
                            or not (folder / "body.npz").is_file():
                        continue
                    try:
                        report = json.loads((folder / "measurements.json").read_text(encoding="utf-8"))
                    except Exception:
                        continue
                    if not isinstance(report, dict) or report.get("avatar_id") != folder.name:
                        continue
                    typed = report.get("typed") or {}
                    taken = report.get("measurements") or {}
                    self.db.add_avatar(folder.name, None,
                                       str(report.get("sex") or "female"),
                                       float(report.get("age") or 0),
                                       float(typed.get("height") or taken.get("height") or 0),
                                       dict(taken), str(folder))
            except Exception:
                pass  # discovery is a heal; the row listing below still stands
            rows = self.db.conn.execute("SELECT * FROM avatars ORDER BY created_at").fetchall()
            from fitme.server.storage import resolve_avatar_folder

            listed = []
            for r in rows:
                row = dict(r)
                try:
                    # Heal-or-hide: point the row at the folder that really
                    # holds body.npz (adopting a stranded body when needed);
                    # a row whose body exists nowhere is never offered for
                    # fitting — picking it could only dead-end the run on a
                    # missing body (2027-01-01 hollow-row incident).
                    row["folder"] = str(resolve_avatar_folder(
                        self.root.root, self.db, row["avatar_id"]))
                except Exception:
                    continue
                listed.append(self._avatar_row(row))
            return ok(listed)
        if method != "POST":
            return bad(405, "POST a person here")
        from fitme import avatar as av

        data = json.loads(body or b"{}")
        user_id = data.pop("user_id", None)
        avatar_id = data.pop("avatar_id", None) or uuid.uuid4().hex[:12]
        skin = data.pop("skin", None)
        async_build = bool(data.pop("async", False))
        if skin is not None and (not isinstance(skin, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", skin)):
            return bad(400, "skin must be a six-digit hex colour")
        try:
            person = av.Person(**data)
        except Exception as e:
            return bad(400, f"the measurements do not check out: {e}")
        folder = self.root.avatar(avatar_id)
        if folder.exists():
            return bad(409, f"{avatar_id} already exists")
        if async_build:
            # Phase 5: body component via the job queue instead of a synchronous
            # in-request build. The worker template (fitme.avatar_job) builds the
            # body and exports the GLB; the queue registers the avatar row when
            # the job lands. Clients poll /api/jobs/<id> (see client waitForJob).
            if self.queue is None:
                return bad(503, "async avatar builds need the job queue; "
                                "omit async to build synchronously")
            if self._avatar_job_pending(avatar_id):
                return bad(409, f"{avatar_id} is already being built")
            from fitme.job import JOB_SCHEMA

            job_id = f"avatar-{uuid.uuid4().hex[:10]}"
            job_folder = self.root.job(job_id)
            payload = {
                "schema_version": JOB_SCHEMA,
                "identifiers": {"job_id": job_id, "template": "avatar_build",
                                "avatar_id": avatar_id},
                "geometry_inputs": {"body": str(job_folder / "body.npz"),
                                    "person": person.model_dump(mode="json"),
                                    "skin": skin},
                "outputs_and_telemetry": {"folder": str(job_folder), "output": "avatar.glb",
                                          "report": "check.json",
                                          "telemetry": "telemetry.json"}}
            self.queue.submit(job_id, "avatar_build", payload, avatar_id=avatar_id)
            return Response(202, json.dumps(
                {"job_id": job_id, "avatar_id": avatar_id, "status": "QUEUED",
                 "events": f"/api/jobs/{job_id}/events",
                 "record": f"/api/avatars/{avatar_id}"}, indent=1) + "\n")
        try:
            options = {"skin": skin} if skin is not None else {}
            built = self.builder(person, self.root.root / "avatars", avatar_id=avatar_id, **options)
        except FileExistsError as e:
            return bad(409, str(e))
        except ModuleNotFoundError as e:
            return bad(422, self._avatar_dependency_error(e.name))
        except Exception as e:
            return bad(422, f"the avatar could not be built: {e}")
        if skin is not None and folder.is_dir():
            (folder / "appearance.json").write_text(json.dumps({"skin": skin.lower()}) + "\n", encoding="utf-8")
        if user_id:
            self.db.add_user(user_id, user_id)
        # the build takes measurements on the body (derived girths included) — keep those
        measurements = dict(person.typed())
        measurements.update(getattr(built, "measurements", None) or {})
        self.db.add_avatar(avatar_id, user_id, person.sex, person.age, person.height,
                           measurements, str(folder))
        return ok(self._avatar_record(avatar_id))

    @staticmethod
    def upgrade_diagnostics() -> dict:
        """Check presence without importing heavyweight modules or exposing personal data."""
        dependencies = []
        for module, package in AVATAR_DEPENDENCIES.items():
            try:
                present = importlib.util.find_spec(module) is not None
            except (ValueError, ImportError, ModuleNotFoundError):
                present = False
            dependencies.append({"module": module, "package": package, "present": present})
        return {"python": sys.version.split()[0], "dependencies": dependencies,
                "note": "Presence only; binary compatibility and runtime functionality are not tested.",
                "install": "python -m pip install -e ."}

    def _avatar_job_pending(self, avatar_id: str) -> bool:
        """True when an async avatar_build job for this avatar is queued/running."""
        for row in self.db.jobs(limit=100):
            if row["status"] not in ("QUEUED", "RUNNING") or row["template"] != "avatar_build":
                continue
            try:
                payload = json.loads(row["payload"])
            except (ValueError, TypeError):
                continue
            if (payload.get("identifiers") or {}).get("avatar_id") == avatar_id:
                return True
        return False

    @staticmethod
    def _avatar_dependency_error(names: str | list[str] | None) -> str:
        if isinstance(names, str):
            names = [names]
        names = names or ["a required package"]
        missing = ", ".join(f"{name} ({AVATAR_DEPENDENCIES.get(name, name)})" for name in names)
        return (f"Avatar creation is missing Python modules: {missing}. Stop the server; "
                "from the server directory run `python -m pip install -e .` using the same "
                "Python used to start it, then restart the server and submit a new job.")

    def upgrade_avatar_job(self, method: str, body: bytes) -> Response:
        """Build a typed avatar asynchronously and expose it as a normal job."""
        if method != "POST":
            return bad(405, "POST measurements here")
        from fitme.avatar import Person
        try:
            data = json.loads(body or b"{}")
            if not isinstance(data, dict):
                raise ValueError("expected an object")
            skin = data.get("skin")
            if skin is not None and (not isinstance(skin, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", skin)):
                raise ValueError("skin must be a six-digit hex colour")
            person = Person(**{k: v for k, v in data.items() if k != "skin"})
        except Exception as e:
            return bad(400, f"the measurements do not check out: {e}")
        # Fail before creating a job if a required runtime dependency is absent.
        # An injected builder is independent of the production body solver.
        if self._default_avatar_builder:
            diagnostics = self.upgrade_diagnostics()
            missing = [item["module"] for item in diagnostics["dependencies"] if not item["present"]]
            if missing:
                return bad(503, self._avatar_dependency_error(missing))
        avatar_id = uuid.uuid4().hex[:12]
        job_id = f"agent-avatar-{uuid.uuid4().hex[:10]}"
        folder = self.root.job(job_id)
        folder.mkdir(parents=True, exist_ok=True)
        payload = person.model_dump(mode="json")
        if skin is not None:
            payload["skin"] = skin.lower()
        self.db.submit_job(job_id, "agent_avatar", payload,
                           str(folder), avatar_id=avatar_id)
        self.db.mark_running(job_id)

        def build():
            try:
                result = self.avatars("POST", json.dumps(data | {"avatar_id": avatar_id}).encode())
                if result.status != 200:
                    try:
                        message = json.loads(result.body).get("error") or str(result.body)
                    except (ValueError, AttributeError, TypeError):
                        message = str(result.body)
                    raise RuntimeError(message)
                avatar_folder = self.root.avatar(avatar_id)
                for name in ("avatar.glb", "measurements.json", "appearance.json"):
                    source = avatar_folder / name
                    if source.is_file():
                        shutil.copyfile(source, folder / name)
                if not (folder / "avatar.glb").is_file():
                    raise ValueError("avatar builder did not produce avatar.glb")
                self.db.mark_done(job_id, 0)
            except Exception as e:
                self.db.mark_done(job_id, 1, f"{type(e).__name__}: {e}")
        thread = threading.Thread(target=build, daemon=True)
        thread.start()
        self._asset_threads.append(thread)
        return Response(202, json.dumps({"job_id": job_id, "avatar_id": avatar_id}))

    def upgrade_fit_job(self, method: str, body: bytes) -> Response:
        """Submit one real gallery outfit with a matching cached ramp style."""
        if method != "POST":
            return bad(405, "POST a fit request here")
        try:
            data = json.loads(body or b"{}")
            if not isinstance(data, dict) or not isinstance(data.get("video", False), bool):
                raise ValueError("invalid fit request")
            avatar = self.db.avatar(str(data.get("avatar_id") or ""))
            outfit = self.db.outfit(str(data.get("outfit_id") or ""))
            category = data.get("avatar_type")
            categories = {"man": "adult_male", "woman": "adult_female",
                          "boy": "kids_boy", "girl": "kids_girl"}
            if not avatar or not outfit or category not in categories:
                raise ValueError("choose a ready avatar and a catalogue outfit")
            if avatar["sex"] != ("male" if category in ("man", "boy") else "female"):
                raise ValueError("avatar type does not match the built avatar")
            outfit = clean(dict(outfit), "spec")
            from fitme.server.storage import resolve_avatar_folder

            avatar_folder = str(resolve_avatar_folder(
                self.root.root, self.db, avatar["avatar_id"]))
            req = {"workflow": "C", "avatar": avatar_folder,
                   "outfit": outfit["outfit_id"], "variant": outfit.get("variant") or "",
                   "name": outfit.get("name"), "mode": "auto_size_tier",
                   "video": data.get("video", False), "fit_only": not data.get("video", False)}
            if outfit.get("spec"):
                req["spec"] = outfit["spec"]
            requested_walk = data.get("walk_type")
            if requested_walk is not None:
                from fitme.rampwalk import CATEGORY_BY_ID
                if not isinstance(requested_walk, str) or requested_walk not in CATEGORY_BY_ID:
                    raise ValueError("choose a listed procedural walk style")
                if not req["video"]:
                    raise ValueError("walk style requires a walk video")
            if req["video"]:
                assets = self._assets()
                assets.ensure_default()
                for walk_type in categories.values():
                    if not assets.walk_record(walk_type):
                        assets.build_walk(walk_type)
                selected_walk = requested_walk or categories[category]
                if not assets.walk_record(selected_walk):
                    assets.build_walk(selected_walk)
                req.update(stage_id="white_cyclorama", walk_type=selected_walk, seconds=10)
        except (ValueError, TypeError, json.JSONDecodeError) as e:
            return bad(400, str(e))
        return self.agent_run(json.dumps(req).encode())

    def _avatar_row(self, row: dict) -> dict:
        """An avatar record: typed values plus the build's fitted measurements (the
        folder's measurements.json knows the derived girths), plus the file list."""
        row = clean(row, "measurements")
        measurements = dict(row.get("measurements") or {})
        folder = Path(row["folder"]) if row.get("folder") else None
        report = folder / "measurements.json" if folder else None
        if report and report.is_file():
            try:
                taken = json.loads(report.read_text()).get("measurements") or {}
                measurements.update({k: v for k, v in taken.items() if v is not None})
            except Exception:
                pass
        row["measurements"] = measurements
        try:
            appearance = json.loads((folder / "appearance.json").read_text(encoding="utf-8")) if folder else {}
            if isinstance(appearance, dict) and re.fullmatch(r"#[0-9a-fA-F]{6}", str(appearance.get("skin", ""))):
                row["skin"] = appearance["skin"]
        except (OSError, ValueError, UnicodeError):
            pass
        row["artifacts"] = sorted(p.name for p in folder.iterdir() if p.is_file()) \
            if folder and folder.exists() else []
        return row

    def _avatar_record(self, avatar_id: str) -> dict:
        row = self.db.avatar(avatar_id)
        if row is None:
            raise ValueError(f"no avatar {avatar_id}")
        return self._avatar_row(dict(row))

    def avatar_one(self, method: str, avatar_id: str, name: str | None) -> Response:
        if method == "DELETE":
            if name:
                return bad(405, "delete the whole avatar")
            try:
                removed = self.db.delete_avatar(avatar_id)
            except KeyError as e:
                return bad(404, e.args[0])
            shutil.rmtree(removed["folder"], ignore_errors=True)
            canonical = self.root.avatar(avatar_id)
            if str(canonical) != str(removed["folder"]):
                shutil.rmtree(canonical, ignore_errors=True)  # no resurrection on the next listing
            return ok({"deleted": avatar_id})
        if name:
            return self._file(self.root.avatar(avatar_id), name, "avatar")
        return ok(self._avatar_record(avatar_id))

    # ---- jobs

    def jobs(self, method: str, body: bytes, query: dict) -> Response:
        if method == "DELETE":
            deleted, skipped, errors = [], [], []
            for row in self.db.jobs(limit=None):
                job_id = row["job_id"]
                try:
                    removed = self.db.delete_job(job_id)  # refuses live jobs
                    shutil.rmtree(removed["folder"])
                    deleted.append(job_id)
                except ValueError:
                    skipped.append(job_id)
                except FileNotFoundError:
                    deleted.append(job_id)
                except Exception as e:
                    errors.append({"job_id": job_id, "error": str(e)})
            return ok({"deleted": deleted, "skipped_active": skipped, "errors": errors})
        if method == "GET":
            status = (query.get("status") or [None])[0]
            rows = []
            for r in self.db.jobs(status):
                row = clean(r, "payload")
                folder = Path(row["folder"]) if row.get("folder") else None
                row["artifacts"] = sorted(p.name for p in folder.iterdir()
                                          if p.is_file()) if folder and folder.exists() else []
                rows.append(row)
            return ok(rows)
        if method != "POST":
            return bad(405, "POST a job spec here")
        from fitme.job import Job

        try:
            job = Job.model_validate(json.loads(body or b"{}"))
        except Exception as e:
            return bad(400, f"the job does not check out: {e}")
        payload = job.model_dump(mode="json")
        job_id = job.identifiers.job_id
        if self.db.job(job_id):
            return bad(409, f"{job_id} already exists")
        if self.queue is not None:
            row = self.queue.submit(job_id, job.identifiers.template, payload,
                                    avatar_id=job.identifiers.avatar_id,
                                    outfit_id=job.identifiers.outfit_id)
        else:
            # No in-process queue (split topology, Phase 6): the jobs runner owns
            # execution and polls the jobs table, so accepting the job here is
            # enough — it will be picked up within one poll interval.
            folder = self.root.job(job_id)
            folder.mkdir(parents=True, exist_ok=True)
            row = self.db.submit_job(job_id, job.identifiers.template, payload,
                                     str(folder), job.identifiers.avatar_id,
                                     job.identifiers.outfit_id)
        return Response(201, json.dumps(clean(row, "payload"), indent=1) + "\n")

    def outputs(self) -> Response:
        """Every output ever produced, newest first, across all jobs — the permanent
        outputs history (owner, 24 Dec: previous outputs must never be overridden;
        each one stays until the user deletes it)."""
        from fitme.server.gallery import collect_outputs

        rows = collect_outputs(self.db, self.root.root / "jobs")
        for r in rows:
            r["url"] = f"/api/jobs/{r['job_id']}/artifacts/{r['file']}"
            if r.get("thumbnail"):
                r["thumbnail_url"] = f"/api/jobs/{r['job_id']}/artifacts/{r['thumbnail']}"
        return ok(rows)

    def delete_outputs(self) -> Response:
        """Delete only listed output files; preserve avatars, job logs and live jobs."""
        from fitme.server.gallery import collect_outputs

        deleted, skipped, errors = [], [], []
        for output in collect_outputs(self.db, self.root.root / "jobs"):
            job_id, name = output["job_id"], output["file"]
            row = self.db.job(job_id)
            if row is None:  # on-disk job folder without a registry row
                row = {"job_id": job_id, "folder": str(self.root.root / "jobs" / job_id),
                       "status": None}
            if row["status"] in ("QUEUED", "RUNNING"):
                skipped.append({"job_id": job_id, "file": name})
                continue
            try:
                target = self.root.artifact(Path(row["folder"]), name)
                target.unlink()
                if output["kind"] == "outfit":
                    # A gallery record may point at this very same file. Preserve
                    # the catalogue record but do not advertise a deleted preview.
                    for outfit in self.db.conn.execute(
                            "SELECT outfit_id, folder FROM outfits WHERE folder IS NOT NULL AND preview=?",
                            (target.name,)).fetchall():
                        if Path(outfit["folder"]).resolve() == target.parent:
                            self.db.conn.execute("UPDATE outfits SET preview=NULL WHERE outfit_id=?",
                                                 (outfit["outfit_id"],))
                    self.db.conn.commit()
                deleted.append({"job_id": job_id, "file": name})
            except FileNotFoundError:
                pass
            except Exception as e:
                errors.append({"job_id": job_id, "file": name, "error": str(e)})
        return ok({"deleted": deleted, "skipped_active": skipped, "errors": errors})

    def pipeline_attachment(self, method: str, job_id: str, slot: str, body: bytes) -> Response:
        """Store an optional attachment, without treating it as validated job input."""
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f"no job {job_id}")
        if method != "POST":
            return bad(405, "POST an attachment")
        if not body or len(body) > 10 * 1024 * 1024:
            return bad(400, "send a file no larger than 10 MB")
        names = {"construction-spec": "construction_stitch_spec.pdf", "lab-dip": "lab_dip.pdf"}
        if slot in names:
            if not body.startswith(b"%PDF-"):
                return bad(400, "send a PDF file")
            filename = names[slot]
        elif slot == "material-bom":
            if body.startswith(b"PK\x03\x04"):
                try:
                    with zipfile.ZipFile(io.BytesIO(body)) as archive:
                        names_in_zip = set(archive.namelist())
                        if not {"[Content_Types].xml", "xl/workbook.xml"} <= names_in_zip:
                            raise ValueError("not an XLSX workbook")
                except (zipfile.BadZipFile, ValueError):
                    return bad(400, "send a valid XLSX workbook or UTF-8 CSV")
                filename = "materials_bom.xlsx"
            else:
                try:
                    text = body.decode("utf-8-sig")
                    if "\0" in text or not text.strip() or "," not in text.splitlines()[0]:
                        raise ValueError("not CSV")
                except (UnicodeError, ValueError, IndexError):
                    return bad(400, "send a valid XLSX workbook or UTF-8 CSV")
                filename = "materials_bom.csv"
        else:
            return bad(404, "unknown attachment slot")
        temp = None
        try:
            target = self.root.artifact(Path(row["folder"]), filename)
            fd, temp = tempfile.mkstemp(prefix=".pipeline-attachment-", dir=target.parent)
            with os.fdopen(fd, "wb") as out:
                out.write(body)
            with self._attachment_lock:
                # Protect the two possible BOM extensions from simultaneous writes.
                if slot == "material-bom" and any((target.parent / n).exists() for n in ("materials_bom.xlsx", "materials_bom.csv")):
                    return bad(409, "a bill of materials is already attached to this job")
                os.link(temp, target)
        except FileExistsError:
            return bad(409, "an attachment for this slot is already present")
        except OSError:
            return bad(500, "could not store attachment")
        finally:
            if temp:
                try:
                    os.unlink(temp)
                except OSError:
                    pass
        return Response(201, json.dumps({"file": target.name, "status": "uploaded",
            "note": "Stored with this job only; not validated or used by the fitting pipeline."}) + "\n")

    def pipeline_stage2(self, method, job_id, name):
        if method != 'GET':
            return bad(405, 'GET stage two draft')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, 'job not found')
        if name in ('blueprint.svg', 'blueprint.json', 'blueprint.dxf', 'blueprint.pdf'):
            from fitme.pipeline_docs.pipeline import build_pipeline
            from fitme.pattern_first.job import load_job_blueprint
            pipeline = build_pipeline(row, Path(row['folder']), self.db.events(job_id))
            source = load_job_blueprint(row, self._pipeline_avatar_folder(row, pipeline))
            if not source:
                return bad(404, 'pattern-first draft unavailable for this job')
            # Fashion-designer publish gate: a 2D pattern is shown (and later
            # fitted) only when its geometry is accurate against the body
            # measurements; the verdict is cached as fashion_check.json.
            from fitme.agent.fashion_designer import publish_gate
            allowed, fashion = publish_gate(source[0], Path(row['folder']),
                                            self._pipeline_avatar_folder(row, pipeline))
            if not allowed:
                return Response(409, json.dumps({
                    "error": "pattern held by the fashion-designer check",
                    "faults": fashion["faults"], "guidance": fashion["guidance"],
                    "report": f"/api/jobs/{job_id}/artifacts/fashion_check.json"}) + "\n")
            try:
                if name.endswith('.svg'):
                    return Response(200, source[1], 'image/svg+xml')
                if name.endswith('.json'):
                    return Response(200, json.dumps(source[0], ensure_ascii=False, indent=2) + '\n', 'application/json')
                if name.endswith('.dxf'):
                    from fitme.pattern_first.export import dxf
                    return Response(200, dxf(source[0]), 'application/dxf')
                import cairosvg
                return Response(200, cairosvg.svg2pdf(bytestring=source[1].encode('utf-8')), 'application/pdf')
            except Exception:
                return bad(500, 'pattern export could not be generated')
        if name in ('overview.svg', 'dimensioned.svg', 'measurements.json'):
            from fitme.pipeline_docs.dimensioned_pattern import svg, overview, json_document
            generated = self._job_generated_layers(row, job_id)
            result = (overview(Path(row['folder']), generated=generated) if name == 'overview.svg' else
                      svg(Path(row['folder']), generated=generated) if name == 'dimensioned.svg' else json_document(Path(row['folder']), generated=generated))
            return Response(200, result, 'image/svg+xml' if name.endswith('.svg') else 'application/json') if result else bad(404, 'recorded panel outlines unavailable')
        from fitme.pipeline_docs.stage2_products import generate
        result = generate(Path(row['folder']), name)
        return Response(200, *result) if result else bad(404, 'required recorded source is unavailable')

    def pipeline_stage7(self, method, job_id, name):
        if method != 'GET':
            return bad(405, 'GET stage seven draft')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, 'job not found')
        from fitme.pipeline_docs.stage7_products import generate
        result = generate(Path(row['folder']), name)
        return Response(200, *result) if result else bad(404, 'recorded garment specification unavailable')

    def pipeline_stage6(self, method, job_id, name):
        if method != 'GET':
            return bad(405, 'GET stage six document')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, 'job not found')
        from fitme.pipeline_docs.draft_products import make_drafts
        from fitme.pipeline_docs.stage6_products import marker, knit_sheet, yarn_sheet, doc_html, review_html, cache_files, cache_zip
        from .stage6_render import state as render_state
        folder = Path(row['folder'])
        draft = make_drafts(folder)
        if name == 'master.svg':
            source = folder / 'pattern.svg'
            try:
                if source.is_symlink() or source.stat().st_size > 4_000_000:
                    return bad(404, 'pattern source unavailable')
                svg = source.read_text(encoding='utf-8')
                if '<svg ' not in svg or '</svg>' not in svg:
                    return bad(404, 'pattern source invalid')
                # Keep the original drawing and calibration; place a visible warning at its origin.
                svg = svg.replace('</svg>', '<text x="0" y="8" font-size="7" fill="#a00000">2D PATTERN — flattened garment panels</text></svg>', 1)
                return Response(200, svg, 'image/svg+xml')
            except (OSError, UnicodeError):
                return bad(404, 'pattern source unavailable')
        if name == 'marker.svg':
            data = marker(folder)
            return Response(200, data, 'image/svg+xml') if data else bad(404, 'recorded panel outlines unavailable or exceed roll width')
        if name in ('knit.html', 'yarn.json'):
            if draft is None:
                return bad(404, 'recorded fabric specification unavailable')
            data = knit_sheet(draft) if name == 'knit.html' else yarn_sheet(draft, folder)
            if data is None:
                return bad(404, 'recorded panel outlines unavailable')
            return Response(200, doc_html('Knit gauge draft', data), 'text/html; charset=utf-8') if name == 'knit.html' else ok(data)
        if name == 'review.html':
            if render_state(folder, start=False)['status'] != 'READY':
                return bad(404, 'fitted front and back previews not available')
            data = review_html(folder)
            return Response(200, data, 'text/html; charset=utf-8') if data else bad(404, 'fit evidence not available')
        files = cache_files(folder)
        if not files:
            return bad(404, 'cache sources absent or exceed the 128 MB safety limit')
        if name == 'cache-manifest.json':
            return ok({'status':'DRAFT — REVIEW BEFORE REUSE', 'included_files':files + ['simulation-diagnostics.json'],
                       'limitations':['Finished GLB is not a raw static solver cache.',
                                      'Walk cache is included only if present and within the package size limit; inspect the included file list and walk metadata.'],
                       'current_solver_presets':[{'piece':p['piece'],'fabric':p['fabric_model'],
                                                  'preset':p['simulation_preset']} for p in (draft or {}).get('pieces',[])]})
        data = cache_zip(folder, draft)
        return Response(200, data, 'application/zip') if data is not None else bad(404, 'cache sources unavailable')

    def pipeline_material(self, method, job_id, name):
        if method != 'GET':
            return bad(405, 'GET material previews')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, 'job not found')
        from fitme.pipeline_docs.draft_products import make_drafts
        from fitme.pipeline_docs.stage5_materials import care_document, care_html, swatches_svg, material_glb
        draft = make_drafts(Path(row['folder']))
        if draft is None:
            return bad(404, 'recorded garment specification unavailable')
        if name == 'material-preview.glb':
            value = material_glb(Path(row['folder']), draft)
            return Response(200, value, 'model/gltf-binary') if value is not None else bad(404, 'fitted mesh or recorded placement mapping unavailable')
        if name == 'swatches.svg':
            return Response(200, swatches_svg(draft), 'image/svg+xml')
        doc = care_document(draft)
        if name == 'care.json':
            return ok(doc)
        return Response(200, care_html(doc), 'text/html; charset=utf-8')

    def pipeline_material_defaults(self, method, job_id, body):
        row = self.db.job(job_id)
        if row is None:
            return bad(404, 'job not found')
        from fitme.pipeline_docs.draft_products import make_drafts
        from fitme.pipeline_docs.stage5_materials import overrides, parse_defaults, save_defaults
        folder = Path(row['folder'])
        draft = make_drafts(folder)
        if draft is None:
            return bad(404, 'recorded garment specification unavailable')
        if method == 'GET':
            return ok({'pieces': draft['pieces'], 'overrides': overrides(folder),
                       'note': 'Editable draft values are unverified and do not change the fitted simulation.'})
        if method != 'POST':
            return bad(405, 'GET or POST material defaults')
        if not body or len(body) > 16384:
            return bad(400, 'material defaults must be 16 KB or smaller')
        try:
            parsed = parse_defaults(json.loads(body), draft)
            with self._attachment_lock:
                save_defaults(folder, parsed)
        except (ValueError, TypeError, UnicodeError) as exc:
            return bad(400, str(exc))
        except OSError:
            return bad(500, 'could not save material defaults')
        return ok(parsed)

    def pipeline_draft(self, method, job_id, name):
        if method != 'GET':
            return bad(405, 'GET for draft documents')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f'no job {job_id}')
        from fitme.pipeline_docs.draft_products import make_drafts, bom_csv, bom_html, tech_html
        from fitme.pipeline_docs.draft_exports import bom_xlsx, records, report_pdf
        draft = make_drafts(Path(row['folder']))
        if draft is None:
            return bad(404, 'fitting garment specification not available')
        if name == 'bom.json':
            return ok(draft)
        if name == 'bom.csv':
            return Response(200, bom_csv(draft), 'text/csv; charset=utf-8')
        if name == 'bom.html':
            return Response(200, bom_html(draft), 'text/html; charset=utf-8')
        if name == 'bom.xlsx':
            return Response(200, bom_xlsx(draft), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        if name in ('fabric-physics.json', 'colorway.json'):
            return ok(records(draft, name))
        if name == 'development-summary.pdf':
            return Response(200, report_pdf('Garment development summary', [
                ('Design specification', draft['design_spec']), ('Material data', draft['pieces']),
                ('Missing information', draft['missing']), ('Limitations', draft['limitations'])]), 'application/pdf')
        return Response(200, tech_html(draft), 'text/html; charset=utf-8')

    def pipeline_report(self, method, job_id, kind):
        if method != 'GET':
            return bad(405, 'GET for recorded reports')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f'no job {job_id}')
        from fitme.pipeline_docs.pipeline import build_pipeline
        from fitme.pipeline_docs.pipeline_evidence import evidence, _read
        from fitme.pipeline_docs.draft_exports import report_pdf
        folder = Path(row['folder'])
        if kind == 'fit-inspection':
            report = _read(folder, 'fit_reconciliation_report.json')
            if not report:
                return bad(404, 'fit report not available')
            from fitme.pipeline_docs.review_notes import load as load_observation
            sections = [('Recorded fit reconciliation', report),
                        ('User-entered physical POM observations (unverified)', load_observation(folder, 'fit-pom')),
                        ('User-entered feedback (unverified)', load_observation(folder, 'fit-feedback')),
                        ('Limitations', 'Simulation results are not physical POM measurements or sample sign-off.')]
            title = 'Recorded fit summary'
        else:
            pipeline = build_pipeline(row, folder, self.db.events(job_id))
            doc = evidence(kind, folder, self._pipeline_avatar_folder(row, pipeline))
            if doc is None:
                return bad(404, 'source evidence is not available')
            title = doc['title']
            sections = [('Source and limitations', {'source': doc.get('source') or doc.get('sources'),
                                                    'limitations': doc['limitations']}),
                        ('Recorded data', doc.get('record') or doc.get('checks'))]
            if kind == 'body-measurements':
                job_spec = _read(folder, 'job.json') or {}
                plan = job_spec.get('plan') if isinstance(job_spec.get('plan'), dict) else {}
                spec = job_spec.get('spec') if isinstance(job_spec.get('spec'), dict) else {}
                pieces = spec.get('pieces') if isinstance(spec.get('pieces'), list) else []
                sections.append(('Recorded fit plan; size selections are not a new recommendation',
                                 {key: plan.get(key) for key in ('mode', 'chart', 'sizes', 'ease_cm')}))
                sections.append(('Recorded design fit preferences',
                                 [{'piece': p.get('name'), 'fit': p.get('fit')} for p in pieces if isinstance(p, dict)]))
            if kind == 'runway-diagnostics':
                from fitme.pipeline_docs.review_notes import load as load_observation
                sections.append(('User-entered runway feedback (unverified)', load_observation(folder, 'runway-feedback')))
        return Response(200, report_pdf(title, sections), 'application/pdf')

    def pipeline_derived(self, method, job_id, name):
        if method != 'GET':
            return bad(405, 'GET derived artifact')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, 'job not found')
        from fitme.pipeline_docs.derived_artifacts import component_csv, strain_svg
        content = component_csv(Path(row['folder'])) if name == 'component-list.csv' else strain_svg(Path(row['folder']))
        if content is None:
            return bad(404, 'source data not recorded')
        return Response(200, content, 'text/csv; charset=utf-8' if name.endswith('.csv') else 'image/svg+xml')

    def pipeline_stage_workbook(self, method, job_id, stage_number):
        if method != 'GET':
            return bad(405, 'GET stage workbook')
        row = self.db.job(job_id)
        if row is None:
            return bad(404, 'job not found')
        response = self.job_one('GET', job_id, '/pipeline', None)
        if response.status != 200:
            return response
        pipeline = json.loads(response.body)
        from fitme.pipeline_docs.stage_documents import stage_html
        document = stage_html(job_id, pipeline['stages'][stage_number - 1],
                              Path(row['folder']), self._pipeline_avatar_folder(row, pipeline))
        return Response(200, document, 'text/html; charset=utf-8')

    def pipeline_stage_inventory(self, method, job_id, stage_number, fmt):
        """A current inventory of recorded artifacts, not a substitute deliverable."""
        if method != 'GET':
            return bad(405, 'GET stage inventory')
        response = self.job_one('GET', job_id, '/pipeline', None)
        if response.status != 200:
            return response
        pipeline = json.loads(response.body)
        stage = pipeline['stages'][stage_number - 1]
        audiences = {}
        for audience in ('user', 'tailor'):
            audiences[audience] = [
                {k: item[k] for k in ('id', 'label', 'type', 'status', 'url', 'preview_url', 'preview_type', 'description', 'warning', 'upload_url', 'upload_note') if k in item}
                for kind in ('deliverables', 'options') for item in stage.get(audience + '_' + kind, [])
            ]
        inventory = {'schema_version': '1.0', 'job_id': job_id,
                     'notice': 'Inventory only: unavailable products are not generated; records and uploads are unverified and not production approval.',
                     'stage': {k: stage.get(k) for k in ('stage_number', 'name', 'status', 'activity_summary', 'input', 'intended_output', 'operations', 'warnings', 'metrics')},
                     'deliverables': audiences}
        if fmt == 'json':
            return ok(inventory)
        if fmt == 'html':
            return self.pipeline_stage_workbook(method, job_id, stage_number)
        from fitme.pipeline_docs.draft_exports import report_pdf
        return Response(200, report_pdf(f'Stage {stage_number} - recorded work product inventory',
                                        [('Stage and activity', inventory['stage']),
                                         ('User options and recorded files', audiences['user']),
                                         ('Tailor options and recorded files', audiences['tailor']),
                                         ('Limitations', inventory['notice'])]), 'application/pdf')

    def pipeline_observation(self, method, job_id, slot, body):
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f'no job {job_id}')
        from fitme.pipeline_docs.review_notes import load, parse, save
        folder = Path(row['folder'])
        if method == 'GET':
            record = load(folder, slot)
            return ok(record) if record else bad(404, 'no observation recorded')
        if method != 'POST':
            return bad(405, 'GET or POST an observation')
        if not body or len(body) > 32768:
            return bad(400, 'observation must be at most 32 KB')
        try:
            data = json.loads(body)
            record = parse(slot, data)
            with self._attachment_lock:
                save(folder, slot, record)
        except (ValueError, UnicodeError, TypeError) as exc:
            return bad(400, str(exc))
        except OSError:
            return bad(500, 'could not save observation')
        return ok(record)

    def pipeline_record(self, method, job_id, slot, body):
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f'no job {job_id}')
        from fitme.pipeline_docs.evidence_records import get_record, parse_record, save_record
        folder = Path(row['folder'])
        if method == 'GET':
            record = get_record(folder, slot)
            return ok(record) if record else bad(404, 'no physical evidence record')
        if method != 'POST':
            return bad(405, 'GET or POST for an evidence record')
        if not body or len(body) > 16384:
            return bad(400, 'record must be 16 KB or smaller')
        try:
            data = json.loads(body)
            record = parse_record(slot, data)
            with self._attachment_lock:
                save_record(folder, slot, record)
        except (ValueError, UnicodeError, TypeError) as exc:
            return bad(400, str(exc))
        except OSError:
            return bad(500, 'could not store physical evidence record')
        return ok(record)

    def pipeline_review(self, method, job_id, slot, body):
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f'no job {job_id}')
        if method != 'POST':
            return bad(405, 'POST a PDF evidence attachment')
        if not body or len(body) > 10 * 1024 * 1024 or not body.startswith(b'%PDF-'):
            return bad(400, 'send a PDF file no larger than 10 MB')
        temp = None
        try:
            target = self.root.artifact(Path(row['folder']), 'review_' + slot + '.pdf')
            fd, temp = tempfile.mkstemp(prefix='.review-', dir=target.parent)
            with os.fdopen(fd, 'wb') as out:
                out.write(body)
            with self._attachment_lock:
                os.link(temp, target)
        except FileExistsError:
            return bad(409, 'evidence is already attached to this job')
        except (OSError, ValueError):
            return bad(500, 'could not store evidence')
        finally:
            if temp:
                try:
                    os.unlink(temp)
                except OSError:
                    pass
        return Response(201, json.dumps({'status': 'EVIDENCE UPLOADED',
                        'note': 'Stored only; not verified, approved or used by fitting.'}) + '\n')

    def _job_generated_layers(self, row, job_id, pipeline=None):
        """Per-layer pattern-first drafts generated from this job's outfit
        spec + avatar measurements (None when an authored pattern-first.json
        owns the sheet or nothing drafts). A complete spec-driven draft is
        also backfilled to pattern-first.json so folder-based consumers
        (workbook, sheet presentation check) see the same drafted pattern.

        Results are memoized per job on a fingerprint of every input the
        draft reads (job payload, pattern-first.json, pattern.svg panel
        labels, folder spec.json, job/avatar measurements.json): the
        Stitch view polls /pipeline every 2 s and re-drafting (RAG
        retrieval + agent consult per layer) on every poll made stage
        loading crawl or hang until a hard refresh."""
        try:
            if pipeline is None:
                from fitme.pipeline_docs.pipeline import build_pipeline

                pipeline = build_pipeline(row, Path(row['folder']), self.db.events(job_id))
            avatar_folder = self._pipeline_avatar_folder(row, pipeline)
            folder = Path(row['folder'])

            def _stamp(path):
                try:
                    st = Path(path).stat()
                    return (st.st_size, st.st_mtime_ns)
                except OSError:
                    return None

            payload = row.get('payload')
            payload_key = payload if isinstance(payload, str) else json.dumps(
                payload, sort_keys=True, default=str)
            key = (job_id, str(folder),
                   hashlib.sha256(payload_key.encode('utf-8', 'replace')).hexdigest()[:16],
                   _stamp(folder / 'pattern-first.json'), _stamp(folder / 'pattern.svg'),
                   _stamp(folder / 'spec.json'), _stamp(folder / 'measurements.json'),
                   str(avatar_folder),
                   _stamp(Path(avatar_folder) / 'measurements.json') if avatar_folder else None)
            cache = getattr(self, '_gen_layers_cache', None)
            if cache is None:
                cache = self._gen_layers_cache = {}
            if key in cache:
                return copy.deepcopy(cache[key])
            from fitme.pattern_first.job import backfill_pattern_first, job_draft

            drafted = job_draft(row, avatar_folder, db=self.db)
            if drafted.get('complete') and drafted.get('spec_driven'):
                backfill_pattern_first(row, avatar_folder, db=self.db)
            layers = drafted.get('layers') or None
            if len(cache) > 64:
                cache.clear()
            cache[key] = copy.deepcopy(layers)
            return layers
        except Exception:
            return None

    def _pipeline_avatar_folder(self, row, pipeline):
        avatar_id = pipeline.get("avatar_id")
        if not avatar_id or not re.fullmatch(r"[A-Za-z0-9_-]+", avatar_id):
            return None
        avatar = self.db.avatar(avatar_id)
        if not avatar:
            return None
        try:
            from fitme.server.storage import resolve_avatar_folder

            return resolve_avatar_folder(self.root.root, self.db, avatar_id)
        except Exception:
            return Path(avatar["folder"])

    def pipeline_evidence(self, method: str, job_id: str, kind: str) -> Response:
        if method != "GET":
            return bad(405, "GET for generated evidence")
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f"no job {job_id}")
        from fitme.pipeline_docs.pipeline import build_pipeline
        from fitme.pipeline_docs.pipeline_evidence import evidence
        pipeline = build_pipeline(row, Path(row["folder"]), self.db.events(job_id))
        result = evidence(kind, Path(row["folder"]), self._pipeline_avatar_folder(row, pipeline))
        return ok(result) if result is not None else bad(404, "source evidence is not available")

    def job_one(self, method: str, job_id: str, marker: str, name: str | None) -> Response:
        row = self.db.job(job_id)
        if row is None and name:
            # An on-disk job folder whose registry row is gone (outputs are
            # files on disk first): its artifacts stay viewable/deletable.
            folder = self.root.job(job_id)
            if folder.is_dir():
                row = {"job_id": job_id, "folder": str(folder), "status": None}
        if row is None:
            return bad(404, f"no job {job_id}")
        if marker == "/cancel":
            if method != "POST":
                return bad(405, "POST to cancel a job")
            return self._cancel(job_id, row)
        if marker == "/events":
            return self._events(job_id)
        if marker == "/diagnostics":
            if method != "GET":
                return bad(405, "GET for job diagnostics")
            from .diagnostics import build_diagnostics
            # Reuse the same enriched projection as the dashboard, including cached
            # avatar files, generated reports, uploads and evidence-gate options.
            response = self.job_one('GET', job_id, '/pipeline', None)
            if response.status != 200:
                return response
            pipeline = json.loads(response.body)
            return ok(build_diagnostics(row, Path(row["folder"]), self.db.events(job_id), pipeline))
        if marker == "/pipeline":
            if method != "GET":
                return bad(405, "GET for pipeline status")
            from fitme.pipeline_docs.pipeline import build_pipeline
            pipeline = build_pipeline(row, Path(row["folder"]), self.db.events(job_id))
            avatar_id = pipeline.get("avatar_id")
            avatar = self.db.avatar(avatar_id) if avatar_id and re.fullmatch(r"[A-Za-z0-9_-]+", avatar_id) else None
            if avatar and pipeline["stages"][0]["status"] == "CACHED":
                avatar_folder = Path(avatar["folder"])
                for filename, audience, typ, label in (("avatar.glb", "user_deliverables", "glb", "Cached 3D avatar"),
                                                       ("measurements.json", "tailor_deliverables", "json", "Avatar measurements")):
                    path = avatar_folder / filename
                    if path.is_file() and not any(item["id"] == filename for item in pipeline["stages"][0][audience]):
                        pipeline["stages"][0][audience.replace("_deliverables", "_options")] = [
                            item for item in pipeline["stages"][0][audience.replace("_deliverables", "_options")]
                            if item["id"] != filename]
                        pipeline["stages"][0][audience].append({"id": filename, "label": label, "type": typ,
                            "url": f"/api/avatars/{avatar_id}/artifacts/{filename}", "status": "CACHED",
                            "meta": {"bytes": path.stat().st_size}})
            # Generated on request from real records, never guessed or persisted as approvals.
            from fitme.pipeline_docs.pipeline_evidence import evidence
            avatar_folder = self._pipeline_avatar_folder(row, pipeline)
            for stage_no, roles, kind, label, description in (
                (1, ('user', 'tailor'), 'body-measurements', 'Body measurement summary', 'Source measurements and estimated fields; no size recommendation is inferred.'),
                (3, ('user', 'tailor'), 'placement-observations', 'Recorded placement activity', 'Recorded placement event and initial mesh bounds when captured; not unsewn panel placement.'),
                (6, ('tailor',), 'simulation-diagnostics', 'Recorded fit simulation diagnostics', 'Source-backed fit attempts and recorded results; not physical testing.'),
                (12, ('tailor',), 'runway-diagnostics', 'Recorded runway diagnostics', 'Available bake and render checks; not production approval.'),
            ):
                if evidence(kind, Path(row['folder']), avatar_folder) is not None:
                    for role in roles:
                        stage = pipeline['stages'][stage_no - 1]
                        replaced = {'simulation-diagnostics': 'simulation_diagnostics.json',
                                    'runway-diagnostics': 'runway_diagnostics.json'}.get(kind)
                        if replaced:
                            stage[role + '_options'] = [item for item in stage[role + '_options'] if item['id'] != replaced]
                        stage[role + '_deliverables'].append({
                            'id': kind + '.json', 'label': label, 'type': 'json', 'status': 'GENERATED',
                            'url': f'/api/jobs/{job_id}/pipeline/evidence/{kind}', 'description': description, 'meta': {}})
            from fitme.pipeline_docs.draft_products import make_drafts
            material_draft = make_drafts(Path(row['folder']))
            if material_draft is not None:
                for stage_no, audience, filename, label, typ in (
                    (5, 'user', 'bom.json', 'Draft materials and simulation data', 'json'),
                    (5, 'user', 'bom.csv', 'Draft materials table', 'csv'),
                    (5, 'user', 'bom.xlsx', 'Draft materials workbook', 'xlsx'),
                    (5, 'tailor', 'bom.json', 'Draft materials and simulation data', 'json'),
                    (5, 'tailor', 'bom.csv', 'Draft materials table', 'csv'),
                    (5, 'tailor', 'bom.xlsx', 'Draft materials workbook', 'xlsx'),
                    (5, 'tailor', 'fabric-physics.json', 'Recorded fabric simulation presets', 'json'),
                    (10, 'user', 'colorway.json', 'Recorded digital colorway', 'json'),
                    (10, 'tailor', 'colorway.json', 'Recorded digital colorway', 'json'),
                    (11, 'tailor', 'bom.xlsx', 'Draft materials workbook', 'xlsx'),
                    (11, 'tailor', 'development-summary.html', 'Draft development summary', 'html'),
                    (11, 'user', 'development-summary.html', 'Draft garment summary', 'html'),
                ):
                    pipeline['stages'][stage_no - 1][audience + '_deliverables'].append({
                        'id': 'draft-' + filename, 'label': label, 'type': typ, 'status': 'DRAFT',
                        'url': f'/api/jobs/{job_id}/pipeline/drafts/{filename}', 'meta': {},
                        'warning_title': 'DRAFT — NOT FOR PRODUCTION',
                        'warning': 'Incomplete source-based development document; not validated for production.'})
                    if filename == 'bom.xlsx':
                        pipeline['stages'][stage_no - 1][audience + '_deliverables'][-1].update(
                            preview_url=f'/api/jobs/{job_id}/pipeline/drafts/bom.html', preview_type='html')
            if material_draft is not None:
                stage = pipeline['stages'][4]
                folder = Path(row['folder'])
                from fitme.pipeline_docs.stage5_materials import material_glb
                stage['material_defaults_form'] = {
                    'url': f'/api/jobs/{job_id}/pipeline/material-defaults',
                    'pieces': material_draft['pieces']}
                material_desc = '; '.join(
                    f"{p['piece']}: {p['fabric_model']} (mass {p['simulation_preset']['mass']}, "
                    f"tension {p['simulation_preset']['tension']}, bend {p['simulation_preset']['bending']}, "
                    f"shear {p['simulation_preset']['shear']}, draft GSM {p['draft_gsm']})"
                    for p in material_draft['pieces'])
                has_material_mesh = ((folder / 'fit_reconciliation_report.json').is_file() and
                                     material_glb(folder, material_draft, metadata_only=True))
                for role in ('user', 'tailor'):
                    cards = [
                        ('fabric_preview.png', 'material-swatches.svg', 'Fabric and material swatches', 'svg',
                         f'/api/jobs/{job_id}/pipeline/materials/swatches.svg',
                         'Illustrative textures, digital color and current solver presets; not physical swatches.'),
                        ('material_care_summary.pdf', 'material-care.html', 'Draft fabric composition and care', 'html',
                         f'/api/jobs/{job_id}/pipeline/materials/care.html',
                         'Editable illustrative defaults; not supplier specifications or care approval.'),
                    ]
                    if has_material_mesh:
                        cards.insert(0, ('fabric_simulation.glb', 'material-assigned.glb',
                                        'Fitted material-assigned garment', 'glb',
                                        f'/api/jobs/{job_id}/pipeline/materials/material-preview.glb',
                                        'Existing fitted GLB with exported materials and source-labelled per-mesh metadata; not a new simulation. ' + material_desc))
                    for old_id, identifier, label, typ, url, description in cards:
                        stage[role + '_options'] = [item for item in stage[role + '_options'] if item['id'] != old_id]
                        stage[role + '_deliverables'].append({
                            'id': identifier, 'label': label, 'type': typ, 'status': 'DRAFT',
                            'url': url, 'description': description, 'meta': {},
                            'warning_title': 'DRAFT — NOT FOR PRODUCTION',
                            'warning': 'Current solver presets are not measured properties and may differ from historical settings. Baseline values do not alter the simulation.'})
            from fitme.pipeline_docs.derived_artifacts import component_csv, strain_svg
            folder = Path(row['folder'])
            for stage_no, filename, label, typ, generate in (
                (2, 'component-list.csv', 'Recorded design component list', 'csv', component_csv),
                (9, 'zone-stretch.svg', 'Recorded simulated zone stretch peaks', 'svg', strain_svg),
            ):
                if generate(folder) is not None:
                    for audience in ('user', 'tailor'):
                        pipeline['stages'][stage_no - 1][audience + '_deliverables'].append({
                            'id': 'derived-' + filename, 'label': label, 'type': typ, 'status': 'DRAFT',
                            'url': f'/api/jobs/{job_id}/pipeline/derived/{filename}', 'meta': {},
                            'warning_title': 'DRAFT — NOT FOR PRODUCTION',
                            'warning': 'Derived from recorded job data; not a validated specification or physical test.'})
            from fitme.pipeline_docs.review_notes import load as load_observation
            for stage_no, slot in ((9, 'fit-pom'), (9, 'fit-feedback'), (12, 'runway-feedback')):
                record = load_observation(Path(row['folder']), slot)
                stage = pipeline['stages'][stage_no - 1]
                stage.setdefault('observation_forms', []).append({
                    'slot': slot, 'url': f'/api/jobs/{job_id}/pipeline/observations/{slot}',
                    'status': 'PENDING_VERIFICATION' if record else 'AWAITING EVIDENCE',
                    'record': record or {}})
            from fitme.pipeline_docs.evidence_records import get_record
            for slot, stage_no in (('physical-tests', 5), ('lab-dip', 10)):
                record = get_record(Path(row['folder']), slot)
                pipeline['stages'][stage_no - 1]['evidence_form'] = {
                    'slot': slot, 'url': f'/api/jobs/{job_id}/pipeline/records/{slot}',
                    'status': 'PENDING_VERIFICATION' if record else 'AWAITING EVIDENCE',
                    'record': record or {}}
            for slot, (stage_no, label) in REVIEW_SLOTS.items():
                filename = 'review_' + slot + '.pdf'
                target = self.root.artifact(Path(row['folder']), filename)
                for audience in ('user', 'tailor'):
                    card = {'id': filename, 'label': label, 'type': 'pdf', 'meta': {},
                            'description': 'Physical evidence requires independent review; upload is not verification or approval.'}
                    if target.is_file():
                        card.update(status='EVIDENCE UPLOADED',
                                    url=f'/api/jobs/{job_id}/artifacts/{filename}',
                                    warning_title='NOT VERIFIED',
                                    warning='Uploaded evidence only; not validated or used by fitting.')
                        pipeline['stages'][stage_no - 1][audience + '_deliverables'].append(card)
                    else:
                        card['status'] = ('PENDING_VERIFICATION' if slot == 'physical-tests' and get_record(Path(row['folder']), slot)
                                          else 'AWAITING EVIDENCE')
                        if audience == 'tailor' or slot == 'physical-tests':
                            card.update(upload_url=f'/api/jobs/{job_id}/pipeline/review/{slot}',
                                        upload_accept='.pdf,application/pdf', upload_label='Upload evidence PDF',
                                        upload_note='Stored with this job only; not verified or approved.')
                        pipeline['stages'][stage_no - 1][audience + '_options'].append(card)
            # Replace the legacy preview with a dimensioned view without modifying
            # the recorded SVG used as the source for other stages.
            from fitme.pipeline_docs.dimensioned_pattern import measurements as pattern_measurements
            generated_layers = self._job_generated_layers(row, job_id, pipeline)
            dimensions = pattern_measurements(Path(row['folder']), generated=generated_layers)
            if dimensions:
                stage2 = pipeline['stages'][1]
                for role in ('user', 'tailor'):
                    for card in stage2[role + '_deliverables']:
                        if card['id'] == 'pattern.svg':
                            card.update(label='Legacy mesh visualization — not a pattern', type='svg', status='DRAFT',
                                url=f'/api/jobs/{job_id}/pipeline/stage2/dimensioned.svg',
                                preview_url=f'/api/jobs/{job_id}/pipeline/stage2/overview.svg', preview_type='svg',
                                description='1:1 recorded outlines with measured bounding dimensions and calibration square; not validated cutting pieces.',
                                warning_title='LEGACY MESH VISUALIZATION — NOT A PATTERN',
                                warning='Outline extents are not sewing measurements. Seam allowances, grain, notches and cut quantities remain unverified.')
                    stage2[role + '_deliverables'].append({
                        'id':'dimensioned-pattern-measurements.json', 'label':'Recorded panel dimensions', 'type':'json', 'status':'DRAFT',
                        'url':f'/api/jobs/{job_id}/pipeline/stage2/measurements.json', 'meta':{},
                        'description':'Coordinate-derived bounding dimensions and outline lengths; not validated seam or cutting measurements.',
                        'warning_title':'DRAFT — NOT VALIDATED FOR CUTTING',
                        'warning':'Mesh outlines are not approved patterns; missing construction details are not inferred.'})
            # Stage two products are source-backed drafts, not production approval.
            from fitme.pipeline_docs.stage2_products import model as stage2_model
            m2 = stage2_model(Path(row['folder']))
            if m2:
                st = pipeline['stages'][1]
                # True garment flats cannot be inferred from unassembled panel outlines.
                for card in st['user_options']:
                    if card['id'] == 'flat_sketch.png':
                        card['description'] = 'An assembled orthographic flat sketch is not recorded; panel outlines are available separately.'
                cards = [
                  ('user','knit_tension_spec.json','knit-spec.json','Draft knit tension specification','json','Current solver preset and illustrative gauge defaults; recovery unrecorded.',None),
                  ('user','assembly_guide.pdf','assembly.json','Draft assembly guidance','json','Conditional style-specific guidance, not verified seam topology.',None),
                  ('tailor','tailor_drafting_spec.pdf','drafting.json','Draft drafting specification','json','Reference ease and assumed 1 cm seam allowance; allowance is not applied.',None),
                  ('tailor','knit_tension_swatch_notes.txt','swatch.json','Draft swatch and gauge notes','json','Illustrative baseline only; supplier swatch data and tolerance unrecorded.',None),
                  ('tailor','pom_grading_chart.xlsx','grading.csv','Draft POM and grading worksheet','csv','Example grade steps; M targets and tolerances unrecorded.', 'grading.json'),
                ]
                if m2['panels']:
                    cards += [
                      ('user','pattern_piece_preview.pdf','panel-preview.svg','Labelled panel outline preview','svg','Unassembled panel outlines; not assembled front/back flats. Cut quantities unrecorded.',None),
                      ('tailor','grading_rule_base.dxf','reference-base.dxf','Draft DXF outline reference','dxf','Mesh-derived outlines only; no cut/seam distinction, grainlines, notches or grading rules recorded. Not ready for grading.', 'markings.json'),
                      ('tailor','component_breakdown_matrix.csv','component-matrix.csv','Draft panel component matrix','csv','Recorded panel labels and material; quantities and tolerances unknown. Seam allowance is an unapplied baseline.',None),
                      ('tailor','pattern_piece_master.pdf','markings.json','Draft panel markings inventory','json','Reports missing cut lines, seam lines, grainlines and notches; no invented markings.',None),
                    ]
                for role, old, filename, label, typ, description, preview in cards:
                    st[role+'_options'] = [card for card in st[role+'_options'] if card['id'] != old]
                    url=f'/api/jobs/{job_id}/pipeline/stage2/{filename}'
                    card={'id':'stage2-'+filename,'label':label,'type':typ,'status':'DRAFT', 'url':url,
                          'description':description,'meta':{},'warning_title':'DRAFT — NOT VALIDATED FOR CUTTING',
                          'warning':'Reference only; missing construction and measurement data must be established and reviewed.'}
                    if preview: card.update(preview_url=f'/api/jobs/{job_id}/pipeline/stage2/{preview}',preview_type='json')
                    if filename in ('panel-preview.svg', 'reference-base.dxf', 'component-matrix.csv', 'markings.json'):
                        card['warning_title'] = 'LEGACY MESH VISUALIZATION — NOT A PATTERN'
                    if filename == 'panel-preview.svg':
                        card.update(preview_url=f'/api/jobs/{job_id}/pipeline/stage2/overview.svg',preview_type='svg')
                    st[role+'_deliverables'].append(card)
            # An authored pattern wins when present; otherwise the 2D pattern is
            # generated from the job's recorded flattened garment panels.
            from fitme.pattern_first.job import load_job_blueprint
            authored = load_job_blueprint(row, self._pipeline_avatar_folder(row, pipeline))
            if not authored:
                stage2 = pipeline['stages'][1]
                legacy_ids = {'pattern.svg', 'dimensioned-pattern-measurements.json',
                              'stage2-panel-preview.svg', 'stage2-reference-base.dxf',
                              'stage2-component-matrix.csv', 'stage2-markings.json'}
                for role in ('user', 'tailor'):
                    stage2[role + '_deliverables'] = [c for c in stage2[role + '_deliverables'] if c['id'] not in legacy_ids]
                if dimensions:
                    # The 2D pattern sheet (dimensioned.svg, 1:1 with dimensions +
                    # grainlines): drafted pattern-first pieces where a block
                    # covers the layer, flattened panels (regularized) elsewhere.
                    if dimensions.get('mixed_sources'):
                        _p2_label = '2D pattern — drafted + flattened pieces'
                        _p2_desc = '2D pattern: drafted pieces from deterministic pattern-first blocks generated from the garment spec and avatar measurements, plus flattened garment panels (regularized) for layers without a block. Each piece is tagged drafted/flattened with Width/Height dimensions and a grainline. Print at 100% and verify the 100 × 100 mm calibration square.'
                        _p2_warn = 'Drafted pieces are generated blocks — validate them against the garment construction before cutting; flattened pieces likewise. Seam allowances, grain direction and cut quantities must be verified.'
                        _p2_stage_warn = '2D pattern: drafted pattern-first pieces + flattened panels (regularized).'
                    else:
                        _p2_label = '2D pattern — flattened garment panels'
                        _p2_desc = '2D pattern generated from the garment panels flattened at 1:1 scale, each piece labelled with Width/Height dimensions and a vertical grainline. Print at 100% and verify the 100 × 100 mm calibration square.'
                        _p2_warn = 'Generated from the flattened garment panels. Validate seam allowances, grain direction and cut quantities before cutting.'
                        _p2_stage_warn = '2D pattern generated from the flattened garment panels.'
                    for role in ('user', 'tailor'):
                        stage2[role + '_deliverables'].append({
                            'id':'pattern-2d.svg', 'label':_p2_label,
                            'type':'svg', 'status':'READY',
                            'url':f'/api/jobs/{job_id}/pipeline/stage2/dimensioned.svg',
                            'preview_url':f'/api/jobs/{job_id}/pipeline/stage2/overview.svg', 'preview_type':'svg',
                            'meta':{},
                            'description':_p2_desc,
                            'warning_title':'2D PATTERN — GENERATED',
                            'warning':_p2_warn})
                    stage2['warnings'] = [w for w in stage2.get('warnings', [])
                                          if not any(s in w for s in ('LEGACY MESH VISUALIZATION', 'Pattern-first block unavailable', 'validate allowances, grain and quantities'))]
                    stage2['warning'] = _p2_stage_warn
                else:
                    stage2['warnings'].append('Pattern-first block unavailable for this garment or inputs; no cutting pattern is provided.')
            if authored:
                stage2 = pipeline['stages'][1]
                stage2['warnings'] = [w for w in stage2.get('warnings', []) if 'LEGACY MESH VISUALIZATION' not in w]
                stage2['warning'] = 'DRAFT — PENDING PHYSICAL SAMPLE FIT'
                legacy_ids = {'pattern.svg', 'dimensioned-pattern-measurements.json',
                              'stage2-panel-preview.svg', 'stage2-reference-base.dxf',
                              'stage2-component-matrix.csv', 'stage2-markings.json'}
                for role in ('user', 'tailor'):
                    stage2[role + '_deliverables'] = [c for c in stage2[role + '_deliverables'] if c['id'] not in legacy_ids]
                    stage2[role + '_deliverables'].append({
                        'id':'pattern-first-blueprint.svg','label':'Pattern-first sewing blueprint',
                        'type':'svg','status':'DRAFT','url':f'/api/jobs/{job_id}/pipeline/stage2/blueprint.svg',
                        'meta':{},'description':'One-scale measurement-driven or authored draft; cut offsets are approximations. Not the source of the fitted 3D garment.',
                        'warning_title':'DRAFT — PENDING PHYSICAL SAMPLE FIT',
                        'warning':'Validate construction, allowances, fabric and a physical sample before cutting.'})
                    stage2[role + '_deliverables'].append({
                        'id':'pattern-first.json','label':'Authored pattern source','type':'json','status':'DRAFT',
                        'url':f'/api/jobs/{job_id}/pipeline/stage2/blueprint.json','meta':{},
                        'warning_title':'DRAFT — PENDING PHYSICAL SAMPLE FIT',
                        'warning':'A graph validation pass does not establish physical fit or approval.'})
                for role in ('user', 'tailor'):
                    for fmt in ('dxf', 'pdf'):
                        stage2[role + '_deliverables'].append({
                            'id':'pattern-first-blueprint.' + fmt, 'label':'Draft CAD sheet (' + fmt.upper() + ')',
                            'type':fmt, 'status':'DRAFT', 'url':f'/api/jobs/{job_id}/pipeline/stage2/blueprint.{fmt}',
                            'meta':{}, 'warning_title':'DRAFT — PENDING PHYSICAL SAMPLE FIT',
                            'warning':'Approximate offsets and incomplete construction require verification; not approved for cutting.'})
            # Stage seven documents distinguish recorded shell/style from unknown internal layers.
            if material_draft is not None:
                stage7 = pipeline['stages'][6]
                for role, old, filename, label, typ, description in (
                    ('user', 'layering_facing.glb', 'layering.svg', 'Draft layering schematic', 'svg',
                     'Illustrative exploded diagram of the recorded garment components; internal layers and order are unconfirmed, not simulated geometry.'),
                    ('user', 'layer_structure_preview.pdf', 'structure.html', 'Draft layer and structure guide', 'html',
                     'Recorded design zones and unconfirmed lining, interlining, padding and reinforcement; includes a schematic.'),
                    ('tailor', 'interlining_topstitch_spec.pdf', 'interlining.json', 'Draft interlining and topstitch options', 'json',
                     'Illustrative source-labelled examples; placement and supplier-specific settings require physical validation.'),
                    ('tailor', 'layer_construction_spec.pdf', 'construction.json', 'Draft layer construction checklist', 'json',
                     'Conditional stack example and explicit unknowns for BOM, bonding, fusing and placement; not a factory instruction.'),
                ):
                    stage7[role + '_options'] = [c for c in stage7[role + '_options'] if c['id'] != old]
                    stage7[role + '_deliverables'].append({
                        'id':'stage7-' + filename, 'label':label, 'type':typ, 'status':'DRAFT',
                        'url':f'/api/jobs/{job_id}/pipeline/stage7/{filename}', 'description':description,
                        'meta':{}, 'warning_title':'DRAFT — NOT FOR PRODUCTION',
                        'warning':'Internal layers are not recorded or simulated; baseline examples are not approved manufacturing settings.'})
            # Stage six previews are derived from the fitted GLB, not another simulation.
            from fitme.pipeline_docs.pipeline_evidence import _read
            from .stage6_render import state as stage6_state
            from fitme.pipeline_docs.stage6_products import marker as stage6_marker, yarn_sheet, cache_files
            folder = Path(row['folder'])
            stage6 = pipeline['stages'][5]
            render = stage6_state(folder, start=(row.get('status') not in ('QUEUED', 'RUNNING') and
                                                 (pipeline.get('workflow') == 'C' or
                                                  evidence('simulation-diagnostics', folder) is not None)))
            stage6['preview_generation'] = {k: render[k] for k in ('status', 'detail') if k in render}
            pipeline['stage6_generation'] = stage6['preview_generation']
            generated = [
                ('front_view_render.png', 'stage6/front.png', 'Front orthographic view', 'image', 'A neutral-studio view of the fitted GLB.'),
                ('turntable_motion.mp4', 'stage6/turntable.gif', 'Static 360° turntable', 'image', 'The fitted pose rotates; this is not cloth motion.'),
                ('drape_simulation_mesh.obj', 'stage6/drape.glb', 'Fitted garment-only mesh', 'glb', 'Garment objects extracted from the fitted GLB; not a solver cache.'),
                ('drape_review.pdf', 'drape-review.html', 'Drape and view review', 'html', 'Recorded fit checks with front and back previews; not physical validation.'),
            ]
            for original, identifier, label, typ, description in generated:
                stage6['user_options'] = [c for c in stage6['user_options'] if c['id'] != original]
                is_review = identifier == 'drape-review.html'
                if render['status'] == 'READY' and (not is_review or (_read(folder, 'check.json') and _read(folder, 'fit_reconciliation_report.json'))):
                    url = (f'/api/jobs/{job_id}/pipeline/stage6/review.html' if is_review else
                           f'/api/jobs/{job_id}/artifacts/{identifier}')
                    stage6['user_deliverables'].append({'id':identifier, 'label':label, 'type':typ,
                        'status':'DRAFT', 'url':url, 'description':description, 'meta':{},
                        'warning_title':'DRAFT — REVIEW', 'warning':'Preview only; no physical test or production approval.'})
                else:
                    stage6['user_options'].append({'id':identifier, 'label':label, 'type':typ,
                        'status':render['status'] if render['status'] != 'READY' else 'NOT AVAILABLE',
                        'description':render.get('detail') if render['status'] != 'READY' else 'Fit evidence was not recorded.', 'meta':{}})
            tailor_cards = []
            if (folder/'pattern.svg').is_file() and not authored:
                tailor_cards.append(('pattern_master_panels.dxf','draft-pattern-panels.svg','Legacy mesh-derived panel visualization','svg',
                    f'/api/jobs/{job_id}/pipeline/stage6/master.svg','Mesh-derived panel outlines, not verified master cutting patterns.',None))
            if material_draft:
                tailor_cards.append(('knit_gauge_spec.pdf','draft-knit-gauge.html','Draft knit gauge sheet','html',
                    f'/api/jobs/{job_id}/pipeline/stage6/knit.html','Generic knit baselines only; woven fabrics are marked not applicable.',None))
                if yarn_sheet(material_draft,folder):
                    tailor_cards.append(('yarn_allocation.json','draft-yarn-allocation.json','Draft yarn allocation','json',
                        f'/api/jobs/{job_id}/pipeline/stage6/yarn.json','One-outline fabric weight proxy; yarn length and garment weight remain unknown without recorded yarn data.',None))
            if stage6_marker(folder):
                tailor_cards.append(('factory_marker_layout.pdf','draft-marker.svg','Draft roll layout','svg',
                    f'/api/jobs/{job_id}/pipeline/stage6/marker.svg','Bounding-box shelf layout; not a factory marker or validated utilization.',None))
            if cache_files(folder):
                tailor_cards.append(('simulation_cache.zip','simulation-cache.zip','Simulation evidence bundle','zip',
                    f'/api/jobs/{job_id}/pipeline/stage6/simulation-cache.zip','Recorded fitted mesh and available walk cache; review completeness before reuse.',
                    f'/api/jobs/{job_id}/pipeline/stage6/cache-manifest.json'))
            for original, identifier, label, typ, url, description, preview in tailor_cards:
                stage6['tailor_options'] = [c for c in stage6['tailor_options'] if c['id'] != original]
                card={'id':identifier, 'label':label, 'type':typ, 'status':'DRAFT', 'url':url,
                      'description':description, 'meta':{}, 'warning_title':'DRAFT — PARAMETRIC / REVIEW',
                      'warning':'Not validated for production, factory cutting, or physical performance.'}
                if preview: card.update(preview_url=preview,preview_type='json')
                if original in ('pattern_master_panels.dxf', 'factory_marker_layout.pdf'):
                    card['warning_title'] = 'LEGACY MESH VISUALIZATION — NOT A PATTERN'
                stage6['tailor_deliverables'].append(card)
            # Promote an existing recorded physics/colorway draft into the matching
            # requested slot, without implying measured properties or physical approval.
            for number, roles, missing_id, draft_id in (
                (5, ('tailor',), 'fabric_physics_spec.json', 'draft-fabric-physics.json'),
                (10, ('tailor',), 'colorway_spec.json', 'draft-colorway.json'),
            ):
                stage = pipeline['stages'][number - 1]
                for role in roles:
                    if any(item['id'] == draft_id for item in stage[role + '_deliverables']):
                        stage[role + '_options'] = [item for item in stage[role + '_options']
                                                   if item['id'] != missing_id]
            # Requested reports are HTML going forward. Uploaded third-party PDFs
            # remain original evidence and are never silently converted or relabelled.
            for stage in pipeline['stages']:
                for role in ('user', 'tailor'):
                    for item in stage[role + '_options']:
                        if item.get('type') == 'pdf' and not item.get('upload_url') and item.get('status') == 'NOT AVAILABLE':
                            item['type'] = 'html'
                            if item['id'].endswith('.pdf'):
                                item['id'] = item['id'][:-4] + '.html'
            # Each stage has one on-demand, standalone HTML workbook for both views.
            # It is a partial source-backed snapshot, never an approval or missing artifact.
            for stage in pipeline['stages']:
                number = stage['stage_number']
                for role in ('user', 'tailor'):
                    stage[role + '_deliverables'].insert(0, {
                        'id': f'stage-{number}-workbook.html', 'label': 'Stage evidence workbook',
                        'type': 'html', 'status': 'DRAFT', 'meta': {},
                        'url': f'/api/jobs/{job_id}/pipeline/stages/{number}/workbook.html',
                        'description': 'Live source-backed snapshot with recorded data and missing work; download as a standalone HTML page.',
                        'warning_title': 'DRAFT — NOT FOR PRODUCTION',
                        'warning': 'A workbook does not create missing deliverables or verify evidence.'})
            return ok(pipeline)
        if marker == "/log":
            if method != "GET":
                return bad(405, "GET for the pipeline log")
            from .joblog import build_job_log
            events = self.db.events(job_id) if hasattr(self.db, "events") else []
            return ok(build_job_log(row, Path(row["folder"]), events))
        if name:
            if method == "DELETE":
                try:
                    target = self.root.artifact(Path(row["folder"]), name)
                except ValueError:
                    return bad(400, "bad artifact name")
                if target.is_file():
                    target.unlink()
                elif target.is_dir():
                    shutil.rmtree(target)  # a built outfit's whole folder
                else:
                    return bad(404, f"no artifact {name}")
                return ok({"deleted": name})
            if name in ('stage6/front.png', 'stage6/back.png', 'stage6/turntable.gif', 'stage6/drape.glb'):
                from .stage6_render import state as stage6_state
                _render = stage6_state(Path(row['folder']), start=False)
                # GLB-ready fallback: if the Blender 2D preview pipeline failed
                # or never ran, still serve the fitted mesh for the interactive
                # 3D viewer (3D image must load). Only this job's own fitted GLB
                # is used, never a placeholder or another job's model.
                if name == 'stage6/drape.glb' and not (Path(row['folder']) / 'stage6' / 'drape.glb').is_file():
                    fitted = Path(row['folder']) / 'output2.glb'
                    if fitted.is_file() and fitted.stat().st_size > 0:
                        try:
                            with fitted.open('rb') as stream:
                                _head = stream.read(12)
                            _valid = len(_head) == 12 and struct.unpack('<4sII', _head) == (b'glTF', 2, fitted.stat().st_size)
                        except OSError:
                            _valid = False
                        if _valid:
                            return self._file(Path(row['folder']), 'output2.glb', 'job')
                if _render['status'] != 'READY':
                    return bad(404, f"fitted preview not ready ({_render['status']}: {_render.get('detail', '')})")
            return self._file(Path(row["folder"]), name, "job")
        if method == "DELETE":
            try:
                removed = self.db.delete_job(job_id)
            except ValueError as e:
                return bad(409, str(e))
            shutil.rmtree(removed["folder"], ignore_errors=True)
            return ok({"deleted": job_id})
        if method != "GET":
            return bad(405, "GET, DELETE or POST /cancel")
        row = clean(row, "payload")
        row["events"] = self.db.events(job_id)
        folder = Path(row["folder"])
        row["artifacts"] = sorted(p.name for p in folder.iterdir()
                                  if p.is_file()) if folder.exists() else []
        return ok(row)

    def _cancel(self, job_id: str, row: dict) -> Response:
        """Stop a live job now: the status sticks, its children get the word."""
        if row["status"] not in ("QUEUED", "RUNNING"):
            return ok({"job_id": job_id, "status": row["status"], "note": "already finished"})
        self.db.mark_cancelled(job_id, "cancelled from the client")
        from fitme.agent import machine
        machine.kill_children(job_id)
        if self.queue is not None:
            self.queue.kill(job_id)
        return ok({"job_id": job_id, "status": "CANCELLED"})

    # ---- the agent (Sprint 10: what the thin client calls)

    def agent_run(self, body: bytes) -> Response:
        """Start one agent workflow run (A, B or C) as a tracked job."""
        from fitme.agent.machine import route

        try:
            request = json.loads(body or b"{}")
        except Exception as e:
            return bad(400, f"the request is not JSON: {e}")
        if not isinstance(request, dict):
            return bad(400, "the request must be a JSON object")
        if not any(k in request for k in ("front", "photo", "video", "avatar", "outfit", "spec")):
            return bad(400, "say what to work on: a video, a front photo, or avatar + outfit")
        try:
            workflow = route(request)
        except Exception as e:
            return bad(400, str(e))
        # The avatar may be named by id, or by a stale folder an old async build
        # registered (its job folder). Resolve to the folder holding body.npz —
        # a clear 400 beats a stage failing minutes later on a missing path.
        if isinstance(request.get("avatar"), str) and request["avatar"]:
            from fitme.server.storage import resolve_avatar_folder

            try:
                request["avatar"] = str(resolve_avatar_folder(
                    self.root.root, self.db, request["avatar"]))
            except ValueError as e:
                return bad(400, str(e))
        # A gallery outfit id carries its stored spec (see enrich_outfit_spec):
        # without it the fit stage finds neither a catalogue entry nor a spec.
        enrich_outfit_spec(self.db, request)
        # Ramp walk assets: the request names a stage and/or a walk type; the resolved,
        # cached records ride along with the request so the walk job reuses them
        # instead of generating a stage or a walk again. `walk_fresh` is the owner's
        # 24 Dec choice: generate a new walk for this avatar instead of replaying the
        # cached one (the category's cloth kinematics still ride along).
        walk_fresh = bool(request.pop("walk_fresh", False))
        if request.get("stage_id") or request.get("walk_type"):
            try:
                assets = self._assets()
                stage_id = str(request.get("stage_id") or "default")
                request["stage"] = assets.stage(stage_id)
                request["stage_id"] = stage_id
                walk_type = request.get("walk_type")
                if walk_type:
                    if not walk_fresh:
                        style = assets.walk_style(str(walk_type))
                        if style is not None:
                            request["walk_style"] = {k: getattr(style, k)
                                                     for k in type(style).__dataclass_fields__}
                    # the category's cloth kinematics ride along to the bake
                    profile = assets.walk_cloth_profile(str(walk_type))
                    if profile:
                        request["cloth_profile"] = profile
            except ValueError as e:
                return bad(400, str(e))
        job_id = str(request.pop("job_id", "") or f"agent-{uuid.uuid4().hex[:10]}")
        if self.db.job(job_id):
            return bad(409, f"{job_id} already exists")
        folder = self.root.job(job_id)
        folder.mkdir(parents=True, exist_ok=True)
        self.db.submit_job(job_id, f"agent_{workflow}", request, str(folder))
        self.db.mark_running(job_id)  # the agent starts immediately; the worker queue skips it
        thread = threading.Thread(target=self.agent, args=(request, job_id, str(folder)), daemon=True)
        thread.start()
        self._asset_threads.append(thread)
        return Response(202, json.dumps(
            {"job_id": job_id, "workflow": workflow,
             "events": f"/api/jobs/{job_id}/events",
             "record": f"/api/jobs/{job_id}"}, indent=1) + "\n")

    def _events(self, job_id: str):
        """Server-sent events: one line per status change, then a close."""
        db = self.db

        def stream():
            sent = 0
            idle = 0
            while idle < 1200:
                events = db.events(job_id)
                for e in events[sent:]:
                    yield f"data: {json.dumps(e)}\n\n".encode()
                sent = len(events)
                if events and events[-1]["status"] in TERMINAL:
                    break
                idle += 1
                time.sleep(0.5)
        return Response(200, stream(), "text/event-stream")

    # ---- unified /v1 gateway (docs/architecture/unified-architecture.md)

    def _v1_authorized(self, query: dict, headers: dict | None) -> bool:
        """Gateway token auth for the /v1 surface (events + agent runs).
        Unset FITME_GATEWAY_TOKEN keeps the trusted-network localhost posture;
        once set, every /v1 call must present it via Authorization: Bearer,
        X-FitMe-Token, or (SSE-only, since EventSource cannot set headers)
        the ?token= query parameter. Constant-time comparison."""
        expected = os.environ.get("FITME_GATEWAY_TOKEN", "").strip()
        if not expected:
            return True
        lowered = {str(k).lower(): v for k, v in (headers or {}).items()}
        auth = str(lowered.get("authorization") or "")
        presented = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        if not presented:
            presented = str(lowered.get("x-fitme-token") or "")
        if not presented:
            token_q = query.get("token")
            if isinstance(token_q, list):
                token_q = token_q[0] if token_q else ""
            presented = str(token_q or "")
        return hmac.compare_digest(presented, expected)

    def _v1_enabled(self) -> bool:
        if self._graph_injected:
            return True
        return os.environ.get("FITME_V1_AGENT", "").strip().lower() in ("1", "true", "yes")

    def _graph(self):
        if self._graph_instance is None:
            from fitme.agent.graph import CheckpointStore, GraphOrchestrator
            from fitme.agent.memory import episodic_memory_for_env
            from fitme.contracts.tools import default_registry

            from fitme.contracts.audit import AuditLog
            from fitme.contracts.governance import Policy

            def _rag_stats() -> dict | None:
                try:
                    from fitme.edna.local_corpus import corpus_stats

                    return corpus_stats()
                except Exception:
                    return None

            _audit_default = None
            try:
                _audit_default = self.db.jobs_path.parent / "agent-audit.jsonl"
            except Exception:
                pass

            self._graph_instance = GraphOrchestrator(
                checkpoints=CheckpointStore(self.db.jobs_conn),
                tools=default_registry(),
                memory=episodic_memory_for_env(self.db.jobs_conn),
                bus=self.bus, policy=Policy.from_env(),
                audit=AuditLog.from_env(_audit_default), rag_stats=_rag_stats)
        return self._graph_instance

    def _v1_events(self, query: dict):
        """GET /v1/events — the single canonical SSE stream: conversation and
        pipeline events in one envelope. Replay buffer first, then live;
        `?types=pipeline.*,hitl.*&job_id=&session_id=` filter. The stream is
        read-only and always available (same trusted-network posture as the
        rest of this API)."""
        def q1(key):
            value = query.get(key)
            if isinstance(value, list):
                return value[0] if value else None
            return value

        types = [t.strip() for t in str(q1("types") or "").split(",") if t.strip()] or None
        session_id, job_id = q1("session_id"), q1("job_id")
        sub = self.bus.subscribe(types=types, session_id=session_id, job_id=job_id)
        seen = {e.id for e in self.bus.snapshot(types=types, session_id=session_id,
                                                job_id=job_id)}

        def stream():
            try:
                for event in self.bus.snapshot(types=types, session_id=session_id,
                                               job_id=job_id):
                    yield event.to_sse()
                while True:
                    event = sub.get(timeout=15)
                    if event is None:
                        yield b": keepalive\n\n"
                        continue
                    if event.id in seen:
                        continue
                    seen.add(event.id)
                    yield event.to_sse()
            finally:
                sub.close()

        return Response(200, stream(), "text/event-stream")

    def _v1_agent_create(self, body: bytes) -> Response:
        """POST /v1/agent/runs {tool, context?, session_id?, job_id?, pre_approved?}
        -> 202 {run_id, tool, status}. HITL tools pause synchronously and
        return an awaiting_hitl run at once; executing tools run on a thread
        (GPU work never blocks HTTP) — poll GET /v1/agent/runs/<id>."""
        if not self._v1_enabled():
            return bad(503, "unified agent gateway disabled; set FITME_V1_AGENT=1")
        try:
            payload = json.loads(body.decode() or "{}")
        except Exception:
            return bad(400, "body must be JSON")
        tool = str(payload.get("tool") or "")
        if not tool:
            return bad(400, "tool is required")
        if not isinstance(payload.get("context") or {}, dict):
            return bad(400, "context must be an object")
        graph = self._graph()
        try:
            spec = graph.tools.get(tool)
        except KeyError as e:
            return bad(400, str(e))
        run_id = str(payload.get("run_id") or "") or uuid.uuid4().hex[:16]
        pre_approved = bool(payload.get("pre_approved"))
        # Persist first (planner + checkpoint), execute second: the run is
        # GET-able from the moment the 202 returns, thread scheduling aside.
        run = graph.prepare(tool, payload.get("context") or {},
                            session_id=payload.get("session_id"),
                            job_id=payload.get("job_id"), run_id=run_id,
                            pre_approved=pre_approved)
        if run.status.value == "awaiting_hitl":
            return Response(202, json.dumps({"run": run.to_dict()}, indent=1, default=str) + "\n")

        def target():
            try:
                graph.execute(run_id)
            except Exception as e:  # a graph thread must never die silently
                print(f"fitme: /v1 agent run {run_id} failed: {type(e).__name__}: {e}",
                      flush=True)

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        self._asset_threads.append(thread)
        return Response(202, json.dumps(
            {"run_id": run_id, "tool": tool, "status": "running"}) + "\n")

    def _v1_agent_get(self, run_id: str) -> Response:
        if not self._v1_enabled():
            return bad(503, "unified agent gateway disabled; set FITME_V1_AGENT=1")
        run = self._graph().get(run_id)
        if run is None:
            return bad(404, f"unknown run {run_id}")
        return ok(run.to_dict())

    def _v1_agent_decision(self, run_id: str, body: bytes) -> Response:
        """POST /v1/agent/runs/<id>/decision {approved, note?} — the HITL
        answer. Rejection commits synchronously; approval resumes the graph
        on a thread (202) exactly where it paused."""
        if not self._v1_enabled():
            return bad(503, "unified agent gateway disabled; set FITME_V1_AGENT=1")
        try:
            payload = json.loads(body.decode() or "{}")
        except Exception:
            return bad(400, "body must be JSON")
        if not isinstance(payload.get("approved"), bool):
            return bad(400, "approved (boolean) is required")
        graph = self._graph()
        run = graph.get(run_id)
        if run is None:
            return bad(404, f"unknown run {run_id}")
        if run.status.value != "awaiting_hitl":
            return bad(409, f"run {run_id} is {run.status.value}, not awaiting_hitl")
        if not payload["approved"]:
            done = graph.resume(run_id, False, note=str(payload.get("note") or ""))
            return ok(done.to_dict())

        def target():
            try:
                graph.resume(run_id, True, note=str(payload.get("note") or ""))
            except Exception as e:
                print(f"fitme: /v1 agent resume {run_id} failed: {type(e).__name__}: {e}",
                      flush=True)

        thread = threading.Thread(target=target, daemon=True)
        thread.start()
        self._asset_threads.append(thread)
        return Response(202, json.dumps(
            {"run_id": run_id, "status": "running"}) + "\n")

    def _v1_agent_cancel(self, run_id: str):
        """POST /v1/agent/runs/<id>/cancel — business rollback for a run
        that has not finished: checkpoint it CANCELLED and commit the
        episode. Terminal runs return unchanged (reverse the underlying
        job via the jobs API instead)."""
        if not self._v1_enabled():
            return bad(503, "unified agent gateway disabled; set FITME_V1_AGENT=1")
        graph = self._graph()
        run = graph.get(run_id)
        if run is None:
            return bad(404, f"unknown run {run_id}")
        try:
            done = graph.cancel_run(run_id)
        except KeyError:
            return bad(404, f"unknown run {run_id}")
        return ok(done.to_dict())

    # ---- gallery

    def reset_gallery_cache(self, method: str) -> Response:
        """Delete built asset libraries, without deleting uploads or other job files."""
        if method != 'POST':
            return bad(405, 'POST to reset built assets')
        from fitme.library import builds
        active = self.db.active_jobs()
        self._asset_threads = [t for t in self._asset_threads if t.is_alive()]
        if active or self._asset_threads or self._outfit_preview_inflight or (self.queue and self.queue._executing.is_set()):
            return bad(409, 'Wait for running or queued jobs and asset previews to finish before resetting assets.')
        self._asset_generation += 1
        root = self.root.root.resolve()
        catalogue_ids = {b.id for b in builds()}
        deleted = {'avatars': [], 'garments': [], 'walks': [], 'stages': []}
        skipped, errors = [], []

        def remove_tree(folder, parent, label):
            # Reject symlinks and paths outside the managed direct child directory.
            if folder.is_symlink() or parent.is_symlink() or folder.resolve().parent != parent.resolve() or parent.resolve().parent != root:
                raise ValueError(f'{label} is outside its managed asset folder')
            if folder.exists():
                if not folder.is_dir():
                    raise ValueError(f'{label} is not a directory')
                shutil.rmtree(folder)

        with self._outfit_preview_lock:
            for record in self.db.conn.execute('SELECT * FROM avatars').fetchall():
                row = dict(record); ident = row['avatar_id']
                try:
                    expected = self.root.avatar(ident)
                    if Path(row['folder']).absolute() != expected.absolute():
                        raise ValueError('avatar folder is outside the managed library')
                    remove_tree(expected, root / 'avatars', 'avatar')
                    self.db.delete_avatar(ident)
                    deleted['avatars'].append(ident)
                except (OSError, ValueError, KeyError) as exc:
                    errors.append({'asset': f'avatar {ident}', 'error': str(exc)})

            # Include orphaned generated avatar folders; leave unrecognized folders alone.
            avatar_parent = root / 'avatars'
            if not avatar_parent.is_symlink() and avatar_parent.is_dir():
                for folder in avatar_parent.iterdir():
                    if folder.name in deleted['avatars'] or self.db.avatar(folder.name):
                        continue
                    if not folder.is_symlink() and folder.is_dir() and any((folder / name).is_file() for name in ('avatar.glb', 'body.npz', 'measurements.json')):
                        try:
                            remove_tree(folder, avatar_parent, 'avatar')
                            deleted['avatars'].append(folder.name)
                        except (OSError, ValueError) as exc:
                            errors.append({'asset': f'avatar {folder.name}', 'error': str(exc)})
                    else:
                        skipped.append({'asset': f'avatar {folder.name}', 'reason': 'unrecognized folder'})

            for row in self.db.gallery():
                ident = row['outfit_id']
                try:
                    folder = Path(row['folder']) if row.get('folder') else self.root.outfit(ident)
                    if ident in catalogue_ids:
                        expected = self.root.outfit(ident)
                        if folder.absolute() != expected.absolute():
                            raise ValueError('catalogue folder is outside the managed library')
                        existed = expected.exists()
                        remove_tree(expected, root / 'gallery', 'garment')
                        self.db.conn.execute("UPDATE outfits SET built=0, status='pending', faults='[]', folder=NULL, thumbnail=NULL, preview=NULL, pattern=NULL WHERE outfit_id=?", (ident,))
                        self.db.conn.commit()
                        if existed or row.get('built'): deleted['garments'].append(ident)
                    elif folder.absolute() == self.root.outfit(ident).absolute():
                        marker = folder / 'outfit.json'
                        if not marker.is_file() or marker.is_symlink() or json.loads(marker.read_text()).get('outfit_id') != ident:
                            raise ValueError('garment identity could not be verified')
                        remove_tree(folder, root / 'gallery', 'garment')
                        self.db.delete_gallery(ident)
                        deleted['garments'].append(ident)
                    elif row.get('folder'):
                        # Photo-built outfits are job-owned asset subfolders. Delete only
                        # verified outfit folders, not their parent job or other outputs.
                        parent = folder.parent
                        jobs = root / 'jobs'
                        if (folder.is_symlink() or parent.is_symlink() or jobs.is_symlink()
                            or parent.resolve().parent != jobs.resolve() or jobs.resolve().parent != root
                            or folder.resolve().parent != parent.resolve()):
                            raise ValueError('not a managed job garment folder')
                        marker = folder / 'outfit.json'
                        if not marker.is_file() or marker.is_symlink() or json.loads(marker.read_text()).get('outfit_id') != ident:
                            raise ValueError('garment identity could not be verified')
                        shutil.rmtree(folder)
                        self.db.delete_gallery(ident)
                        deleted['garments'].append(ident)
                except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
                    errors.append({'asset': f'garment {ident}', 'error': str(exc)})

            # Recognize completed library builds not currently registered in SQLite.
            gallery_parent = root / 'gallery'
            if not gallery_parent.is_symlink() and gallery_parent.is_dir():
                for folder in gallery_parent.iterdir():
                    if self.db.outfit(folder.name) or folder.name in deleted['garments']:
                        continue
                    try:
                        marker = folder / 'outfit.json'
                        if folder.is_symlink() or not folder.is_dir() or marker.is_symlink() or not marker.is_file() or json.loads(marker.read_text()).get('outfit_id') != folder.name:
                            skipped.append({'asset': f'garment {folder.name}', 'reason': 'unrecognized folder'})
                            continue
                        remove_tree(folder, gallery_parent, 'garment')
                        deleted['garments'].append(folder.name)
                    except (OSError, ValueError) as exc:
                        errors.append({'asset': f'garment {folder.name}', 'error': str(exc)})

            for kind, category in (('walks', 'walks'), ('stages', 'stages')):
                parent = root / kind
                if not parent.exists(): continue
                if parent.is_symlink() or parent.resolve().parent != root:
                    errors.append({'asset': kind, 'error': 'asset directory is outside the data root'})
                    continue
                for folder in parent.iterdir():
                    try:
                        remove_tree(folder, parent, kind)
                        deleted[category].append(folder.name)
                    except (OSError, ValueError) as exc:
                        errors.append({'asset': f'{kind} {folder.name}', 'error': str(exc)})
            self._preview_started.clear()
            self._preview_failed.clear()
        return ok({'deleted': deleted, 'reset_count': sum(map(len, deleted.values())), 'skipped': skipped,
                   'errors': errors, 'scope': 'Built avatars, garments, walks and stages. Uploads and other job outputs are kept.'})

    def gallery(self, method: str, path: str, query: dict) -> Response:
        if path.rstrip("/") != "/api/gallery":
            return bad(404, "no such route")
        one = lambda k: (query.get(k) or [None])[0]  # noqa: E731
        wave = one("wave")
        built = one("built")
        rows = self.db.gallery(
            category=one("category"), gender=one("gender"), age_group=one("age_group"),
            wave=int(wave) if wave else None,
            built=None if built is None else built not in ("0", "false", "no"),
            q=one("q"))
        return ok([clean(r, "faults", "spec") for r in rows])

    def outfit_one(self, method: str, outfit_id: str, marker: str | None) -> Response:
        row = self.db.outfit(outfit_id)
        if row is None:
            return bad(404, f"no gallery outfit {outfit_id}")
        if marker == "/preview":
            return self._outfit_preview(method, outfit_id, row)
        name = marker
        folder = self._outfit_folder(outfit_id, row)
        if method == "DELETE":
            if name:
                return bad(405, "delete the whole outfit")
            self.db.delete_gallery(outfit_id)
            shutil.rmtree(folder, ignore_errors=True)
            return ok({"deleted": outfit_id})
        if name:
            return self._file(folder, name, "outfit")
        row = clean(row, "faults", "spec")
        row["preview_state"] = self._preview_state(outfit_id, row)
        sheet = folder / "outfit.json"
        if sheet.is_file():
            # the 2D sheet's facts: the size it is cut for and each piece's measurements
            try:
                o = json.loads(sheet.read_text())
                row["sheet"] = {"size": o.get("size"), "cloths": o.get("cloths") or [],
                                "name": o.get("name")}
            except Exception:
                row["sheet"] = None
        row["artifacts"] = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
        return ok(row)

    def _outfit_folder(self, outfit_id: str, row: dict | None = None) -> Path:
        """An outfit's artifacts live in the folder its row records (photo-built
        outfits sit in their job's folder); catalogue outfits default to gallery/<id>."""
        row = row if row is not None else self.db.outfit(outfit_id)
        if row and row.get("folder"):
            return Path(row["folder"])
        return self.root.outfit(outfit_id)

    def _preview_state(self, outfit_id: str, row: dict) -> str:
        """ready / building / failed: … / none — what the garment's picture is doing."""
        folder = self._outfit_folder(outfit_id, row)
        if row.get("built") and row.get("thumbnail") and (folder / str(row["thumbnail"])).is_file():
            return "ready"
        if outfit_id in self._preview_failed:
            return f"failed: {self._preview_failed[outfit_id]}"[:200]
        if outfit_id in self._preview_started:
            return "building"
        return "none"

    def _outfit_preview(self, method: str, outfit_id: str, row: dict) -> Response:
        """Start a single preview build, serialized against cache resets."""
        with self._outfit_preview_lock:
            row = self.db.outfit(outfit_id)
            if row is None:
                return bad(404, f"no gallery outfit {outfit_id}")
            state = self._preview_state(outfit_id, row)
            if method == "GET":
                return ok({"outfit_id": outfit_id, "preview_state": state})
            if method != "POST":
                return bad(405, "POST to draw the preview, GET to check it")
            if state == "ready":
                return ok({"outfit_id": outfit_id, "preview_state": "ready"})
            if not row.get("spec"):
                return bad(400, "this outfit has no build definition, so its picture cannot be drawn")
            if outfit_id not in self._outfit_preview_inflight:
                self._preview_started.discard(outfit_id)
                self._preview_failed.pop(outfit_id, None)
                self._preview_started.add(outfit_id)
                self._outfit_preview_inflight.add(outfit_id)
                def run():
                    try:
                        self.preview_builder(outfit_id)
                    except Exception as e:
                        with self._outfit_preview_lock:
                            self._preview_failed[outfit_id] = f"{type(e).__name__}: {e}"[:180]
                            self._preview_started.discard(outfit_id)
                    finally:
                        with self._outfit_preview_lock:
                            self._outfit_preview_inflight.discard(outfit_id)
                threading.Thread(target=run, daemon=True).start()
            return Response(202, json.dumps({"outfit_id": outfit_id, "preview_state": "building"}, indent=1) + "\n")

    def _build_outfit_preview(self, outfit_id: str) -> None:
        """Draw one catalogue garment's picture (thumbnail, 3D preview, pattern) into
        the gallery and register it. This is the real builder; tests inject their own."""
        from fitme.library import build_library, builds

        wanted = [b for b in builds() if b.id == outfit_id]
        if not wanted:
            raise ValueError(f"{outfit_id} is not a catalogue garment")
        out = self.root.root / "gallery"
        # The library builder subprocesses Blender directly, bypassing the job queue:
        # hold the shared slot gate (garment_validate = slot 4) so a preview build can
        # never share the GPU with a queued/agent stage (decomposition Phase 0 fix).
        from fitme.agent.slots import TEMPLATE_SLOT, lease_service

        with lease_service().lease(TEMPLATE_SLOT.get("garment_validate", 4)):
            outfits, broken = build_library(wanted, out, workers=1, pixels=640, samples=8,
                                            say=lambda *_: None)
        if broken or not outfits:
            raise RuntimeError((broken.get(outfit_id) if broken else None)
                               or "the garment preview did not build")
        from fitme.server.gallery import register_built

        register_built(self.db, out / outfit_id)

    # ---- ramp walk assets: stages and walk types (built once, cached, reused)

    def _track_asset_thread(self, thread):
        self._asset_threads = [t for t in self._asset_threads if t.is_alive()]
        if thread is not None:
            self._asset_threads.append(thread)

    def _assets(self):
        from fitme.rampwalk import WalkAssets

        return WalkAssets(self.root.root)

    def stages(self, method: str, body: bytes) -> Response:
        if method == "POST":
            try:
                req = json.loads(body or b"{}")
            except Exception as e:
                return bad(400, f"the request is not JSON: {e}")
            if not isinstance(req, dict) or not req.get("name"):
                return bad(400, "say what to call the new stage: {name, description?, params?}")
            stage_id = re.sub(r"[^A-Za-z0-9_-]+", "-", str(req.get("stage_id") or
                                                            req["name"]).strip()).strip("-").lower()
            try:
                assets = self._assets()
                record = assets.create_stage(stage_id, str(req["name"]),
                                             str(req.get("description") or ""),
                                             req.get("params"))
                self._track_asset_thread(assets.render_preview_async("stage", stage_id))
            except ValueError as e:
                return bad(400, str(e))
            return ok(record)
        assets = self._assets()
        out = assets.stages()
        from fitme.rampwalk import BUILTIN_BY_ID

        for s in out:
            if (s["stage_id"] in BUILTIN_BY_ID and not s.get("preview")
                    and s["stage_id"] not in self._preview_started):
                self._preview_started.add(s["stage_id"])
                self._track_asset_thread(assets.render_preview_async("stage", s["stage_id"]))  # first look: draw it
        return ok(out)

    def stage_one(self, method: str, stage_id: str, name: str | None) -> Response:
        assets = self._assets()
        if name:
            return self._file(assets.stage_folder(stage_id), name, "stage")
        return ok(assets.stage(stage_id))

    def walks_list(self, method: str) -> Response:
        return ok(self._assets().walks())

    def walk_one(self, method: str, type_id: str, action: str | None, name: str | None) -> Response:
        assets = self._assets()
        if name:
            return self._file(assets.walk_folder(type_id), name, "walk")
        if action == "build" and method == "POST":
            try:
                record = assets.build_walk(type_id)
                self._track_asset_thread(assets.render_preview_async("walk", type_id))
            except ValueError as e:
                return bad(400, str(e))
            return ok(record | {"built": True})
        record = assets.walk_record(type_id)
        if record is None:
            return bad(404, f"walk type {type_id!r} has not been built yet")
        return ok(record | {"built": True})

    # ---- files and the web page

    def _file(self, folder: Path, name: str, what: str) -> Response:
        try:
            path = self.root.artifact(folder, name)
        except ValueError:
            return bad(400, "bad artifact name")
        if not path.is_file():
            return bad(404, f"no {what} artifact {name}")
        ctype = {"json": "application/json", "npz": "application/octet-stream",
                 "glb": "model/gltf-binary", "jpg": "image/jpeg", "png": "image/png",
                 "svg": "image/svg+xml", "mp4": "video/mp4", "pdf": "application/pdf",
                 "gif": "image/gif", "txt": "text/plain; charset=utf-8", "csv": "text/csv; charset=utf-8", "jsonl": "application/x-ndjson"}.get(path.suffix.lstrip("."), "application/octet-stream")
        return Response(200, path.read_bytes(), ctype)

    def page(self, query: dict) -> str:
        from fitme.server.gallery import render_page

        embed = ((query.get("embed") or [""])[0] or "") not in ("", "0", "false")
        return render_page(self.db, query, embed=embed)



from fitme.edna.log import set_request_id
from fitme.contracts.trace import emit as _trace_emit
from fitme.contracts.trace import set_trace_context as _set_trace_context


def _trace_http(request_id, method, path, status, started, job_id=None,
                component="api", trace_status=None):
    """One unified-trace event per HTTP exchange (never raises)."""
    import time as _time
    try:
        _trace_emit(
            component, f"{method} {path}", step="http",
            status=trace_status or ("passed" if status < 400 else "failed"),
            level="INFO" if status < 400 else ("WARN" if status < 500 else "ERROR"),
            job_id=job_id, trace_id=request_id,
            duration_ms=(_time.perf_counter() - started) * 1000,
            metrics={"status_code": status})
    except Exception:
        pass


def _ui_origins() -> list[str]:
    """Allowed browser origins for the Edna UI (EDNA_UI_ORIGINS, comma list).

    Empty means the legacy behaviour: any origin gets `*`. When set, only
    listed origins are echoed back (with Vary: Origin) and preflights for
    them are answered by do_OPTIONS.
    """
    return [o.strip() for o in os.environ.get("EDNA_UI_ORIGINS", "").split(",") if o.strip()]


def _edna_ready() -> dict:
    """Edna subsystem status for /readyz: mode + configuration + the
    connector's cached heartbeat state. Never performs I/O, so readiness
    stays light and can never gate traffic on Edna.
    """
    try:
        from fitme.agent.edna import get_connector

        return get_connector().subsystem_health()
    except Exception as e:
        return {"mode": "unavailable", "available": False,
                "error": f"{type(e).__name__}: {e}"}


def make_server(app: App, host: str = "0.0.0.0", port: int = 8080) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # quiet unless FITME_ACCESS_LOG=1
            if os.environ.get("FITME_ACCESS_LOG"):
                from fitme.contracts.events import redact_token_params

                msg = (format % args) if args else str(format)
                print(redact_token_params(msg), file=sys.stderr, flush=True)

        def _run(self, method: str):
            import time as _time
            _started = _time.perf_counter()
            request_id = self.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
            set_request_id(request_id)
            _set_trace_context(trace_id=request_id)
            _job_match = re.match(r"^/api/jobs/([A-Za-z0-9_-]+)", unquote(urlsplit(self.path).path))
            _job_id = _job_match.group(1) if _job_match else None
            if _job_id:
                _set_trace_context(job_id=_job_id)
            url = urlsplit(self.path)
            # Single-gateway proxy (before any body read): the avatar WS
            # is reachable on this one origin/port (its upstream stays
            # bound to loopback internally).
            if url.path == "/v1/ws/avatar" and "websocket" in (self.headers.get("Upgrade") or "").lower():
                _trace_http(request_id, method, url.path, 101, _started, _job_id,
                            component="ws", trace_status="started")
                self._ws_proxy(url)
                return
            query = parse_qs(url.query)
            length = int(self.headers.get("Content-Length") or 0)
            limit = MAX_BODY
            if length > limit:
                response = bad(413, "the body is too large")
            else:
                body = self.rfile.read(length) if length else b""
                response = app.dispatch(method, unquote(url.path), query, body,
                                        host=self.headers.get("Host", ""),
                                        headers={k.lower(): v for k, v in self.headers.items()})
            self.send_response(response.status)
            self.send_header("Content-Type", response.ctype)
            _origin = self.headers.get("Origin", "")
            _origins = _ui_origins()
            if _origin and _origins and _origin in _origins:
                self.send_header("Access-Control-Allow-Origin", _origin)
                self.send_header("Access-Control-Expose-Headers", "X-Request-ID")
                self.send_header("Vary", "Origin")
            elif not _origins:
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Expose-Headers", "X-Request-ID")
            self.send_header("X-Request-ID", request_id)
            for key, value in response.headers.items():
                self.send_header(key, value)
            if response.ctype != "text/event-stream" and (url.path.startswith(('/api/', '/v1/')) or url.path in ('/', '/page')
                                                         or response.ctype == 'text/html' or url.path.endswith('/sw.js')):
                # API JSON and the app shell/worker must never be heuristically
                # cached: a stale shell after a deploy pinned the old bundle
                # until a hard reset (Ctrl+Shift+R).
                self.send_header("Cache-Control", "no-store")
            if response.ctype == "text/event-stream":
                self.send_header("Cache-Control", "no-cache")
                _trace_http(request_id, method, url.path, response.status, _started, _job_id,
                            component="sse", trace_status="started")
                self.end_headers()
                _stream_status = "passed"
                try:
                    for chunk in response.body:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    _stream_status = "cancelled"
                _trace_http(request_id, method, url.path, response.status, _started, _job_id,
                            component="sse", trace_status=_stream_status)
                return
            payload = response.body.encode() if isinstance(response.body, str) else response.body
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            _trace_http(request_id, method, url.path, response.status, _started, _job_id)
            if method != "HEAD":            # HEAD answers with the headers only
                self.wfile.write(payload)

        def _ws_proxy(self, url) -> None:
            """Relay a WebSocket upgrade to the loopback avatar WS server
            (127.0.0.1:EDNA_AVATAR_PORT, path /avatar) so the browser-facing
            surface is one origin/port: ws://<host>/v1/ws/avatar. Handshake
            bytes pass through verbatim; frames relay raw both ways."""
            import socket
            import threading

            port = int(os.environ.get("EDNA_AVATAR_PORT") or "8765")
            try:
                upstream = socket.create_connection(("127.0.0.1", port), timeout=10)
            except OSError as e:
                payload = (json.dumps({"error": f"avatar WS upstream unavailable: {e}"}) + "\n").encode()
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            try:
                target = "/avatar" + (("?" + url.query) if url.query else "")
                lines = [f"GET {target} HTTP/1.1"]
                for key, value in self.headers.items():
                    if key.lower() != "host":
                        lines.append(f"{key}: {value}")
                lines.append(f"Host: 127.0.0.1:{port}")
                upstream.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
                upstream.settimeout(10)
                data = b""
                while b"\r\n\r\n" not in data and len(data) < 65536:
                    chunk = upstream.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                if not data:
                    return
                self.wfile.write(data)
                self.wfile.flush()
                upstream.settimeout(None)
                self.connection.settimeout(None)

                def _pump(src, dst):
                    try:
                        while True:
                            chunk = src.recv(65536)
                            if not chunk:
                                break
                            dst.sendall(chunk)
                    except OSError:
                        pass
                    finally:
                        try:
                            dst.shutdown(socket.SHUT_WR)
                        except OSError:
                            pass

                t1 = threading.Thread(target=_pump, args=(self.connection, upstream), daemon=True)
                t2 = threading.Thread(target=_pump, args=(upstream, self.connection), daemon=True)
                t1.start()
                t2.start()
                t1.join()
                t2.join(timeout=5)
            finally:
                try:
                    upstream.close()
                except OSError:
                    pass

        def do_OPTIONS(self):
            origin = self.headers.get("Origin", "")
            origins = _ui_origins()
            self.send_response(204)
            if origin and (not origins or origin in origins):
                self.send_header("Access-Control-Allow-Origin",
                                 origin if origins else "*")
                if origins:
                    self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Methods",
                             "GET, POST, DELETE, HEAD, OPTIONS")
            self.send_header("Access-Control-Allow-Headers",
                             self.headers.get("Access-Control-Request-Headers",
                                              "Content-Type"))
            self.send_header("Access-Control-Max-Age", "86400")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_DELETE(self):
            self._run("DELETE")

        def do_HEAD(self):
            self._run("HEAD")

    return ThreadingHTTPServer((host, port), Handler)
