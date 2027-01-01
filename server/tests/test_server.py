"""Sprint 6: the local server — storage layout, metadata DB, FIFO queue, REST API, gallery."""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.server import EXIT_STATUS  # noqa: E402
from fitme.server.api import App, enrich_outfit_spec, make_server  # noqa: E402
from fitme.server.db import Database  # noqa: E402
from fitme.server.gallery import scan_built, seed_catalogue  # noqa: E402
from fitme.server.queue import JobQueue  # noqa: E402
from fitme.server.storage import DataRoot  # noqa: E402


@pytest.fixture()
def root(tmp_path):
    return DataRoot(tmp_path / "data")


@pytest.fixture()
def db(root):
    d = Database(root.root / "app.db")
    yield d
    d.close()


def test_storage_layout_and_artifact_guard(root):
    for kind, made in (("avatars", root.avatar("a-1")), ("gallery", root.outfit("o_1")),
                       ("jobs", root.job("job-1"))):
        assert made.parts[-2] == kind
        assert made.name.isidentifier() or "-" in made.name
    for bad_name in ("../escape", "a/b", "", "..", "x" * 200):
        with pytest.raises(ValueError):
            root._checked("jobs", bad_name)
    folder = root.job("j1")
    folder.mkdir(parents=True)
    (folder / "ok.json").write_text("{}")
    assert root.artifact(folder, "ok.json").name == "ok.json"
    # subpaths inside the folder are allowed (photo-built outfits live one folder down)
    (folder / "sub").mkdir()
    (folder / "sub" / "outfit.glb").write_bytes(b"glTF")
    assert root.artifact(folder, "sub/outfit.glb").name == "outfit.glb"
    for bad in ("../app.db", "..", "", "sub/../../app.db", "/etc/passwd", "a/b/c/d/e/f"):
        with pytest.raises(ValueError):
            root.artifact(folder, bad)


def test_job_lifecycle_is_logged(db, root):
    row = db.submit_job("j1", "avatar_build", {"x": 1}, str(root.job("j1")))
    assert row["status"] == "QUEUED"
    assert db.next_queued()["job_id"] == "j1"
    db.mark_running("j1")
    assert db.job("j1")["status"] == "RUNNING" and db.next_queued() is None
    assert db.mark_done("j1", 0) == "DONE"
    assert db.job("j1")["exit_code"] == 0
    statuses = [e["status"] for e in db.events("j1")]
    assert statuses == ["QUEUED", "RUNNING", "DONE"]  # the whole passage is on file
    db.submit_job("j2", "t", {}, "f")
    assert db.mark_done("j2", 3) == "NEEDS_REVIEW"
    assert db.job("j2")["status"] == "NEEDS_REVIEW"


def test_queue_is_fifo_and_one_at_a_time(db, root):
    order, gate = [], threading.Event()

    def runner(payload, folder):
        if not order:  # the first job holds the gate open
            gate.wait(5)
        order.append(payload["n"])
        (folder / "telemetry.json").write_text(json.dumps({"job_id": payload["n"]}))
        return 0, ""

    q = JobQueue(db, root, runner=runner)
    q.submit("j1", "t", {"n": 1})
    q.submit("j2", "t", {"n": 2})
    q.submit("j3", "t", {"n": 3})
    q.start()
    time.sleep(0.5)
    assert order == [] and db.job("j2")["status"] == "QUEUED"  # one active, rest wait
    gate.set()
    q.drain()
    q.stop()
    assert order == [1, 2, 3]  # first in, first out
    assert all(db.job(f"j{i}")["status"] == "DONE" for i in (1, 2, 3))
    assert json.loads((root.job("j2") / "telemetry.json").read_text())["job_id"] == 2
    tele = db.jobs_conn.execute("SELECT report FROM telemetry WHERE job_id='j2'").fetchone()
    assert json.loads(tele["report"])["job_id"] == 2  # receipts filed in the database too


def test_queue_survives_a_crashing_runner(db, root):
    def runner(payload, folder):
        raise RuntimeError("boom")

    q = JobQueue(db, root, runner=runner)
    q.submit("j1", "t", {})
    q.start()
    q.drain()
    q.stop()
    row = db.job("j1")
    assert row["status"] == "BROKE" and "boom" in row["error"]


def test_gallery_seeding_and_filters(db, root):
    n = seed_catalogue(db)
    assert n > 150  # the whole catalogue is browsable before anything is built
    assert db.gallery() and all(r["built"] == 0 for r in db.gallery(built=False))
    formal = [r for r in db.gallery(q="formal-shirt") if "formal" in r["outfit_id"]]
    assert formal and all(r["spec"] is not None for r in formal)
    waves = {r["simulation_wave"] for r in db.gallery()}
    assert 1 in waves and 2 in waves
    assert all(r["sex"] == "male" for r in db.gallery(gender="male"))
    some_category = db.gallery()[0]["category"]
    assert db.gallery(category=some_category) and all(
        r["category"] == some_category for r in db.gallery(category=some_category))

    folder = root.outfit("demo-outfit-m")
    folder.mkdir(parents=True)
    (folder / "outfit.json").write_text(json.dumps({
        "outfit_id": "demo-outfit-m", "name": "Demo Shirt", "variant": "", "category": "Shirts",
        "sex": "male", "age_group": "young_adults", "ages": [18, 30], "simulation_wave": 1,
        "default_fabric": "Cotton Poplin", "view_coverage": "front_back",
        "status": "passed", "faults": [], "spec": {}}))
    (folder / "outfit.glb").write_bytes(b"glTF")
    (folder / "look0-front.jpg").write_bytes(b"\xff\xd8fake")
    assert scan_built(db, root) == 1
    row = db.outfit("demo-outfit-m")
    assert row["built"] == 1 and row["preview"] == "outfit.glb"
    assert row["thumbnail"] == "look0-front.jpg" and row["view_coverage"] == "front_back"


def job_payload(job_id: str = "job-1") -> dict:
    return {"schema_version": "1.0",
            "identifiers": {"job_id": job_id, "template": "avatar_build", "avatar_id": "demo"},
            "geometry_inputs": {"body": "body.npz", "levels": {"chest": 1.2}},
            "outputs_and_telemetry": {"folder": "unused", "output": "avatar.glb"}}


def call(base: str, path: str, method: str = "GET", body: dict | None = None):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            raw = r.read()
            parsed = json.loads(raw) if "json" in r.headers.get("Content-Type", "") else raw
            return r.status, parsed, dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            parsed = json.loads(raw or b"{}")
        except Exception:
            parsed = raw
        return e.code, parsed, dict(e.headers)


@pytest.fixture()
def base(root, db):
    def fake_runner(payload, folder):
        (folder / "avatar.glb").write_bytes(b"glTF")
        (folder / "telemetry.json").write_text(json.dumps({"schema_version": "1.0"}))
        return 0, ""

    queue = JobQueue(db, root, runner=fake_runner)
    queue.start()
    app = App(db, root, queue, builder=lambda person, out, avatar_id: (
        (Path(out) / avatar_id).mkdir(parents=True), (Path(out) / avatar_id / "body.npz").write_bytes(b"npz")))
    server = make_server(app, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    queue.stop()
    server.shutdown()
    server.server_close()


def test_api_health_gallery_and_jobs(base, db, root):
    status, health, _ = call(base, "/api/health")
    assert status == 200 and health["ok"] and health["schema"] == "1.0"

    seed_catalogue(db)
    status, rows, _ = call(base, "/api/gallery?wave=1&built=0&q=shirt")
    assert status == 200 and rows and all(r["simulation_wave"] == 1 for r in rows)
    status, one, _ = call(base, "/api/gallery/" + rows[0]["outfit_id"])
    assert status == 200 and one["spec"]  # metadata + the pattern spec
    status, _, _ = call(base, "/api/gallery/no-such-outfit")
    assert status == 404

    status, job, _ = call(base, "/api/jobs", "POST", job_payload())
    assert status == 201 and job["status"] == "QUEUED"
    status, again, _ = call(base, "/api/jobs", "POST", job_payload())
    assert status == 409
    for _ in range(100):
        status, job, _ = call(base, "/api/jobs/job-1")
        if job["status"] in ("DONE", "BROKE"):
            break
        time.sleep(0.1)
    assert job["status"] == "DONE"
    assert [e["status"] for e in job["events"]] == ["QUEUED", "RUNNING", "DONE"]
    status, artifact, headers = call(base, "/api/jobs/job-1/artifacts/avatar.glb")
    assert status == 200 and headers["Content-Type"] == "model/gltf-binary"
    status, bad_body, _ = call(base, "/api/jobs", "POST", {"schema_version": "1.0"})
    assert status == 400 and "error" in bad_body


def test_api_avatars(base):
    status, avatar, _ = call(base, "/api/avatars", "POST", {
        "sex": "female", "age": 25, "height": 162, "chest": 88, "waist": 72, "hip": 96,
        "avatar_id": "demo-woman", "user_id": "u1"})
    assert status == 200 and avatar["avatar_id"] == "demo-woman"
    assert avatar["measurements"]["chest"] == 88
    assert "body.npz" in avatar["artifacts"]
    status, _, _ = call(base, "/api/avatars", "POST", {
        "sex": "female", "age": 25, "height": 162, "avatar_id": "demo-woman"})
    assert status == 409
    status, bad, _ = call(base, "/api/avatars", "POST", {"sex": "female", "age": 25})
    assert status == 400  # no height
    status, body, headers = call(base, "/api/avatars/demo-woman/artifacts/body.npz")
    assert status == 200 and headers["Content-Type"] == "application/octet-stream"
    # `/` is the front door to the single SPA at /avatar/ (consolidation);
    # urllib would follow it to a 404 without an avatar dist configured.
    import http.client
    from urllib.parse import urlsplit

    parts = urlsplit(base)
    conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=10)
    conn.request("GET", "/")
    front = conn.getresponse()
    front.read()
    conn.close()
    assert front.status == 302 and front.getheader("Location") == "/avatar/"


def test_avatar_artifacts_answer_with_and_without_the_artifacts_segment(base, root):
    """Regression: the client's View body button once asked /api/avatars/<id>/avatar.glb
    (no /artifacts/) and got 404 — the plain avatar never loaded. Both forms serve now."""
    status, avatar, _ = call(base, "/api/avatars", "POST", {
        "sex": "female", "age": 25, "height": 162, "avatar_id": "view-check"})
    assert status == 200
    (root.avatar("view-check") / "avatar.glb").write_bytes(b"glTF-plain-avatar")

    for path in ("/api/avatars/view-check/artifacts/avatar.glb",
                 "/api/avatars/view-check/avatar.glb"):        # the old client's shape
        status, blob, headers = call(base, path)
        assert status == 200 and blob == b"glTF-plain-avatar", path
        assert headers["Content-Type"] == "model/gltf-binary"
    status, record, _ = call(base, "/api/avatars/view-check")
    assert status == 200 and record["avatar_id"] == "view-check"  # still the record
    status, _, _ = call(base, "/api/avatars/view-check/no-such-file.glb")
    assert status == 404
    status, _, _ = call(base, "/api/avatars/view-check/..%2F..%2Fapp.db")
    assert status == 404


def test_root_redirects_to_the_app_and_page_is_gone(base, db):
    """Owner, 24 Dec: `/` is a front door to `/app`. The gallery page at `/page`
    (embedded in the Assets tab) was kept by the pipeline-dashboard branch, so
    it is served alongside the redirect after the merge."""
    import http.client
    from urllib.parse import urlsplit

    seed_catalogue(db)
    parts = urlsplit(base)

    def raw(path):
        conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=10)
        conn.request("GET", path)
        r = conn.getresponse()
        body = r.read()
        headers = dict(r.getheaders())
        conn.close()
        return r.status, body, headers

    status, _, headers = raw("/")
    assert status == 302 and headers.get("Location") == "/avatar/"
    page_status, _, page_headers = raw("/page")
    assert page_status == 302 and page_headers.get("Location") == "/avatar/?view=studio&tab=page"
    status, body, _ = raw("/app")
    assert status == 302


def test_dummy_job_reaches_done_through_the_worker(root):
    """The DoD job: QUEUED to RUNNING to DONE through the real worker, artifacts filed."""
    from fitme.body.sizes import mannequin

    db = Database(root.root / "app.db")
    body_path = root.root / "body.npz"
    mannequin("young_adults", "male", "M").save(body_path)
    queue = JobQueue(db, root)  # the real runner
    queue.submit("dod-job", "studio_render", {
        "schema_version": "1.0",
        "identifiers": {"job_id": "dod-job", "template": "studio_render"},
        "geometry_inputs": {"body": str(body_path)},
        "render_controls": {"engine": "auto", "resolution": [640, 480], "samples": 4},
        "outputs_and_telemetry": {"folder": "ignored", "frame": "frame.png"}})
    assert db.job("dod-job")["status"] == "QUEUED"
    queue.start()
    queue.drain(timeout=300)
    queue.stop()
    row = db.job("dod-job")
    assert row["status"] == "DONE", row["error"]
    assert [e["status"] for e in db.events("dod-job")] == ["QUEUED", "RUNNING", "DONE"]
    folder = Path(row["folder"])
    assert (folder / "job.json").is_file()  # artifacts under jobs/<job_id>/
    assert (folder / "frame.png").read_bytes()[:4] == b"\x89PNG"
    assert (folder / "telemetry.json").is_file()
    assert json.loads((folder / "telemetry.json").read_text())["status"] == "passed"
    assert db.jobs_conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 1
    db.close()


