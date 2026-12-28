#!/usr/bin/env python3
"""Round 14 gate self-test — both gates must bite, and pass honestly.

    python3 scripts/check_gates.py

1. a deliberately broken master draft scores below 95 and is rejected;
2. a Step 2 failure blocks Step 3 (no flat, no sheet emitted, explicit reason);
3. a normal on-demand run reaches 95+ on both steps with cited sources.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from patterncad import garments, blocks                      # noqa: E402
from patterncad.agent import (standards, pattern_validator,  # noqa: E402
                              master)

FAILS = []


def check(name, ok, detail=""):
    print(("  ok   " if ok else "  FAIL ") + name + (f"  · {detail}" if detail else ""))
    if not ok:
        FAILS.append(name)


def _cleanup(out):
    """Remove the sheets this test generated, then refresh the manifest."""
    import glob
    for path in glob.glob(os.path.join(out, "gen_men_outerwear_jeans_*")):
        try:
            os.remove(path)
        except OSError:
            pass
    from patterncad import manifest as manifest_mod
    manifest_mod.write(out)


def main():
    os.environ.setdefault("FITME_WEB_PROBE", "0")
    sp = garments.resolve("Jeans", "men", "outerwear", "32")
    st = standards.lookup(sp, "Jeans")

    # ---- 1. the Step 2 gate rejects an incomplete sheet -------------------
    pieces = []
    for part in sp["parts"]:
        pieces += blocks.build_part(part, sp["body"], sp["fabric"])
    doc = pattern_validator.validate({"spec": sp, "pieces": pieces, "text": ""}, st)
    check("step 2 rejects a sheet with no cut list / trims",
          (not doc["pass"]) and doc["score"] < 95,
          f"score {doc['score']}")
    check("defect report is itemised", len(doc["defects"]) >= 4,
          f"{len(doc['defects'])} defects")

    # a trims-only sheet still cannot sneak through
    doc2 = pattern_validator.validate(
        {"spec": sp, "pieces": pieces[:2], "text": "CUT LIST STITCH GRAIN NOTCH"},
        st)
    check("step 2 rejects a sheet missing pieces", not doc2["pass"],
          f"score {doc2['score']}")

    # ---- 2. a Step 2 failure blocks Step 3 -------------------------------
    doctored = json.loads(json.dumps(st, default=str))
    doctored["pieces"] = list(doctored.get("pieces") or []) + [
        {"name": "PAD STITCH PANEL", "cut": 4},
        {"name": "QUILTED YOKE INSERT", "cut": 2},
        {"name": "SEAM TAPE RUNNER", "cut": 6},
    ]
    step2 = master.build_step2("men", "outerwear", "Jeans", "32",
                               standard=doctored)
    blocked = not step2["report"]["pass"]
    check("a failing Step 2 stays below 95", blocked,
          f"score {step2['report']['score']}")
    if blocked:
        out = os.path.join(HERE, "..", "patterns")
        res = master.generate("men", "outerwear", "Jeans", "32", out_dir=out,
                              standard=doctored)
        stem = res.get("stem") or ""
        check("step 3 is blocked when step 2 fails",
              res["state"] == master.STATE_FAIL and res.get("step") == 2
              and res.get("flat") is None and res.get("flat_report") is None,
              res.get("blocked") or res["state"])
        check("no master sheet is emitted for a rejected run",
              not os.path.exists(os.path.join(out, stem + ".svg")),
              stem or "(no stem)")

    # ---- 3. an honest on-demand run clears both gates --------------------
    out = os.path.join(HERE, "..", "patterns")
    run = master.generate("men", "outerwear", "Jeans", "32", out_dir=out)
    pr = run.get("pattern_report") or {}
    fr = run.get("flat_report") or {}
    check("step 2 passes at >=95", pr.get("pass") and pr.get("score") >= 95,
          f"score {pr.get('score')}")
    check("step 3 runs only after step 2", bool(fr), fr.get("state", "not run"))
    check("step 3 passes at >=95", fr.get("pass") and fr.get("score") >= 95,
          f"score {fr.get('score')}")
    check("reports carry cited web references",
          bool(pr.get("sources")) and bool(fr.get("sources")),
          f"{len(pr.get('sources') or [])} + {len(fr.get('sources') or [])} sources")
    check("reports carry retry counts",
          "retries_used" in pr and "retries_used" in fr)
    stem = run.get("stem") or ""
    for suffix in (".pattern-validation-report.json",
                   ".flat-validation-report.json",
                   ".flat-front-back.svg"):
        path = os.path.join(out, stem + suffix)
        check("written " + suffix, os.path.exists(path), path.split("/")[-1])

    _cleanup(out)
    print(f"\n{'OK — gates bite and pass honestly' if not FAILS else 'FAILED: ' + ', '.join(FAILS)}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
