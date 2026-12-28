#!/usr/bin/env python3
"""Front / back technical flats from the drafted garment spec.

The viewer's *Front / Back* button calls ``GET /api/flat/<stem>?view=front``
which renders through :func:`patterncad.flat.svg_for`; this CLI is the headless
twin (and the regression gate used by ``--check``).

    python3 scripts/preview_flats.py --stem 01_mens_oxford_shirt_M --out /tmp/f.svg
    python3 scripts/preview_flats.py --garment "Oxford Shirt" --view back
    python3 scripts/preview_flats.py --check        # every catalog garment
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from patterncad import catalog, flat, garments          # noqa: E402

PATTERNS = os.path.join(ROOT, "patterns")


def spec_for_meta(meta):
    return flat.spec_for_meta(meta)


def load_stem(stem):
    with open(os.path.join(PATTERNS, stem + ".meta.json")) as fh:
        return json.load(fh)


def shape_report(svg):
    """(paths, points, width, height) — used by --check to spot empty draws."""
    paths = re.findall(r'<path d="([^"]+)"', svg)
    pts = 0
    for d in paths:
        pts += len(re.findall(r"[-\d.]+", d)) // 2
    m = re.search(r'viewBox="0 0 ([-\d.]+) ([-\d.]+)"', svg)
    w, h = (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)
    return len(paths), pts, w, h


def check(verbose=False):
    """Every catalog garment must draw both elevations with real geometry."""
    bad, n = [], 0
    for aud in catalog.audiences():
        for cat in catalog.categories(aud):
            for g in catalog.garments(aud, cat):
                n += 1
                try:
                    spec = garments.resolve(g, aud, cat)
                    for view in ("front", "back"):
                        svg = flat.svg_for(spec, view)
                        paths, pts, w, h = shape_report(svg)
                        if paths < 2 or pts < 12 or w < 150 or h < 150:
                            raise ValueError(
                                f"{view}: {paths} paths / {pts} pts / "
                                f"{w:.0f}x{h:.0f} mm")
                except Exception as err:                # noqa: BLE001
                    bad.append((aud, cat, g, f"{type(err).__name__}: {err}"))
                    if verbose:
                        print("  FAIL", aud, cat, g, err)
    print(f"flats checked {n} garments · {len(bad)} failed")
    for row in bad:
        print("  FAIL", " / ".join(row))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stem", help="sheet stem in patterns/ (uses its meta.json)")
    ap.add_argument("--garment")
    ap.add_argument("--audience", default="men")
    ap.add_argument("--category", default="outerwear")
    ap.add_argument("--size", default=None)
    ap.add_argument("--view", default="front", choices=("front", "back", "both"))
    ap.add_argument("--out", help="write <out>[.front|.back].svg")
    ap.add_argument("--check", action="store_true", help="render every garment")
    args = ap.parse_args(argv)

    if args.check:
        return check()

    if args.stem:
        spec = spec_for_meta(load_stem(args.stem))
        stem = args.stem
    else:
        spec = garments.resolve(args.garment or "Oxford Shirt", args.audience,
                                args.category, args.size)
        stem = "flat"

    views = ("front", "back") if args.view == "both" else (args.view,)
    for view in views:
        svg = flat.svg_for(spec, view)
        if args.out:
            base = args.out[:-4] if args.out.endswith(".svg") else args.out
            name = base + (".svg" if len(views) == 1 else f".{view}.svg")
            with open(name, "w") as fh:
                fh.write(svg)
            paths, pts, w, h = shape_report(svg)
            print(f"wrote {name}  ({paths} paths, {w:.0f}×{h:.0f} mm)")
        else:
            sys.stdout.write(svg + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
