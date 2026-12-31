"""Phase 5: the garment component seam — spec validation, look, CLI, imports."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError


def _spec() -> dict:
    return {"name": "Test shirt", "pieces": [
        {"name": "Shirt", "kind": "top", "fabric": "cotton", "look": {"colour": "#112233"}},
        {"name": "Trousers", "kind": "trousers", "fabric": "denim", "look": {"colour": "#445566"}},
    ]}


def test_load_spec_validates_the_closed_vocabulary():
    from fitme.garment.service import load_spec
    from fitme.garment.spec import GarmentSpec

    spec = load_spec(_spec())
    assert isinstance(spec, GarmentSpec) and len(spec.pieces) == 2
    with pytest.raises(ValidationError):
        load_spec({"name": 1, "pieces": []})
    with pytest.raises(ValidationError):
        load_spec({**_spec(), "surprise": True})


def test_apply_look_through_the_service():
    from fitme.garment.service import apply_look
    from fitme.garment.spec import Fabric

    out = apply_look(_spec(), {"palette_id": "sage", "fabric": "linen"})
    assert all(p.look.colour == "#9caf88" and p.fabric == Fabric.linen for p in out.pieces)
    with pytest.raises(ValueError):
        apply_look(_spec(), {"fabric": "plastic"})


def test_service_imports_without_torch_or_bpy():
    import fitme

    env = dict(os.environ)
    server_root = str(Path(fitme.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = server_root + os.pathsep + env.get("PYTHONPATH", "")
    code = ("import sys, fitme.garment.service;"
            "print(','.join(m for m in ('torch','bpy','anny','warp') if m in sys.modules))")
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         timeout=120, env=env)
    assert run.returncode == 0, run.stderr[-500:]
    assert run.stdout.strip() == ""


def test_cli_probe_check_and_refusal(tmp_path, capsys):
    from fitme.garment.service import main

    assert main(["--probe"]) == 0
    assert json.loads(capsys.readouterr().out)["catalogue_entries"] > 0

    good = tmp_path / "garment-job.json"
    good.write_text(json.dumps({"spec": _spec(), "body": "body.npz",
                                "folder": str(tmp_path / "out"), "look": {"palette_id": "sage"}}))
    assert main(["--check", str(good)]) == 0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"spec": {"name": 1}, "body": "b.npz", "folder": "x"}))
    assert main([str(bad)]) == 2


@pytest.mark.skipif(not os.environ.get("FITME_TEST_BODY_NPZ"),
                    reason="needs a real body.npz (set FITME_TEST_BODY_NPZ to run the build)")
def test_build_outfit_from_npz_saves_cloths_and_manifest(tmp_path):
    from fitme.contracts.manifests import verify_manifest
    from fitme.garment.service import build_outfit_from_npz

    _dressed, summary = build_outfit_from_npz(
        _spec(), os.environ["FITME_TEST_BODY_NPZ"], folder=tmp_path / "outfit")
    assert summary["cloths"]
    assert verify_manifest(tmp_path / "outfit")["ok"] is True
