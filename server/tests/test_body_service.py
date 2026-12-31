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
