"""Phase 5 step 1: the body component is one callable, importable torch-free."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest


def test_service_imports_without_loading_torch():
    import fitme

    env = dict(os.environ)
    server_root = str(Path(fitme.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = server_root + os.pathsep + env.get("PYTHONPATH", "")
    code = ("import sys, fitme.body.service;"
            "print('torch' in sys.modules or 'bpy' in sys.modules)")
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         timeout=120, env=env)
    assert run.returncode == 0, run.stderr[-500:]
    assert run.stdout.strip() == "False"


@pytest.mark.skipif(importlib.util.find_spec("torch") is None,
                    reason="building a body needs torch/anny (absent in this sandbox)")
def test_build_body_returns_a_measured_body():
    from fitme.avatar import Person
    from fitme.body.service import build_body

    person = Person(sex="female", age=25, height=162, chest=88, waist=72, hip=96)
    body, measured = build_body(person.sex, person.age, person.targets())
    assert body.vertices.ndim == 2 and len(body.vertices) > 0
    assert measured["stature"] == pytest.approx(1.62, abs=0.02)


def test_cli_probe_check_and_refusal(tmp_path, capsys):
    import json as _json

    from fitme.body.service import main

    assert main(["--probe"]) == 0
    probe = _json.loads(capsys.readouterr().out)
    assert probe["component"] == "fitme.body" and "torch" in probe

    good = tmp_path / "body-job.json"
    good.write_text(_json.dumps({"sex": "female", "age": 25,
                                 "targets": {"stature": 1.62}, "folder": str(tmp_path / "out")}))
    assert main(["--check", str(good)]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text(_json.dumps({"sex": "female"}))
    assert main([str(bad)]) == 2
    assert main([str(tmp_path / "missing.json")]) == 2


@pytest.mark.skipif(importlib.util.find_spec("torch") is not None,
                    reason="the missing-dependency path only exists where torch is absent")
def test_cli_job_without_torch_is_exit_1_not_a_crash(tmp_path):
    import json as _json

    from fitme.body.service import main

    job = tmp_path / "job.json"
    job.write_text(_json.dumps({"sex": "female", "age": 25, "targets": {"stature": 1.62},
                                "folder": str(tmp_path / "out")}))
    assert main([str(job)]) == 1


def test_write_body_artifacts_commits_a_verifiable_manifest(tmp_path):
    import json as _json

    from fitme.body.service import write_body_artifacts
    from fitme.contracts.manifests import load_manifest, verify_manifest

    class FakeBody:
        def save(self, path):
            Path(path).write_bytes(b"fake-npz")

    result = write_body_artifacts(FakeBody(), {"stature": 1.62}, tmp_path / "avatar1")
    assert Path(result["body"]).read_bytes() == b"fake-npz"
    assert _json.loads(Path(result["measurements"]).read_text()) == {"stature": 1.62}
    manifest = load_manifest(tmp_path / "avatar1")
    assert manifest.subject_type == "body" and manifest.producer == "fitme.body"
    assert verify_manifest(tmp_path / "avatar1")["ok"] is True
