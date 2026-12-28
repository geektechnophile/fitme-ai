"""Command line entry point: draft a spec, a catalog item, or the whole catalog."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import catalog as catalog_mod
from .assets import write_assets
from .blocks import draft as draft_blocks
from .measure import body as load_body
from .pipeline import run
from .qa import run_qa
from .spec import GarmentSpec


def _load_spec(args) -> GarmentSpec:
    if args.spec:
        return GarmentSpec.model_validate_json(Path(args.spec).read_text(encoding="utf-8"))
    if args.item:
        return catalog_mod.find(args.item)
    raise SystemExit("give either --spec <file.json> or --item <catalog id>")


def cmd_draft(args) -> int:
    spec = _load_spec(args)
    started = time.time()
    result = run(spec, args.out, pdf=not args.no_pdf)
    elapsed = time.time() - started
    print(f"job    : {spec.id} {spec.name} ({spec.avatar})")
    print(f"output : {result.out_dir}")
    print(f"panels : {len(result.draft.panels)}")
    print(f"qa     : {result.summary}")
    print(f"time   : {elapsed:.2f}s")
    for name, path in result.files.items():
        if name != "spec":
            print(f"  {name:11s} {path}")
    return 0 if result.report.passed else 1


def cmd_catalog(args) -> int:
    path = catalog_mod.write_catalog(Path(args.out))
    data = json.loads(path.read_text(encoding="utf-8"))
    print(f"wrote {path} ({data['count']} items: {data['by_gender']})")
    return 0


def cmd_check(args) -> int:
    """Draft every catalog item and report seam QA - the coverage proof."""
    items = catalog_mod.build_catalog()
    failures = 0
    worst = 0.0
    started = time.time()
    for spec in items:
        try:
            d = draft_blocks(spec, load_body(spec.avatar))
            rep = run_qa(d)
        except Exception as exc:  # noqa: BLE001 - a failure here is the point
            failures += 1
            print(f"  ERROR {spec.id:6s} {spec.name:26s} {type(exc).__name__}: {exc}")
            continue
        net = max((abs(s.net_mm) for s in rep.seams), default=0.0)
        worst = max(worst, net)
        if not rep.passed:
            failures += 1
            print(f"  FAIL  {spec.id:6s} {spec.name:26s} {rep.failures[:3]}")
    elapsed = time.time() - started
    print(
        f"\n{len(items) - failures}/{len(items)} garments drafted and passed seam QA "
        f"(worst seam error {worst:.6f} mm) in {elapsed:.1f}s"
    )
    return 0 if failures == 0 else 1


def cmd_list(args) -> int:
    for spec in catalog_mod.build_catalog():
        if args.gender and spec.gender != args.gender:
            continue
        print(f"{spec.id:6s} {spec.gender:6s} {spec.category:10s} {spec.name}")
    return 0


def cmd_show(args) -> int:
    spec = catalog_mod.find(args.item)
    print(spec.model_dump_json(indent=2))
    return 0


def cmd_assets(args) -> int:
    started = time.time()
    written = write_assets(Path(args.out), thumbs=not args.no_thumbs)
    for name, path in written.items():
        print(f"{name:9s} {path}")
    if not args.no_thumbs:
        thumbs = list((Path(args.out) / "thumbs").glob("*.png"))
        size = sum(p.stat().st_size for p in thumbs)
        print(f"thumbs    {len(thumbs)} PNG, {size / 1024:.0f} KB")
    print(f"time      {time.time() - started:.1f}s")
    return 0


def cmd_serve(args) -> int:
    try:
        import uvicorn
    except ImportError:  # pragma: no cover - depends on the optional extra
        raise SystemExit("the studio needs the ui extra: pip install -e '.[ui]'") from None
    print(f"fitme studio : http://{'localhost' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}")
    print("jobs land in: workspace/jobs")
    uvicorn.run("pattern.server:app", host=args.host, port=args.port, reload=args.reload, log_level="info")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fitme", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("draft", help="draft one garment and write every artifact")
    p.add_argument("--spec", help="path to a spec.json")
    p.add_argument("--item", help="catalog id, e.g. f-021")
    p.add_argument("--out", required=True, help="output directory")
    p.add_argument("--no-pdf", action="store_true", help="skip the 1:1 PDF")
    p.set_defaults(func=cmd_draft)

    p = sub.add_parser("catalog", help="write the 100-item catalog index")
    p.add_argument("--out", default="catalog.json")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("check", help="draft all 100 catalog items and run QA")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("list", help="list catalog items")
    p.add_argument("--gender", choices=["male", "female"])
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("show", help="print one catalog spec")
    p.add_argument("item")
    p.set_defaults(func=cmd_show)

    p = sub.add_parser("assets", help="write avatars.json, garments.json and thumbnails")
    p.add_argument("--out", default="assets")
    p.add_argument("--no-thumbs", action="store_true")
    p.set_defaults(func=cmd_assets)

    p = sub.add_parser("serve", help="run the studio (FastAPI + the operation timeline)")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--reload", action="store_true")
    p.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
