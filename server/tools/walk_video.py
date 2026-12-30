"""Render Output 3: the ramp-walk video.

Builds the avatar and one outfit, settles the garment, bakes the walk simulation to a cache
folder once, renders the four camera cuts from that cache, and stitches the frames into an
MP4 with FFmpeg. The cache is reusable: run again with `--render-only` to re-cut or re-render
without simulating again.

Usage:
    python tools/walk_video.py --outfit young-adults-female-formal-shirts --variant Regular \
        --seconds 12 --every 3 --pixels 854x480 --out ../lab/walk
    python tools/walk_video.py --render-only --cache ../lab/walk/cache --out ../lab/walk

The full Output 3 is `--seconds 60 --every 1 --pixels 1920x1080`; on a processor-only machine
that render runs for hours — start it in the background. Frame interpolation (RIFE and
friends) is optional: the render can target 12-24 fps and an interpolator can raise it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv: list[str]) -> int:
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--outfit", default="young-adults-female-formal-shirt")
    a.add_argument("--variant", default="")
    a.add_argument("--sex", default="female")
    a.add_argument("--age", type=float, default=25)
    a.add_argument("--height", type=float, default=162, help="cm")
    a.add_argument("--bust", type=float, default=88)
    a.add_argument("--waist", type=float, default=72)
    a.add_argument("--hip", type=float, default=96)
    a.add_argument("--seconds", type=float, default=12, help="video length")
    a.add_argument("--every", type=int, default=3, help="render every Nth cache frame "
                    "(cache runs at 24 fps: 2 = 12 fps video, 3 = 8 fps)")
    a.add_argument("--pixels", default="854x480")
    a.add_argument("--samples", type=int, default=8)
    a.add_argument("--cache", default=None, help="reuse an existing cache folder")
    a.add_argument("--render-only", action="store_true")
    a.add_argument("--out", default=str(ROOT.parent / "lab" / "walk"))
    args = a.parse_args(argv[1:])

    try:
        import bpy  # noqa: F401
    except ImportError:
        # one retry with the display stand-ins (tools/make_stubs.py) on the loader path
        if not os.environ.get("FITME_STUBS"):
            stubs = str(Path.home() / "stubs")
            env = os.environ | {
                "FITME_STUBS": "1",
                "LD_LIBRARY_PATH": stubs + os.pathsep + os.environ.get("LD_LIBRARY_PATH", ""),
            }
            os.execve(sys.executable, [sys.executable, __file__, *argv[1:]], env)
        raise

    from fitme import avatar as av
    from fitme.body.model import Body
    from fitme.body.gait import Gait
    from fitme.blender import cloth, walk
    from fitme.garment import outfit as fit_outfit
    from fitme.fitting import find_outfit

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cache = Path(args.cache) if args.cache else out / "cache"
    frames_dir = out / "frames"
    pixels = tuple(int(v) for v in args.pixels.lower().split("x"))
    t0 = time.time()

    body_file = out / "avatar" / "walk" / "body.npz"
    if body_file.exists():
        body = Body.load(body_file)
    else:
        person = av.Person(sex=args.sex, age=args.age, height=args.height,
                           chest=args.bust, waist=args.waist, hip=args.hip)
        av.build_avatar(person, out / "avatar", avatar_id="walk")
        body = Body.load(body_file)
    gait = Gait(body, "ramp_walk", 24)

    if not args.render_only:
        entry, spec = find_outfit(args.outfit, args.variant)
        from fitme.garment.outfit import frame_for
        from fitme.fitting import plan

        worn = frame_for(body)
        pl = plan(spec, worn, "auto_size_tier", args.sex, args.age,
                  entry.category, entry.id, args.variant)
        dressed = fit_outfit.assemble(spec, [p.cut_for for p in pl.pieces], worn, ease=pl.ease)
        cloths, fabrics = dressed.cloths, dressed.fabrics
        sim = {"cloth_substeps": 10, "collision_margin": 0.003, "max_retries": 2}
        print(f"[1/3] settling {spec.name} ...", flush=True)
        settle = cloth.fit(body, cloths, fabrics, sim)
        seconds_sim = args.seconds + 2.6  # the bake skips its walk-up lead-in
        print(f"[2/3] baking walk cache ({args.seconds} s + lead) ...", flush=True)

        def bake_progress(fraction):
            print(f"    sim {fraction:.0%}", flush=True)

        report = cloth.bake(body, cloths, fabrics, settle["settled"], gait, sim,
                            seconds_sim, cache, progress=bake_progress)
        walk.save_meta(cache, cloths, gait, report)
        (out / "bake_report.json").write_text(json.dumps(report, indent=1))
        print(f"    cache: {report['frames']} frames, complete={report['complete']}, "
              f"{report['seconds']} s", flush=True)

    print(f"[3/3] rendering cuts from cache ...", flush=True)

    def render_progress(f, total, cut):
        if f % 20 == 0:
            print(f"    frame {f}/{total} ({cut})", flush=True)

    rep = walk.walk_render(body, gait, cache, frames_dir, pixels=pixels,
                           every=args.every, samples=args.samples,
                           progress=render_progress)
    video = walk.stitch(frames_dir, rep["fps"], out / "output3.mp4")
    rep["video"] = str(video)
    rep["video_bytes"] = video.stat().st_size
    rep["total_seconds"] = round(time.time() - t0, 1)
    (out / "walk_report.json").write_text(json.dumps(rep, indent=1))
    print(f"video: {video} ({rep['frames']} frames, {rep['seconds']} s at {rep['fps']} fps, "
          f"{rep['blank_frames'] or 'no'} blank frames, total {rep['total_seconds']} s)")
    return 3 if rep["blank_frames"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