# ---------------------------------------------------------------- garment preview on selection


def _catalogue_row(db):
    """One seeded catalogue row (not built) to preview against."""
    rows = db.gallery()
    if not rows:
        seed_catalogue(db)
        rows = db.gallery()
    return next(r for r in rows if not r["built"] and r.get("spec"))


def test_selecting_an_unbuilt_garment_draws_its_preview_and_keeps_it(db, root, tmp_path):
    """Owner, 24 Dec: when a garment is selected its preview must show. An unbuilt
    catalogue row starts a background build; when the picture lands the row is built,
    the state turns ready, and the picture is served from the gallery."""
    built = {}

    def fake_builder(outfit_id):
        folder = root.root / "gallery" / outfit_id
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "outfit.json").write_text(json.dumps(
            {"outfit_id": outfit_id, "name": "Tee", "category": "tops", "sex": "female",
             "age_group": "young_adults", "ages": [18, 29], "status": "passed",
             "spec": {"name": "tee", "pieces": []}}))
        (folder / "look_front.jpg").write_bytes(b"\xff\xd8fake")
        (folder / "outfit.glb").write_bytes(b"glTF-fake")
        from fitme.server.gallery import register_built

        register_built(db, folder)
        built["id"] = outfit_id

    app = App(db, root, preview_builder=fake_builder)
    row = _catalogue_row(db)
    oid = row["outfit_id"]
    assert app.dispatch("GET", f"/api/gallery/{oid}", {}, b"").status == 200
    assert json.loads(app.dispatch("GET", f"/api/gallery/{oid}", {}, b"").body)[
        "preview_state"] == "none"
    r = app.dispatch("POST", f"/api/gallery/{oid}/preview", {}, b"")
    assert r.status == 202
    for _ in range(100):                     # the fake builder is instant
        if built:
            break
        time.sleep(0.01)
    assert built["id"] == oid
    state = json.loads(app.dispatch("GET", f"/api/gallery/{oid}/preview", {}, b"").body)
    assert state["preview_state"] == "ready"
    served = app.dispatch("GET", f"/api/gallery/{oid}/artifacts/look_front.jpg", {}, b"")
    assert served.status == 200 and served.ctype == "image/jpeg"
    listed = json.loads(app.dispatch("GET", "/api/gallery", {"built": ["1"]}, b"").body)
    assert any(x["outfit_id"] == oid and x["thumbnail"] == "look_front.jpg" for x in listed)


def test_preview_builds_are_bounded_and_honest(db, root):
    """Unknown ids are 404; rows without a build definition are 400; a builder that
    fails leaves an honest failed state instead of an endless 'building'."""
    def failing_builder(outfit_id):
        raise RuntimeError("no Blender today")

    app = App(db, root, preview_builder=failing_builder)
    assert app.dispatch("POST", "/api/gallery/no-such-outfit/preview", {}, b"").status == 404
    row = _catalogue_row(db)
    db.upsert_outfit({"outfit_id": "photo-built-no-spec", "name": "x", "variant": "",
                      "category": "", "sex": "", "age_group": "", "min_age": 0, "max_age": 0,
                      "simulation_wave": 1, "default_fabric": "", "view_coverage": "front_only",
                      "built": 1, "status": "passed", "faults": [], "folder": None,
                      "thumbnail": None, "preview": None, "pattern": None, "spec": None})
    r = app.dispatch("POST", "/api/gallery/photo-built-no-spec/preview", {}, b"")
    assert r.status == 400
    r = app.dispatch("POST", f"/api/gallery/{row['outfit_id']}/preview", {}, b"")
    assert r.status == 202
    for _ in range(100):
        state = json.loads(app.dispatch(
            "GET", f"/api/gallery/{row['outfit_id']}/preview", {}, b"").body)
        if str(state["preview_state"]).startswith("failed"):
            break
        time.sleep(0.01)
    assert "no Blender today" in state["preview_state"]
    # and a retry is allowed after a failure
    r = app.dispatch("POST", f"/api/gallery/{row['outfit_id']}/preview", {}, b"")
    assert r.status == 202


def test_outfit_artifacts_are_served_from_the_rows_own_folder(db, root, tmp_path):
    """Photo-built outfits live in their job's folder, not the gallery — their
    artifacts must still be served (and their delete must remove the right folder)."""
    job_folder = tmp_path / "jobs" / "j9" / "my-shirt"
    job_folder.mkdir(parents=True)
    (job_folder / "outfit.glb").write_bytes(b"glTF")
    (job_folder / "look_front.jpg").write_bytes(b"\xff\xd8x")
    db.upsert_outfit({"outfit_id": "my-shirt-j9", "name": "My shirt", "variant": "",
                      "category": "tops", "sex": "female", "age_group": "young_adults",
                      "min_age": 18, "max_age": 29, "simulation_wave": 1, "default_fabric": "cotton",
                      "view_coverage": "front_back", "built": 1, "status": "passed", "faults": [],
                      "folder": str(job_folder), "thumbnail": "look_front.jpg",
                      "preview": "outfit.glb", "pattern": None, "spec": {"name": "s", "pieces": []}})
    app = App(db, root, preview_builder=lambda _i: None)
    served = app.dispatch("GET", "/api/gallery/my-shirt-j9/artifacts/outfit.glb", {}, b"")
    assert served.status == 200
    rec = json.loads(app.dispatch("GET", "/api/gallery/my-shirt-j9", {}, b"").body)
    assert rec["preview_state"] == "ready" and "outfit.glb" in rec["artifacts"]
    r = app.dispatch("DELETE", "/api/gallery/my-shirt-j9", {}, b"")
    assert r.status == 200 and not job_folder.exists()


def test_register_built_reads_an_outfit_folder_back(db, root, tmp_path):
    """register_built turns one finished folder into its gallery row (outfit.json is
    the truth) — the shared path for catalogue builds, previews and photo builds."""
    from fitme.server.gallery import register_built

    folder = tmp_path / "gal" / "red-tee"
    folder.mkdir(parents=True)
    assert register_built(db, folder) is None      # nothing finished in there yet
    (folder / "outfit.json").write_text(json.dumps(
        {"outfit_id": "red-tee", "name": "Red tee", "category": "tops", "sex": "male",
         "age_group": "young_adults", "ages": [18, 29], "status": "passed",
         "spec": {"name": "red tee", "pieces": []}}))
    (folder / "look_1.jpg").write_bytes(b"\xff\xd8")
    (folder / "outfit.glb").write_bytes(b"glTF")
    assert register_built(db, folder) == "red-tee"
    row = db.outfit("red-tee")
    assert row["built"] == 1 and row["thumbnail"] == "look_1.jpg"
    assert row["preview"] == "outfit.glb" and row["folder"] == str(folder)


# ---------------------------------------------------------------- the permanent outputs history


def _fake_job(db, root, job_id, status="DONE", created=None):
    folder = root.job(job_id)
    folder.mkdir(parents=True, exist_ok=True)
    db.submit_job(job_id, "agent_workflow", {"name": job_id}, str(folder))
    db.mark_running(job_id)
    db.mark_done(job_id, 0 if status == "DONE" else 3)
    return folder


def test_every_output_stays_listed_beyond_a_hundred_jobs(db, root):
    """Owner, 24 Dec: previous outputs were overridden because the list read only the
    newest 100 jobs. /api/outputs walks ALL jobs — the oldest output is still there."""
    old = _fake_job(db, root, "job-oldest")
    (old / "output3.mp4").write_bytes(b"mp4")
    for i in range(120):
        _fake_job(db, root, f"job-{i:03d}")
    new = _fake_job(db, root, "job-newest")
    (new / "output2.glb").write_bytes(b"glb")
    app = App(db, root, preview_builder=lambda _i: None)
    rows = json.loads(app.dispatch("GET", "/api/outputs", {}, b"").body)
    files = [(r["job_id"], r["file"]) for r in rows]
    assert ("job-oldest", "output3.mp4") in files      # nothing fell off the list
    assert ("job-newest", "output2.glb") in files
    kinds = {r["kind"] for r in rows}
    assert kinds == {"walk", "fit"}
    assert rows[0]["job_id"] == "job-newest"           # newest first
    assert rows[0]["url"] == "/api/jobs/job-newest/artifacts/output2.glb"
    assert len(db.jobs(limit=None)) == 122             # no cap when asked honestly
    assert len(db.jobs()) == 100                       # the old default is unchanged


def test_outputs_include_a_fit_from_an_ondisk_job_folder_without_a_row(db, root):
    """The fitted Output 2 is a file in the job folder first: even when the
    registry row is missing, the fit (with its thumbnail) stays listed in
    Outputs, viewable and deletable (owner report, 2027-01-02)."""
    folder = root.job("agent-orphanfit")
    folder.mkdir(parents=True)
    (folder / "output2.glb").write_bytes(b"glTF")
    (folder / "thumbnail.jpg").write_bytes(b"\xff\xd8")
    app = App(db, root, preview_builder=lambda _i: None)
    rows = json.loads(app.dispatch("GET", "/api/outputs", {}, b"").body)
    fit = next((r for r in rows if r["job_id"] == "agent-orphanfit"), None)
    assert fit is not None and fit["kind"] == "fit"
    assert fit["thumbnail_url"] == "/api/jobs/agent-orphanfit/artifacts/thumbnail.jpg"
    served = app.dispatch("GET", "/api/jobs/agent-orphanfit/artifacts/output2.glb", {}, b"")
    assert served.status == 200
    deleted = app.dispatch("DELETE", "/api/jobs/agent-orphanfit/artifacts/output2.glb", {}, b"")
    assert deleted.status == 200 and not (folder / "output2.glb").exists()


def test_outputs_carry_garment_colour_fabric_and_avatar_meta(db, root):
    """Each output row says what garment, colour and avatar it used: the
    look the owner picked (palette + fabric) and the avatar from the job
    payload, with the outfit display name resolved from the registry."""
    db.upsert_outfit({
        "outfit_id": "young-adults-female-trousers", "name": "Young Adults Female Trousers",
        "variant": "", "category": "bottoms", "sex": "female", "age_group": "young_adults",
        "min_age": 18, "max_age": 29, "simulation_wave": 1, "default_fabric": "cotton",
        "view_coverage": "front_back", "built": 1, "status": "passed", "faults": [],
        "folder": None, "thumbnail": None, "preview": None, "pattern": None, "spec": None})
    folder = root.job("agent-metafit")
    folder.mkdir(parents=True)
    db.submit_job("agent-metafit", "agent_C",
                  {"workflow": "C", "avatar": "05fa16c09031",
                   "outfit": "young-adults-female-trousers-m",
                   "look": {"palette_id": "sage", "fabric": "linen"}}, str(folder))
    db.mark_done("agent-metafit", 0)
    (folder / "output2.glb").write_bytes(b"glTF")
    (folder / "thumbnail.jpg").write_bytes(b"\xff\xd8")
    app = App(db, root, preview_builder=lambda _i: None)
    rows = json.loads(app.dispatch("GET", "/api/outputs", {}, b"").body)
    fit = next(r for r in rows if r["job_id"] == "agent-metafit")
    assert fit["avatar_id"] == "05fa16c09031"
    assert fit["outfit_name"] == "Young Adults Female Trousers"
    assert fit["color_hex"] == "#9caf88" and fit["color_name"] == "Sage"
    assert fit["fabric"] == "linen" and fit["fabric_name"] == "Linen"
    assert fit["thumbnail_url"] == "/api/jobs/agent-metafit/artifacts/thumbnail.jpg"


def test_outputs_meta_falls_back_to_the_garment_spec(db, root):
    """With no owner look, the colour/fabric recorded on the garment spec
    itself is the provenance; a folder-path avatar reduces to its id."""
    folder = root.job("agent-specfit")
    folder.mkdir(parents=True)
    db.submit_job("agent-specfit", "agent_C",
                  {"workflow": "C", "avatar": "/data/avatars/abc999", "outfit": "x1",
                   "spec": {"pieces": [{"name": "Top", "fabric": "denim",
                                         "look": {"colour": "#123456"}}]}}, str(folder))
    db.mark_done("agent-specfit", 0)
    (folder / "output2.glb").write_bytes(b"glTF")
    app = App(db, root, preview_builder=lambda _i: None)
    rows = json.loads(app.dispatch("GET", "/api/outputs", {}, b"").body)
    fit = next(r for r in rows if r["job_id"] == "agent-specfit")
    assert fit["avatar_id"] == "abc999"
    assert fit["color_hex"] == "#123456" and fit["fabric"] == "denim"


def test_outputs_resolve_a_relative_job_folder(db, root):
    """Older registries stored relative folder paths: collection resolves
    them against the data root instead of missing the job's outputs."""
    folder = root.job("agent-relfit")
    folder.mkdir(parents=True)
    (folder / "output2.glb").write_bytes(b"glTF")
    db.submit_job("agent-relfit", "agent_C", {"workflow": "C"}, "jobs/agent-relfit")
    db.mark_done("agent-relfit", 0)
    app = App(db, root, preview_builder=lambda _i: None)
    rows = json.loads(app.dispatch("GET", "/api/outputs", {}, b"").body)
    assert ("agent-relfit", "output2.glb") in [(r["job_id"], r["file"]) for r in rows]


