"""The pattern-lab quarantine (docs/quality/pattern-lab.md), enforced.

The production import chain — API, agent, worker, fitting, library, garment
build — must never load the experimental pattern modules. Draft-document
routes import pattern_first lazily inside handlers, which is exactly why this
runs in a subprocess: importing the chain must not pull the lab in.
"""

import os
import subprocess
import sys
from pathlib import Path

LAB_MODULES = ("fitme.pattern_first", "fitme.garment.pattern2d",
               "fitme.garment.pattern_mesh", "fitme.garment.stitch_plan",
               "fitme.garment.garmentcode_reference")


def test_production_import_chain_never_loads_the_lab():
    import fitme

    env = dict(os.environ)
    server_root = str(Path(fitme.__file__).resolve().parent.parent)
    env["PYTHONPATH"] = server_root + os.pathsep + env.get("PYTHONPATH", "")
    imports = ["fitme.server.api", "fitme.agent.machine", "fitme.worker",
               "fitme.fitting", "fitme.library", "fitme.garment.build"]
    code = "\n".join(
        ["import sys"] + [f"import {m}" for m in imports]
        + ["lab = (" + ", ".join(repr(m) for m in LAB_MODULES) + ")",
           "loaded = sorted(m for m in lab if m in sys.modules)",
           "print(','.join(loaded))"]) + "\n"
    run = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         timeout=180, env=env)
    assert run.returncode == 0, run.stderr[-800:]
    assert run.stdout.strip() == ""
