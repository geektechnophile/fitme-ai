"""Sprint 10: the thin mobile client and its server contract — screens, uploads, agent
runs, job progress and artifact serving. Everything here is what app.js calls, in order."""

from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.server.api import App  # noqa: E402
from fitme.server.db import Database  # noqa: E402
from fitme.server.storage import DataRoot  # noqa: E402


class FakeAgent:
    """Stands in for fitme.agent.machine.serve: writes artifacts and finishes the job."""

    def __init__(self, db):
        self.db = db
        self.requests = []
        self.done = threading.Event()

    def __call__(self, request, job_id, folder):
        self.requests.append(dict(request))
        folder = Path(folder)
        (folder / "agent_log.json").write_text(
            json.dumps({"outcome": "fitted", "stages": []}))
        (folder / "outfit.glb").write_bytes(b"glTF-fake")
        self.db.add_event(job_id, "RUNNING", "stage photo_to_asset attempt 1")
        self.db.mark_done(job_id, 0, "")
        self.done.set()


@pytest.fixture()
def world(tmp_path):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    agent = FakeAgent(db)
    app = App(db, root, queue=None, builder=lambda *a, **k: {"ok": True}, agent=agent)
    return app, db, root, agent


def get(app, path, query=None):
    return app.dispatch("GET", path, query or {}, b"")


def post(app, path, body: bytes, query=None):
    return app.dispatch("POST", path, query or {}, body)


def delete(app, path):
    return app.dispatch("DELETE", path, {}, b"")


def test_the_client_screens_are_served(world):
    # Consolidation (2026-12-30): client/ is retired as a served frontend.
    # `/` is the front door to the one SPA at /avatar/; /app redirects to
    # FitMe Core; /page redirects to Studio/Page (embed mode still renders
    # the server document the Studio route iframes).
    app, *_ = world
    root = get(app, "/")
    assert root.status == 302 and root.headers["Location"] == "/avatar/"
    page = get(app, "/app")
    assert page.status == 302 and page.headers["Location"] == "/avatar/?view=core&tab=library"
    assert get(app, "/app/../../etc/passwd").status == 302   # redirects, never serves files
    assert get(app, "/page").status == 302
    embed = get(app, "/page", {"embed": ["1"]})
    assert embed.status == 200 and "outfit gallery" in embed.body


def test_upload_is_content_addressed_and_idempotent(world):
    # Standards: content-hashed upload IDs — identical bytes dedupe instead
    # of duplicating storage on retry; different bytes never collide.
    app, *_ = world
    body = b"\xff\xd8fake-jpeg-bytes"
    first = json.loads(post(app, "/api/uploads", body, {"name": ["front photo.jpg"]}).body)
    second = json.loads(post(app, "/api/uploads", body, {"name": ["front photo.jpg"]}).body)
    assert first["sha256"] == second["sha256"] and len(first["sha256"]) == 64
    assert first["upload"] == second["upload"] and second["deduped"] is True
    assert first["deduped"] is False
    other = json.loads(post(app, "/api/uploads", body + b"x", {"name": ["front photo.jpg"]}).body)
    assert other["upload"] != first["upload"] and other["deduped"] is False


def test_the_upload_and_agent_run_journey(world):
    app, db, root, agent = world
    up = post(app, "/api/uploads", b"\xff\xd8fake-jpeg-bytes", {"name": ["front photo.jpg"]})
    assert up.status == 201
    saved = json.loads(up.body)["upload"]
    assert Path(saved).read_bytes() == b"\xff\xd8fake-jpeg-bytes"
    assert " " not in Path(saved).name  # the name is sanitised

    run = post(app, "/api/agent/run",
               json.dumps({"workflow": "B", "front": saved, "sex": "female",
                           "name": "My shirt"}).encode())
    assert run.status == 202
    job_id = json.loads(run.body)["job_id"]
    assert agent.done.wait(5), "the agent thread never finished"

    record = json.loads(get(app, f"/api/jobs/{job_id}").body)
    assert record["status"] == "DONE"
    assert record["template"] == "agent_B"
    assert "outfit.glb" in record["artifacts"] and "agent_log.json" in record["artifacts"]
    assert [e["status"] for e in record["events"]][:2] == ["QUEUED", "RUNNING"]
    assert record["events"][-1]["status"] == "DONE"
    artifact = get(app, f"/api/jobs/{job_id}/artifacts/agent_log.json")
    assert artifact.status == 200 and json.loads(artifact.body)["outcome"] == "fitted"
    assert agent.requests[0]["front"] == saved  # the upload path reached the machine

    health = json.loads(get(app, "/api/health").body)
    assert health["ok"] and health["queued"] == 0


