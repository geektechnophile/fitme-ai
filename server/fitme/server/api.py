"""The REST API and a small HTML client on top of it.

The contract (all JSON unless said otherwise):

    GET  /api/health                          liveness and queue depth
    GET  /api/runtime                         the runtime probe (GPU, Blender, FFmpeg, ...)
    GET  /api/avatars                         every avatar
    POST /api/avatars                         typed measurements in, avatar built (409 exists)
    GET  /api/avatars/<id>                    one avatar with its artifact list
    GET  /api/avatars/<id>/artifacts/<name>   body.npz, measurements.json, ...
    POST /api/jobs                            a Sprint 4 job spec, validated, enqueued (201)
    GET  /api/jobs?status=                    the queue, newest first
    GET  /api/jobs/<id>                       one job with its full event log
    GET  /api/jobs/<id>/events                SSE: one event per status change
    GET  /api/jobs/<id>/artifacts/<name>      frame.png, telemetry.json, output3.mp4, ...
    GET  /api/gallery?category&gender&age_group&wave&built&q     browse and filter
    GET  /api/gallery/<id>                    select: metadata, spec, artifact list
    GET  /api/gallery/<id>/artifacts/<name>   outfit.glb (3D preview), thumbnail.jpg, ...

Statuses are QUEUED → RUNNING → DONE | NEEDS_REVIEW | REFUSED | BROKE. Artifacts under
`/api/.../artifacts/` are served by name out of the record's own folder, never elsewhere.
`/` is a plain HTML browse page — the test client the definition of done asks for.
"""

from __future__ import annotations

import html
import json
import re
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fitme.server import APP_SCHEMA, TERMINAL
from fitme.server.db import Database
from fitme.server.queue import JobQueue
from fitme.server.runtime import probe
from fitme.server.storage import DataRoot

MAX_BODY = 20 * 1024 * 1024  # measurements and job specs, not video

AVATAR_ROUTE = re.compile(r"^/api/avatars/([A-Za-z0-9_-]+)(/artifacts/([A-Za-z0-9._-]+))?$")
JOB_ROUTE = re.compile(r"^/api/jobs/([A-Za-z0-9_-]+)(/artifacts/([A-Za-z0-9._-]+)|/events)?$")
GALLERY_ROUTE = re.compile(r"^/api/gallery/([A-Za-z0-9_-]+)(/artifacts/([A-Za-z0-9._-]+))?$")


class Response:
    def __init__(self, status: int, body, ctype: str = "application/json"):
        self.status, self.body, self.ctype = status, body, ctype


def ok(data) -> Response:
    return Response(200, json.dumps(data, indent=1) + "\n")


def bad(status: int, message: str) -> Response:
    return Response(status, json.dumps({"error": message}) + "\n")


def clean(row: dict, *fields: str) -> dict:
    out = dict(row)
    for f in fields:
        if isinstance(out.get(f), str):
            try:
                out[f] = json.loads(out[f])
            except Exception:
                pass
    return out


