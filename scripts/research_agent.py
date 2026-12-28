#!/usr/bin/env python3
"""Node 0 — web reference & construction researcher (CLI).

    python3 scripts/research_agent.py --garment "Double-Breasted Blazer" --size M
    python3 scripts/research_agent.py --garment "Kurta" --force --online
    python3 scripts/research_agent.py --stem 02_mens_5pocket_jeans_W32
    python3 scripts/research_agent.py --check        # trigger matrix + grounding
    python3 scripts/research_agent.py --cache        # what is cached locally

``--online`` opts into the live provider (``FITME_RESEARCH_ENDPOINT``); without
it the node uses the cited corpus, and with ``FITME_RESEARCH_OFFLINE=1`` it
never touches the network at all.

``--check`` is the gate: it runs the trigger over every sheet plus a matrix of
unfamiliar garment types, then asserts that

* known garment types do **not** trigger a lookup,
* unfamiliar types do, and are served by a cached or cited profile,
* every filled fact carries a source URL (grounding rule),
* no image/drawing data ever ends up in a profile,
* the same garment type is served from cache on the second run.
"""
import argparse
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PATTERNS = os.path.join(ROOT, "patterns")
sys.path.insert(0, HERE)

from patterncad import agent                                   # noqa: E402
from patterncad.agent import manifest_node, research            # noqa: E402

# garment types we do not know locally — the node must research these
UNFAMILIAR = [
    ("Double-Breasted Blazer", "men", "outerwear", "M"),
    ("Kurta", "men", "outerwear", "M"),
    ("Furisode", "women", "outerwear", "M"),
    ("Tuxedo Jacket", "men", "outerwear", "L"),
]
# garment types the local profiles cover — the node must stay quiet
KNOWN = ["01_mens_oxford_shirt_M", "02_mens_5pocket_jeans_W32",
         "03_mens_pullover_hoodie_M", "cat_women_outerwear_wrap-dress_M"]

IMAGE_KEYS = ("image", "img", "picture", "photo", "thumbnail", "svg", "drawing")


def load_meta(stem):
    with open(os.path.join(PATTERNS, stem + ".meta.json")) as fh:
        return json.load(fh)


def _no_images(profile, path="profile"):
    bad = []
    if isinstance(profile, dict):
        for k, v in profile.items():
            if str(k).lower() in IMAGE_KEYS:
                bad.append(f"{path}.{k}")
            bad += _no_images(v, f"{path}.{k}")
    elif isinstance(profile, list):
        for i, v in enumerate(profile):
            bad += _no_images(v, f"{path}[{i}]")
    elif isinstance(profile, str):
        low = profile.lower()
        if "<img" in low or low.endswith((".png", ".jpg", ".jpeg", ".gif",
                                           ".webp", ".svg")):
            bad.append(f"{path}={profile[:40]!r}")
    return bad