def test_gallery_rows_browse_and_serve(world):
    app, db, root, agent = world
    db.upsert_outfit({"outfit_id": "photo-female-demo", "name": "Photo Shirt", "variant": "",
                      "category": "top", "sex": "female", "age_group": "young_adults",
                      "min_age": 18, "max_age": 35, "simulation_wave": 1,
                      "default_fabric": "cotton", "view_coverage": "front_only",
                      "built": True, "status": "passed", "preview": "outfit.glb"})
    folder = root.outfit("photo-female-demo")
    folder.mkdir(parents=True)
    (folder / "outfit.glb").write_bytes(b"glTF-fake")
    rows = json.loads(get(app, "/api/gallery").body)
    assert rows[0]["outfit_id"] == "photo-female-demo" and rows[0]["built"] == 1
    glb = get(app, "/api/gallery/photo-female-demo/artifacts/outfit.glb")
    assert glb.status == 200 and glb.body == b"glTF-fake"
    assert get(app, "/api/gallery/photo-female-demo/artifacts/../../app.db").status in (400, 404)


def test_bad_agent_requests_are_refused(world):
    app, *_ = world
    assert post(app, "/api/agent/run", b"not json").status == 400
    assert post(app, "/api/agent/run", b"{}").status == 400  # nothing to work on
    assert post(app, "/api/uploads", b"").status == 400
    assert post(app, "/api/uploads", b"x", {"name": ["../escape"]}).status == 201


def test_the_worker_queue_never_steals_an_agent_run(tmp_path):
    """Regression: the FIFO queue picked up agent_* rows and REFUSED them as bad job specs."""
    from fitme.server.queue import JobQueue

    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    agent = FakeAgent(db)
    ran = []

    def runner(payload, folder):
        ran.append(payload)
        return 0, ""

    queue = JobQueue(db, root, runner=runner, poll=0.05)
    queue.start()
    try:
        app = App(db, root, queue=queue, builder=lambda *a, **k: {"ok": True}, agent=agent)
        run = post(app, "/api/agent/run",
                   json.dumps({"workflow": "B", "front": "/tmp/x.jpg"}).encode())
        job_id = json.loads(run.body)["job_id"]
        assert agent.done.wait(5)
        record = db.job(job_id)
        assert record["status"] == "DONE"          # finished by the agent, not the queue
        assert ran == []                            # the worker runner never saw it
        # a real worker job still flows through the queue
        db.submit_job("plain-1", "studio_render", {"x": 1}, str(root.job("plain-1")))
        end = time.time() + 5
        while time.time() < end and not ran:
            time.sleep(0.05)
        assert len(ran) == 1
    finally:
        queue.stop()


def test_the_default_agent_binding_reaches_the_machine(tmp_path, monkeypatch):
    """Regression: the thread called serve() without the db and died silently."""
    from fitme.agent import machine

    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    seen = []

    def fake_serve(db_arg, request, job_id, folder):
        seen.append((db_arg, job_id))
        db_arg.mark_done(job_id, 0, "")

    monkeypatch.setattr(machine, "serve", fake_serve)
    app = App(db, root, queue=None)               # production default agent
    run = post(app, "/api/agent/run",
               json.dumps({"workflow": "B", "front": "/tmp/x.jpg"}).encode())
    job_id = json.loads(run.body)["job_id"]
    end = time.time() + 5
    while time.time() < end and not seen:
        time.sleep(0.05)
    assert seen == [(db, job_id)]                 # the db reached the machine


def test_cancel_sticks_and_jobs_delete(tmp_path):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    app = App(db, root, queue=None, builder=lambda *a, **k: {"ok": True}, agent=FakeAgent(db))
    folder = root.job("j-live")
    folder.mkdir(parents=True)
    (folder / "output2.glb").write_bytes(b"x")
    db.submit_job("j-live", "agent_C", {"workflow": "C"}, str(folder))
    db.mark_running("j-live")
    assert post(app, "/api/jobs/j-live/cancel", b"").status == 200
    assert db.job("j-live")["status"] == "CANCELLED"
    db.mark_done("j-live", 0, "")                        # a slow runner reports back …
    assert db.job("j-live")["status"] == "CANCELLED"     # … and never overwrites the cancel
    assert delete(app, "/api/jobs/j-live").status == 200
    assert db.job("j-live") is None and not folder.exists()
    db.submit_job("j-run", "agent_C", {}, str(root.job("j-run")))
    db.mark_running("j-run")
    assert delete(app, "/api/jobs/j-run").status == 409   # cancel a live job first
    assert delete(app, "/api/jobs/ghost").status == 404


