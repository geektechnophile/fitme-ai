#!/usr/bin/env python3
"""
Reader for the drafting books.

Pattern-making books are the primary source: the blocks in `src/data/blocks.js` should be
transcriptions of a published draft, not my guesses. This tool is how a PDF gets from the
shelf into that transcription:

    python3 tools/book.py info  books/aldrich.pdf
    python3 tools/book.py text  books/aldrich.pdf 34-41
    python3 tools/book.py page  books/aldrich.pdf 36 --dpi 200
    python3 tools/book.py page  books/aldrich.pdf 36 --dpi 400 --clip 0.05,0.1,0.55,0.5

`text` prints the page text (works when the PDF has a text layer — most modern books do);
`page` rasterises pages to `.book/pNNN.png`, which is what I actually read for the figures,
dimension arrows and numbered construction steps. `--clip` zooms into a fraction of the page
(left, top, right, bottom) at a high dpi when the dimension figures are small.

Books live in `books/` and renders in `.book/`; both are git-ignored. Nothing scanned is
committed — only the derived geometry and a page reference in a comment.
"""
import argparse
import os
import re
import sys

try:
    import pymupdf as fitz
except ImportError:  # older wheels expose the module as `fitz`
    try:
        import fitz  # type: ignore
    except ImportError:
        sys.exit("PyMuPDF is missing. Install it with:\n  pip install --break-system-packages pymupdf")

OUT_DIR = ".book"


def parse_pages(spec, total):
    """`34-41`, `7,12,44`, `all`, or a single page. Pages are 1-based, like the printed book."""
    if not spec or spec == "all":
        return list(range(1, total + 1))
    pages = []
    for chunk in spec.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            a, b = chunk.split("-", 1)
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(chunk))
    return [p for p in pages if 1 <= p <= total]


def cmd_info(path):
    doc = fitz.open(path)
    print(f"{path}: {doc.page_count} pages")
    print(f"  metadata : {doc.metadata.get('title') or '—'} / {doc.metadata.get('author') or '—'}")
    widths = {round(p.rect.width) for p in doc}
    print(f"  page size: {sorted(widths)} pt")
    # a text layer is what makes `text` useful; scans only have images
    density = []
    for i, page in enumerate(doc):
        if i >= 40:
            break
        density.append(len(page.get_text().strip()))
    if density:
        avg = sum(density) / len(density)
        has_text = sum(1 for d in density if d > 120)
        print(f"  text layer: {'yes' if has_text > len(density) / 3 else 'no'}  (avg {avg:.0f} chars/page over the first {len(density)})")
        if has_text < len(density) / 3:
            print("  → scanned book: use `page` and read the images")
    toc = doc.get_toc()
    if toc:
        print("  contents:")
        for level, title, page in toc[:60]:
            print(f"    {'  ' * (level - 1)}{title}  · p{page}")


def cmd_text(path, spec, limit):
    doc = fitz.open(path)
    for number in parse_pages(spec, doc.page_count):
        text = re.sub(r"\n{3,}", "\n\n", doc[number - 1].get_text()).strip()
        print(f"\n===== page {number} =====")
        print(text[:limit] if limit else text)


def cmd_page(path, spec, dpi, clip, out):
    doc = fitz.open(path)
    os.makedirs(OUT_DIR, exist_ok=True)
    for number in parse_pages(spec, doc.page_count):
        page = doc[number - 1]
        box = page.rect
        if clip:
            fx0, fy0, fx1, fy1 = (float(v) for v in clip.split(","))
            box = fitz.Rect(
                box.x0 + box.width * fx0,
                box.y0 + box.height * fy0,
                box.x0 + box.width * fx1,
                box.y0 + box.height * fy1,
            )
        pix = page.get_pixmap(dpi=dpi, clip=box)
        target = out or os.path.join(OUT_DIR, f"p{number:03d}.png")
        pix.save(target)
        print(f"{target}  ({pix.width}×{pix.height}, {dpi} dpi)")


def main():
    ap = argparse.ArgumentParser(description="Read a pattern-making book: info, text, or page renders.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_info = sub.add_parser("info", help="page count, text layer, contents")
    p_info.add_argument("pdf")

    p_text = sub.add_parser("text", help="print the text of some pages")
    p_text.add_argument("pdf")
    p_text.add_argument("pages", nargs="?", default="all", help="e.g. 34-41 or 12,44")
    p_text.add_argument("--limit", type=int, default=6000, help="characters per page (0 = all)")

    p_page = sub.add_parser("page", help="rasterise pages to PNG for reading the figures")
    p_page.add_argument("pdf")
    p_page.add_argument("pages", nargs="?", default="all")
    p_page.add_argument("--dpi", type=int, default=200)
    p_page.add_argument("--clip", help="fraction of the page: left,top,right,bottom (0–1)")
    p_page.add_argument("--out", help="single output path (one page only)")

    args = ap.parse_args()
    if args.cmd == "info":
        cmd_info(args.pdf)
    elif args.cmd == "text":
        cmd_text(args.pdf, args.pages, args.limit)
    else:
        cmd_page(args.pdf, args.pages, args.dpi, args.clip, args.out)


if __name__ == "__main__":
    main()
