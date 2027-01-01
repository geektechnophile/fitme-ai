"""The avatar body-path bug (2026-12-31): async avatar builds registered to
their job folder, so later fits/walks chased `<root>/jobs/avatar-<job>/body.npz`
that was never written there. Registration now copies artifacts to the
canonical `avatars/<id>` home, resolution heals stale rows, the avatar job
fails loudly on missing artifacts, and run_fit faults clearly."""

import json
from pathlib import Path

import pytest

from fitme.server.db import Database
from fitme.server.queue import JobQueue
from fitme.server.storage import (DataRoot, heal_avatar_folders,
                                  resolve_avatar_folder)

PERSON = {"sex": "female", "age": 25, "height": 162,
          "chest": 88, "waist": 72, "hip": 96}


@pytest.fixture
def world(tmp_path):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    return root, db


def _seed_async_build(root, db, avatar_id="avatar-abc123", job_id="avatar-job1",
                      body=True):
    """A finished async avatar build exactly as the bug left it: artifacts in
    the job folder, and (pre-fix) the row pointing at that job folder."""
    folder = root.job(job_id)
    folder.mkdir(parents=True, exist_ok=True)
    if body:
        (folder / "body.npz").write_bytes(b"body")
    (folder / "avatar.glb").write_bytes(b"glb")
    (folder / "measurements.json").write_text("{}")
    payload = {"geometry_inputs": {"person": PERSON},
               "identifiers": {"avatar_id": avatar_id}}
    db.submit_job(job_id, "avatar_build", payload, str(folder), avatar_id=avatar_id)
    db.mark_done(job_id, 0)
    return folder


def test_registration_copies_artifacts_to_the_canonical_avatar_folder(world):
    root, db = world
    folder = _seed_async_build(root, db)
    queue = JobQueue(db, root, runner=lambda payload, f: (0, ""))
    queue._register_avatar("avatar-job1", folder)
    row = db.avatar("avatar-abc123")
    assert row is not None
    assert Path(row["folder"]) == root.avatar("avatar-abc123")
    assert (root.avatar("avatar-abc123") / "body.npz").is_file()
    assert (root.avatar("avatar-abc123") / "avatar.glb").is_file()
    # the job folder keeps its own copies for the job-artifact views
    assert (folder / "body.npz").is_file()


def test_registration_never_registers_a_hollow_avatar(world):
    root, db = world
    folder = _seed_async_build(root, db, body=False)
    queue = JobQueue(db, root, runner=lambda payload, f: (0, ""))
    queue._register_avatar("avatar-job1", folder)
    assert db.avatar("avatar-abc123") is None


def test_resolve_by_id_heals_a_stale_job_folder_row(world):
    root, db = world
    stale = root.job("avatar-oldjob")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-abc123", None, "female", 25, 162, {}, str(stale))
    canonical = root.avatar("avatar-abc123")
    canonical.mkdir(parents=True)
    (canonical / "body.npz").write_bytes(b"body")
    resolved = resolve_avatar_folder(root.root, db, "avatar-abc123")
    assert resolved == canonical
    assert db.avatar("avatar-abc123")["folder"] == str(canonical)


def test_resolve_by_stale_folder_path_finds_the_row(world):
    root, db = world
    stale = root.job("avatar-oldjob")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-abc123", None, "female", 25, 162, {}, str(stale))
    canonical = root.avatar("avatar-abc123")
    canonical.mkdir(parents=True)
    (canonical / "body.npz").write_bytes(b"body")
    assert resolve_avatar_folder(root.root, db, str(stale)) == canonical


def test_resolve_unknown_avatar_lists_every_tried_folder(world):
    root, db = world
    with pytest.raises(ValueError, match="no avatar body found"):
        resolve_avatar_folder(root.root, db, "avatar-missing")


def test_startup_heal_repoints_rows_whose_body_moved(world):
    root, db = world
    stale = root.job("avatar-oldjob")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-abc123", None, "female", 25, 162, {}, str(stale))
    canonical = root.avatar("avatar-abc123")
    canonical.mkdir(parents=True)
    (canonical / "body.npz").write_bytes(b"body")
    healthy = root.avatar("avatar-ok")
    healthy.mkdir(parents=True)
    (healthy / "body.npz").write_bytes(b"body")
    db.add_avatar("avatar-ok", None, "male", 30, 178, {}, str(healthy))
    assert heal_avatar_folders(db, root.root) == 1
    assert db.avatar("avatar-abc123")["folder"] == str(canonical)
    assert db.avatar("avatar-ok")["folder"] == str(healthy)


def test_avatar_job_fails_loudly_when_the_builder_artifacts_are_missing(tmp_path, monkeypatch):
    from fitme import avatar_job

    def fake_build(person, staging, avatar_id=None, skin=None):
        folder = Path(staging) / avatar_id
        folder.mkdir(parents=True)
        (folder / "measurements.json").write_text("{}")  # body.npz/glb never produced
        return object()

    monkeypatch.setattr("fitme.avatar.build_avatar", fake_build)
    folder = tmp_path / "jobs" / "avatar-job9"
    job_file = tmp_path / "job.json"
    job_file.write_text(json.dumps({"folder": str(folder), "avatar_id": "a1",
                                    "person": PERSON}))
    assert avatar_job.main(str(job_file)) == 1
    assert not (folder / "body.npz").exists()