def test_delete_and_head_over_real_http(tmp_path):
    """Regression: the HTTP handler had no do_DELETE — real DELETEs answered 501
    while dispatch()-level tests stayed green."""
    import http.client
    import threading

    from fitme.server.api import make_server

    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    folder = root.job("j1")
    folder.mkdir(parents=True)
    (folder / "x.glb").write_bytes(b"x")
    db.submit_job("j1", "agent_C", {}, str(folder))
    db.mark_running("j1")
    server = make_server(App(db, root, queue=None, builder=lambda *a, **k: {"ok": True},
                             agent=FakeAgent(db)), "127.0.0.1", 0)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        def call(method, path):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request(method, path)
            r = conn.getresponse()
            body = r.read()
            conn.close()
            return r.status, body

        assert call("POST", "/api/jobs/j1/cancel")[0] == 200   # do_POST existed
        status, _ = call("DELETE", "/api/jobs/j1")
        assert status == 200                                   # do_DELETE now exists
        assert db.job("j1") is None
        status, body = call("HEAD", "/api/gallery")
        assert status == 200 and body == b""                   # HEAD: headers only
    finally:
        server.shutdown()
        server.server_close()


def test_delete_artifacts_avatars_and_gallery(tmp_path):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    app = App(db, root, queue=None, builder=lambda *a, **k: {"ok": True}, agent=FakeAgent(db))
    folder = root.job("j1")
    folder.mkdir(parents=True)
    (folder / "output3.mp4").write_bytes(b"v")
    (folder / "output2.glb").write_bytes(b"g")
    db.submit_job("j1", "agent_C", {}, str(folder))
    assert delete(app, "/api/jobs/j1/artifacts/output3.mp4").status == 200
    assert (folder / "output2.glb").exists() and not (folder / "output3.mp4").exists()
    assert delete(app, "/api/jobs/j1/artifacts/nope.bin").status == 404
    af = root.avatar("av1")
    af.mkdir(parents=True)
    (af / "avatar.glb").write_bytes(b"a")
    db.add_avatar("av1", None, "female", 25, 165.0, {"height": 165}, str(af))
    assert delete(app, "/api/avatars/av1").status == 200
    assert db.avatar("av1") is None and not af.exists()
    assert delete(app, "/api/avatars/ghost").status == 404
    gf = root.outfit("o1")
    gf.mkdir(parents=True)
    (gf / "outfit.glb").write_bytes(b"o")
    db.upsert_outfit({"outfit_id": "o1", "name": "dress", "variant": "", "category": "dress",
                      "sex": "female", "age_group": "adult", "min_age": 18, "max_age": 80,
                      "simulation_wave": 1, "default_fabric": "jersey", "view_coverage": "full",
                      "built": 1, "status": "built", "faults": [], "folder": str(gf),
                      "thumbnail": "thumbnail.jpg", "preview": "outfit.glb",
                      "pattern": "pattern.svg", "spec": None})
    assert delete(app, "/api/gallery/o1").status == 200
    assert db.outfit("o1") is None and not gf.exists()
    assert delete(app, "/api/gallery/ghost").status == 404


def test_a_plain_fit_never_bakes_even_with_an_ambient_walk_type(world):
    """2027-01-01 recurrence (agent-8df50949f5): a fit submitted with no
    video opted in still baked. The legacy UI preselects walk_type to
    match the avatar and always sends stage_id, so its payload carries
    both with video=False — walk_type selects the walk, it must never
    trigger the bake. Asserted through the real submit path."""
    from fitme.agent.machine import build_workflow, wants_walk_bake

    app, db, root, agent = world
    avatar_folder = root.avatar("a")
    avatar_folder.mkdir(parents=True, exist_ok=True)
    (avatar_folder / "body.npz").write_bytes(b"body")  # a real avatar folder has its body
    run = post(app, "/api/agent/run", json.dumps({
        "workflow": "C", "avatar": str(avatar_folder), "outfit": "x",
        "video": False, "stage_id": "white_cyclorama",
        "walk_type": "adult_female"}).encode())
    assert run.status == 202
    assert agent.done.wait(5)
    req = agent.requests[0]
    assert wants_walk_bake(req) is False
    assert [st.name for st in build_workflow("C", req).stages] == ["fit_outfit"]


