#!/usr/bin/env python3
"""Regenerate every pattern sheet + DXF in patterns/, then the viewer manifest."""
import glob
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "patterns")
BUILDERS = ["build_shirt.py", "build_jeans.py", "build_hoodie.py"]

for b in BUILDERS:
    print(f"--- {b}")
    subprocess.run([sys.executable, os.path.join(HERE, b)], check=True)

records = []
for f in sorted(glob.glob(os.path.join(OUT, "*.meta.json"))):
    with open(f) as fh:
        records.append(json.load(fh))
records.sort(key=lambda r: r["stem"])

manifest = {
    "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    "sheet_count": len(records),
    "piece_count": sum(len(r["pieces"]) for r in records),
    "sheets": records,
}
path = os.path.join(OUT, "manifest.json")
with open(path, "w") as fh:
    json.dump(manifest, fh, indent=2)
print("wrote", path)
