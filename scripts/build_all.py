#!/usr/bin/env python3
"""Regenerate every pattern sheet + DXF in patterns/."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BUILDERS = ["build_shirt.py", "build_jeans.py", "build_hoodie.py"]

for b in BUILDERS:
    print(f"--- {b}")
    subprocess.run([sys.executable, os.path.join(HERE, b)], check=True)