def test_outputs_include_built_outfits_in_job_subfolders(db, root):
    """Photo-built outfits land one folder down in the job — they must appear as
    outputs with their own picture, and be deletable folder and all."""
    folder = _fake_job(db, root, "job-photo")
    sub = folder / "blue-shirt"
    sub.mkdir()
    (sub / "outfit.json").write_text(json.dumps(
        {"outfit_id": "blue-shirt-abc123", "name": "Blue shirt"}))
    (sub / "outfit.glb").write_bytes(b"glTF")
    (sub / "look_front.jpg").write_bytes(b"\xff\xd8")
    app = App(db, root, preview_builder=lambda _i: None)
    rows = json.loads(app.dispatch("GET", "/api/outputs", {}, b"").body)
    outfit = next(r for r in rows if r["kind"] == "outfit")
    assert outfit["job_id"] == "job-photo"
    assert outfit["file"] == "blue-shirt/outfit.glb"
    assert outfit["thumbnail_url"] == "/api/jobs/job-photo/artifacts/blue-shirt/look_front.jpg"
    served = app.dispatch("GET", "/api/jobs/job-photo/artifacts/blue-shirt/outfit.glb", {}, b"")
    assert served.status == 200
    r = app.dispatch("DELETE", "/api/jobs/job-photo/artifacts/blue-shirt", {}, b"")
    assert r.status == 200 and not sub.exists()


def test_photo_builds_join_the_gallery_additively_with_unique_ids(db, root):
    """Owner, 24 Dec: building an outfit from a photo never replaces the previous
    build — each finished build becomes its own gallery outfit with its own id and
    folder, served from where it was built."""
    from fitme.server.gallery import register_job_outfits

    for job_id in ("agent-aaa111bbb", "agent-ccc222ddd"):
        folder = _fake_job(db, root, job_id)
        sub = folder / "my-shirt"
        sub.mkdir()
        (sub / "outfit.json").write_text(json.dumps(
            {"outfit_id": "my-shirt", "name": "My shirt", "category": "tops",
             "sex": "female", "age_group": "young_adults", "ages": [18, 29],
             "status": "passed", "spec": {"name": "my shirt", "pieces": []}}))
        (sub / "outfit.glb").write_bytes(b"glTF")
        (sub / "look_front.jpg").write_bytes(b"\xff\xd8")
        made = register_job_outfits(db, job_id, folder)
        assert len(made) == 1
    rows = [r for r in db.gallery() if r["name"] == "My shirt"]
    assert len(rows) == 2                              # both builds, nothing replaced
    assert rows[0]["outfit_id"] != rows[1]["outfit_id"]
    assert {r["outfit_id"] for r in rows} == {"my-shirt-111bbb", "my-shirt-222ddd"}
    app = App(db, root, preview_builder=lambda _i: None)
    for r in rows:
        served = app.dispatch(
            "GET", f"/api/gallery/{r['outfit_id']}/artifacts/outfit.glb", {}, b"")
        assert served.status == 200
        assert r["built"] == 1 and r["thumbnail"] == "look_front.jpg"


def test_a_finished_agent_job_registers_its_outfit_in_the_gallery(db, root):
    """The registration is wired into the agent's own serve path: when a workflow B
    run finishes, its built outfit is already a gallery outfit."""
    import fitme.agent.machine as machine

    folder = root.job("agent-run1")
    folder.mkdir(parents=True, exist_ok=True)

    def fake_run_photo(request):
        # graph-default serve(): workflow B's stage runner is the seam now
        sub = Path(request["out"]) / "tee"
        sub.mkdir(parents=True, exist_ok=True)
        (sub / "outfit.json").write_text(json.dumps(
            {"outfit_id": "tee", "name": "Tee", "status": "passed",
             "spec": {"name": "tee", "pieces": []}}))
        (sub / "outfit.glb").write_bytes(b"glTF")
        return {"outcome": "fitted", "faults": [], "seconds": 1.0}

    db.submit_job("agent-run1", "agent_workflow", {"front": "x.jpg"}, str(folder))
    db.mark_running("agent-run1")
    orig_run = machine.run_photo
    machine.run_photo = fake_run_photo
    try:
        machine.serve(db, {"workflow": "B", "front": "x.jpg"}, "agent-run1", str(folder))
    finally:
        machine.run_photo = orig_run
    assert db.job("agent-run1")["status"] == "DONE"
    rows = [r for r in db.gallery() if r["outfit_id"].startswith("tee-")]
    assert len(rows) == 1 and rows[0]["built"] == 1


# ---------------------------------------------------------------- sprint 15: the five-step pipeline log

def _get(app, path):
    r = app.dispatch("GET", path, {}, b"")
    return r.status, json.loads(r.body)


def _fake_c_job(root, db):
    """A finished workflow-C job folder with agent log + stage checks, as the agent
    really writes them."""
    folder = root.job("logjob0001")
    (folder / "fit_plan").mkdir(parents=True, exist_ok=True)
    (folder / "walk_bake" / "cache").mkdir(parents=True, exist_ok=True)
    (folder / "walk_render").mkdir(parents=True, exist_ok=True)
    (folder / "fit_plan" / "fit_plan.json").write_text(json.dumps({"mode": "auto_size_tier"}))
    (folder / "walk_bake" / "cache" / "looks.json").write_text("{}")
    (folder / "output3.mp4").write_bytes(b"\x00\x00\x00\x18ftyp")
    (folder / "agent_log.json").write_text(json.dumps({
        "outcome": "fitted", "seconds": 93.4,
        "stages": [
            {"stage": "fit_outfit", "attempts": [
                {"attempt": 1, "passed": False, "faults": ["too tight at the chest — adding room"]},
                {"attempt": 2, "passed": True, "faults": []}],
             "passed": True, "outcome": "fitted", "seconds": 31.2, "faults": []},
            {"stage": "walk_bake", "attempts": [{"attempt": 1, "passed": True, "faults": []}],
             "passed": True, "outcome": "done", "seconds": 40.1, "faults": []},
            {"stage": "walk_render", "attempts": [{"attempt": 1, "passed": True, "faults": []}],
             "passed": True, "outcome": "done", "seconds": 22.1, "faults": []}]}))
    (folder / "walk_bake" / "check.json").write_text(json.dumps({
        "baked": {"stage_seconds": 40.1, "frames": 422, "fps": 24.0, "cache": "cache"},
        "cut": {"source": "fit", "mode": "auto_size_tier", "extra_ease_cm": {}},
        "walk_type": {"type_id": "walk_female_young_adults", "reused": True},
        "cloth": [{"piece": "top_front", "stretch_p95": 1.08, "measured": True}],
        "faults": []}))
    (folder / "walk_render" / "check.json").write_text(json.dumps({
        "stage": {"stage_id": "white_cyclorama", "name": "Minimalist White Cyclorama Stage",
                  "reused": True},
        "frames": 211, "fps": 12, "seconds": 15.0, "seconds_taken": 22.1,
        "video": "output3.mp4", "faults": []}))
    payload = {"workflow": "C", "avatar": str(root.root / "avatars" / "ada-25"),
               "outfit": "shirt-classic", "name": "Classic Shirt", "video": True, "seconds": 15}
    db.submit_job("logjob0001", "agent_workflow", payload, str(folder))
    db.mark_running("logjob0001")
    db.mark_done("logjob0001", 0, "")


def test_job_log_five_steps_times_sources_and_errors(db, root):
    """The Jobs-tab pipeline log (owner, 24 Dec): five steps, each with its processing
    time, every sub-step tagged created or used-cached, and errors in every step."""
    _fake_c_job(root, db)
    app = App(db, root, preview_builder=lambda _i: None)
    status, log = _get(app, "/api/jobs/logjob0001/log")
    assert status == 200
    assert log["workflow"] == "C" and log["status"] == "DONE" and log["seconds"] == 93.4
    assert [s["key"] for s in log["steps"]] == \
        ["avatar", "outfit", "fit", "walk_bake", "walk_render"]
    by = {s["key"]: s for s in log["steps"]}

    # step 1 + 2: read from the caches — marked cached, no processing time
    assert by["avatar"]["status"] == "cached" and by["avatar"]["seconds"] == 0.0
    assert by["avatar"]["items"][0]["source"] == "cached"
    assert by["outfit"]["status"] == "cached"
    assert "Classic Shirt" in by["outfit"]["items"][0]["label"]

    # step 3: created, timed, the self-repair attempt listed, its error on record
    assert by["fit"]["status"] == "done" and by["fit"]["seconds"] == 31.2
    sources = [i["source"] for i in by["fit"]["items"]]
    assert "created" in sources and "cached" in sources
    assert any("fit plan saved" in i["label"] for i in by["fit"]["items"])
    assert not by["fit"]["errors"]
    assert any("too tight at the chest" in e for e in by["fit"]["attempt_history"][0]["faults"])

    # step 4: walk style + fit-plan cut are cached; the simulation is created + timed
    assert by["walk_bake"]["status"] == "done" and by["walk_bake"]["seconds"] == 40.1
    items = by["walk_bake"]["items"]
    assert any(i["label"] == "walk style 'walk_female_young_adults'" and i["source"] == "cached"
               for i in items)
    assert any(i["source"] == "cached" and "fit plan reused" in i["label"] for i in items)
    assert any("422 frames" in i["label"] and i["seconds"] == 40.1 for i in items)
    assert any("no tears" in i["label"] for i in items)

    # step 5: the stage is reused, the frames are created and timed, the video exists
    assert by["walk_render"]["status"] == "done" and by["walk_render"]["seconds"] == 22.1
    assert any("White Cyclorama" in i["label"] and i["source"] == "cached"
               for i in by["walk_render"]["items"])
    assert any("211 video frames" in i["label"] and i["source"] == "created"
               for i in by["walk_render"]["items"])
    assert any("output3.mp4" in i["label"] for i in by["walk_render"]["items"])

    # the flattened error list names the step each error came from
    assert not any("step 3" in e and "too tight" in e for e in log["errors"])


def test_job_log_running_job_lights_the_current_step(db, root):
    folder = root.job("runlog0001")
    payload = {"workflow": "C", "avatar": str(root.root / "avatars" / "ada-25"),
               "outfit": "shirt-classic", "video": True}
    db.submit_job("runlog0001", "agent_workflow", payload, str(folder))
    db.mark_running("runlog0001")
    db.add_event("runlog0001", "RUNNING", "stage fit_outfit attempt 1")
    app = App(db, root, preview_builder=lambda _i: None)
    status, log = _get(app, "/api/jobs/runlog0001/log")
    assert status == 200
    by = {s["key"]: s for s in log["steps"]}
    assert log["status"] == "RUNNING"
    assert by["avatar"]["status"] == "cached" and by["outfit"]["status"] == "cached"
    assert by["fit"]["status"] == "running" and "fit_outfit" in by["fit"]["detail"]
    assert by["walk_bake"]["status"] == "pending"
    assert by["walk_render"]["status"] == "pending"


def test_job_log_queue_job_and_missing_job(db, root):
    folder = root.job("queuelog01")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "check.json").write_text(json.dumps({"seconds": 4.2, "frames": 240,
                                                   "faults": []}))
    db.submit_job("queuelog01", "avatar_build", {"schema_version": "1.0"}, str(folder))
    db.mark_running("queuelog01")
    db.mark_done("queuelog01", 0, "")
    app = App(db, root, preview_builder=lambda _i: None)
    status, log = _get(app, "/api/jobs/queuelog01/log")
    assert status == 200
    by = {s["key"]: s for s in log["steps"]}
    assert by["avatar"]["status"] == "done" and by["avatar"]["seconds"] == 4.2
    assert by["outfit"]["status"] == "skipped"   # not part of this run
    assert by["walk_render"]["status"] == "skipped"

    status, _ = _get(app, "/api/jobs/nosuchjob/log")
    assert status == 404


# ------------------------------------------- sprint 16: the reference ramp walks (Dress.abc)

def test_reference_walks_are_cached_out_of_the_box_and_served(db, root):
    """The six ramp walks replicated from the owner's Dress.abc (24 Dec) ship built:
    catalogue listing, cached record, animated GLB served over HTTP."""
    app = App(db, root, preview_builder=lambda _i: None)
    status, walks = _get(app, "/api/walks")
    assert status == 200 and len(walks) == 14          # the owner's eight + six references
    refs = [w for w in walks if w.get("reference")]
    assert len(refs) == 6 and all(w["built"] for w in refs)
    assert {w["type_id"] for w in refs} == {
        "ref_kid_female", "ref_kid_male", "ref_teen_female", "ref_teen_male",
        "ref_adult_female", "ref_adult_male"}
    assert all("Dress.abc" in (w.get("source") or "") for w in refs)

    # the animated GLB and the preview are copied into the data root and served
    served = app.dispatch("GET", "/api/walks/ref_adult_female/artifacts/ramp_walk.glb", {}, b"")
    assert served.status == 200 and served.body[:4] == b"glTF"
    thumb = app.dispatch("GET", "/api/walks/ref_kid_male/artifacts/preview.png", {}, b"")
    assert thumb.status == 200 and thumb.body[:4] == b"\x89PNG"

    # the cached record carries the measured replication numbers
    rec = json.loads(app.dispatch(
        "GET", "/api/walks/ref_adult_female", {}, b"").body)
    assert rec.get("reference") is True
    ref = rec["reference_record"]
    assert ref["measured"]["cadence_spm"] == 111.0
    assert ref["generated"]["frames"] == 250 and ref["generated"]["fps"] == 24
    assert abs(ref["generated"]["turn_degrees"] - 180.0) < 10.0

    # building a reference walk again just returns the shipped record
    r = app.dispatch("POST", "/api/walks/ref_teen_male/build", {}, b"")
    assert r.status == 200
    assert json.loads(r.body)["type_id"] == "ref_teen_male"


