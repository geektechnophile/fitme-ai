"""Command line entry point.

One verb per component, plus the all-in-one runner:

    fitme select  "a relaxed crew neck tee ..."  --out job   # 1: model -> spec.json
    fitme drafter --item f-021 --out job                     # 2: spec -> panels.json
    fitme cad     --panels job/panels.json --out job          # 3: panels -> DXF/PDF
    fitme draft   --item f-021 --out job                      # all three
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import catalog as catalog_mod
from . import pipeline
from .assets import write_assets
from .contracts.spec import GarmentSpec
from .drafter.blocks import draft as draft_blocks
from .drafter.measure import body as load_body
from .drafter.qa import run_qa
from .selector import extract_spec, get_backend


def _load_spec(args) -> GarmentSpec:
    if args.spec:
        return GarmentSpec.model_validate_json(Path(args.spec).read_text(encoding="utf-8"))
    if args.item:
        return catalog_mod.find(args.item)
    raise SystemExit("give either --spec <file.json> or --item <catalog id>")


def cmd_draft(args) -> int:
    spec = _load_spec(args)
    started = time.time()
    result = pipeline.run(spec, args.out, pdf=not args.no_pdf)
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


def cmd_brief(args) -> int:
    """Brief (and/or photo) -> spec.json, optionally drafted straight away."""
    import base64

    image_b64 = None
    if args.photo:
        raw = Path(args.photo).read_bytes()
        if len(raw) > 8 * 1024 * 1024:
            raise SystemExit("photo is too large (limit 8 MB)")
        image_b64 = base64.b64encode(raw).decode()
    started = time.time()
    result = extract_spec(args.text, image_b64=image_b64, avatar=args.avatar, spec_id=args.id)
    spec = result.spec
    elapsed = time.time() - started
    print(f"brief   : {args.text.strip()[:90]}")
    print(f"backend : {result.backend} / {result.model} ({result.source})")
    print(f"spec    : {spec.id} {spec.name}")
    print(
        f"fields  : {spec.category} {spec.design.silhouette} / {spec.neckline} neck / "
        f"{spec.sleeve} sleeve / {spec.length} / {spec.ease_cm:g} cm ease / {spec.fabric_gsm} gsm"
    )
    repaired = " (repaired)" if result.repaired else ""
    print(f"time    : {elapsed * 1000:.0f} ms, {result.attempts} attempt(s){repaired}")
    for note in result.notes[:6]:
        print(f"  note  {note}")
    for err in result.errors[:4]:
        print(f"  warn  {err}")

    if args.out:
        out = Path(args.out)
        from .selector import write_spec_file

        path = write_spec_file(spec, out)
        print(f"written : {path}")
        if args.draft:
            fres = pipeline.run(spec, out / "job", pdf=not args.no_pdf)
            print(f"drafted : {fres.out_dir}")
            print(f"qa      : {fres.summary}")
            for name, fpath in fres.files.items():
                if name != "spec":
                    print(f"  {name:11s} {fpath}")
            return 0 if fres.report.passed else 1
    return 0


def cmd_vlm(args) -> int:
    """Print what the local model layer is doing right now."""
    backend = get_backend(args.backend)
    probe = backend.health()
    print(f"backend : {backend.info.backend}")
    print(f"model   : {backend.info.name}")
    print(f"url     : {backend.info.url}")
    print(f"licence : {backend.info.licence}")
    print(f"vram    : ~{backend.info.vram_gb:.1f} GB")
    print(f"reachable: {probe.get('ok')} {probe.get('detail', '')}")
    if not probe.get("ok"):
        print("fallback: the deterministic brief parser answers instead (offline, no GPU)")
    return 0 if probe.get("ok") or backend.info.backend == "heuristic" else 1


def cmd_select(args) -> int:
    """Component 1 alone: brief (and/or photo) -> spec.json."""
    import base64

    image_b64 = None
    if args.photo:
        raw = Path(args.photo).read_bytes()
        if len(raw) > 8 * 1024 * 1024:
            raise SystemExit("photo is too large (limit 8 MB)")
        image_b64 = base64.b64encode(raw).decode()
    spec, payload = pipeline.select(
        args.text, args.out, image_b64=image_b64, avatar=args.avatar, spec_id=args.id
    )
    print(f"stage   : 1 · selector   ({payload['backend']} / {payload['model']})")
    print(f"source  : {payload['source']}  attempts {payload['attempts']}")
    print(f"spec    : {spec.id} {spec.name}")
    print(f"written : {Path(args.out) / 'spec.json'}")
    print(f"next    : fitme drafter --spec {Path(args.out) / 'spec.json'} --out {args.out}")
    return 0


def cmd_drafter(args) -> int:
    """Component 2 alone: spec + measurements -> panels.json + stitch_pairs.json."""
    spec = _load_spec(args)
    draft, report = pipeline.draft_stage(spec, args.out)
    print("stage   : 2 · drafter")
    print(f"panels  : {len(draft.panels)} net pieces, {len(draft.pairs)} seam pairs")
    print(f"qa      : {pipeline.summary_line(report)}")
    print(f"written : {Path(args.out) / 'panels.json'}, {Path(args.out) / 'stitch_pairs.json'}")
    print(f"next    : fitme cad --panels {Path(args.out) / 'panels.json'} --out {args.out}")
    return 0 if report.passed else 1


def cmd_cad(args) -> int:
    """Component 3 alone: panels.json -> allowances, notches, DXF, PDF, SVG."""
    panels = Path(args.panels)
    if not panels.exists():
        raise SystemExit(f"no panels.json at {panels} - run `fitme drafter` first")
    files = pipeline.cad_from_panels(panels, args.out, pdf=not args.no_pdf)
    print("stage   : 3 · cad")
    for key, path in files.items():
        print(f"  {key:11s} {path}")
    return 0


def cmd_stages(_args) -> int:
    """Print the three components and the artifact each one owns."""
    info = pipeline.describe_stages()
    for stage in info["stages"]:
        print(f"{stage['order']}. {stage['key']:9s} {stage['module']}")
        print(f"   in       {stage['in']}")
        print(f"   out      {stage['out']}")
        print(f"   skip it  {stage['skip_cost']}")
        if stage.get("model"):
            print(f"   model    {stage['model']}")
    return 0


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

    p = sub.add_parser("select", help="stage 1: brief/photo -> spec.json (local VLM or parser)")
    p.add_argument("text", help="the brief")
    p.add_argument("--photo", help="reference photo (JPEG/PNG)")
    p.add_argument("--avatar", help="force a size, e.g. female-l")
    p.add_argument("--id", help="spec id (default: derived from the brief)")
    p.add_argument("--out", required=True, help="job directory")
    p.set_defaults(func=cmd_select)

    p = sub.add_parser("drafter", help="stage 2: spec -> panels.json + stitch_pairs.json")
    p.add_argument("--spec", help="path to a spec.json")
    p.add_argument("--item", help="catalog id, e.g. f-021")
    p.add_argument("--out", required=True, help="job directory")
    p.set_defaults(func=cmd_drafter)

    p = sub.add_parser("cad", help="stage 3: panels.json -> allowances, DXF, PDF, SVG")
    p.add_argument("--panels", required=True, help="path to panels.json")
    p.add_argument("--out", required=True, help="where the exports land")
    p.add_argument("--no-pdf", action="store_true", help="skip the 1:1 PDF")
    p.set_defaults(func=cmd_cad)

    p = sub.add_parser("stages", help="print the three components and their artifacts")
    p.set_defaults(func=cmd_stages)

    p = sub.add_parser("brief", help="all-in-one: brief -> spec -> panels -> DXF (alias of draft --brief)")
    p.add_argument("text", help='the brief, e.g. "a relaxed crew neck tee in cotton jersey"')
    p.add_argument("--photo", help="reference photo (JPEG/PNG) for the vision model")
    p.add_argument("--avatar", help="force a size, e.g. female-l")
    p.add_argument("--id", help="spec id (default: derived from the brief)")
    p.add_argument("--out", help="directory for spec.json (and the drafted job)")
    p.add_argument("--draft", action="store_true", help="draft the pattern after extracting")
    p.add_argument("--no-pdf", action="store_true", help="skip the 1:1 PDF when drafting")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("vlm", help="report the local model backend (llama.cpp / ollama / offline)")
    p.add_argument("--backend", choices=["auto", "llama", "ollama", "heuristic"])
    p.set_defaults(func=cmd_vlm)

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
