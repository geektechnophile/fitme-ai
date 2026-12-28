#!/usr/bin/env python3
"""Regenerate pattern sheets + DXFs in patterns/, then the viewer manifest.

    python3 scripts/build_all.py                  # every sheet
    python3 scripts/build_all.py --target shirt   # one garment
    python3 scripts/build_all.py --manifest-only  # just re-aggregate sidecars
    python3 scripts/build_all.py --list           # machine-readable targets
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "patterns")

sys.path.insert(0, HERE)
from patterncad import manifest as manifest_mod  # noqa: E402

BUILDERS = ["build_shirt.py", "build_jeans.py", "build_hoodie.py"]

# target id -> (label, builder script)
TARGETS = {
    "all":    ("All sheets",              BUILDERS),
    "shirt":  ("Men's Oxford Shirt",      ["build_shirt.py"]),
    "jeans":  ("Men's 5-Pocket Jeans",    ["build_jeans.py"]),
    "hoodie": ("Men's Pullover Hoodie",   ["build_hoodie.py"]),
}

ALIASES = {
    "shirts": "shirt", "oxford": "shirt", "build_shirt": "shirt",
    "denim": "jeans", "build_jeans": "jeans",
    "sweatshirt": "hoodie", "build_hoodie": "hoodie",
    "": "all",
}


def resolve(target):
    """Accept a target id, an alias, or a sheet stem like 02_mens_..._W32."""
    t = (target or "all").strip().lower()
    if t in TARGETS:
        return t
    if t in ALIASES:
        return ALIASES[t]
    for key in ("shirt", "jeans", "hoodie"):
        if key in t:
            return key
    return t


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default="all",
                    help="all | shirt | jeans | hoodie (default: all)")
    ap.add_argument("--manifest-only", action="store_true",
                    help="only re-aggregate existing *.meta.json sidecars")
    ap.add_argument("--list", action="store_true",
                    help="print the available targets as JSON and exit")
    args = ap.parse_args(argv)

    if args.list:
        print(json.dumps([{"id": k, "label": v[0], "scripts": v[1]}
                          for k, v in TARGETS.items()], indent=2))
        return 0

    target = resolve(args.target)
    if target not in TARGETS:
        print(f"unknown target {args.target!r} — choose from "
              f"{', '.join(TARGETS)}", file=sys.stderr)
        return 2

    if not args.manifest_only:
        for builder in TARGETS[target][1]:
            print(f"--- {builder}")
            proc = subprocess.run([sys.executable, os.path.join(HERE, builder)],
                                  cwd=ROOT, text=True)
            if proc.returncode:
                print(f"build failed: {builder}", file=sys.stderr)
                return proc.returncode

    path, data = manifest_mod.write(OUT)
    print("wrote", path)
    print(f"{data['sheet_count']} sheets · {data['piece_count']} pieces")
    return 0


if __name__ == "__main__":
    sys.exit(main())
