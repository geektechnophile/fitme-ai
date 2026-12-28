"""Render several catalog garments into one contact sheet PNG.

    python scripts/contact_sheet.py --items f-021,f-034,m-010 --out sheet.png

Each cell is the real drafted pattern piece set (cut line solid red, stitch line
blue) with its seam-QA verdict, so the shapes can be inspected at a glance.
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from pattern.blocks import draft
from pattern.catalog import build_catalog, find
from pattern.exporters import write_png
from pattern.measure import body
from pattern.qa import run_qa


def render(items: list[str], out: Path, cols: int = 3, cell_w: int = 720) -> Path:
    specs = [find(i) for i in items] if items else build_catalog()[:6]
    cells = []
    with tempfile.TemporaryDirectory() as tmp:
        for spec in specs:
            d = draft(spec, body(spec.avatar))
            report = run_qa(d)
            png = write_png(d, Path(tmp) / f"{spec.id}.png", px_per_mm=1.0)
            img = Image.open(png).convert("RGB")
            scale = cell_w / img.width
            img = img.resize((cell_w, max(1, int(img.height * scale))))
            cells.append((spec, report, img))

    pad, header = 18, 46
    cell_h = max(c[2].height for c in cells)
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new(
        "RGB", (cols * cell_w + pad * (cols + 1), rows * (cell_h + header) + pad * (rows + 1)), "white"
    )
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 20)
        small = ImageFont.truetype("DejaVuSans.ttf", 16)
    except OSError:  # pragma: no cover
        font = small = ImageFont.load_default()

    for idx, (spec, report, img) in enumerate(cells):
        r, c = divmod(idx, cols)
        x = pad + c * (cell_w + pad)
        y = pad + r * (cell_h + header + pad)
        counts = report.counts()
        draw.text((x, y), f"{spec.id}  {spec.name}", fill=(10, 10, 10), font=font)
        draw.text(
            (x, y + 24),
            f"{spec.design.silhouette} | {spec.avatar} | "
            f"seams {counts['seams_pass']}/{counts['seams_total']} pass | "
            f"max net {max((abs(s.net_mm) for s in report.seams), default=0):.4f} mm",
            fill=(70, 70, 70),
            font=small,
        )
        sheet.paste(img, (x, y + header))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", default="", help="comma separated catalog ids")
    ap.add_argument("--out", default="contact_sheet.png")
    ap.add_argument("--cols", type=int, default=3)
    args = ap.parse_args()
    items = [i.strip() for i in args.items.split(",") if i.strip()]
    print(render(items, Path(args.out), cols=args.cols))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