def cmd_check(offline=True):
    """Trigger matrix + grounding rules."""
    if offline:
        os.environ["FITME_RESEARCH_OFFLINE"] = "1"
    os.environ.setdefault("FITME_RESEARCH_CACHE",
                          os.path.join("/tmp", "fitme-research-check.json"))
    cache_file = os.environ["FITME_RESEARCH_CACHE"]
    for p in (cache_file,):
        if os.path.exists(p):
            os.remove(p)

    failures, lines = [], []

    def bad(msg):
        failures.append(msg)

    known_lines = []
    for stem in KNOWN:
        meta = load_meta(stem)
        man = manifest_node.build(meta, stem)
        doc, man2 = agent.research_only(meta, stem, write=False)
        ok = not doc["triggered"]
        known_lines.append(f"  {stem:34s} triggered={doc['triggered']!s:5s} "
                           f"provider={doc['provider']}")
        if not ok:
            bad(f"{stem}: research triggered for a locally known type "
                f"({[r['kind'] for r in doc['reasons']]})")
        if man2["research"]["filled"]:
            bad(f"{stem}: facts were overwritten on a known type")

    print("— known garment types (must use the local profile)")
    print("\n".join(known_lines))
    print("\n— unfamiliar garment types (must research, cite, cache)")
    base = load_meta("01_mens_oxford_shirt_M")
    for garment, aud, cat, size in UNFAMILIAR:
        meta = copy.deepcopy(base)
        meta.update({"garment": garment, "garment_key": garment, "audience": aud,
                     "category": cat, "size": size, "stem": "research-check"})
        man = manifest_node.build(meta, "research-check")
        doc, man2 = agent.research_only(meta, "research-check", write=True)
        filled = man2["research"]["filled"]
        det = man2.get("researched_details") or {}
        grounded = all(v.get("url") for v in filled.values()) if filled else True
        srcs = [s for s in doc["sources"] if s.get("url")]
        imgs = _no_images(doc.get("profile") or {})
        lines.append(f"  {garment:24s} triggered={doc['triggered']!s:5s} "
                     f"provider={doc['provider']:6s} sources={len(srcs)} "
                     f"filled={len(filled)} details={len(det)}")
        if not doc["triggered"]:
            bad(f"{garment}: did not trigger research")
        if not det:
            bad(f"{garment}: no construction facts extracted")
        if not srcs:
            bad(f"{garment}: no cited source")
        if not grounded:
            bad(f"{garment}: a researched fact has no source URL")
        if imgs:
            bad(f"{garment}: image data leaked into the profile: {imgs[:2]}")
        if any(str(s.get("source")) != research.SOURCE_TAG for s in srcs):
            bad(f"{garment}: source tag is not {research.SOURCE_TAG!r}")

        # second run: must be served from the cache, no network
        doc2, _ = agent.research_only(meta, "research-check", write=False)
        lines.append(f"  {'':24s} second run cached={doc2['cached']} "
                     f"provider={doc2['provider']}")
        if not doc2["cached"]:
            bad(f"{garment}: second run was not served from the cache")

    print("\n".join(lines))
    cache = research.load_cache(cache_file)
    print(f"\ncache: {len(cache.get('profiles') or {})} garment profiles · "
          f"{cache_file}")
    if failures:
        print("\nFAILED")
        for f in failures:
            print("  ✗", f)
        return 1
    print("\nOK — trigger, grounding, source tagging, image exclusion and cache "
          "all behave")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stem", help="sheet stem in patterns/")
    ap.add_argument("--garment", help="garment type to research")
    ap.add_argument("--audience", default="men")
    ap.add_argument("--category", default="outerwear")
    ap.add_argument("--size", default="M")
    ap.add_argument("--force", action="store_true", help="research even if known")
    ap.add_argument("--online", action="store_true",
                    help="use the live provider (FITME_RESEARCH_ENDPOINT)")
    ap.add_argument("--json", action="store_true", help="print the whole document")
    ap.add_argument("--cache", action="store_true", help="print the cache index")
    ap.add_argument("--check", action="store_true", help="run the gate")
    args = ap.parse_args(argv)

    if args.check:
        return cmd_check(offline=not args.online)

    if args.cache:
        cache = research.load_cache()
        for key, prof in sorted((cache.get("profiles") or {}).items()):
            print(f"{key:34s} {prof.get('provider','?'):7s} "
                  f"facts={len(prof.get('profile') or {})} "
                  f"sources={len(prof.get('sources') or [])}")
        print(f"runs: {len(cache.get('runs') or [])}")
        return 0

    if args.stem:
        meta = load_meta(args.stem)
        stem = args.stem
    elif args.garment:
        meta = {"garment": args.garment, "garment_key": args.garment,
                "audience": args.audience, "category": args.category,
                "size": args.size, "stem": "research"}
        stem = "research"
    else:
        ap.error("pass --stem, --garment, --cache or --check")

    man = manifest_node.build(meta, stem)
    doc, man2 = agent.research_only(meta, stem, force=args.force, write=True)
    # --online: re-run through the live provider when configured
    if args.online:
        os.environ.pop("FITME_RESEARCH_OFFLINE", None)
        doc = research.research(meta, man, stem, force=True, fetch=True,
                                write=True)
        man2 = research.apply(man, doc)

    print(f"garment      {doc['garment']}  ({doc['garment_key']})")
    print(f"triggered    {doc['triggered']}  {[r['kind'] for r in doc['reasons']]}")
    print(f"provider     {doc['provider']}   cached={doc['cached']}")
    if doc.get("error"):
        print(f"note         {doc['error']}")
    print(f"sources      {len(doc['sources'])}")
    for s in doc["sources"]:
        print(f"  · {s.get('title')} — {s.get('url')}")
    print(f"filled       {sorted(man2['research']['filled'])}")
    print(f"details      {sorted((man2.get('researched_details') or {}))}")
    if doc["profile"].get("pieces"):
        names = ", ".join(f"{p['name']} (cut {p.get('cut', '?')})"
                          for p in doc["profile"]["pieces"][:12])
        print(f"pieces       {names}")
    if args.json:
        print(research.dumps(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
