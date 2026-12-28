#!/usr/bin/env python3
"""Fact-verification gate: nothing is "done" under 95 %.

    python3 scripts/verify_gate.py --check      # gate (exit 1 on failure)
    python3 scripts/verify_gate.py --stem 02_mens_5pocket_jeans_W32
    python3 scripts/verify_gate.py --stem ... --json

What `--check` asserts

1. every sheet in patterns/ renders **complete**: critic score >= 95 % *and*
   fact accuracy >= 95 % over at least MIN_FACTS measurable facts;
2. a manifest whose facts disagree with the drawing scores below the mark, so
   the gate can actually bite (a plant: waistband + belt loops are corrupted);
3. `export()` refuses to write the SVG / audit for such a run;
4. a garment the drafter cannot satisfy is reported INCOMPLETE, not PASS.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATTERNS = os.path.join(ROOT, "patterns")
sys.path.insert(0, HERE)

from patterncad import flat                           # noqa: E402
from patterncad.agent import (assembly, manifest_node, pipeline,  # noqa: E402
                              research, verify)


def stems():
    """Every checked-in / catalog sheet.  On-demand gen_* sheets are gated by
    the dual-engine gate (scripts/check_gates.py), not by this audit."""
    return sorted(n[:-len(".meta.json")] for n in os.listdir(PATTERNS)
                  if n.endswith(".meta.json") and not n.startswith("gen_"))


def load(stem):
    with open(os.path.join(PATTERNS, stem + ".meta.json")) as fh:
        return json.load(fh)


def _build(stem=None, garment=None):
    """Manifest + layer graphs for a sheet, without the retry loop."""
    if stem:
        meta = load(stem)
        man = manifest_node.build(meta, stem)
        spec = flat.spec_for_meta(meta)
        rdoc = research.research(meta, man, stem, write=False)
        man = research.apply(man, rdoc)
        stem = stem
    else:
        base = load("01_mens_oxford_shirt_M")
        meta = dict(base, garment=garment, garment_key=garment, stem="probe")
        man = manifest_node.build(meta, "probe")
        spec = flat.spec_for_meta(meta)
        rdoc = research.research(meta, man, "probe", force=True, write=False)
        man = research.apply(man, rdoc)
        stem = "probe"
    graphs = [g for g in (assembly.build(spec, man, v)
                          for v in ("front", "back")) if g]
    return meta, man, spec, graphs, stem


def _verify(stem=None, garment=None, mutate=None):
    meta, man, spec, graphs, name = _build(stem, garment)
    if mutate:
        mutate(man)
    doc = verify.check(graphs, man, spec)
    return doc, man, spec, graphs, name


# --------------------------------------------------------------- gate pieces
def check_all_sheets():
    print("— every sheet must reach both marks")
    bad, worst = [], 1.0
    for stem in stems():
        rep = pipeline.run(load(stem), stem)["report"]
        ver = rep["verification"]
        acc = rep.get("accuracy") or 0.0
        worst = min(worst, acc)
        flag = "ok  " if rep.get("complete") else "FAIL"
        if not rep.get("complete"):
            bad.append(stem)
        print(f"  {flag} {stem:34s} score {round(rep['score'] * 100):3d}%"
              f"  facts {round(acc * 100):3d}%"
              f"  ({ver['passed']}/{ver['total']})"
              f"  {rep['verdict']}")
    return bad, worst


def check_gate_bites():
    print("\n— a drawing that disagrees with its own facts must not pass")

    def corrupt(man):
        man["features"]["waistband_cm"] = [24.0, 9.5]     # sheet says 6.5
        man["features"]["belt_loops"] = 9                 # sheet draws 7

    doc, man, spec, graphs, _ = _verify("02_mens_5pocket_jeans_W32",
                                        mutate=corrupt)
    ids = [f["id"] for f in doc["failures"]]
    ok = (not doc["complete"] and doc["accuracy"] < verify.MARK
          and "waistband_height" in ids and "belt_loop_count" in ids)
    print(f"  {'ok  ' if ok else 'FAIL'} corrupted jeans: accuracy "
          f"{round(doc['accuracy'] * 100)}% < {round(verify.MARK * 100)}%,"
          f" complete={doc['complete']}, failures={ids}")
    return ok, doc


def check_export_refuses(doc_snapshot):
    print("\n— export() must refuse an unverified run")
    tmp = os.path.join("/tmp", "fitme-verify-gate")
    os.makedirs(tmp, exist_ok=True)
    for f in os.listdir(tmp):
        os.remove(os.path.join(tmp, f))

    real_run = pipeline.run

    def fake_run(meta, stem=None, **kw):
        return {"front": "<svg/>", "back": "<svg/>", "both": "<svg/>",
                "report": doc_snapshot, "manifest": {}, "score": 0.9,
                "research": {}, "verification": {}, "complete": False}

    pipeline.run = fake_run
    try:
        svg, qa, rep = pipeline.export({"garment": "probe"}, tmp, stem="probe")
    finally:
        pipeline.run = real_run
    wrote = os.listdir(tmp)
    ok = svg is None and qa is None and not wrote and not rep["complete"]
    print(f"  {'ok  ' if ok else 'FAIL'} export returned "
          f"({svg}, {qa}) and wrote {wrote}")

    # ...and the debug flag still writes, so a human can inspect a bad run
    pipeline.run = fake_run
    try:
        svg2, qa2, _ = pipeline.export({"garment": "probe"}, tmp, stem="probe",
                                       allow_incomplete=True)
    finally:
        pipeline.run = real_run
    forced = [f for f in os.listdir(tmp) if f.endswith(".svg")]
    ok2 = bool(svg2) and bool(forced)
    print(f"  {'ok  ' if ok2 else 'FAIL'} --allow-incomplete wrote "
          f"{forced}")
    return ok and ok2


def check_unknown_garment():
    print("\n— a garment the drafter cannot satisfy is INCOMPLETE, not PASS")
    rep = pipeline.run(dict(load("01_mens_oxford_shirt_M"),
                            garment="Space Suit", garment_key="Space Suit",
                            stem="probe"),
                       "probe", force_research=True)["report"]
    ok = (not rep["complete"]) and rep["verdict"] in ("INCOMPLETE",
                                                      "PASS-WITH-DEFECTS")
    print(f"  {'ok  ' if ok else 'FAIL'} space suit: {rep['verdict']}"
          f"  score {round(rep['score'] * 100)}%"
          f"  facts {round((rep.get('accuracy') or 0) * 100)}%"
          f"  complete={rep['complete']}")
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stem", help="verify one sheet")
    ap.add_argument("--garment", help="verify a garment name through node 0")
    ap.add_argument("--check", action="store_true", help="run the gate")
    ap.add_argument("--json", action="store_true", help="print the document")
    args = ap.parse_args(argv)

    if args.check:
        bad, worst = check_all_sheets()
        ok2, doc = check_gate_bites()
        ok3 = check_export_refuses(dict(doc, complete=False))
        ok4 = check_unknown_garment()
        print()
        if bad or not (ok2 and ok3 and ok4):
            print(f"GATE FAILED — {len(bad)} sheet(s) below the marks: {bad}")
            return 1
        print(f"OK — every sheet complete · worst fact accuracy "
              f"{round(worst * 100)}% · the gate bites when facts and drawing "
              f"disagree")
        return 0

    if not (args.stem or args.garment):
        ap.error("pass --stem, --garment or --check")

    doc, man, spec, graphs, name = _verify(args.stem, args.garment)
    if args.json:
        print(json.dumps(doc, indent=2))
    else:
        print(f"{man.get('garment') or name}: "
              f"{'COMPLETE' if doc['complete'] else 'INCOMPLETE'}")
        print(verify.dumps(doc))
    return 0 if doc["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
