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
from fitme.server.api import App, make_server  # noqa: E402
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
    tele = db.conn.execute("SELECT report FROM telemetry WHERE job_id='j2'").fetchone()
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
    status, page, headers = call(base, "/")
    assert status == 200  # the HTML browse page answers too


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


def test_web_page_lists_gallery(base, db):
    seed_catalogue(db)
    request = urllib.request.Request(base + "/?wave=1")
    with urllib.request.urlopen(request, timeout=10) as r:
        page = r.read().decode()
    assert "outfit gallery" in page and "formal-shirt" in page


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
    assert db.conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0] == 1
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

    def fake_run_agent(request, job_id, out_folder):
        sub = Path(out_folder) / "tee"
        sub.mkdir(exist_ok=True)
        (sub / "outfit.json").write_text(json.dumps(
            {"outfit_id": "tee", "name": "Tee", "status": "passed",
             "spec": {"name": "tee", "pieces": []}}))
        (sub / "outfit.glb").write_bytes(b"glTF")
        return {"outcome": "fitted", "faults": [], "seconds": 1.0}

    db.submit_job("agent-run1", "agent_workflow", {"front": "x.jpg"}, str(folder))
    db.mark_running("agent-run1")
    orig_run = machine.Orchestrator.run
    machine.Orchestrator.run = lambda self, wf, req: fake_run_agent(req, "agent-run1", folder)
    try:
        machine.serve(db, {"workflow": "B", "front": "x.jpg"}, "agent-run1", str(folder))
    finally:
        machine.Orchestrator.run = orig_run
    assert db.job("agent-run1")["status"] == "DONE"
    rows = [r for r in db.gallery() if r["outfit_id"].startswith("tee-")]
    assert len(rows) == 1 and rows[0]["built"] == 1
