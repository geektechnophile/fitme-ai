"""Video frames in and out, with FFmpeg (the plan's first tool).

Decoding writes PNGs into a work folder and hands back their paths — everything
downstream is plain arrays. Encoding assembles PNGs into an MP4 the same way the ramp
walk stitches its cuts. No OpenCV needed for I/O.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import numpy as np


def _ffmpeg() -> str:
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def probe(path: Path | str) -> dict:
    """Duration and size without decoding everything."""
    run = subprocess.run([_ffmpeg(), "-i", str(path)], capture_output=True, text=True)
    info = {"duration_s": None, "width": None, "height": None, "error": run.stderr.strip()[-200:]}
    for line in run.stderr.splitlines():
        line = line.strip()
        if line.startswith("Duration:"):
            try:
                clock = line.split()[1].rstrip(",")
                h, m, s = clock.split(":")
                info["duration_s"] = int(h) * 3600 + int(m) * 60 + float(s)
            except Exception:
                pass
        if "Video:" in line and "x" in line:
            try:
                size = [p for p in line.replace(",", " ").split()
                        if re.fullmatch(r"\d+x\d+", p)]
                w, h = size[0].split("x")
                info["width"], info["height"] = int(w), int(h)
            except Exception:
                pass
    return info


def decode(path: Path | str, out: Path, fps: float = 8.0, limit: int = 240) -> list[Path]:
    """Sample the capture at `fps` into `out/frame_0001.png` and so on."""
    out.mkdir(parents=True, exist_ok=True)
    pattern = out / "frame_%04d.png"
    run = subprocess.run([_ffmpeg(), "-y", "-i", str(path), "-vf", f"fps={fps}",
                          "-frames:v", str(limit), str(pattern)],
                         capture_output=True, text=True)
    frames = sorted(out.glob("frame_*.png"))
    if run.returncode or not frames:
        raise ValueError(f"the video could not be decoded: {run.stderr.strip()[-200:]}")
    return frames


def read(paths: list[Path]) -> np.ndarray:
    """PNG paths to one (N, H, W, 3) uint8 array."""
    from PIL import Image

    return np.stack([np.asarray(Image.open(p).convert("RGB"), dtype=np.uint8) for p in paths])


def encode(paths: list[Path], fps: float, out: Path) -> Path:
    """Assemble PNGs into an MP4 (H.264)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    listing = out.parent / f".{out.stem}_frames.txt"
    listing.write_text("".join(f"file '{p.resolve()}'\n" for p in paths))
    run = subprocess.run([_ffmpeg(), "-y", "-f", "concat", "-safe", "0", "-r", str(fps),
                          "-i", str(listing), "-pix_fmt", "yuv420p", "-c:v", "libx264",
                          "-crf", "12", str(out)], capture_output=True, text=True)
    listing.unlink(missing_ok=True)
    if run.returncode or not out.exists() or out.stat().st_size < 1024:
        raise RuntimeError(f"ffmpeg could not assemble the video: {run.stderr[-300:]}")
    return out


def save(array: np.ndarray, path: Path) -> Path:
    """One frame out."""
    from PIL import Image

    Image.fromarray(array.astype(np.uint8)).save(path)
    return path