def test_reference_walk_player_replays_the_measured_walk():
    """The route player itself (pure numpy): the measured walk replayed frame for frame
    on a mannequin — start at the mark, 250 frames, the full pivot turn, real cadence."""
    import numpy as np
    from fitme.body.reference import MEASURED, ReferenceWalk, reference_measurements
    from fitme.body.sizes import mannequin

    m = reference_measurements()
    assert m["cadence_spm"] == 111.0 and m["frames"] == 250 and m["source"] == "uploads/Dress.abc"
    assert abs(m["bob_share"] - 31.0 / 1311.0) < 1e-9

    body = mannequin("kids", "female", "M")
    walk = ReferenceWalk(body, "ref_kid_female")
    assert walk.frames == 250 and walk.duration > 10.3
    pose, root = walk.pose(0.0)
    assert abs(root[0]) < 0.05 and abs(root[1]) < 0.05      # starts on the mark
    ys = [walk.pose(f / 24.0)[1][1] for f in range(0, 250, 20)]
    assert min(ys) < -2.5                                   # walks out down the ramp
    assert ys[-1] > min(ys) + 0.5                           # and comes back
    yaw = np.degrees(walk.yaw)
    assert float(yaw.max() - yaw.min()) > 170.0             # the full pivot turn
    assert walk.cadence_spm > 100.0                         # quick kid cadence

    summary = walk.summary()
    assert summary["source"] == "uploads/Dress.abc"
    assert summary["replication"]["ramp_length_m"] > 2.0


def test_reference_cloth_profile_comes_from_the_base_category(db, root):
    from fitme.rampwalk import cloth_profile
    p = cloth_profile("ref_kid_male")
    assert p.get("mass") == 1.05            # the kids-boy cloth profile, inherited
    assert cloth_profile("ref_adult_female").get("mass") == 1.00


# --------------------------------- sprint 17: the tear story — repair wired, caught early, told honestly

def test_worker_folds_code_3_as_review_not_broke(tmp_path):
    """The crossed wire that broke the user's job (24 Dec): a walk template that
    finishes with faults exits 3 — that is a completed run for review, never a break,
    so the agent's automatic ease repair can actually fire."""
    from fitme.worker import fold_report

    check_file = tmp_path / "check.json"
    check_file.write_text(json.dumps(
        {"faults": ["the cloth tore in the walk: 01 Jacket stretched far past its cut"]}))
    code, check, status, faults = fold_report(3, "", "walk_bake", check_file)
    assert code == 3 and status == "needs_review" and "tore" in faults[0]
    # a clean run with faults in the check is a review too, exactly as before
    code, check, status, faults = fold_report(0, "", "walk_bake", check_file)
    assert status == "needs_review"
    # a genuine crash stays a break, and so does a missing check file
    assert fold_report(1, "boom", "walk_bake", check_file)[2] == "broke"
    assert fold_report(3, "", "walk_bake", tmp_path / "gone.json")[2] == "broke"


def test_tear_early_abort_needs_two_torn_checkpoints():
    from fitme.garment.check import should_abort_tearing

    assert should_abort_tearing([["01 Jacket"], ["01 Jacket"]]) is True
    assert should_abort_tearing([[], ["01 Jacket"]]) is False        # could be a spike
    assert should_abort_tearing([["01 Jacket"], []]) is False
    assert should_abort_tearing([["x"]], needed=2) is False


def test_swing_tear_at_the_fit_is_repaired_with_extra_room():
    """The walk-swing test's verdict: caught at the fit, repaired with +2 cm of room,
    and only a genuinely wrong-sized garment reaches a person."""
    from fitme.agent.machine import EASE_BOOST_CEIL_CM, qc_fit

    fault = ("fits standing, but the walk's arm swing would tear it: 01 Jacket stretch "
             "far past the cut — the garment is too tight for this avatar's walk; add "
             "room (ease) in the Fit tab or choose a looser fit")
    report = {"outcome": "needs_review", "faults": [fault],
              "check": {"ease_boost_cm_used": 0.0}}
    verdict = qc_fit(report)
    assert verdict["passed"] is False and verdict["repairable"] is True
    assert verdict["repair"] == {"ease_boost_cm": 2.0}
    assert any("swing" in f for f in verdict["faults"])
    # room maxed out: the plain story goes to a person, no endless retries
    report["check"]["ease_boost_cm_used"] = EASE_BOOST_CEIL_CM
    verdict = qc_fit(report)
    assert verdict["passed"] is False and verdict["repairable"] is False


def test_torn_bake_now_gets_the_ease_repair_it_was_denied():
    """qc_walk_bake's designed repair (+2 cm room) was dead code while torn bakes were
    mislabelled 'broke' — now outcome needs_review reaches it."""
    from fitme.agent.machine import qc_walk_bake

    torn_fault = "the cloth tore in the walk: 01 Jacket stretched far past its cut"
    report = {"outcome": "needs_review", "faults": [torn_fault],
              "sim": {}, "check": {"ease_boost_cm_used": 0.0,
                                   "cloth": [{"piece": "01 Jacket", "stretch_p95": 1.71,
                                              "stretch_median": 1.15, "measured": True}]}}
    verdict = qc_walk_bake(report)
    assert verdict["repairable"] is True
    assert verdict["repair"] == {"ease_boost_cm": 2.0}


def test_a_torn_bake_ends_needs_review_never_broke(db, root, monkeypatch):
    """serve(): whatever the exit code claimed, a torn garment ends amber (needs
    review) with its plain advice — never a red BROKE."""
    import fitme.agent.machine as machine

    folder = root.job("tornjob001")
    folder.mkdir(parents=True, exist_ok=True)
    torn = "the cloth tore in the walk: 01 Jacket stretched far past its cut"

    # serve() now fails fast on an avatar whose body exists nowhere, so the
    # placeholder avatar needs a real (if token) body to reach the fit stage.
    avatar_folder = root.avatar("a")
    avatar_folder.mkdir(parents=True, exist_ok=True)
    (avatar_folder / "body.npz").write_bytes(b"body")
    db.add_avatar("a", None, "female", 25, 162, {}, str(avatar_folder))
    db.submit_job("tornjob001", "agent_workflow", {"workflow": "C", "avatar": "a",
                                                   "outfit": "jacket"}, str(folder))
    db.mark_running("tornjob001")
    # graph-default serve(): patch the fit runner (garment.fit's tool seam)
    orig_run = machine.run_fit
    machine.run_fit = lambda req: {
        "outcome": "broke", "faults": [torn], "seconds": 1.0,
        "check": {"cloth": [{"piece": "01 Jacket", "stretch_p95": 1.71,
                            "stretch_median": 1.15, "measured": True}]}}
    try:
        machine.serve(db, {"workflow": "C", "avatar": "a", "outfit": "jacket"},
                      "tornjob001", str(folder))
    finally:
        machine.run_fit = orig_run
    assert db.job("tornjob001")["status"] == "NEEDS_REVIEW"


def test_job_log_tells_the_tear_story_in_plain_words(db, root):
    """The pipeline log shows the whole story: where the tear was caught, the room
    added, and every repair in words the owner reads (24 Dec: 'the job log shows it all')."""
    folder = root.job("logjob00001")
    (folder / "walk_bake").mkdir(parents=True, exist_ok=True)
    (folder / "check.json").write_text(json.dumps({
        "swing": {"torn": ["01 Jacket"], "seconds": 21.5},
        "ease_boost_cm_used": 2.0}))
    (folder / "walk_bake" / "check.json").write_text(json.dumps({
        "torn_aborted_at": 97,
        "ease_boost_cm_used": 2.0,
        "faults": ["the cloth tore in the walk: 01 Jacket stretched far past its cut"],
        "baked": {"frames": 422, "complete": False, "stage_seconds": 66.5,
                  "torn_early": True, "attempts": []}}))
    (folder / "agent_log.json").write_text(json.dumps({
        "workflow": "C",
        "stages": [
            {"stage": "fit_outfit", "outcome": "fitted", "passed": True, "attempts": [
                {"attempt": 1, "outcome": "needs_review", "seconds": 90.0,
                 "faults": ["fits standing, but the walk's arm swing would tear it"],
                 "repair": {"ease_boost_cm": 2.0}},
                {"attempt": 2, "outcome": "fitted", "seconds": 95.0, "faults": [],
                 "repair": {}}]},
            {"stage": "walk_bake", "outcome": "needs_review", "passed": False,
             "attempts": [
                {"attempt": 1, "outcome": "needs_review", "seconds": 66.5,
                 "faults": ["the cloth tore in the walk: 01 Jacket"],
                 "repair": {"ease_boost_cm": 2.0}}]}]}))
    # the fixture simulates a run that baked (and tore) — the bake is
    # opt-in since 2027-01-01, so the request carries bake=True for the
    # joblog to include the walk_bake step this test asserts on.
    db.submit_job("logjob00001", "agent_workflow", {"workflow": "C", "avatar": "a",
                                                    "outfit": "jacket", "bake": True,
                                                    "walk_type": "confident"}, str(folder))
    db.mark_running("logjob00001")
    db.mark_done("logjob00001", 3, "the cloth tore in the walk")
    app = App(db, root, preview_builder=lambda _i: None)
    status, log = _get(app, "/api/jobs/logjob00001/log")
    assert status == 200
    text = json.dumps(log, ensure_ascii=False)
    assert "tear caught at frame 97 of 422" in text
    assert "extra room added before baking: 2 cm" in text
    assert "added 2 cm room and retried" in text
    assert "walk swing tested — would tear at 01 Jacket" in text


def _pattern_gate_log(db, root, report):
    """A finished workflow-C job whose folder carries a fashion-gate report
    (fashion_check.json), fetched through the real /log endpoint."""
    _fake_c_job(root, db)
    folder = root.job("logjob0001")
    (folder / "fashion_check.json").write_text(json.dumps(report))
    app = App(db, root, preview_builder=lambda _i: None)
    status, log = _get(app, "/api/jobs/logjob0001/log")
    assert status == 200
    return folder, log


def test_job_log_reports_edna_pattern_approval(db, root):
    _, log = _pattern_gate_log(db, root, {
        "outcome": "published", "published": True, "category": "shirt", "faults": [],
        "edna_approval": {"pipeline_stage": 2, "called": True, "verdict": "validated",
                          "summary": "geometry and measurements match this shirt", "ms": 900}})
    step2 = log["steps"][1]
    assert any("Edna approved this pattern" in i["label"] for i in step2["items"])
    assert not any("2D pattern" in e for e in step2["errors"])
    assert not any("PATTERN_EDNA" in r for r in log["recommendations"])
    # the gate report is a stage-2 artifact in the pipeline guide too
    assert "fashion_check.json" in log["stage_guide"][1]["artifacts"]


def test_job_log_edna_unavailable_gives_the_fast_fix(db, root):
    _, log = _pattern_gate_log(db, root, {
        "outcome": "held", "published": False, "category": "shirt",
        "faults": [{"role": "edna_approval", "check": "edna_approval_unavailable",
                    "message": "Edna has not approved this 2D pattern", "guidance": "x"}],
        "edna_approval": {"pipeline_stage": 2, "called": False, "verdict": "unavailable",
                          "summary": "Edna fashion designer unreachable", "ms": 0}})
    step2 = log["steps"][1]
    assert step2["status"] == "review"
    assert any("has NOT approved" in e for e in step2["errors"])
    # reaches the copied log's top-level errors with its step prefix
    assert any("step 2" in e and "NOT approved" in e for e in log["errors"])
    recs = "\n".join(log["recommendations"])
    assert "FITME_PATTERN_EDNA_APPROVAL=0" in recs and "FITME_LLM_URL" in recs


def test_job_log_edna_concerns_quote_edna_and_point_at_the_evidence(db, root):
    _, log = _pattern_gate_log(db, root, {
        "outcome": "held", "published": False, "category": "shirt", "faults": [],
        "edna_approval": {"pipeline_stage": 2, "called": True, "verdict": "concerns",
                          "summary": "sleeve ease is at its upper edge", "ms": 800}})
    assert any("Edna concerns this pattern" in e and "sleeve ease" in e
               for e in log["steps"][1]["errors"])
    assert any("fashion_check.json" in r for r in log["recommendations"])


