"""The upgrade prototype is a separate, safely served frontend."""
from pathlib import Path
import os
import sys
import json
import re

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.server import api  # noqa: E402
from fitme.server import static as static_web  # noqa: E402
from fitme.server.db import Database  # noqa: E402
from fitme.server.storage import DataRoot  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    upgrade = tmp_path / "upgrade"
    # Consolidation: the bundle root resolves per call from
    # FITME_UPGRADE_ROOT in fitme.server.static (no module constants).
    monkeypatch.setenv("FITME_UPGRADE_ROOT", str(upgrade))
    return api.App(db, root, builder=lambda *args, **kwargs: None, agent=lambda *args: None)


def get(app, path, method="GET"):
    return app.dispatch(method, path, {}, b"")


def test_missing_upgrade_files_are_reported(app):
    # /upgrade exact redirects into the SPA Studio route; the bundle itself
    # is served at /upgrade/ and honestly 503s while unbuilt.
    page = get(app, "/upgrade")
    assert page.status == 302 and page.headers["Location"] == "/avatar/?view=studio&tab=upgrade"
    page = get(app, "/upgrade/")
    assert page.status == 503 and "FITME_UPGRADE_ROOT" in page.body
    assert get(app, "/upgrade/assets/missing.js").status == 404


def test_upgrade_page_and_assets_are_isolated(app, tmp_path):
    dist = Path(os.environ["FITME_UPGRADE_ROOT"]) / "built"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<script src="/upgrade/assets/main-123.js"></script>')
    (dist / "assets" / "main-123.js").write_bytes(b"export {};")
    (dist / "assets" / "style-123.css").write_bytes(b"body{}")
    (dist / "assets" / "man-123.obj").write_bytes(b"v 0 0 0\n")
    secret = tmp_path / "secret.js"
    secret.write_text("private")
    (dist / "assets" / "link.js").symlink_to(secret)
    page = get(app, "/upgrade/")
    assert page.status == 200 and b'/upgrade/assets/main-123.js' in page.body
    assert get(app, "/upgrade/", "HEAD").status == 200
    assert get(app, "/upgrade").status == 302  # exact path -> SPA Studio route
    for name, mime in (("main-123.js", "text/javascript"), ("style-123.css", "text/css"),
                       ("man-123.obj", "text/plain")):
        response = get(app, "/upgrade/assets/" + name)
        assert response.status == 200 and response.ctype.startswith(mime)
        assert isinstance(response.body, bytes)
    for route in ("/upgrade/assets/../index.html", "/upgrade/assets/../../secret.js",
                  "/upgrade/assets/link.js", "/upgrade/assets/missing.js", "/upgrade/index.html"):
        assert get(app, route).status == 404


def test_upgrade_rejects_symlinked_asset_directory(app, tmp_path):
    dist = Path(os.environ["FITME_UPGRADE_ROOT"]) / "built"
    dist.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.js").write_text("private")
    (dist / "assets").symlink_to(outside, target_is_directory=True)
    assert get(app, "/upgrade/assets/private.js").status == 404


def test_upgrade_models_are_discovered_and_restricted(app, tmp_path):
    models = Path(os.environ["FITME_UPGRADE_ROOT"]) / "assets-obj"
    models.mkdir(parents=True)
    (models / "one.obj").write_bytes(b"v 0 0 0\n")
    (models / "two.OBJ").write_bytes(b"v 1 0 0\n")
    (models / "private.txt").write_text("not a model")
    outside = tmp_path / "outside.obj"
    outside.write_text("private")
    (models / "link.obj").symlink_to(outside)
    manifest = get(app, "/upgrade/models.json")
    assert manifest.status == 200
    assert json.loads(manifest.body) == {"models": ["one.obj", "two.OBJ"]}
    assert get(app, "/upgrade/assets-obj/one.obj").body == b"v 0 0 0\n"
    assert get(app, "/upgrade/assets-obj/two.OBJ", "HEAD").status == 200
    for route in ("/upgrade/assets-obj/../outside.obj", "/upgrade/assets-obj/link.obj",
                  "/upgrade/assets-obj/private.txt", "/upgrade/assets-obj/missing.obj"):
        assert get(app, route).status == 404
    # The server discovers a newly added model without rebuilding the frontend.
    (models / "new.obj").write_text("v 2 0 0\n")
    assert "new.obj" in json.loads(get(app, "/upgrade/models.json").body)["models"]


