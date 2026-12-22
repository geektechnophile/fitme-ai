"""Sprint 7: video intake — contract, QC, guidance, silhouettes, memory gates, the fit."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.video import contract, fit as fitting, frames, memory, messages, pipeline, qc  # noqa: E402
from fitme.video import segment  # noqa: E402


def test_capture_contract():
    ok = contract.Capture(video="clip.mp4", height=162, body_base="female", age=25)
    assert ok.height_m == pytest.approx(1.62)
    inches = contract.Capture(video="clip.mov", height=64, height_unit="in", body_base="male")
    assert inches.height_m == pytest.approx(1.6248, abs=1e-3)
    for bad in ({"video": "clip.avi", "height": 162, "body_base": "female"},
                {"video": "clip.mp4", "height": 162, "body_base": "other"},
                {"video": "clip.mp4", "height": 162, "body_base": "female", "height_unit": "m"},
                {"video": "clip.mp4", "height": 900, "body_base": "female"}):
        with pytest.raises(Exception):
            contract.Capture(**bad)
    missing = contract.Capture(video="nope.mp4", height=162, body_base="female")
    with pytest.raises(ValueError):
        missing.check_file()


def test_every_fault_gets_actionable_guidance():
    from fitme.video.messages import GUIDANCE

    for code, (problem, instruction) in GUIDANCE.items():
        assert len(problem) > 10 and len(instruction) > 10
    guide = messages.recapture(["BLURRY", "NO_PERSON"])
    assert [g["code"] for g in guide] == ["BLURRY", "NO_PERSON"]
    assert "steady" in guide[0]["instruction"]


def test_memory_gate():
    snap = memory.snapshot()
    assert "gpu_used_mb" in snap and "ram_used_mb" in snap
    before = {"gpu_used_mb": 100.0, "ram_used_mb": 500.0}
    after = {"gpu_used_mb": 102.0, "ram_used_mb": 520.0}
    gate = memory.gate("slot1_pose_qc", before, after)
    assert gate["stage"] == "slot1_pose_qc" and gate["released"] is True
    assert gate["gpu_delta_mb"] == 2.0 and gate["ram_delta_mb"] == 20.0
    leak = memory.gate("slot2", before, {"gpu_used_mb": 400.0, "ram_used_mb": 500.0})
    assert leak["released"] is False


def test_frames_round_trip(tmp_path):
    from PIL import Image

    rng = np.random.default_rng(0)
    paths = []
    for i in range(6):
        p = tmp_path / f"f_{i:04d}.png"
        Image.fromarray(rng.integers(0, 255, (48, 64, 3), dtype=np.uint8)).save(p)
        paths.append(p)
    video = frames.encode(paths, 8, tmp_path / "clip.mp4")
    info = frames.probe(video)
    assert info["width"] == 64 and info["height"] == 48
    assert info["duration_s"] == pytest.approx(0.75, abs=0.2)
    back = frames.decode(video, tmp_path / "decoded", fps=8)
    assert len(back) >= 5
    with pytest.raises(ValueError):
        frames.decode(tmp_path / "missing.mp4", tmp_path / "never")


def test_blur_and_exposure_math():
    from PIL import Image, ImageFilter

    sharp = np.zeros((64, 64))
    sharp[::4, :] = 255  # a striped target: sharp edges
    blurry = np.asarray(Image.fromarray(sharp.astype(np.uint8))
                        .filter(ImageFilter.GaussianBlur(8))).astype(float)
    assert qc.blur_score(sharp) > qc.blur_score(blurry)
    assert qc.edge_strength(sharp) > qc.edge_strength(blurry)
    dark = np.full((32, 32), 10.0)
    stats = qc.exposure_stats(dark)
    assert stats["mean"] < 0.12 and stats["dark_fraction"] > 0.85
    blown = qc.exposure_stats(np.full((32, 32), 250.0))
    assert blown["bright_fraction"] > 0.85


def phantom(height_m: float, w: dict, d: dict, n: int = 32,
            size: tuple[int, int] = (480, 640)) -> np.ndarray:
    """A rotating body whose cross-sections are ellipses with the given axes — the
    projected widths are exact, so the pipeline's girths can be checked against them."""
    h, width_px = size
    person_px = int(0.80 * h)  # head to toe, comfortably inside the frame
    frames_out = []
    for i in range(n):
        yaw = 2 * np.pi * i / n
        frame = np.full((h, width_px, 3), 180, np.uint8)
        for row in range(h):
            z = (person_px - 1 - (row - (h - person_px) // 2)) / (person_px - 1)
            if z < 0 or z > 1:
                continue
            if z < 0.48:
                breadth, depth = 0.20, 0.22  # two legs together
            elif z <= 0.85:
                keys = sorted(w)
                breadth = float(np.interp(z, keys, [w[k] for k in keys]))
                keys_d = sorted(d)
                depth = float(np.interp(z, keys_d, [d[k] for k in keys_d]))
            else:
                breadth, depth = 0.16, 0.19  # head
            projected = breadth * abs(np.cos(yaw)) + depth * abs(np.sin(yaw))
            half = int(round(projected * (person_px - 1) / (2 * height_m)))
            centre = width_px // 2
            frame[row, centre - half:centre + half + 1] = 120
        frames_out.append(frame)
    return np.stack(frames_out)


ANCHORS_W = {0.53: 0.38, 0.62: 0.28, 0.745: 0.32, 0.818: 0.40}  # hip, waist, chest, shoulder
ANCHORS_D = {0.53: 0.24, 0.62: 0.21, 0.745: 0.24, 0.818: 0.22}


def test_segmentation_finds_the_four_views():
    array = phantom(1.62, ANCHORS_W, ANCHORS_D)
    masks = segment.classical_masks(array)
    assert masks.shape == array.shape[:3] and masks.any()
    views = segment.view_masks(masks)
    assert sorted(views) == [0, 45, 90, 180]
    assert views[0]["width_px"] > views[90]["width_px"] * 1.2  # front wider than the side
    assert all(v["bbox"] is not None for v in views.values())


def test_silhouette_girths_match_the_phantom():
    array = phantom(1.62, ANCHORS_W, ANCHORS_D)
    views = segment.view_masks(segment.classical_masks(array))
    got = fitting.silhouette_measurements(views, 1.62)
    assert got["stature"] == 1.62
    assert got["shoulder_width"] == pytest.approx(0.40, abs=0.03)
    assert got["hip"] == pytest.approx(fitting.ellipse_girth(0.38, 0.24), abs=0.04)
    assert got["chest"] == pytest.approx(fitting.ellipse_girth(0.32, 0.24), abs=0.04)
    assert got["waist"] == pytest.approx(fitting.ellipse_girth(0.28, 0.21), abs=0.04)


def test_strip_arms_keeps_the_torso():
    mask = np.zeros((200, 200), bool)
    mask[20:180, 85:115] = True   # the torso: 30 px wide
    mask[60:120, 30:55] = True    # one arm, clearly separated
    mask[60:120, 145:170] = True  # the other

    def lm(x, y):
        return {"x": x / 200, "y": y / 200, "visible": True}

    lms = [lm(0, 0)] * 33
    lms[11], lms[13], lms[15] = lm(42, 70), lm(42, 95), lm(42, 118)    # one arm chain
    lms[19], lms[21] = lm(42, 122), lm(42, 123)                        # its hand
    lms[12], lms[14], lms[16] = lm(158, 70), lm(158, 95), lm(158, 118)  # the other
    lms[20], lms[22] = lm(158, 122), lm(158, 123)                       # its hand
    clean = fitting.strip_arms(mask, lms)
    assert not clean[90, 42] and not clean[90, 158]   # arms are gone
    assert clean[90, 100]                              # the torso stays
    assert clean[:, 85:115].sum() > 4000
    untouched = fitting.strip_arms(mask, None)          # no pose, no change
    assert (untouched == mask).all()


def test_accuracy_table():
    table = fitting.accuracy({"chest": 88.0, "waist": 72.5},  # built avatar, in cm
                             {"chest": 87.2, "waist": 72.0})  # tape ground truth, in cm
    assert table["measurements"]["chest"] == pytest.approx(0.8, abs=1e-6)
    assert table["within_1cm"] is True
    assert table["worst_cm"] == pytest.approx(0.8, abs=1e-6)


def _write_phantom_video(tmp_path, darken: float = 1.0) -> tuple[Path, dict]:
    from PIL import Image, ImageFilter

    array = phantom(1.62, ANCHORS_W, ANCHORS_D, n=24)
    paths = []
    for i, frame in enumerate(array):
        im = Image.fromarray((np.clip(frame * darken, 0, 255)).astype(np.uint8))
        if darken < 1:
            im = im.filter(ImageFilter.GaussianBlur(6))
        p = tmp_path / f"f_{i:04d}.png"
        im.save(p)
        paths.append(p)
    video = frames.encode(paths, 8, tmp_path / "turn.mp4")
    expected = {"stature": 162.0, "shoulder_width": 40.0, "chest": round(fitting.ellipse_girth(0.32, 0.24) * 100, 1),
                "waist": round(fitting.ellipse_girth(0.28, 0.21) * 100, 1),
                "hip": round(fitting.ellipse_girth(0.38, 0.24) * 100, 1)}
    return video, expected


def test_pipeline_fits_the_phantom(tmp_path):
    video, expected = _write_phantom_video(tmp_path)
    capture = {"video": str(video), "height": 162, "height_unit": "cm", "body_base": "female",
               "age": 25}
    report = pipeline.run(capture, tmp_path / "out", expected=expected)
    assert report["outcome"] == "fitted", report.get("error")
    assert (tmp_path / "out" / "views" / "view_000.png").is_file()  # clean multi-angle masks
    assert (tmp_path / "out" / "views" / "view_180.png").is_file()
    assert report["qc"]["passed"] and report["qc"]["pose_method"] in (
        "mediapipe-pose", "silhouette", "yolo11n-pose")
    assert [g["stage"] for g in report["memory"]] == ["slot1_pose_qc", "slot2_segmentation"]
    assert all(g["released"] for g in report["memory"])  # nothing left behind
    accuracy = report["accuracy_vs_expected"]
    assert accuracy["worst_cm"] is not None and accuracy["worst_cm"] < 4.0
    avatar = Path(report["avatar"]["folder"])
    assert (avatar / "body.npz").is_file()  # a correctly scaled, rigged body, by the numbers
    assert (avatar / "measurements.json").is_file()


def test_pipeline_rejects_a_poor_capture_with_guidance(tmp_path):
    video, _ = _write_phantom_video(tmp_path, darken=0.12)
    capture = {"video": str(video), "height": 162, "body_base": "female"}
    report = pipeline.run(capture, tmp_path / "poor")
    assert report["outcome"] == "rejected"
    codes = set(report["qc"]["faults"])
    assert "BLURRY" in codes or "UNDEREXPOSED" in codes
    assert report["guidance"] and all(g["instruction"] for g in report["guidance"])