def test_job_log_deterministic_pattern_hold_lists_the_faults(db, root):
    _, log = _pattern_gate_log(db, root, {
        "outcome": "held", "published": False, "category": "shirt",
        "faults": [{"role": "pattern_maker", "check": "seam_allowance",
                    "message": "Front: seam allowance 2 mm is below the 6 mm cutting minimum",
                    "guidance": "Give Front at least 10 mm seam allowance."}],
        "edna_approval": {"pipeline_stage": 2, "called": False, "verdict": "skipped",
                          "summary": "deterministic fashion gate held this pattern; "
                                     "Edna approval not requested", "ms": 0}})
    errors = log["steps"][1]["errors"]
    assert any("pattern_maker/seam_allowance" in e and "seam allowance 2 mm" in e for e in errors)
    assert any("fashion_check.json" in r for r in log["recommendations"])


def test_job_log_legacy_pattern_gate_has_no_approval_to_claim(db, root):
    _, log = _pattern_gate_log(db, root, {
        "outcome": "published", "published": True, "category": "shirt", "faults": []})
    assert any("not recorded" in i["label"] for i in log["steps"][1]["items"])


def test_pipeline_projection_surfaces_the_pattern_gate_approval(db, root):
    from fitme.pipeline_docs.pipeline import build_pipeline

    folder, _ = _pattern_gate_log(db, root, {
        "outcome": "published", "published": True, "category": "shirt", "faults": [],
        "edna_approval": {"pipeline_stage": 2, "called": True, "verdict": "validated",
                          "summary": "geometry and measurements match this shirt", "ms": 900}})
    pipe = build_pipeline(db.job("logjob0001"), folder, [])
    stage2 = pipe["stages"][1]
    assert stage2["edna_validation"]["status"] == "VALIDATED"
    assert stage2["edna_validation"]["machine_stage"] == "fashion_gate"
    assert stage2["edna_validation"]["edna_called"] is True


def test_job_log_includes_eleven_stage_guide_without_inventing_status(db, root):
    _fake_c_job(root, db)
    status, log = _get(App(db, root, preview_builder=lambda _i: None), '/api/jobs/logjob0001/log')
    assert status == 200
    stages = log['stage_guide']
    assert [s['n'] for s in stages] == list(range(1, 12))
    assert [s['title'] for s in stages] == [
        'Avatar & Sizing Setup', '2D Pattern Drafting', 'Arrangement & Placement',
        'Virtual Sewing', 'Fabric & Physics Assignment', 'Simulation & Draping',
        'Layering & Internal Structure', 'Trims & Hardware', 'Fit & Stress Inspection',
        'Colorways & Rendering', 'Export & Packaging',
    ]
    assert all(s['input'] and s['output'] and 'status' not in s for s in stages)
    assert [s['key'] for s in log['steps']] == ['avatar', 'outfit', 'fit', 'walk_bake', 'walk_render']
def test_pipeline_progress_shows_only_observed_activity_and_existing_artifacts(db, root):
    _fake_c_job(root, db)
    status, log = _get(App(db, root, preview_builder=lambda _i: None), '/api/jobs/logjob0001/log')
    assert status == 200
    stages = log['stage_guide']
    assert stages[0]['activity']['title'] == 'Avatar'
    assert stages[1]['activity'] is None
    assert stages[5]['activity']['title'] == 'Fit outfit on avatar'
    assert 'Outfit: shirt-classic' in stages[5]['actual_inputs']
    assert stages[5]['artifacts'] == []  # not promised by a finished fit record
    assert stages[9]['artifacts'] == ['output3.mp4']
    assert stages[10]['artifacts'] == ['output3.mp4']
    assert all('status' not in stage for stage in stages)


def test_pipeline_progress_updates_from_running_to_completed(tmp_path):
    from fitme.server.pipeline_guide import stage_progress
    steps = [{'key': 'avatar', 'title': 'Avatar', 'status': 'running', 'detail': 'building'}]
    running = stage_progress(steps, {'height': 170}, tmp_path)
    assert running[0]['activity']['status'] == 'running'
    assert running[0]['actual_inputs'] == ['Height: 170']
    assert running[0]['artifacts'] == []
    assert running[3]['activity'] is None
    (tmp_path / 'avatar.glb').write_bytes(b'actual file')
    steps[0]['status'] = 'done'
    completed = stage_progress(steps, {'height': 170}, tmp_path)
    assert completed[0]['activity']['status'] == 'done'
    assert completed[0]['artifacts'] == ['avatar.glb']
    assert completed[3]['activity'] is None


def test_pipeline_operation_events_and_preview_files(db, root):
    from fitme.pipeline_events import record
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    events = folder / 'pipeline_events.jsonl'
    record(events, 'garment_settle', 'running', 'settling cloth')
    record(events, 'procedural_pattern_preview', 'done', 'mesh-derived visualization')
    (folder / 'pattern.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')
    (folder / 'fit_reconciliation_report.json').write_text('{}')
    (folder / 'thumbnail.jpg').write_bytes(b'jpeg')
    status, log = _get(App(db, root, preview_builder=lambda _i: None), '/api/jobs/logjob0001/log')
    assert status == 200
    stages = {stage['key']: stage for stage in log['stage_guide']}
    assert stages['simulation']['activity']['title'] == 'Garment settling'
    assert stages['simulation']['activity']['status'] == 'interrupted'  # job already finished
    assert stages['pattern_drafting']['activity']['status'] == 'done'  # visualization, not stage completion
    assert stages['pattern_drafting']['artifacts'] == ['pattern.svg']
    assert stages['fit_inspection']['artifacts'] == ['fit_reconciliation_report.json']
    assert stages['rendering']['artifacts'] == ['thumbnail.jpg', 'output3.mp4']
    assert stages['sewing']['activity'] is None
    assert 'status' not in stages['pattern_drafting']


def test_pipeline_events_tolerate_partial_and_invalid_lines(tmp_path):
    from fitme.pipeline_events import read, record
    path = tmp_path / 'events.jsonl'
    record(path, 'garment_settle', 'running', 'started')
    with path.open('a') as stream:
        stream.write('{"operation":[] ,"status":"done"}\nnot json\n')
    record(path, 'garment_settle', 'done', 'finished')
    with path.open('a') as stream:
        stream.write('{"operation":')
    assert read(path) == {'garment_settle': {'status': 'done', 'detail': 'finished'}}


def test_live_walk_progress_reaches_related_stage(db, root):
    from fitme.server.joblog import build_job_log
    folder = root.job('livewalk0001')
    folder.mkdir(parents=True, exist_ok=True)
    job = {'job_id': 'livewalk0001', 'status': 'RUNNING', 'template': 'agent_workflow',
           'payload': {'workflow': 'C', 'avatar': 'ada', 'outfit': 'dress', 'video': True}}
    events = [{'status': 'RUNNING', 'detail': 'stage walk_bake attempt 1'},
              {'status': 'PROGRESS', 'detail': 'stage walk_bake simulated frame 25 of 100'}]
    log = build_job_log(job, folder, events)
    stage = log['stage_guide'][5]
    assert stage['activity']['title'] == 'Bake the walk cloth'
    assert stage['activity']['status'] == 'running'
    assert 'frame 25 of 100' in stage['activity']['detail']


def test_pipeline_groups_all_coarse_operations_without_losing_details(db, root):
    _fake_c_job(root, db)
    _, log = _get(App(db, root, preview_builder=lambda _i: None), '/api/jobs/logjob0001/log')
    grouped = [op for stage in log['stage_guide'] for op in stage['operations']]
    assert {op['key'] for op in grouped} == {step['key'] for step in log['steps']}
    for step in log['steps']:
        assert next(op for op in grouped if op['key'] == step['key']) == step
    assert all('status' not in stage for stage in log['stage_guide'])


