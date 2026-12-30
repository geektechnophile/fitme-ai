#!/usr/bin/env python3
"""Normalise the ink plates that the viewer uses as pictograms.

Every subject the console offers is drawn once as a black-and-white plate.
This turns each raw drawing into a small, predictable asset:

  * greyscale, paper forced to pure white (so `mix-blend-mode: multiply`
    leaves no grey box on the cream tile),
  * trimmed to the ink and re-squared on white with an even margin,
  * 256 px on the long edge,
  * WebP, quality stepped down until the file is under 5 KB — line art this
    sparse compresses to 1.5–3 KB, well inside the budget.

    python3 scripts/icon_plates.py                 # normalise everything
    python3 scripts/icon_plates.py --budget 5120   # stricter byte budget
    python3 scripts/icon_plates.py --check         # report only, no writes

Unknown inputs (anything that is not a .jpg/.png/.webp in patterns/icons)
are left alone, and a drawing that cannot fit the budget is reported as a
failure rather than silently shipped too big.
"""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "patterns" / "icons"
SIZE = 256
MARGIN = 0.07          # share of the canvas kept as breathing room
WHITE_FLOOR = 242      # everything brighter becomes paper white
INK_FLOOR = 246        # threshold used to find the drawing's bounding box
QUALITY_LADDER = (80, 74, 68, 60, 52, 45, 38)
DEFAULT_BUDGET = 5 * 1024


def _square(im: Image.Image) -> Image.Image:
    box = im.point(lambda v: 255 if v > INK_FLOOR else 0).getbbox()
    if box:
        im = im.crop(box)
    w, h = im.size
    side = max(1, int(max(w, h) / (1 - 2 * MARGIN)))
    canvas = Image.new("L", (side, side), 255)
    canvas.paste(im, ((side - w) // 2, (side - h) // 2))
    return canvas.resize((SIZE, SIZE), Image.LANCZOS)


def _encode(im: Image.Image, budget: int) -> tuple[bytes, int]:
    """Newest quality that still fits, else the smallest we could make."""
    smallest, smallest_q = None, None
    for q in QUALITY_LADDER:
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=q, method=6)
        data = buf.getvalue()
        if smallest is None or len(data) < len(smallest):
            smallest, smallest_q = data, q
        if len(data) <= budget:
            return data, q
    return smallest, smallest_q


def normalise(path: Path, budget: int, write: bool) -> dict:
    im = Image.open(path).convert("L")
    im = ImageOps.autocontrast(im, cutoff=0)
    im = im.point(lambda v: 255 if v > WHITE_FLOOR else int(v * 0.96))
    im = _square(im)
    data, quality = _encode(im, budget)
    out = path.with_suffix(".webp")
    ok = len(data) <= budget
    if write:
        out.write_bytes(data)
        if path != out and path.exists():
            path.unlink()
    return {"name": out.name, "bytes": len(data), "quality": quality, "ok": ok,
            "source": path.name}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--budget", type=int, default=DEFAULT_BUDGET,
                    help="max bytes per plate (default 5120)")
    ap.add_argument("--check", action="store_true", help="verify, do not write")
    args = ap.parse_args(argv)

    if not ICONS.is_dir():
        print(f"no {ICONS.relative_to(ROOT)}/ directory", file=sys.stderr)
        return 2

    raw = sorted(p for p in ICONS.iterdir()
                 if p.suffix.lower() in {".jpg", ".jpeg", ".png"})
    done = sorted(ICONS.glob("*.webp"))
    if not raw and not done:
        print(f"no drawings in {ICONS.relative_to(ROOT)}/", file=sys.stderr)
        return 2

    failures = 0
    total = 0
    count = 0

    for path in raw:
        info = normalise(path, args.budget, write=not args.check)
        total += info["bytes"]
        count += 1
        flag = "ok  " if info["ok"] else "OVER"
        print(f"{flag} {info['name']:14s} {info['bytes'] / 1024:5.2f} KB  "
              f"q{info['quality']:>2}  <- {info['source']}")
        failures += 0 if info["ok"] else 1

    # already-normalised plates: still have to sit inside the budget
    for path in done:
        size = path.stat().st_size
        total += size
        count += 1
        ok = size <= args.budget
        print(f"{'ok  ' if ok else 'OVER'} {path.name:14s} {size / 1024:5.2f} KB")
        failures += 0 if ok else 1

    print(f"\n{count} plates · {total / 1024:.1f} KB total · "
          f"budget {args.budget / 1024:.1f} KB each")
    if failures:
        print(f"{failures} plate(s) over budget", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
