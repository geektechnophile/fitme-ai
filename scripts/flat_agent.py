#!/usr/bin/env python3
"""Autonomous 2D-pattern -> Front/Back technical flat agent (CLI).

    python3 scripts/flat_agent.py --stem 02_mens_5pocket_jeans_W32
    python3 scripts/flat_agent.py --all
    python3 scripts/flat_agent.py --stem ... --manifest      # print the manifest
    python3 scripts/flat_agent.py --stem ... --json          # print the audit

Runs the five-node loop (parse -> assemble -> render -> critic -> export) for a
sheet in patterns/ and writes

    patterns/<stem>.flat-front-back.svg
    patterns/<stem>.qa-audit-report.json
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATTERNS = os.path.join(ROOT, "patterns")
sys.path.insert(0, HERE)

from patterncad import agent                       # noqa: E402
from patterncad.agent import manifest_node, verify  # noqa: E402


def stems():
    out = []
    for name in sorted(os.listdir(PATTERNS)):
        if name.endswith(".meta.json"):
            out.append(name[:-len(".meta.json")])
    return out


def load(stem):
    with open(os.path.join(PATTERNS, stem + ".meta.json")) as fh:
        return json.load(fh)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stem", help="sheet stem without extension")
    ap.add_argument("--all", action="store_true", help="every sheet in patterns/")
    ap.add_argument("--manifest", action="store_true", help="print the manifest only")
    ap.add_argument("--json", action="store_true", help="print the QA report")
    ap.add_argument("--no-write", action="store_true", help="do not export files")
    ap.add_argument("--research", action="store_true",
                    help="force node 0 (web reference research) for this run")
    ap.add_argument("--research-json", action="store_true",
                    help="print the reference-research document")
    ap.add_argument("--verify", action="store_true",
                    help="print the fact-verification table")
    ap.add_argument("--include-generated", action="store_true",
                    help="also audit on-demand gen_* sheets (gated by the "
                         "dual-engine gate in scripts/check_gates.py)")
    ap.add_argument("--allow-incomplete", action="store_true",
                    help="export even when a run misses the 95%% marks")
    args = ap.parse_args(argv)

    targets = stems() if args.all else ([args.stem] if args.stem else [])
    if args.all and not args.include_generated:
        # on-demand sheets are gated by the dual-engine gate, not by this audit
        targets = [t for t in targets if not t.startswith("gen_")]
    if not targets:
        ap.error("pass --stem <stem> or --all")

    worst, bad = 1.0, 0
    for stem in targets:
        path = os.path.join(PATTERNS, stem + ".meta.json")
        if not os.path.exists(path):
            print(f"{stem}: no sidecar", file=sys.stderr)
            return 2
        meta = load(stem)
        if args.manifest:
            print(manifest_node.dumps(manifest_node.build(meta, stem)))
            continue
        res = agent.run(meta, stem=stem, force_research=args.research)
        rep = res["report"]
        svg_path = qa_path = None
        if not args.no_write:
            svg_path, qa_path, rep = agent.export(
                meta, PATTERNS, stem=stem, force_research=args.research,
                allow_incomplete=args.allow_incomplete)
        worst = min(worst, rep["score"])
        bad += 0 if rep.get("complete") else 1
        ver = rep.get("verification") or {}
        print(f"{stem}: {rep['verdict']}  QA {round(rep['score'] * 100)}% "
              f"({rep['passed']}/{rep['total']} checks)  ·  "
              f"VERIFIED {round((rep.get('accuracy') or 0) * 100)}% "
              f"({ver.get('passed')}/{ver.get('total')} facts)  ·  "
              f"{rep['retries_used']} retr{'y' if rep['retries_used'] == 1 else 'ies'}")
        if args.verify:
            print(verify.dumps(ver))
        rs = rep.get("research") or {}
        if rs.get("triggered"):
            print(f"    research: node 0 {rs['provider']}"
                  f"{' (cached)' if rs.get('cached') else ''} · "
                  f"{len(rs.get('sources') or [])} source(s) · "
                  f"{len(rs.get('filled') or [])} fact(s) filled · "
                  f"{len(rs.get('details') or [])} detail(s)")
        for d in rep["defects"]:
            print(f"    DEFECT {d['id']}: {d['detail']}")
        for d in (ver.get("failures") or []):
            print(f"    UNVERIFIED {d['id']}: {d['detail']}")
        if not args.no_write and svg_path is None:
            print("    NOT EXPORTED: run did not reach the 95% marks"
                  " (use --allow-incomplete to write anyway)")
        if args.research_json and not args.no_write:
            with open(os.path.join(PATTERNS, stem + ".reference-research.json"),
                      "w") as fh:
                json.dump(res["research"], fh, indent=2)
            print("    wrote " + stem + ".reference-research.json")
        if args.json:
            print(json.dumps(rep, indent=2))
    if not args.manifest and targets:
        print(f"worst score {round(worst * 100)}%  ·  "
              f"{bad} sheet(s) not verified to 95%")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
