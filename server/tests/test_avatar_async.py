"""Phase 5 step 3: async avatar builds through the job queue.

Covers the split() person mode, the avatar_job template adapter (with the
real builder faked — no torch/bpy needed), the API async branch, and the
queue-side registration that turns a finished job into an avatar row.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

PERSON = {"sex": "female", "age": 25, "height": 162, "chest": 88, "waist": 72, "hip": 96}


def _job_payload(**geo_over):
    geo = {"body": "body.npz"}
    geo.update(geo_over)
    return {"schema_version": "1.0",
            "identifiers": {"job_id": "j1", "template": "avatar_build", "avatar_id": "a1"},
            "geometry_inputs": geo,
            "outputs_and_telemetry": {"folder": "f", "output": "avatar.glb",
                                      "report": "check.json"}}


def test_split_person_mode_routes_to_avatar_job():
    from fitme.job import Job, split

    module, legacy = split(Job.model_validate(_job_payload(person=PERSON, skin="#c08f73")))
    assert module == "fitme.avatar_job"
    assert set(legacy) == {"person", "skin", "avatar_id", "folder", "output", "report"}
    assert legacy["person"] == PERSON and legacy["skin"] == "#c08f73"


def test_split_prebuilt_mode_is_unchanged():
    from fitme.job import Job, split

    module, legacy = split(Job.model_validate(_job_payload(
        levels={"chest": 1.2}, textures={"colour": "c.png", "surface": "s.png"})))
    assert module == "fitme.blender.avatar"
    assert set(legacy) == {"avatar_id", "body", "levels", "colour", "surface",
                           "output", "report"}


class FakeQueue:
    def __init__(self):
        self.submitted = []

    def submit(self, job_id, template, payload, avatar_id=None, outfit_id=None):
        self.submitted.append((job_id, template, payload, avatar_id))
        return {"job_id": job_id, "status": "QUEUED"}


def _app(tmp_path, queue):
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    def no_build(*a, **k):
        raise AssertionError("the sync builder must not run for an async build")

    return App(Database(tmp_path / "app.db"), DataRoot(tmp_path / "data"),
               queue=queue, builder=no_build)


def test_api_async_avatar_submits_a_person_job(tmp_path):
    queue = FakeQueue()
    app = _app(tmp_path, queue)
    resp = app.dispatch("POST", "/api/avatars", {},
                        json.dumps({**PERSON, "avatar_id": "async-woman",
                                    "skin": "#C08F73", "async": True}).encode())
    assert resp.status == 202
    body = json.loads(resp.body)
    assert body["avatar_id"] == "async-woman" and body["status"] == "QUEUED"
    job_id, template, payload, avatar_id = queue.submitted[0]
    assert template == "avatar_build" and avatar_id == "async-woman"
    geo = payload["geometry_inputs"]
    assert geo["person"]["chest"] == 88 and geo["skin"] == "#C08F73"
    assert payload["identifiers"]["job_id"] == job_id


def test_api_async_avatar_without_queue_is_a_clean_503(tmp_path):
    app = _app(tmp_path, queue=None)
    resp = app.dispatch("POST", "/api/avatars", {},
                        json.dumps({**PERSON, "async": True}).encode())
    assert resp.status == 503 and "queue" in resp.body


def test_api_async_avatar_duplicate_pending_is_409(tmp_path):
    queue = FakeQueue()
    app = _app(tmp_path, queue)
    app.db.submit_job("avatar-pending", "avatar_build",
                      {"identifiers": {"job_id": "avatar-pending", "template": "avatar_build",
                                       "avatar_id": "dup-woman"},
                       "geometry_inputs": {"body": "b.npz", "person": PERSON}},
                      str(tmp_path / "jobfolder"), avatar_id="dup-woman")
    resp = app.dispatch("POST", "/api/avatars", {},
                        json.dumps({**PERSON, "avatar_id": "dup-woman", "async": True}).encode())
    assert resp.status == 409 and queue.submitted == []


def test_queue_collect_registers_the_finished_avatar(tmp_path):
    from fitme.server.db import Database
    from fitme.server.queue import JobQueue
    from fitme.server.storage import DataRoot

    db = Database(tmp_path / "app.db")
    root = DataRoot(tmp_path / "data")
    queue = JobQueue(db, root, runner=lambda payload, folder: (0, ""))
    folder = root.job("avatar-job1")
    folder.mkdir(parents=True)
    (folder / "measurements.json").write_text(json.dumps({"chest": 87.5, "height": 161.9}))
    (folder / "avatar.glb").write_bytes(b"glTF")
    (folder / "body.npz").write_bytes(b"npz")
    payload = {"identifiers": {"job_id": "avatar-job1", "template": "avatar_build",
                               "avatar_id": "reg-woman"},
               "geometry_inputs": {"body": "b.npz", "person": PERSON}}
    db.submit_job("avatar-job1", "avatar_build", payload, str(folder), avatar_id="reg-woman")
    db.mark_done("avatar-job1", 0)
    queue._collect("avatar-job1", folder)

    row = db.avatar("reg-woman")
    # the row points at the canonical avatar home, not the build's job folder
    # (job-folder paths leaking into later fits caused the body.npz bug)
    assert row is not None and row["folder"] == str(root.avatar("reg-woman"))
    assert (root.avatar("reg-woman") / "body.npz").is_file()
    assert (folder / "body.npz").is_file()  # the job folder keeps its own copy
    measurements = json.loads(row["measurements"])
    assert measurements["chest"] == 87.5  # measured wins over typed, as in the sync API
    assert measurements["waist"] == 72  # typed value survives where unmeasured


def test_avatar_job_adapter_copies_artifacts_and_writes_check(tmp_path, monkeypatch):
    import fitme.avatar as avatar_mod
    import fitme.avatar_job as avatar_job

    class FakeFileCheck:
        def model_dump(self, mode=None):
            return {"ok": True, "closed_surface": True, "every_vertex_follows_a_bone": True,
                    "feet_on_floor": True, "faces_viewer": True, "measured_cm": {"chest": 88.0}}

    def fake_build(person, out, avatar_id=None, skin=None):
        dest = Path(out) / avatar_id
        dest.mkdir(parents=True)
        (dest / "avatar.glb").write_bytes(b"glTF")
        (dest / "body.npz").write_bytes(b"npz")
        (dest / "measurements.json").write_text(json.dumps({"chest": 88.0}))
        return SimpleNamespace(file_check=FakeFileCheck())

    monkeypatch.setattr(avatar_mod, "build_avatar", fake_build)
    folder = tmp_path / "job1"
    job_file = tmp_path / "legacy.json"
    job_file.write_text(json.dumps({"person": PERSON, "skin": "#C08F73",
                                    "avatar_id": "adapter-woman", "folder": str(folder),
                                    "output": "avatar.glb", "report": "check.json"}))
    assert avatar_job.main(str(job_file)) == 0
    assert (folder / "avatar.glb").read_bytes() == b"glTF"
    check = json.loads((folder / "check.json").read_text())
    assert check["avatar_id"] == "adapter-woman" and check["closed_surface"] is True
    assert json.loads((folder / "appearance.json").read_text()) == {"skin": "#c08f73"}
    assert (folder / "manifest.json").is_file()
    assert not (folder.parent / f".{folder.name}.avatar-src").exists()


def test_avatar_job_refuses_a_bad_person(tmp_path):
    import fitme.avatar_job as avatar_job

    job_file = tmp_path / "legacy.json"
    job_file.write_text(json.dumps({"person": {"sex": "female"}, "avatar_id": "x",
                                    "folder": str(tmp_path / "j")}))
    assert avatar_job.main(str(job_file)) == 2