def test_shipped_upgrade_bundle_and_models_work_without_node(tmp_path):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    application = api.App(db, root, builder=lambda *args, **kwargs: None, agent=lambda *args: None)
    page = get(application, "/upgrade/")
    assert page.status == 200
    body_text = page.body.decode() if isinstance(page.body, bytes) else page.body
    urls = re.findall(r'(?:src|href)="(/upgrade/assets/[^" ]+)"', body_text)
    assert len(urls) >= 2
    for url in urls:
        response = get(application, url)
        assert response.status == 200
        if url.endswith(".js"):
            assert b"models.json" in response.body and b"assets-obj/" in response.body
    models = json.loads(get(application, "/upgrade/models.json").body)["models"]
    assert "EmperorSketchfab.obj" in models
    assert get(application, "/upgrade/assets-obj/EmperorSketchfab.obj").status == 200


def post(app, path, data):
    return app.dispatch("POST", path, {}, json.dumps(data).encode())


def test_avatar_job_builds_and_registers_output(app):
    import time
    from types import SimpleNamespace

    def builder(person, parent, avatar_id):
        folder = parent / avatar_id
        folder.mkdir(parents=True)
        (folder / "avatar.glb").write_bytes(b"avatar")
        (folder / "measurements.json").write_text("{}")
        return SimpleNamespace(measurements={})

    app.builder = builder
    response = post(app, "/api/upgrade/avatar-job", {"sex": "female", "age": 25, "height": 170, "weight": 65})
    assert response.status == 202
    job = json.loads(response.body)
    for _ in range(100):
        row = app.db.job(job["job_id"])
        if row["status"] not in ("QUEUED", "RUNNING"):
            break
        time.sleep(.01)
    assert row["status"] == "DONE", row.get("error")
    assert app.db.avatar(job["avatar_id"])
    assert get(app, f"/api/jobs/{job['job_id']}/artifacts/avatar.glb").body == b"avatar"
    assert post(app, "/api/upgrade/avatar-job", {"sex": "female", "age": 100, "height": 170}).status == 400


def test_fit_job_uses_real_outfit_and_cached_walk(app, monkeypatch):
    from fitme.agent.machine import build_workflow
    from fitme.server.gallery import seed_catalogue
    seed_catalogue(app.db)
    avatar_folder = app.root.avatar("testavatar")
    avatar_folder.mkdir(parents=True, exist_ok=True)
    (avatar_folder / "body.npz").write_bytes(b"body")  # a real avatar folder has its body
    app.db.add_avatar("testavatar", None, "male", 30, 170, {"height": 170}, str(avatar_folder))
    outfit = app.db.gallery()[0]
    submitted = []
    def agent_run(body):
        submitted.append(json.loads(body))
        return api.Response(202, '{"job_id":"agent-test"}')
    monkeypatch.setattr(app, "agent_run", agent_run)
    request = {"avatar_id": "testavatar", "avatar_type": "man", "outfit_id": outfit["outfit_id"], "video": True}
    assert post(app, "/api/upgrade/fit-job", request).status == 202
    run = submitted[-1]
    assert (run["outfit"], run["seconds"], run["walk_type"], run["stage_id"]) == (outfit["outfit_id"], 10, "adult_male", "white_cyclorama")
    for kind in ("adult_male", "adult_female", "kids_boy", "kids_girl"):
        assert app._assets().walk_record(kind)
    assert [stage.name for stage in build_workflow("C", run).stages] == ["fit_outfit", "walk_bake", "walk_render"]
    options = json.loads(get(app, "/api/upgrade/walk-styles").body)
    assert {option["id"] for option in options} >= {"adult_male", "adult_female", "kids_girl", "toddler_unisex"}
    request["walk_type"] = "toddler_unisex"
    assert post(app, "/api/upgrade/fit-job", request).status == 202
    assert submitted[-1]["walk_type"] == "toddler_unisex"
    assert app._assets().walk_record("toddler_unisex")
    request["walk_type"] = "made-up-motion"
    assert post(app, "/api/upgrade/fit-job", request).status == 400
    request["walk_type"] = ["adult_male"]
    assert post(app, "/api/upgrade/fit-job", request).status == 400
    request["walk_type"] = "adult_male"
    request["video"] = False
    assert post(app, "/api/upgrade/fit-job", request).status == 400
    request.pop("walk_type")
    assert post(app, "/api/upgrade/fit-job", request).status == 202
    run = submitted[-1]
    assert "walk_type" not in run and "seconds" not in run
    assert [stage.name for stage in build_workflow("C", run).stages] == ["fit_outfit"]
    request["avatar_type"] = "girl"
    assert post(app, "/api/upgrade/fit-job", request).status == 400