def test_enterprise_pipeline_endpoint_maps_real_files_without_fabrication(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    for name in ('pattern.svg', 'output2.glb', 'thumbnail.jpg', 'fit_reconciliation_report.json'):
        (folder / name).write_text('{}')
    app = App(db, root, preview_builder=lambda _i: None)
    status, result = _get(app, '/api/jobs/logjob0001/pipeline')
    assert status == 200 and result['overall_status'] == 'COMPLETED'
    assert len(result['stages']) == 12
    assert result['stages'][1]['is_draft'] is True
    assert '2D pattern generated' in result['stages'][1]['warnings'][0]
    # the recorded pattern.svg surfaces as the generated 2D pattern, not the raw file
    assert all(c['id'] != 'pattern.svg' for c in result['stages'][1]['tailor_deliverables'])
    def _ids(stage, role='user_deliverables'):
        return {c['id'] for c in result['stages'][stage][role] if 'id' in c}
    assert 'output2.glb' in _ids(5)
    assert 'fit_reconciliation_report.json' in _ids(8)
    assert 'thumbnail.jpg' in _ids(9)
    assert 'output3.mp4' in _ids(11)
    assert not any(d['type'] == 'mtn' for d in result['stages'][11]['tailor_deliverables'])
    assert result['stages'][2]['status'] == 'NOT RECORDED'
    assert app.dispatch('POST', '/api/jobs/logjob0001/pipeline', {}, b'').status == 405


def test_pipeline_live_walk_and_uncertain_status(tmp_path):
    from fitme.server.pipeline import build_pipeline
    job = {'job_id':'livejob', 'status':'RUNNING', 'template':'agent_workflow',
           'payload':{'workflow':'C','avatar':'avatar1','outfit':'shirt','video':True}}
    events = [{'status':'RUNNING','detail':'stage walk_bake attempt 1'},
              {'status':'PROGRESS','detail':'stage walk_bake walk_bake: 5 files written'}]
    pipeline = build_pipeline(job, tmp_path, events)
    assert pipeline['active_stage'] == 6
    assert pipeline['stages'][5]['status'] == 'RUNNING'
    assert pipeline['stages'][5]['metrics']['files_written'] == 5
    assert pipeline['stages'][3]['status'] == 'NOT RECORDED'
    job['status'] = 'NEEDS_REVIEW'
    assert build_pipeline(job, tmp_path, events)['source_status'] == 'NEEDS_REVIEW'


def test_pipeline_serves_shared_dashboard_assets(db, root):
    app = App(db, root, preview_builder=lambda _i: None)
    # Retired with client/ (consolidation): the dashboard assets now live
    # in the avatar-ui SPA; the old paths redirect into the shell.
    for path in ('/app/plm-dashboard.js', '/app/plm-dashboard.css'):
        response = app.dispatch('GET', path, {}, b'')
        assert response.status == 302


def test_stage_two_and_three_options_follow_actual_files(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'pattern.svg').write_text('<svg/>')
    (folder / 'arrangement_map.glb').write_bytes(b'glTF')
    (folder / 'tailor_drafting_spec.pdf').write_bytes(b'%PDF-1.4\n%%EOF')
    app = App(db, root, preview_builder=lambda _i: None)
    _, data = _get(app, '/api/jobs/logjob0001/pipeline')
    drafting, arrangement = data['stages'][1:3]
    assert any(d['id'] == 'pattern.svg' and d['warning'] for d in drafting['user_deliverables'])
    assert any(d['id'] == 'tailor_drafting_spec.pdf' for d in drafting['tailor_deliverables'])
    assert any(d['id'] == 'grading_rule_base.dxf' and d['status'] == 'NOT AVAILABLE' and 'url' not in d for d in drafting['tailor_options'])
    assert any(d['id'] == 'arrangement_map.glb' for d in arrangement['user_deliverables'])
    assert any(d['id'] == 'placement_grid.png' and d['status'] == 'NOT AVAILABLE' for d in arrangement['user_options'])
    assert any(d['id'] == 'construction_stitch_spec.pdf' and d.get('upload_url') for d in arrangement['tailor_options'])
    assert arrangement['status'] == 'PENDING'


def test_stage_three_construction_spec_upload_is_limited_and_not_overwritten(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    app = App(db, root, preview_builder=lambda _i: None)
    path = '/api/jobs/logjob0001/pipeline/attachments/construction-spec'
    assert app.dispatch('GET', path, {}, b'').status == 405
    assert app.dispatch('POST', path, {}, b'not a PDF').status == 400
    assert not (folder / 'construction_stitch_spec.pdf').exists()
    pdf = b'%PDF-1.4\nfirst\n%%EOF'
    assert app.dispatch('POST', path, {}, pdf).status == 201
    assert app.dispatch('POST', path, {}, b'%PDF-1.4\nsecond').status == 409
    assert (folder / 'construction_stitch_spec.pdf').read_bytes() == pdf
    assert not list(folder.glob('.construction-spec-*'))
    _, data = _get(app, '/api/jobs/logjob0001/pipeline')
    stage = data['stages'][2]
    attachment = next(d for d in stage['tailor_deliverables'] if d['id'] == 'construction_stitch_spec.pdf')
    assert attachment['warning_title'] == 'NOT VALIDATED'
    assert 'not verified or used' in attachment['warning']
    assert not any(o['id'] == 'construction_stitch_spec.pdf' for o in stage['tailor_options'])
    assert stage['status'] == 'PENDING'
    response = app.dispatch('GET', attachment['url'], {}, b'')
    assert response.status == 200 and response.ctype == 'application/pdf' and response.body == pdf


def test_pipeline_has_evidence_based_options_for_stages_four_to_twelve(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'trim_placement.png').write_bytes(b'png')
    (folder / 'interlining_topstitch_spec.pdf').write_bytes(b'%PDF-1.4\n%%EOF')
    (folder / 'output2.glb').write_bytes(b'glTF')
    app = App(db, root, preview_builder=lambda _i: None)
    _, log = _get(app, '/api/jobs/logjob0001/pipeline')
    for stage in log['stages'][3:12]:
        assert stage['user_deliverables'] or stage['user_options']
        assert stage['tailor_deliverables'] or stage['tailor_options']
        for item in stage['user_options'] + stage['tailor_options']:
            assert item['status'] in ('NOT AVAILABLE', 'AWAITING EVIDENCE') and 'url' not in item
    assert any(x['id'] == 'trim_placement.png' for x in log['stages'][7]['user_deliverables'])
    assert any(x['id'] == 'interlining_topstitch_spec.pdf' for x in log['stages'][6]['tailor_deliverables'])
    assert any(x['id'] == 'output3.mp4' for x in log['stages'][11]['user_deliverables'])
    assert not any(s['status'] in ('DONE', 'READY') for s in log['stages'][2:11])


def test_material_and_lab_dip_uploads_are_not_treated_as_validated(db, root):
    import io
    import zipfile
    _fake_c_job(root, db)
    app = App(db, root, preview_builder=lambda _i: None)
    base = '/api/jobs/logjob0001/pipeline/attachments/'
    assert app.dispatch('POST', base + 'material-bom', {}, b'bad input').status == 400
    assert app.dispatch('POST', base + 'lab-dip', {}, b'bad input').status == 400
    xlsx = io.BytesIO()
    with zipfile.ZipFile(xlsx, 'w') as z:
        z.writestr('[Content_Types].xml', '<Types/>')
        z.writestr('xl/workbook.xml', '<workbook/>')
    assert app.dispatch('POST', base + 'material-bom', {}, xlsx.getvalue()).status == 201
    assert app.dispatch('POST', base + 'material-bom', {}, b'gsm,fiber\n100,cotton').status == 409
    assert app.dispatch('POST', base + 'lab-dip', {}, b'%PDF-1.4\n%%EOF').status == 201
    _, data = _get(app, '/api/jobs/logjob0001/pipeline')
    for index, name in ((4, 'materials_bom.xlsx'), (9, 'lab_dip.pdf')):
        item = next(x for x in data['stages'][index]['tailor_deliverables'] if x['id'] == name)
        assert item['status'] == 'UPLOADED' and item['warning_title'] == 'NOT VALIDATED'
        assert 'not verified or used' in item['warning']
        assert data['stages'][index]['status'] == 'PENDING'
    assert app.dispatch('POST', base + 'unknown', {}, b'%PDF-1.4').status == 404


def test_walk_frame_progress_uses_current_observed_attempt(tmp_path):
    from fitme.server.pipeline import build_pipeline
    job = {'job_id': 'livewalk', 'status': 'RUNNING', 'template': 'agent_workflow',
           'payload': {'workflow': 'C', 'avatar': 'ada', 'outfit': 'shirt', 'video': True}}
    events = [{'status': 'RUNNING', 'detail': 'stage walk_bake attempt 1'},
              {'status': 'PROGRESS', 'detail': 'stage walk_bake baking frame 24 of 120'},
              {'status': 'PROGRESS', 'detail': 'stage walk_bake walk_bake: 5 files written'}]
    metrics = build_pipeline(job, tmp_path, events)['stages'][5]['metrics']
    assert metrics['frame'] == 24 and metrics['total_frames'] == 120 and metrics['files_written'] == 5
    events.append({'status': 'RUNNING', 'detail': 'stage walk_bake attempt 2'})
    metrics = build_pipeline(job, tmp_path, events)['stages'][5]['metrics']
    assert 'frame' not in metrics and 'files_written' not in metrics


def test_enterprise_work_products_cover_both_audiences_without_claiming_approval(tmp_path):
    from fitme.server.pipeline import build_pipeline
    job = {'job_id': 'enterprise1', 'status': 'QUEUED', 'payload': {}}
    stages = build_pipeline(job, tmp_path, [])['stages']
    assert len(stages) == 12
    for stage in stages:
        for role in ('user', 'tailor'):
            cards = stage[role + '_deliverables'] + stage[role + '_options']
            assert cards
            assert len({card['id'] for card in cards}) == len(cards)
            assert all(card['status'] == 'NOT AVAILABLE' and 'url' not in card for card in cards)
    assert any(c['id'] == 'pom_grading_chart.xlsx' for c in stages[1]['tailor_options'])
    assert any(c['id'] == 'production_release_record.pdf' for c in stages[10]['tailor_options'])
    assert not any(c['id'].endswith('.mtn') for c in stages[11]['tailor_options'])


def test_generated_pipeline_evidence_uses_only_real_source_records(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    app = App(db, root, preview_builder=lambda _i: None)
    path = '/api/jobs/logjob0001/pipeline/evidence/'
    assert app.dispatch('GET', path + 'body-measurements', {}, b'').status == 404
    (folder / 'measurements.json').write_text(json.dumps({'measurements': {'chest': 90}, 'units': {'length': 'cm'}, 'estimated': ['waist']}))
    (folder / 'check.json').write_text(json.dumps({'attempts': [{'faults': ['warning']}]}))
    assert app.dispatch('GET', path + 'simulation-diagnostics', {}, b'').status == 404
    (folder / 'fit_reconciliation_report.json').write_text(json.dumps({'faults': ['warning']}))
    (folder / 'walk_bake').mkdir(exist_ok=True)
    (folder / 'walk_bake' / 'check.json').write_text(json.dumps({'faults': ['tear']}))
    _, pipeline = _get(app, '/api/jobs/logjob0001/pipeline')
    for stage, role, kind in ((0, 'user', 'body-measurements'), (0, 'tailor', 'body-measurements'),
                              (5, 'tailor', 'simulation-diagnostics'), (11, 'tailor', 'runway-diagnostics')):
        card = next(d for d in pipeline['stages'][stage][role + '_deliverables'] if d['id'] == kind + '.json')
        status, data = _get(app, card['url'])
        assert status == 200 and data['limitations']
    _, summary = _get(app, path + 'body-measurements')
    assert summary['record']['measurements']['chest'] == 90
    assert summary['record']['estimated'] == ['waist']
    _, runway = _get(app, path + 'runway-diagnostics')
    assert runway['checks']['walk_bake/check.json']['faults'] == ['tear']
    assert app.dispatch('POST', path + 'runway-diagnostics', {}, b'').status == 405
    (folder / 'walk_bake' / 'check.json').write_text('{broken')
    (folder / 'walk_render' / 'check.json').unlink(missing_ok=True)
    assert app.dispatch('GET', path + 'runway-diagnostics', {}, b'').status == 404


def test_generated_evidence_rejects_missing_invalid_or_escaping_sources(tmp_path):
    from fitme.server.pipeline_evidence import evidence
    folder = tmp_path / 'job'
    folder.mkdir()
    external = tmp_path / 'outside.json'
    external.write_text(json.dumps({'measurements': {'chest': 91}}))
    (folder / 'measurements.json').symlink_to(external)
    assert evidence('body-measurements', folder) is None
    (folder / 'measurements.json').unlink()
    (folder / 'measurements.json').write_text('[]')
    assert evidence('body-measurements', folder) is None
    (folder / 'measurements.json').write_text(json.dumps({'measurements': {'chest': 92}, 'estimated': []}))
    assert evidence('body-measurements', folder)['record']['measurements']['chest'] == 92
    assert evidence('unknown', folder) is None


def test_draft_documents_use_recorded_spec_and_preserve_unknowns(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    app = App(db, root, preview_builder=lambda _i: None)
    base = '/api/jobs/logjob0001/pipeline/drafts/'
    assert app.dispatch('GET', base + 'bom.json', {}, b'').status == 404
    (folder / 'job.json').write_text(json.dumps({'spec': {'name': '<script>x</script>', 'pieces': [
        {'name': '=FORMULA()', 'kind': 'top', 'fabric': 'cotton', 'look': {'colour': '#abcdef'}}]}}))
    status, bom = _get(app, base + 'bom.json')
    assert status == 200 and bom['status'].startswith('DRAFT')
    assert bom['pieces'][0]['fabric_model'] == 'cotton'
    assert bom['pieces'][0]['hex'] == '#abcdef'
    assert bom['pieces'][0]['gsm'] is None and bom['pieces'][0]['fiber_composition'] is None
    assert 'simulation_preset' in bom['pieces'][0]
    csv = app.dispatch('GET', base + 'bom.csv', {}, b'')
    assert "'=FORMULA()" in csv.body
    page = app.dispatch('GET', base + 'development-summary.html', {}, b'')
    assert '&lt;script&gt;' in page.body and '<script>' not in page.body
    _, pipeline = _get(app, '/api/jobs/logjob0001/pipeline')
    assert any(d['id'] == 'bom.csv' and d['status'] == 'DRAFT' for d in pipeline['stages'][4]['tailor_deliverables'])
    assert any(d['id'] == 'development-summary.html' for d in pipeline['stages'][10]['user_deliverables'])
    (folder / 'job.json').write_text(json.dumps({'spec': {'name': 'invalid', 'pieces': []}}))
    assert app.dispatch('GET', base + 'bom.json', {}, b'').status == 404


def test_physical_review_gates_store_only_unverified_evidence(db, root):
    _fake_c_job(root, db)
    app = App(db, root, preview_builder=lambda _i: None)
    path = '/api/jobs/logjob0001/pipeline/review/fit-sample'
    _, before = _get(app, '/api/jobs/logjob0001/pipeline')
    card = next(d for d in before['stages'][8]['tailor_options'] if d['id'] == 'review_fit-sample.pdf')
    assert card['status'] == 'AWAITING EVIDENCE' and card['upload_url'] == path
    assert app.dispatch('POST', path, {}, b'not a pdf').status == 400
    assert app.dispatch('GET', path, {}, b'').status == 405
    assert app.dispatch('POST', path, {}, b'%PDF-1.4\n%%EOF').status == 201
    assert app.dispatch('POST', path, {}, b'%PDF-1.4\n%%EOF').status == 409
    _, after = _get(app, '/api/jobs/logjob0001/pipeline')
    for role in ('user', 'tailor'):
        card = next(d for d in after['stages'][8][role + '_deliverables'] if d['id'] == 'review_fit-sample.pdf')
        assert card['status'] == 'EVIDENCE UPLOADED' and card['warning_title'] == 'NOT VERIFIED'
        assert app.dispatch('GET', card['url'], {}, b'').status == 200
    assert not any(x['status'] == 'VERIFIED' for stage in after['stages'] for x in stage['tailor_deliverables'])


def test_fit_preparation_activities_precede_simulation_without_fake_sewing(tmp_path):
    from fitme.pipeline_events import record
    from fitme.server.pipeline import build_pipeline
    job = {'job_id': 'ordered', 'status': 'RUNNING', 'template': 'agent_workflow',
           'payload': {'workflow': 'C', 'avatar': 'avatar1', 'outfit': 'shirt'}}
    events = [{'status': 'RUNNING', 'detail': 'stage fit_outfit attempt 1'}]
    path = tmp_path / 'pipeline_events.jsonl'
    # The coarse fit worker starting is not itself proof the solver is running.
    result = build_pipeline(job, tmp_path, events)
    assert result['stages'][5]['status'] != 'RUNNING'
    record(path, 'procedural_pattern_build', 'running', 'Building procedural patterns')
    result = build_pipeline(job, tmp_path, events)
    assert result['active_stage'] == 2
    assert result['stages'][5]['status'] != 'RUNNING'
    record(path, 'procedural_pattern_build', 'done', 'Prepared patterns, not validated')
    record(path, 'garment_placement', 'running', 'Placing cloth')
    result = build_pipeline(job, tmp_path, events)
    assert result['active_stage'] == 3
    assert result['stages'][1]['status'] == 'OBSERVED'
    record(path, 'garment_placement', 'done', 'Placed')
    record(path, 'sewing_topology_check', 'done', 'No loose sewing constraints; preconnected mesh, no separate virtual sewing performed')
    record(path, 'fabric_assignment', 'running', 'Selecting fabric')
    result = build_pipeline(job, tmp_path, events)
    assert result['active_stage'] == 5
    assert result['stages'][3]['status'] == 'NOT PERFORMED'
    record(path, 'fabric_assignment', 'done', 'Fabric identifiers selected')
    record(path, 'garment_settle', 'running', 'Settling')
    result = build_pipeline(job, tmp_path, events)
    assert result['active_stage'] == 6
    assert result['stages'][4]['status'] == 'OBSERVED'


def test_job_diagnostics_are_job_scoped_bounded_and_redact_sensitive_data(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'pipeline_events.jsonl').write_text('{"operation":"garment_settle","status":"running","detail":"token=secret-value"}\n')
    (folder / 'agent_log.json').write_text(json.dumps({'password': 'example-secret', 'measurements': {'chest': 88}, 'stages': []}))
    app = App(db, root, preview_builder=lambda _i: None)
    status, data = _get(app, '/api/jobs/logjob0001/diagnostics')
    assert status == 200 and data['job']['job_id'] == 'logjob0001'
    assert data['files']['agent_log.json']['data']['password'] == '[REDACTED]'
    assert data['files']['agent_log.json']['data']['measurements'] == '[REDACTED]'
    assert 'secret-value' not in json.dumps(data)
    assert app.dispatch('POST', '/api/jobs/logjob0001/diagnostics', {}, b'').status == 405
    assert app.dispatch('GET', '/api/jobs/unknown/diagnostics', {}, b'').status == 404


def test_copy_diagnostics_includes_every_stage_and_enriched_deliverable(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'job.json').write_text(json.dumps({'spec': {'name': 'shirt', 'pieces': [{'name': 'top', 'kind': 'top'}]}}))
    app = App(db, root, preview_builder=lambda _i: None)
    _, pipeline = _get(app, '/api/jobs/logjob0001/pipeline')
    _, report = _get(app, '/api/jobs/logjob0001/diagnostics')
    stages = report['pipeline']['stages']
    assert len(stages) == 12
    for actual, logged in zip(pipeline['stages'], stages, strict=True):
        for role in ('user', 'tailor'):
            cards = actual[role + '_deliverables'] + actual[role + '_options']
            assert [card['id'] for card in logged[role + '_deliverables']] == [card['id'] for card in cards]
            for card in logged[role + '_deliverables']:
                if card['availability'] == 'not_available':
                    assert card['diagnostic']['level'] == 'warning'
                    assert 'does not by itself establish a failure' in card['diagnostic']['detail']
    assert any(item['id'] == 'draft-bom.json' for item in stages[4]['tailor_deliverables'])
    assert 'files' in report and 'events' in report


def test_stage_inventory_and_source_backed_outputs(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'job.json').write_text(json.dumps({'spec': {'name': 'shirt', 'pieces': [{'name': '=unsafe', 'kind': 'top', 'fabric': 'cotton'}]}}))
    (folder / 'fit_reconciliation_report.json').write_text(json.dumps({'pieces': [{'piece': 'shirt', 'zones': [{'zone': 'trunk', 'stretch_peak': 1.07}]}]}))
    app = App(db, root, preview_builder=lambda _i: None)
    response, payload = _get(app, '/api/jobs/logjob0001/pipeline/stages/9/inventory.json')
    assert response == 200
    assert payload['stage']['stage_number'] == 9
    assert any(card['id'] == 'derived-zone-stretch.svg' for card in payload['deliverables']['user'])
    assert any(card['status'] == 'NOT AVAILABLE' for card in payload['deliverables']['tailor'])
    svg = app.dispatch('GET', '/api/jobs/logjob0001/pipeline/derived/zone-stretch.svg', {}, b'')
    assert svg.status == 200 and '1.070' in svg.body and 'not physical measurement' in svg.body
    csv = app.dispatch('GET', '/api/jobs/logjob0001/pipeline/derived/component-list.csv', {}, b'')
    assert csv.status == 200 and "'=unsafe" in csv.body
    assert app.dispatch('GET', '/api/jobs/logjob0001/pipeline/stages/13/inventory.json', {}, b'').status == 404


def test_repaired_attempt_errors_remain_history_not_current(db, root):
    from fitme.server.joblog import build_job_log
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'agent_log.json').write_text(json.dumps({'stages': [{'stage': 'walk_render', 'outcome': 'fitted', 'passed': True, 'faults': [], 'attempts': [{'attempt': 1, 'faults': ['cropped'], 'repair': {'distance_scale': 1.15}}, {'attempt': 2, 'faults': []}]}]}))
    log = build_job_log(db.job('logjob0001'), folder, [])
    assert log['steps'][4]['errors'] == []
    assert log['steps'][4]['attempt_history'][0]['faults'] == ['cropped']
    assert not any('cropped' in error for error in log['errors'])


def test_recorded_placement_evidence_for_historical_jobs_and_fit_cautions(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'pipeline_events.jsonl').write_text(json.dumps({'operation': 'garment_placement', 'status': 'done', 'detail': '2 cloth meshes positioned around the avatar'}) + '\n')
    (folder / 'fit_reconciliation_report.json').write_text(json.dumps({'pieces': [{'piece': 'brief', 'size': {'inside': False}, 'clearance_mm': {'min': -7.2}}]}))
    (folder / 'check.json').write_text(json.dumps({'used': 0, 'attempts': [{'simulated': [{'piece': 'brief', 'pinched_count': 12}]}]}))
    app = App(db, root, preview_builder=lambda _i: None)
    status, data = _get(app, '/api/jobs/logjob0001/pipeline/evidence/placement-observations')
    assert status == 200 and data['initial_mesh_placement'] is None
    status, pipeline = _get(app, '/api/jobs/logjob0001/pipeline')
    assert any(d['id'] == 'placement-observations.json' for d in pipeline['stages'][2]['user_deliverables'])
    warnings = ' '.join(pipeline['stages'][8]['warnings'])
    assert 'outside the size chart' in warnings and '-7.2 mm' in warnings and '12 pinched vertices' in warnings



def test_reset_built_assets_deletes_libraries_but_keeps_uploads_and_job_outputs(db, root):
    seed_catalogue(db)
    row = db.gallery()[0]
    garment = root.outfit(row['outfit_id']); garment.mkdir()
    (garment / 'outfit.json').write_text('{}')
    db.conn.execute("UPDATE outfits SET built=1, folder=?, preview='outfit.glb' WHERE outfit_id=?", (str(garment), row['outfit_id']))
    avatar = root.avatar('avatar1'); avatar.mkdir(); (avatar / 'avatar.glb').write_text('avatar')
    db.add_avatar('avatar1', None, 'female', 25, 170, {}, str(avatar))
    photo = root.job('finished') / 'photo-garment'; photo.mkdir(parents=True)
    (photo / 'outfit.json').write_text(json.dumps({'outfit_id': 'photo-garment'}))
    (photo / 'outfit.glb').write_text('garment')
    db.upsert_outfit(dict(outfit_id='photo-garment', name='Photo', variant='', category='dress', sex='female', age_group='adult', min_age=18, max_age=80, simulation_wave=1, default_fabric='', view_coverage='front', built=1, status='passed', faults=[], folder=str(photo), thumbnail=None, preview='outfit.glb', pattern=None, spec={}))
    job_output = root.job('finished') / 'output3.mp4'; job_output.write_text('keep')
    upload = root.root / 'uploads' / 'source.png'
    upload.parent.mkdir(parents=True, exist_ok=True); upload.write_text('keep')
    for kind in ('walks', 'stages'):
        folder = root.root / kind / 'custom'; folder.mkdir(parents=True); (folder / 'record.json').write_text('{}')
    app = App(db, root, preview_builder=lambda _: None)
    response = app.dispatch('POST', '/api/gallery/cache/reset', {}, b'')
    payload = json.loads(response.body)
    assert response.status == 200 and not payload['errors']
    assert db.avatar('avatar1') is None and not avatar.exists()
    assert db.outfit(row['outfit_id'])['built'] == 0 and not garment.exists()
    assert db.outfit('photo-garment') is None and not photo.exists()
    assert not (root.root / 'walks' / 'custom').exists()
    assert not (root.root / 'stages' / 'custom').exists()
    assert upload.is_file() and job_output.is_file()
    assert app.dispatch('GET', '/api/gallery/cache/reset', {}, b'').status == 405


def test_reset_refuses_while_work_is_active(db, root):
    db.submit_job('active', 'fit', {}, str(root.job('active')))
    app = App(db, root, preview_builder=lambda _: None)
    assert app.dispatch('POST', '/api/gallery/cache/reset', {}, b'').status == 409
    db.mark_done('active', 0)
    app._outfit_preview_inflight.add('test')
    assert app.dispatch('POST', '/api/gallery/cache/reset', {}, b'').status == 409


def test_reset_does_not_follow_asset_directory_symlinks(db, root, tmp_path):
    outside = tmp_path / 'outside'; outside.mkdir()
    (outside / 'body.npz').write_text('keep')
    link = root.avatar('linked'); link.symlink_to(outside, target_is_directory=True)
    db.add_avatar('linked', None, 'female', 25, 170, {}, str(link))
    app = App(db, root, preview_builder=lambda _: None)
    result = json.loads(app.dispatch('POST', '/api/gallery/cache/reset', {}, b'').body)
    assert result['errors'] and db.avatar('linked') is not None
    assert (outside / 'body.npz').is_file() and link.is_symlink()


def test_reset_clears_embedded_outfit_assets_but_keeps_catalogue_definitions(db, root):
    from fitme.server.gallery import render_page
    seed_catalogue(db)
    row = db.gallery()[0]
    ident = row['outfit_id']
    folder = root.outfit(ident); folder.mkdir()
    for name in ('outfit.json', 'thumbnail.jpg', 'pattern.svg', 'outfit.glb'):
        (folder / name).write_text('generated')
    db.conn.execute("UPDATE outfits SET built=1, folder=?, thumbnail='thumbnail.jpg', pattern='pattern.svg', preview='outfit.glb' WHERE outfit_id=?", (str(folder), ident))
    db.conn.commit()
    app = App(db, root, preview_builder=lambda _: None)
    assert f'data-preview="{ident}"' in render_page(db, {}, embed=True)
    assert app.dispatch('POST', '/api/gallery/cache/reset', {}, b'').status == 200
    page = render_page(db, {}, embed=True)
    assert 'No generated outfits' in page and f'data-preview="{ident}"' not in page
    assert app.dispatch('GET', f'/api/gallery/{ident}/artifacts/outfit.glb', {}, b'').status == 404
    assert app.dispatch('GET', f'/api/gallery/{ident}/artifacts/pattern.svg', {}, b'').status == 404
    catalogue = render_page(db, {'built': ['all'], 'q': [ident]}, embed=True)
    assert f'data-preview="{ident}"' in catalogue
    assert 'disabled title="2D pattern not generated"' in catalogue
    assert 'disabled title="3D model not generated"' in catalogue


def test_reviewed_walk_reports_actual_status_and_only_applied_repairs(db, root):
    from fitme.server.pipeline import build_pipeline
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'walk_bake').mkdir(exist_ok=True)
    (folder / 'walk_bake' / 'check.json').write_text(json.dumps({
        'faults': ['excessive stretch'], 'cloth': [{'piece': 'Dress', 'measured': True,
        'stretch_p95': 1.64, 'stretch_median': 1.047}], 'baked': {'frames': 422}}))
    attempts = [{'attempt': i, 'outcome': 'needs_review', 'faults': ['excessive stretch'],
                 'repair': {'ease_boost_cm': 2}} for i in (1, 2, 3)]
    (folder / 'agent_log.json').write_text(json.dumps({'stages': [
        {'stage': 'walk_bake', 'outcome': 'needs_review', 'passed': False,
         'faults': ['excessive stretch'], 'attempts': attempts},
        {'stage': 'walk_render', 'outcome': 'needs_review', 'passed': False,
         'faults': ['not rendered'], 'attempts': [{'attempt': 1, 'faults': ['not rendered']}]}]}))
    job = db.job('logjob0001'); job['status'] = 'NEEDS_REVIEW'
    pipeline = build_pipeline(job, folder, [])
    assert pipeline['overall_status'] == 'NEEDS REVIEW'
    assert pipeline['stages'][11]['status'] == 'NEEDS REVIEW'
    assert pipeline['stages'][11]['metrics']['Dress walk stretch_p95'] == 1.64
    bake = next(op for op in pipeline['stages'][5]['operations'] if op['key'] == 'walk_bake')
    assert len([item for item in bake['items'] if 'repair: added' in item['label']]) == 2
    assert bake['attempt_history'][-1]['repair'] == {}
    assert bake['attempt_history'][-1]['proposed_repair'] == {'ease_boost_cm': 2}


def test_job_timing_is_submission_to_finish_and_preserves_execution_time(tmp_path):
    from fitme.server.joblog import build_job_log
    from fitme.server.pipeline import build_pipeline
    job = {'job_id': 'timed', 'template': 'agent_C', 'status': 'DONE',
           'payload': {'workflow': 'C'}, 'created_at': 1000, 'started_at': 1010, 'finished_at': 1042.25}
    (tmp_path / 'agent_log.json').write_text(json.dumps({'seconds': 30, 'stages': []}))
    log = build_job_log(job, tmp_path, [])
    assert log['seconds'] == 30  # existing execution-time meaning remains intact
    assert log['timing'] == {'created_at': 1000.0, 'started_at': 1010.0,
                             'finished_at': 1042.25, 'total_seconds': 42.25, 'includes_queue': True}
    assert build_pipeline(job, tmp_path, [])['timing'] == log['timing']
    job.update(status='RUNNING', finished_at=None)
    assert build_pipeline(job, tmp_path, [])['timing']['total_seconds'] is None
    job.update(status='CANCELLED', created_at=None, finished_at=None)
    assert build_pipeline(job, tmp_path, [])['timing']['total_seconds'] is None


def test_stage_html_workbooks_are_source_backed_and_not_approvals(db, root):
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'initial_placement.json').write_text(json.dumps({
        'state': '<script>alert(1)</script>', 'meshes': [{'mesh': 'shirt'}]}))
    app = App(db, root, preview_builder=lambda _i: None)
    _, pipeline = _get(app, '/api/jobs/logjob0001/pipeline')
    for number, stage in enumerate(pipeline['stages'], 1):
        for role in ('user', 'tailor'):
            card = next(d for d in stage[role + '_deliverables']
                        if d['id'] == f'stage-{number}-workbook.html')
            assert card['type'] == 'html' and card['status'] == 'DRAFT'
            response = app.dispatch('GET', card['url'], {}, b'')
            assert response.status == 200 and response.ctype.startswith('text/html')
            assert 'NOT FOR PRODUCTION' in response.body
    response = app.dispatch('GET', '/api/jobs/logjob0001/pipeline/stages/3/workbook.html', {}, b'')
    assert '&lt;script&gt;' in response.body and '<script>alert' not in response.body
    assert 'not a cutting marker' in response.body.lower() or 'missing' in response.body.lower()
    assert app.dispatch('GET', '/api/jobs/logjob0001/pipeline/stages/13/workbook.html', {}, b'').status == 404
    assert app.dispatch('GET', '/api/jobs/missing/pipeline/stages/3/workbook.html', {}, b'').status == 404


def test_stage_five_material_outputs_and_unverified_evidence(db, root):
    import struct
    _fake_c_job(root, db)
    folder = root.job('logjob0001')
    (folder / 'job.json').write_text(json.dumps({'spec': {'name': 'Two pieces', 'pieces': [
        {'name': 'Top', 'kind': 'top', 'fabric': 'cotton'},
        {'name': 'Legs', 'kind': 'trousers', 'fabric': 'denim'}]}}))
    (folder / 'fit_reconciliation_report.json').write_text('{"pieces": []}')
    (folder / 'initial_placement.json').write_text(json.dumps({'meshes': [
        {'ordered_piece_index': 0}, {'ordered_piece_index': 1}]}))
    content = json.dumps({'asset': {'version': '2.0'}, 'nodes': [
        {'name': 'piece0', 'mesh': 0}, {'name': 'piece1', 'mesh': 1}], 'meshes': [{}, {}]}).encode()
    content += b' ' * (-len(content) % 4)
    (folder / 'output2.glb').write_bytes(struct.pack('<4sIIII', b'glTF', 2, 20 + len(content), len(content), 0x4e4f534a) + content)
    app = App(db, root, preview_builder=lambda _i: None)
    _, pipeline = _get(app, '/api/jobs/logjob0001/pipeline')
    stage = pipeline['stages'][4]
    for role in ('user', 'tailor'):
        cards = {d['id']: d for d in stage[role + '_deliverables']}
        for key in ('material-assigned.glb', 'material-swatches.svg', 'material-care.html', 'draft-bom.xlsx'):
            assert key in cards and cards[key]['status'] == 'DRAFT'
            assert app.dispatch('GET', cards[key]['url'], {}, b'').status == 200
        assert any(d['id'] == 'review_physical-tests.pdf' and d['status'] == 'AWAITING EVIDENCE'
                   and d.get('upload_url') for d in stage[role + '_options'])
    preview = app.dispatch('GET', cards['material-assigned.glb']['url'], {}, b'').body
    _, _, _, n, _ = struct.unpack('<4sIIII', preview[:20])
    gltf = json.loads(preview[20:20+n])
    bound = [node['extras']['fitme_material'] for node in gltf['nodes']]
    assert {entry['fabric_identifier'] for entry in bound} == {'cotton', 'denim'}
    assert all(entry['gsm_source'] == 'industry_baseline_default' for entry in bound)
    status, report = _get(app, '/api/jobs/logjob0001/pipeline/materials/care.json')
    assert status == 200 and len(report['pieces']) == 2
    assert all(p['gsm_source'] == 'industry_baseline_default' for p in report['pieces'])
    update = {'pieces': [{'gsm': 200, 'care_wash': 'Sample wash'}, {}]}
    response = app.dispatch('POST', '/api/jobs/logjob0001/pipeline/material-defaults', {}, json.dumps(update).encode())
    assert response.status == 200
    _, report = _get(app, '/api/jobs/logjob0001/pipeline/materials/care.json')
    assert report['pieces'][0]['gsm'] == 200 and report['pieces'][0]['gsm_source'] == 'user_entered_unverified'
    assert report['pieces'][1]['gsm_source'] == 'industry_baseline_default'
    assert app.dispatch('POST', '/api/jobs/logjob0001/pipeline/records/physical-tests', {},
                        b'{"measured_gsm":200}').status == 200
    _, pipeline = _get(app, '/api/jobs/logjob0001/pipeline')
    assert pipeline['stages'][4]['evidence_form']['status'] == 'PENDING_VERIFICATION'
    assert any(x['status'] == 'PENDING_VERIFICATION' for x in pipeline['stages'][4]['user_options']
               if x['id'] == 'review_physical-tests.pdf')
    html = app.dispatch('GET', '/api/jobs/logjob0001/pipeline/stages/5/workbook.html', {}, b'')
    assert 'material-preview.glb' in html.body and 'industry_baseline_default' in html.body

def test_enrich_outfit_spec_resolves_gallery_build_ids(db):
    """A wardrobe pick sends the gallery/build id (entry+tier); the agent run
    must carry the row's spec or the fit stage faults 'nothing to fit'."""
    spec = {"name": "Trousers", "pieces": [{"name": "legs"}]}
    db.upsert_outfit({"outfit_id": "young-adults-female-trousers-m", "name": "Trousers",
                      "variant": "", "category": "bottom", "sex": "female",
                      "age_group": "young_adults", "min_age": 20, "max_age": 40,
                      "simulation_wave": 1, "default_fabric": "cotton",
                      "view_coverage": "front_back", "built": 0, "status": "pending",
                      "faults": [], "folder": None, "thumbnail": None, "preview": None,
                      "pattern": None, "spec": spec})
    req = {"outfit": "young-adults-female-trousers-m"}
    enrich_outfit_spec(db, req)
    assert req["spec"] == spec
    # a client-supplied spec always wins
    req2 = {"outfit": "young-adults-female-trousers-m", "spec": {"name": "Mine"}}
    enrich_outfit_spec(db, req2)
    assert req2["spec"] == {"name": "Mine"}
    # a bare catalogue entry id or an unknown outfit: left for the fit stage
    req3 = {"outfit": "young-adults-female-trousers"}
    enrich_outfit_spec(db, req3)
    assert "spec" not in req3
    req4 = {}
    enrich_outfit_spec(db, req4)
    assert req4 == {}

def test_joblog_fit_step_reads_fit_check_without_stage_record(root):
    """agent-3a5427c195: the five-step log called the fit 'skipped' under a
    BROKE job; with no stage record, step 3 must read the fit's own check."""
    from fitme.server.joblog import build_job_log
    folder = root.job('agent-fitlog1')
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'check.json').write_text(json.dumps({
        "seconds": 42.0, "used": 0,
        "attempts": [{"simulated": [{"penetration_count": 7}],
                      "finished": [{"penetration_count": 7, "layer_penetration_count": 0}],
                      "faults": ["jacket: 7 points are up to 3.1 mm inside the skin"]}]}))
    job = {"job_id": "agent-fitlog1", "template": "agent_C", "status": "BROKE",
           "payload": {"workflow": "C", "avatar": "av-1", "outfit": "some-jacket"},
           "created_at": 1000.0, "started_at": 1000.0, "finished_at": 1090.0,
           "error": "7 vertices are inside the skin or another layer"}
    log = build_job_log(job, folder, [])
    step3 = log["steps"][2]
    assert step3["status"] == "failed", step3
    assert any("inside the skin" in e for e in step3["errors"])