def test_a_fresh_walk_is_generated_not_reused(world):
    """`walk_fresh` (owner, 24 Dec): the Fit tab's default generates a new walk for the
    avatar instead of replaying the cached style — but the category's cloth profile and
    the stage still ride along."""
    app, db, root, agent = world
    from fitme.rampwalk import WalkAssets

    WalkAssets(root.root).build_walk("adult_female")   # cached, so reuse is possible
    avatar_folder = root.avatar("a")
    avatar_folder.mkdir(parents=True, exist_ok=True)
    (avatar_folder / "body.npz").write_bytes(b"body")  # a real avatar folder has its body
    run = post(app, "/api/agent/run", json.dumps({
        "workflow": "C", "avatar": str(root.avatar("a")), "outfit": "x",
        "video": True, "stage_id": "white_cyclorama",
        "walk_type": "adult_female", "walk_fresh": True}).encode())
    assert run.status == 202
    assert agent.done.wait(5)
    req = agent.requests[0]
    assert req["walk_type"] == "adult_female"
    assert "walk_style" not in req            # the cached walk was NOT replayed
    assert req["cloth_profile"]                # the category's cloth dynamics still ride
    assert "walk_fresh" not in req             # the flag is consumed by the server
    # without the flag the cached style is attached as before
    run2 = post(app, "/api/agent/run", json.dumps({
        "workflow": "C", "avatar": str(root.avatar("a")), "outfit": "x",
        "video": True, "stage_id": "white_cyclorama",
        "walk_type": "adult_female"}).encode())
    assert run2.status == 202 and agent.done.wait(5)
    assert "walk_style" in agent.requests[1]


def test_the_avatar_takes_a_weight(world):
    app, *_ = world
    r = post(app, "/api/avatars",
             json.dumps({"sex": "female", "age": 25, "height": 165, "weight": 62}).encode())
    assert r.status == 200
    assert json.loads(r.body)["measurements"]["weight"] == 62   # stored, in kilograms
    bad = post(app, "/api/avatars",
               json.dumps({"sex": "female", "age": 25, "height": 165, "weight": 400}).encode())
    assert bad.status == 400                                     # the plausibility check


def test_the_avatar_card_gets_the_fitted_measurements(tmp_path):
    """Regression: the build's derived girths never reached the record -> 'chest ?'."""
    import types

    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")

    def builder(person, out, avatar_id=None):
        folder = root.avatar(avatar_id)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "avatar.glb").write_bytes(b"glTF")
        (folder / "measurements.json").write_text(json.dumps(
            {"measurements": {"height": 165.0, "chest": 88.5, "waist": 72.0, "hip": 96.3}}))
        return types.SimpleNamespace(measurements={"height": 165.0, "chest": 88.5,
                                                   "waist": 72.0, "hip": 96.3})

    app = App(db, root, queue=None, builder=builder)
    r = post(app, "/api/avatars",
             json.dumps({"sex": "female", "age": 25, "height": 165}).encode())
    assert r.status == 200
    m = json.loads(r.body)["measurements"]
    assert (m["chest"], m["waist"], m["hip"]) == (88.5, 72.0, 96.3)   # fitted values kept
    # an avatar typed before the fix is healed from its folder's measurements.json
    aid = json.loads(r.body)["avatar_id"]
    db.conn.execute("UPDATE avatars SET measurements=? WHERE avatar_id=?",
                    (json.dumps({"height": 165.0}), aid))
    db.conn.commit()
    m2 = json.loads(get(app, f"/api/avatars/{aid}").body)["measurements"]
    assert m2["chest"] == 88.5


def test_reset_button_captures_event_target_before_confirmation(world):
    # The legacy app.js reset handler retired with client/; the SPA's
    # behaviour is covered by avatar-ui tests. Here: the old asset path
    # only redirects into the shell, it never serves script bytes.
    app, *_ = world
    resp = get(app, '/app/app.js')
    assert resp.status == 302 and resp.headers["Location"].startswith("/avatar/")


def test_shared_pipeline_dashboard_has_live_and_completed_job_timers(world):
    # plm-dashboard.js retired with client/; job timers live in the SPA's
    # Studio/Pipeline route now (avatar-ui tests cover the shell). The old
    # asset path redirects instead of serving the retired script.
    app, *_ = world
    resp = get(app, '/app/plm-dashboard.js')
    assert resp.status == 302 and resp.headers["Location"].startswith("/avatar/")