def test_missing_scipy_rejected_before_avatar_job(app, monkeypatch):
    app._default_avatar_builder = True
    monkeypatch.setattr(api.importlib.util, "find_spec", lambda name: None)
    response = post(app, "/api/upgrade/avatar-job", {"sex": "female", "age": 25, "height": 170})
    assert response.status == 503
    error = json.loads(response.body)["error"]
    assert "scipy" in error and "python -m pip install -e ." in error
    assert not app.db.jobs()


def test_avatar_job_log_reports_actual_failure(app, tmp_path):
    from fitme.server.joblog import build_job_log
    job = {"template": "agent_avatar", "status": "BROKE", "error": "No module named 'scipy'"}
    log = build_job_log(job, tmp_path)
    assert log["steps"][0]["status"] == "failed"
    assert "scipy" in log["steps"][0]["errors"][0]
    assert all(step["status"] == "skipped" for step in log["steps"][1:])


def test_direct_avatar_reports_missing_dependency(app):
    def missing(*args, **kwargs):
        raise ModuleNotFoundError("No module named 'scipy'", name="scipy")
    app.builder = missing
    response = post(app, "/api/avatars", {"sex": "female", "age": 25, "height": 170})
    assert response.status == 422
    assert "python -m pip install -e ." in json.loads(response.body)["error"]


def test_preflight_reports_all_missing_packages_and_maps_warp(app, monkeypatch):
    app._default_avatar_builder = True
    monkeypatch.setattr(api.importlib.util, "find_spec", lambda name: None if name in ("warp", "scipy") else object())
    diagnostics = json.loads(get(app, "/api/upgrade/diagnostics").body)
    assert {item["module"] for item in diagnostics["dependencies"] if not item["present"]} == {"warp", "scipy"}
    assert "Presence only" in diagnostics["note"]
    response = post(app, "/api/upgrade/avatar-job", {"sex": "female", "age": 25, "height": 170})
    assert response.status == 503
    text = json.loads(response.body)["error"]
    assert "warp-lang==1.20.1" in text and "scipy==1.17.1" in text
    assert not app.db.jobs()


def test_old_warp_error_has_avatar_step_and_repair_advice(app, tmp_path):
    from fitme.server.joblog import build_job_log
    error = '''ValueError: {"error": "the avatar could not be built: No module named 'warp'"}'''
    log = build_job_log({"template": "agent_avatar", "status": "BROKE", "error": error}, tmp_path)
    assert log["steps"][0]["status"] == "failed"
    assert "warp-lang==1.20.1" in log["recommendations"][0]
    assert "python -m pip install -e ." in log["recommendations"][0]
    assert error in log["errors"]


def test_avatar_log_does_not_claim_outputs_on_failure(tmp_path):
    from fitme.server.joblog import build_job_log
    job = {"template": "agent_avatar", "status": "BROKE", "error": "missing module"}
    step = build_job_log(job, tmp_path)["steps"][0]
    assert step["status"] == "failed" and not step["items"]
    job["status"] = "RUNNING"
    job["error"] = ""
    assert build_job_log(job, tmp_path)["steps"][0]["status"] == "running"