def test_pipeline_stages_carry_detailed_log_lines(db, root):
    """Stages 1-12 carry detailed log lines (operations, attempts, warnings)
    so a BROKE stage's story is readable without opening the job folder."""
    _fake_c_job(root, db)
    status, pipe = _get(App(db, root, preview_builder=lambda _i: None),
                        '/api/jobs/logjob0001/pipeline')
    assert status == 200
    stages = pipe['stages']
    assert len(stages) == 12
    assert all(isinstance(s.get('log'), list) for s in stages)
    fit_log = '\n'.join(stages[5]['log'])  # stage 6 carries the fit operation
    assert 'attempt 1' in fit_log and 'too tight at the chest' in fit_log

def _write_pattern_svg(folder):
    (folder / "pattern.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<text font-weight="bold">00 shirt</text>'
        '<path d="M0 0 L120 0 L120 180 L0 180 Z"/>'
        '<text>front</text></svg>')


def test_pipeline_stage2_generates_2d_pattern_from_panels(db, root):
    """Stage 2 (2D Pattern Drafting) drafts the catalogue shirt job with
    pattern-first blocks (authored blueprint card) instead of the recorded
    flattened panels; the 1:1 sheet draws the drafted pieces."""
    _fake_c_job(root, db)
    _write_pattern_svg(root.job("logjob0001"))
    app = App(db, root, preview_builder=lambda _i: None)
    status, pipe = _get(app, "/api/jobs/logjob0001/pipeline")
    assert status == 200
    stage2 = pipe["stages"][1]
    cards = {c["id"]: c for c in stage2["user_deliverables"] if "id" in c}
    assert cards["pattern-first-blueprint.svg"]["url"].endswith("/pipeline/stage2/blueprint.svg")
    tailor = {c["id"]: c for c in stage2["tailor_deliverables"] if "id" in c}
    assert "pattern-first-blueprint.svg" in tailor
    warnings = " ".join(stage2.get("warnings") or [])
    assert "LEGACY" not in warnings
    r = app.dispatch("GET", "/api/jobs/logjob0001/pipeline/stage2/dimensioned.svg", {}, b"")
    body = r.body.decode() if isinstance(r.body, (bytes, bytearray)) else str(r.body)
    assert r.status == 200 and "2D PATTERN" in body and "LEGACY" not in body
    assert "Grainline shown" in body and "· drafted" in body and "Width" in body