def test_run_fit_faults_clearly_when_the_body_is_absent(tmp_path):
    from fitme.agent import machine

    report = machine.run_fit({"avatar": str(tmp_path / "nope"), "out": str(tmp_path)})
    assert report["outcome"] == "broke"
    assert "body.npz" in " ".join(report["faults"])
    assert "rebuild" in " ".join(report["faults"])


def _app_with_fake_agent(db, root, seen):
    from fitme.server.api import App

    def fake_agent(request, job_id, folder):
        seen.update(request)
        seen["job_id"] = job_id

    return App(db, root, queue=None, agent=fake_agent, builder=lambda *a, **k: None)


def test_agent_run_resolves_a_bare_avatar_id_to_its_body_folder(world):
    root, db = world
    stale = root.job("avatar-oldjob")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-abc123", None, "female", 25, 162, {}, str(stale))
    canonical = root.avatar("avatar-abc123")
    canonical.mkdir(parents=True)
    (canonical / "body.npz").write_bytes(b"body")
    seen = {}
    app = _app_with_fake_agent(db, root, seen)
    resp = app.agent_run(json.dumps(
        {"workflow": "C", "avatar": "avatar-abc123", "outfit": "some-outfit"}).encode())
    assert resp.status == 202
    app._asset_threads[-1].join(timeout=5)
    assert seen["avatar"] == str(canonical)


def test_agent_run_rejects_an_unknown_avatar_with_a_clear_400(world):
    root, db = world
    app = _app_with_fake_agent(db, root, {})
    resp = app.agent_run(json.dumps(
        {"workflow": "C", "avatar": "avatar-missing", "outfit": "some-outfit"}).encode())
    assert resp.status == 400
    body = resp.body.decode() if isinstance(resp.body, bytes) else resp.body
    assert "no avatar body found" in body


def test_resolve_adopts_a_body_stranded_in_an_old_build_job_folder(world):
    root, db = world
    stale = root.job("avatar-oldjob")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-abc123", None, "female", 25, 162, {}, str(stale))
    stranded = root.job("avatar-build99")
    stranded.mkdir(parents=True)
    (stranded / "body.npz").write_bytes(b"body")
    (stranded / "measurements.json").write_text(
        json.dumps({"avatar_id": "avatar-abc123"}))
    resolved = resolve_avatar_folder(root.root, db, "avatar-abc123")
    assert resolved == root.avatar("avatar-abc123")
    assert (resolved / "body.npz").is_file()
    assert db.avatar("avatar-abc123")["folder"] == str(resolved)


def test_startup_heal_adopts_stranded_bodies(world):
    root, db = world
    stale = root.job("avatar-oldjob")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-abc123", None, "female", 25, 162, {}, str(stale))
    stranded = root.job("avatar-build99")
    stranded.mkdir(parents=True)
    (stranded / "body.npz").write_bytes(b"body")
    (stranded / "measurements.json").write_text(
        json.dumps({"avatar_id": "avatar-abc123"}))
    assert heal_avatar_folders(db, root.root) == 1
    assert db.avatar("avatar-abc123")["folder"] == str(root.avatar("avatar-abc123"))
    assert (root.avatar("avatar-abc123") / "body.npz").is_file()


def test_avatars_listing_hides_hollow_rows_and_heals_stale_ones(world):
    """2027-01-01 incident: a pre-fix hollow row (folder = dead job folder,
    body nowhere) stayed selectable, so the picker offered an avatar that
    could only dead-end a fit. The listing now heals rows whose body is
    findable (stale folder, stranded build folder) and hides the rest."""
    root, db = world
    # hollow: row exists, body exists nowhere
    hollow_folder = root.job("avatar-deadjob")
    hollow_folder.mkdir(parents=True)
    db.add_avatar("avatar-hollow", None, "female", 25, 162, {}, str(hollow_folder))
    # healthy: canonical home with body
    good = root.avatar("avatar-good")
    good.mkdir(parents=True)
    (good / "body.npz").write_bytes(b"body")
    db.add_avatar("avatar-good", None, "male", 30, 178, {}, str(good))
    # stranded: row points at an empty job folder, body in a build job folder
    stale = root.job("avatar-oldjob2")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-stranded", None, "female", 25, 162, {}, str(stale))
    stranded = root.job("avatar-build77")
    stranded.mkdir(parents=True)
    (stranded / "body.npz").write_bytes(b"body")
    (stranded / "measurements.json").write_text(
        json.dumps({"avatar_id": "avatar-stranded"}))

    app = _app_with_fake_agent(db, root, {})
    resp = app.avatars("GET", b"")
    assert resp.status == 200
    records = json.loads(resp.body)
    listed = {r["avatar_id"] for r in records}
    assert listed == {"avatar-good", "avatar-stranded"}  # hollow row hidden
    # the stranded avatar was adopted into its canonical home during listing
    canonical = root.avatar("avatar-stranded")
    assert (canonical / "body.npz").is_file()
    assert db.avatar("avatar-stranded")["folder"] == str(canonical)


