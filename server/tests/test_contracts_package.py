"""Phase 2: the contracts facade and artifact manifests."""

import json
import sys


def test_facade_resolves_lazily_to_the_canonical_objects():
    import fitme.contracts as contracts
    from fitme.job import JOB_SCHEMA, Job, split

    assert contracts.Job is Job
    assert contracts.split is split
    assert contracts.JOB_SCHEMA == JOB_SCHEMA
    from fitme.garment.spec import GarmentSpec

    assert contracts.GarmentSpec is GarmentSpec
    try:
        contracts.nope
    except AttributeError:
        pass
    else:  # pragma: no cover
        raise AssertionError("unknown contract names must raise AttributeError")


def test_manifest_write_load_verify_round_trip(tmp_path):
    from fitme.contracts.manifests import load_manifest, verify_manifest, write_manifest

    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.bin").write_bytes(b"\x00\x01")
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "frame.tmp").write_text("working state, not an artifact")

    manifest = write_manifest(tmp_path, subject_type="job", subject_id="j1", producer="test")
    names = [a.name for a in manifest.artifacts]
    assert names == ["a.txt", "sub/b.bin"]  # sorted, cache excluded, no self-entry
    assert all(a.producer == "test" and a.bytes > 0 for a in manifest.artifacts)

    loaded = load_manifest(tmp_path)
    assert loaded == manifest or loaded.artifacts == manifest.artifacts
    assert verify_manifest(tmp_path)["ok"] is True

    (tmp_path / "a.txt").write_text("tampered")
    result = verify_manifest(tmp_path)
    assert result["ok"] is False and result["changed"] == ["a.txt"]

    (tmp_path / "a.txt").write_text("hello")
    (tmp_path / "sub" / "b.bin").unlink()
    result = verify_manifest(tmp_path)
    assert result["missing"] == ["sub/b.bin"]


def test_no_manifest_is_an_honest_answer(tmp_path):
    from fitme.contracts.manifests import load_manifest, verify_manifest

    assert load_manifest(tmp_path) is None
    result = verify_manifest(tmp_path)
    assert result["ok"] is False and result["error"] == "no manifest"


def test_worker_writes_a_manifest_for_the_job_folder(tmp_path, monkeypatch):
    import fitme.worker as worker_mod

    (tmp_path / "fake_tpl.py").write_text(
        "import json\nfrom pathlib import Path\n"
        "Path(r'" + str(tmp_path / "check.json") + "').write_text(json.dumps({'faults': []}))\n"
        "Path(r'" + str(tmp_path / "frame.png") + "').write_bytes(b'png-bytes')\n")
    monkeypatch.setattr(worker_mod, "SERVER", str(tmp_path))
    monkeypatch.setattr(worker_mod, "split",
                        lambda j: ("fake_tpl", {"body": "b.npz", "folder": str(tmp_path),
                                                "report": str(tmp_path / "check.json")}))
    job = {"schema_version": "1.0",
           "identifiers": {"job_id": "manifest-job", "template": "studio_render"},
           "geometry_inputs": {"body": "b.npz"},
           "outputs_and_telemetry": {"folder": str(tmp_path)}}
    job_path = tmp_path / "job.json"
    job_path.write_text(json.dumps(job))
    before = set(sys.modules)  # full-suite runs may already have bpy/torch loaded
    assert worker_mod.main([str(job_path)]) == 0

    from fitme.contracts.manifests import load_manifest, verify_manifest

    manifest = load_manifest(tmp_path)
    assert manifest is not None
    assert manifest.subject_type == "job" and manifest.subject_id == "manifest-job"
    assert manifest.producer == "fitme.worker"
    names = {a.name for a in manifest.artifacts}
    assert {"telemetry.json", "check.json", "frame.png"} <= names
    assert "manifest.json" not in names
    assert verify_manifest(tmp_path)["ok"] is True
    added = set(sys.modules) - before  # the worker path itself must stay light
    assert "bpy" not in added and "torch" not in added