def test_delete_all_jobs_skips_active_and_has_no_hundred_job_limit(app):
    for i in range(103):
        job_id = f"bulk-{i}"
        folder = app.root.job(job_id)
        folder.mkdir()
        (folder / "output2.glb").write_bytes(b"output")
        app.db.submit_job(job_id, "test", {}, str(folder))
        if i != 102:
            app.db.mark_done(job_id, 0)
    result = json.loads(get(app, "/api/jobs", "DELETE").body)
    assert len(result["deleted"]) == 102
    assert result["skipped_active"] == ["bulk-102"]
    assert not result["errors"]
    assert app.db.job("bulk-102") is not None
    assert (app.root.job("bulk-102") / "output2.glb").exists()
    assert app.db.job("bulk-0") is None


def test_delete_outputs_only_deletes_listed_finished_files_and_retains_job(app):
    for job_id, complete in (("finished", True), ("active", False)):
        folder = app.root.job(job_id)
        folder.mkdir()
        (folder / "output2.glb").write_bytes(b"model")
        (folder / "log.txt").write_text("keep")
        app.db.submit_job(job_id, "test", {}, str(folder))
        if complete:
            app.db.mark_done(job_id, 0)
    result = json.loads(get(app, "/api/outputs", "DELETE").body)
    assert result["deleted"] == [{"job_id": "finished", "file": "output2.glb"}]
    assert result["skipped_active"] == [{"job_id": "active", "file": "output2.glb"}]
    assert not result["errors"]
    assert app.db.job("finished") is not None
    assert (app.root.job("finished") / "log.txt").read_text() == "keep"
    assert not (app.root.job("finished") / "output2.glb").exists()
    assert (app.root.job("active") / "output2.glb").exists()


def test_delete_outputs_removes_built_preview_without_deleting_gallery_record(app):
    folder = app.root.job("photo-job")
    sub = folder / "photo-outfit"
    sub.mkdir(parents=True)
    (sub / "outfit.glb").write_bytes(b"mesh")
    (sub / "outfit.json").write_text(json.dumps({"outfit_id": "photo-outfit", "name": "Photo"}))
    app.db.submit_job("photo-job", "test", {}, str(folder))
    app.db.mark_done("photo-job", 0)
    app.db.upsert_outfit({"outfit_id": "photo-outfit", "name": "Photo", "variant": "",
        "category": "dress", "sex": "female", "age_group": "adult", "min_age": 18,
        "max_age": 80, "simulation_wave": 1, "default_fabric": "cotton", "built": 1,
        "view_coverage": "front_back", "status": "passed",
        "folder": str(sub), "preview": "outfit.glb"})
    result = json.loads(get(app, "/api/outputs", "DELETE").body)
    assert result["deleted"] == [{"job_id": "photo-job", "file": "photo-outfit/outfit.glb"}]
    assert (sub / "outfit.json").exists()
    assert app.db.outfit("photo-outfit")["preview"] is None


def test_avatar_skin_preset_is_validated_built_and_saved(app):
    import time
    from types import SimpleNamespace
    captured = []
    def builder(person, parent, avatar_id, skin=None):
        captured.append(skin)
        folder = parent / avatar_id
        folder.mkdir(parents=True)
        (folder / 'avatar.glb').write_bytes(b'avatar')
        (folder / 'body.npz').write_bytes(b'body')  # real builders always write it
        (folder / 'measurements.json').write_text('{}')
        return SimpleNamespace(measurements={})
    app.builder = builder
    assert post(app, '/api/upgrade/avatar-job', {'sex': 'female', 'age': 25,
                'height': 170, 'skin': 'not-a-colour'}).status == 400
    response = post(app, '/api/upgrade/avatar-job', {'sex': 'female', 'age': 25,
                    'height': 170, 'skin': '#372821'})
    assert response.status == 202
    job = json.loads(response.body)
    for _ in range(100):
        row = app.db.job(job['job_id'])
        if row['status'] not in ('RUNNING', 'QUEUED'):
            break
        time.sleep(.01)
    assert row['status'] == 'DONE' and captured == ['#372821']
    records = json.loads(get(app, '/api/avatars').body)
    assert next(a for a in records if a['avatar_id'] == job['avatar_id'])['skin'] == '#372821'