def test_serve_fails_fast_when_the_avatar_body_exists_nowhere(world):
    """serve() must end the run in seconds with the resolver's clear fault —
    no stage may start (and no fitting child may die 36 s later on a raw
    ENOENT). The job lands BROKE with the rebuild instruction."""
    from fitme.agent import machine

    root, db = world
    folder = root.job("agent-fastfail")
    folder.mkdir(parents=True, exist_ok=True)
    db.submit_job("agent-fastfail", "agent_C",
                  {"workflow": "C", "avatar": "avatar-missing", "outfit": "o1"},
                  str(folder))
    db.mark_running("agent-fastfail")
    report = machine.serve(db, {"workflow": "C", "avatar": "avatar-missing",
                                "outfit": "o1"}, "agent-fastfail", str(folder))
    assert report["outcome"] == "broke"
    assert "no avatar body found" in " ".join(report["faults"])
    assert "stages" not in report  # nothing executed
    assert db.job("agent-fastfail")["status"] == "BROKE"


def test_resolve_adopts_a_body_named_only_by_the_jobs_table(world):
    """A stranded body whose measurements.json is the flat body-service
    format (no avatar_id) is still adoptable: the build job row in the
    jobs table names this avatar and its folder. Without this the avatar
    vanished from the picker after a refresh (owner report, 2027-01-02)."""
    root, db = world
    stale = root.job("avatar-oldjob9")
    stale.mkdir(parents=True)
    db.add_avatar("avatar-abc123", None, "female", 25, 162, {}, str(stale))
    stranded = root.job("avatar-build42")
    stranded.mkdir(parents=True)
    (stranded / "body.npz").write_bytes(b"body")
    (stranded / "avatar.glb").write_bytes(b"glb")
    (stranded / "measurements.json").write_text(json.dumps({"chest": 88.0}))
    db.submit_job("avatar-build42", "avatar_build",
                  {"identifiers": {"avatar_id": "avatar-abc123"},
                   "geometry_inputs": {"person": PERSON}},
                  str(stranded), avatar_id="avatar-abc123")
    db.mark_done("avatar-build42", 0)
    resolved = resolve_avatar_folder(root.root, db, "avatar-abc123")
    assert resolved == root.avatar("avatar-abc123")
    assert (resolved / "body.npz").is_file()
    assert (resolved / "avatar.glb").is_file()


def test_avatars_listing_discovers_a_canonical_folder_without_a_row(world):
    """A built avatar whose registry row is missing (lost/stale registry)
    is re-registered from its canonical folder + measurements.json during
    listing, so it stays pickable in Avatar & Fit after a refresh."""
    root, db = world
    folder = root.avatar("avatar-orphan1")
    folder.mkdir(parents=True)
    (folder / "body.npz").write_bytes(b"body")
    (folder / "avatar.glb").write_bytes(b"glb")
    (folder / "measurements.json").write_text(json.dumps({
        "avatar_id": "avatar-orphan1", "sex": "male", "age": 31,
        "typed": {"height": 178}, "measurements": {"height": 178.0}}))
    app = _app_with_fake_agent(db, root, {})
    resp = app.avatars("GET", b"")
    assert resp.status == 200
    records = json.loads(resp.body)
    listed = {r["avatar_id"]: r for r in records}
    assert "avatar-orphan1" in listed
    assert listed["avatar-orphan1"]["sex"] == "male"
    assert db.avatar("avatar-orphan1") is not None
    # a staging dot-folder with a body is never discovered as an avatar
    staging = root.root / "avatars" / ".avatar-orphan1.tmp"
    staging.mkdir(parents=True)
    (staging / "body.npz").write_bytes(b"body")
    (staging / "measurements.json").write_text(
        json.dumps({"avatar_id": ".avatar-orphan1.tmp", "sex": "male", "age": 31}))
    resp = app.avatars("GET", b"")
    assert ".avatar-orphan1.tmp" not in {r["avatar_id"] for r in json.loads(resp.body)}


def test_delete_avatar_removes_stale_and_canonical_folders(world):
    """Deleting an avatar whose row points at a stale job folder also
    removes the canonical copy, so folder discovery cannot resurrect it."""
    root, db = world
    stale = root.job("avatar-oldjob7")
    stale.mkdir(parents=True)
    (stale / "avatar.glb").write_bytes(b"glb")
    canonical = root.avatar("avatar-del1")
    canonical.mkdir(parents=True)
    (canonical / "body.npz").write_bytes(b"body")
    db.add_avatar("avatar-del1", None, "female", 25, 162, {}, str(stale))
    app = _app_with_fake_agent(db, root, {})
    resp = app.avatar_one("DELETE", "avatar-del1", None)
    assert resp.status == 200
    assert not stale.exists() and not canonical.exists()
    listed = {r["avatar_id"] for r in json.loads(app.avatars("GET", b"").body)}
    assert "avatar-del1" not in listed