def test_pipeline_stage2_flattened_card_without_draftable_spec(db, root):
    """No outfit spec anywhere (unknown outfit id): stage 2 falls back to
    the flattened-pattern READY card, honestly labelled."""
    folder = root.job("flatjob1")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "pattern.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<text font-weight="bold">00 trousers</text>'
        '<path d="M0 0 L120 0 L120 180 L0 180 Z"/>'
        '<text>front</text></svg>')
    payload = {"workflow": "C", "avatar": str(root.root / "avatars" / "ada-25"),
               "outfit": "no-such-outfit", "name": "Archive Trousers"}
    db.submit_job("flatjob1", "agent_workflow", payload, str(folder))
    db.mark_done("flatjob1", 0, "")
    app = App(db, root, preview_builder=lambda _i: None)
    status, pipe = _get(app, "/api/jobs/flatjob1/pipeline")
    assert status == 200
    stage2 = pipe["stages"][1]
    cards = {c["id"]: c for c in stage2["user_deliverables"] if "id" in c}
    assert cards["pattern-2d.svg"]["label"] == "2D pattern — flattened garment panels"
    assert cards["pattern-2d.svg"]["status"] == "READY"
    r = app.dispatch("GET", "/api/jobs/flatjob1/pipeline/stage2/dimensioned.svg", {}, b"")
    body = r.body.decode() if isinstance(r.body, (bytes, bytearray)) else str(r.body)
    assert r.status == 200 and "Width 120.00 mm" in body and "· flattened" in body

def test_joblog_includes_chronological_backend_log(db, root):
    """The live log carries the backend's own record (job status events +
    pipeline operations) merged chronologically beside the UI steps, so the
    exact failure point is pinpointable."""
    _fake_c_job(root, db)
    db.add_event("logjob0001", "RUNNING", "fit_outfit starting")
    (root.job("logjob0001") / "pipeline_events.jsonl").write_text(
        json.dumps({"operation": "procedural_pattern_preview", "status": "done",
                    "detail": "2D pattern generated", "at": 100.0}) + "\n"
        + json.dumps({"operation": "garment_settle", "status": "failed",
                      "detail": "No settled garment produced", "at": 200.0}) + "\n")
    app = App(db, root, preview_builder=lambda _i: None)
    status, log = _get(app, "/api/jobs/logjob0001/log")
    assert status == 200
    rows = log["backend_log"]
    kinds = [r["kind"] for r in rows]
    assert "job" in kinds and "operation" in kinds
    ats = [r["at"] for r in rows if r["at"] is not None]
    assert ats == sorted(ats)
    failed = [r for r in rows if r["status"] == "failed"]
    assert failed and "No settled garment" in failed[0]["text"]
    assert any("fit_outfit starting" in r["text"] for r in rows if r["kind"] == "job")
    assert any("2D pattern generated" in r["text"] for r in rows)

def test_pipeline_stage_logs_concise_without_step_blocks(db, root):
    """Stage logs (stages 1-12) carry the stage's own story — observed
    operation, attempts with faults, errors, warnings, Edna verdict — and
    never embed the five-step job-log blocks ([n] Title/status/item lines)
    that duplicated the summary inside every stage (agent-7a4131224b log)."""
    _fake_c_job(root, db)
    app = App(db, root, preview_builder=lambda _i: None)
    status, pipe = _get(app, "/api/jobs/logjob0001/pipeline")
    assert status == 200 and len(pipe["stages"]) == 12
    step_headers = ('[1] Avatar —', '[2] Outfit —', '[3] Fit outfit on avatar —',
                    '[4] Bake the walk cloth —', '[5] Render the ramp-walk video —')
    for stage in pipe["stages"]:
        for line in stage.get("log") or []:
            assert not line.startswith(step_headers), (stage["stage_number"], line)
            assert not line.strip().startswith("+ "), (stage["stage_number"], line)
    stage6 = pipe["stages"][5]["log"]
    assert any("attempt 1" in l and "too tight at the chest" in l for l in stage6)
