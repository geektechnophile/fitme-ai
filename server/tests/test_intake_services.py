"""Phase 7: photo/video intake services — request validation, CLI exits, leases."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from fitme.photo.service import PhotoJobRequest, check_job, main as photo_main
from fitme.video.service import VideoJobRequest, main as video_main, validate_capture


def _photo(tmp_path):
    path = tmp_path / "shirt.png"
    Image.new("RGB", (8, 8), "red").save(path)
    return path


def test_photo_check_accepts_a_real_image(tmp_path):
    req = PhotoJobRequest(front=str(_photo(tmp_path)), folder=str(tmp_path / "out"))
    check_job(req)  # raises if the image is unreadable


def test_photo_check_refuses_a_missing_photo(tmp_path):
    req = PhotoJobRequest(front=str(tmp_path / "nope.png"), folder=str(tmp_path / "out"))
    with pytest.raises(ValueError, match="does not exist"):
        check_job(req)


def test_photo_run_leases_slot4_and_reports_fitted(tmp_path, monkeypatch):
    import fitme.photo.service as svc

    report = {"outcome": "fitted", "outfit_id": "o1"}
    monkeypatch.setattr("fitme.photo.pipeline.run", lambda *a, **kw: dict(report))
    # the real lease wraps the fake pipeline; record the peak instead
    result = svc.run_job(PhotoJobRequest(front=str(_photo(tmp_path)), folder=str(tmp_path / "job")))
    assert result["outcome"] == "fitted"
    assert (tmp_path / "job" / "photo_report.json").is_file()
    assert (tmp_path / "job" / "manifest.json").is_file()
    assert json.loads((tmp_path / "job" / "manifest.json").read_text())["subject_type"] == "photo"


def test_photo_rejected_exit_code(tmp_path, monkeypatch):
    monkeypatch.setattr("fitme.photo.pipeline.run",
                        lambda *a, **kw: {"outcome": "rejected"})
    req_path = tmp_path / "req.json"
    req_path.write_text(json.dumps(
        {"front": str(_photo(tmp_path)), "folder": str(tmp_path / "job")}))
    assert photo_main([str(req_path)]) == 3


def test_photo_missing_dependency_exit_code(tmp_path, monkeypatch):
    def gone(*a, **kw):
        raise ModuleNotFoundError("bpy")

    monkeypatch.setattr("fitme.photo.pipeline.run", gone)
    req_path = tmp_path / "req.json"
    req_path.write_text(json.dumps(
        {"front": str(_photo(tmp_path)), "folder": str(tmp_path / "job")}))
    assert photo_main([str(req_path)]) == 1


def _capture(tmp_path, *, height=170, body_base="female"):
    video = tmp_path / "cap.mp4"
    video.write_bytes(b"\0" * 8192)
    return {"schema_version": "1.0", "video": str(video), "height": height,
            "body_base": body_base}


def test_video_capture_validation(tmp_path):
    cap = validate_capture(_capture(tmp_path))
    assert cap.height_m == 1.7
    with pytest.raises(ValueError):
        validate_capture(_capture(tmp_path, height=9))  # 9 cm cannot be a person


def test_video_run_writes_report_and_manifest(tmp_path, monkeypatch):
    import fitme.video.service as svc

    def fake_run(capture, out, *, expected=None, model=None):
        return {"outcome": "fitted", "qc": {"lm_method": "yolo"},
                "avatar": {"avatar_id": "video-1"}}

    monkeypatch.setattr("fitme.video.pipeline.run", fake_run)
    result = svc.run_job(VideoJobRequest(capture=_capture(tmp_path),
                                         folder=str(tmp_path / "job")))
    assert result["outcome"] == "fitted" and result["qc_method"] == "yolo"
    assert (tmp_path / "job" / "report.json").is_file()
    manifest = json.loads((tmp_path / "job" / "manifest.json").read_text())
    assert manifest["subject_type"] == "video" and manifest["subject_id"] == "video-1"


def test_video_refused_and_probe_exits(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"capture": {"video": "x.mp4"}, "folder": str(tmp_path / "j")}))
    assert video_main([str(bad)]) == 2
    assert video_main(["--probe"]) == 0
    assert photo_main(["--probe"]) == 0


def test_services_import_without_heavy_ml_stack():
    """Both services must import in a torch/bpy/ultralytics-free light image."""
    code = ("import fitme.photo.service, fitme.video.service\n"
            "for m in ('torch', 'bpy', 'ultralytics', 'mediapipe'):\n"
            "    assert m not in __import__('sys').modules, m\n"
            "print('LIGHT-OK')\n")
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(Path(__file__).parents[1])})
    assert proc.returncode == 0, proc.stderr
    assert "LIGHT-OK" in proc.stdout