class App:
    """Routes against (db, root, queue). The avatar builder is injectable for tests."""

    def __init__(self, db: Database, root: DataRoot, queue: JobQueue | None = None, builder=None):
        self.db, self.root, self.queue = db, root, queue
        if builder is None:
            from fitme import avatar as av
            builder = av.build_avatar
        self.builder = builder

    # ---- dispatch

    def dispatch(self, method: str, path: str, query: dict, body: bytes) -> Response:
        try:
            return self._dispatch(method, path, query, body)
        except ValueError as e:
            return bad(400, str(e))

    def _dispatch(self, method: str, path: str, query: dict, body: bytes) -> Response:
        if method == "GET" and path == "/":
            return Response(200, self.page(query), "text/html; charset=utf-8")
        if method == "GET" and path == "/api/health":
            queued = self.db.conn.execute("SELECT COUNT(*) FROM jobs WHERE status='QUEUED'").fetchone()[0]
            running = self.db.conn.execute("SELECT COUNT(*) FROM jobs WHERE status='RUNNING'").fetchone()[0]
            return ok({"ok": True, "app": "fitme", "schema": APP_SCHEMA,
                       "queued": queued, "running": running})
        if method == "GET" and path == "/api/runtime":
            return ok(probe(self.root.root))
        if path == "/api/avatars":
            return self.avatars(method, body)
        if path == "/api/jobs":
            return self.jobs(method, body, query)
        if path == "/api/gallery":
            return self.gallery(method, path, query)
        m = AVATAR_ROUTE.match(path)
        if m:
            return self.avatar_one(method, m.group(1), m.group(3))
        m = JOB_ROUTE.match(path)
        if m:
            return self.job_one(method, m.group(1), m.group(2), m.group(3))
        m = GALLERY_ROUTE.match(path)
        if m:
            return self.outfit_one(method, m.group(1), m.group(3))
        return bad(404, "no such route")

    # ---- avatars

    def avatars(self, method: str, body: bytes) -> Response:
        if method == "GET":
            rows = self.db.conn.execute("SELECT * FROM avatars ORDER BY created_at").fetchall()
            return ok([clean(dict(r), "measurements") for r in rows])
        if method != "POST":
            return bad(405, "POST a person here")
        from fitme import avatar as av

        data = json.loads(body or b"{}")
        user_id = data.pop("user_id", None)
        avatar_id = data.pop("avatar_id", None) or uuid.uuid4().hex[:12]
        try:
            person = av.Person(**data)
        except Exception as e:
            return bad(400, f"the measurements do not check out: {e}")
        folder = self.root.avatar(avatar_id)
        if folder.exists():
            return bad(409, f"{avatar_id} already exists")
        try:
            self.builder(person, self.root.root / "avatars", avatar_id=avatar_id)
        except FileExistsError as e:
            return bad(409, str(e))
        except Exception as e:
            return bad(422, f"the avatar could not be built: {e}")
        if user_id:
            self.db.add_user(user_id, user_id)
        self.db.add_avatar(avatar_id, user_id, person.sex, person.age, person.height,
                           person.typed(), str(folder))
        return ok(self._avatar_record(avatar_id))

    def _avatar_record(self, avatar_id: str) -> dict:
        row = self.db.avatar(avatar_id)
        if row is None:
            raise ValueError(f"no avatar {avatar_id}")
        row = clean(row, "measurements")
        folder = Path(row["folder"])
        row["artifacts"] = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
        return row

    def avatar_one(self, method: str, avatar_id: str, name: str | None) -> Response:
        if name:
            return self._file(self.root.avatar(avatar_id), name, "avatar")
        return ok(self._avatar_record(avatar_id))

    # ---- jobs

    def jobs(self, method: str, body: bytes, query: dict) -> Response:
        if method == "GET":
            status = (query.get("status") or [None])[0]
            return ok([clean(r, "payload") for r in self.db.jobs(status)])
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
        if self.queue is None:
            return bad(503, "the queue is not running")
        row = self.queue.submit(job_id, job.identifiers.template, payload,
                                avatar_id=job.identifiers.avatar_id,
                                outfit_id=job.identifiers.outfit_id)
        return Response(201, json.dumps(clean(row, "payload"), indent=1) + "\n")

    def job_one(self, method: str, job_id: str, marker: str, name: str | None) -> Response:
        row = self.db.job(job_id)
        if row is None:
            return bad(404, f"no job {job_id}")
        if marker == "/events":
            return self._events(job_id)
        if name:
            return self._file(Path(row["folder"]), name, "job")
        row = clean(row, "payload")
        row["events"] = self.db.events(job_id)
        return ok(row)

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

    # ---- gallery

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

    def outfit_one(self, method: str, outfit_id: str, name: str | None) -> Response:
        row = self.db.outfit(outfit_id)
        if row is None:
            return bad(404, f"no gallery outfit {outfit_id}")
        if name:
            return self._file(self.root.outfit(outfit_id), name, "outfit")
        row = clean(row, "faults", "spec")
        folder = self.root.outfit(outfit_id)
        row["artifacts"] = sorted(p.name for p in folder.iterdir()) if folder.exists() else []
        return ok(row)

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
                 "svg": "image/svg+xml"}.get(path.suffix.lstrip("."), "application/octet-stream")
        return Response(200, path.read_bytes(), ctype)

    def page(self, query: dict) -> str:
        one = lambda k: (query.get(k) or [""])[0]  # noqa: E731
        rows = self.db.gallery(
            category=one("category") or None, gender=one("gender") or None,
            wave=int(one("wave")) if one("wave") else None,
            built=None if one("built") == "" else one("built") not in ("0", "false"),
            q=one("q") or None)
        jobs = self.db.jobs(limit=20)
        esc = html.escape
        filters = "".join(
            f'<label>{k} <input name="{k}" value="{esc(one(k))}"></label> ' for k in
            ("category", "gender", "wave", "q")) + (
            f'<label>built <select name="built"><option value="">any</option>'
            f'<option value="1"{" selected" if one("built") not in ("", "0", "false") else ""}>built</option>'
            f'<option value="0"{" selected" if one("built") == "0" else ""}>not built</option>'
            f'</select></label> ') + "<button>filter</button>"
        gallery_rows = []
        for r in rows:
            if r["preview"]:
                link = ('<a href="/api/gallery/' + esc(str(r["outfit_id"])) +
                        '/artifacts/' + esc(str(r["preview"])) + '">3D preview</a>')
            else:
                link = "—"
            gallery_rows.append(
                f"<tr><td>{esc(str(r['outfit_id']))}</td><td>{esc(r['name'])}</td>"
                f"<td>{esc(r['category'])}</td><td>{esc(r['sex'])}</td><td>{esc(r['age_group'])}</td>"
                f"<td>{r['simulation_wave']}</td><td>{esc(r['default_fabric'])}</td>"
                f"<td>{esc(r['view_coverage'])}</td><td>{'yes' if r['built'] else 'no'}</td>"
                f"<td>{link}</td></tr>")
        gallery_rows = "".join(gallery_rows)
        job_rows = "".join(
            f"<tr><td>{esc(str(j['job_id']))}</td><td>{esc(j['template'])}</td>"
            f"<td>{esc(j['status'])}</td>"
            f"<td><a href=\"/api/jobs/{esc(str(j['job_id']))}\">record</a></td></tr>"
            for j in jobs)
        return f"""<!doctype html><html><head><meta charset="utf-8">
<title>FitMe AI — gallery</title><style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #222; }}
table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
th, td {{ border: 1px solid #ccc; padding: .35rem .6rem; text-align: left; font-size: .9rem; }}
th {{ background: #f2f2f2; }} form label {{ margin-right: .6rem; }}
input, select {{ padding: .2rem; }} h1 {{ font-size: 1.3rem; }}
</style></head><body>
<h1>FitMe AI — outfit gallery</h1>
<form method="get">{filters}</form>
<table><tr><th>id</th><th>name</th><th>category</th><th>sex</th><th>age group</th>
<th>wave</th><th>fabric</th><th>views</th><th>built</th><th>preview</th></tr>
{gallery_rows}</table>
<h1>Jobs</h1>
<table><tr><th>job</th><th>template</th><th>status</th><th>record</th></tr>{job_rows}</table>
</body></html>"""


def make_server(app: App, host: str = "0.0.0.0", port: int = 8080) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet
            pass

        def _run(self, method: str):
            url = urlsplit(self.path)
            query = parse_qs(url.query)
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                response = bad(413, "the body is too large")
            else:
                body = self.rfile.read(length) if length else b""
                response = app.dispatch(method, url.path, query, body)
            self.send_response(response.status)
            self.send_header("Content-Type", response.ctype)
            self.send_header("Access-Control-Allow-Origin", "*")
            if response.ctype == "text/event-stream":
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    for chunk in response.body:
                        self.wfile.write(chunk)
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            payload = response.body.encode() if isinstance(response.body, str) else response.body
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

    return ThreadingHTTPServer((host, port), Handler)
