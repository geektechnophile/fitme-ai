"""Phase 4: the API process is light — heavy engines are lazy/worker-side.

These run in an environment without torch/bpy (like the sandbox) and prove the
degraded behaviours the split api image relies on: jobs POST without a queue is
a clean 503, and an avatar build without torch is the mapped dependency error,
not a crash or a 500.
"""

import importlib.util
import json

import pytest


@pytest.fixture()
def app(tmp_path):
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    return App(Database(tmp_path / "app.db"), DataRoot(tmp_path / "data"), queue=None)


def test_jobs_post_without_queue_is_accepted_for_an_external_runner(app):
    # Phase 6: with no in-process queue the API writes the job row itself; the
    # jobs-only runner polls the jobs table and picks it up within one interval.
    payload = {"schema_version": "1.0",
               "identifiers": {"job_id": "light-1", "template": "studio_render"},
               "geometry_inputs": {"body": "body.npz"},
               "outputs_and_telemetry": {"folder": "unused"}}
    resp = app.dispatch("POST", "/api/jobs", {}, json.dumps(payload).encode())
    assert resp.status == 201
    row = app.db.job("light-1")
    assert row is not None and row["status"] == "QUEUED"


@pytest.mark.skipif(importlib.util.find_spec("torch") is not None,
                    reason="only meaningful where torch is absent (the light api image)")
def test_avatar_build_without_torch_is_a_dependency_error(app):
    payload = {"sex": "female", "age": 25, "height": 162, "avatar_id": "light-woman"}
    resp = app.dispatch("POST", "/api/avatars", {}, json.dumps(payload).encode())
    assert resp.status == 422
    # The mapped, human-readable dependency message (warp is imported before torch).
    assert "missing Python modules" in resp.body
    assert any(name in resp.body for name in ("torch", "warp", "anny"))


def test_heavy_modules_are_not_imported_by_the_api_chain():
    # Subprocess: a full-suite run may legitimately have imported torch elsewhere.
    import os
    import subprocess
    import sys

    import fitme

    env = dict(os.environ)
    server_root = str(__import__("pathlib").Path(fitme.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = server_root + os.pathsep + env.get("PYTHONPATH", "")
    code = ("import sys, fitme.server.api, fitme.avatar, fitme.rampwalk, fitme.library;"
            "print(','.join(m for m in ('bpy','torch','anny','warp','mediapipe','ultralytics','cv2')"
            " if m in sys.modules))")
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         timeout=120, env=env)
    assert run.returncode == 0, run.stderr[-500:]
    assert run.stdout.strip() == ""
