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


def test_the_client_screens_are_served(world):
    app, *_ = world
    page = get(app, "/app")
    assert page.status == 200 and "FitMe AI" in page.body
    for name, marker in (("app.js", "thin mobile client"), ("style.css", "mobile-first")):
        served = get(app, f"/app/{name}")
        assert served.status == 200 and marker in served.body
    assert get(app, "/app/../../etc/passwd").status == 404    # no traversal
    assert get(app, "/app/server.py").status == 404           # only the allowlist
    # the original browse page stays where it was
    assert get(app, "/").status == 200 and "gallery" in get(app, "/").body.lower()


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
    assert [e["status"] for e in record["events"]] == ["QUEUED", "RUNNING", "DONE"]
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
