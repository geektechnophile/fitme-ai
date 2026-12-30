"""Command line: one outfit photo in, one gallery asset out.

    python -m fitme.photo shirt.jpg --out ../gallery --sex female
    python -m fitme.photo front.jpg --back back.jpg --out ../gallery

Exit 0 = asset built and filed (possibly `needs_review`, see the report), 3 = the photo
was rejected with guidance, 1 = the build broke.
"""

from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("front", help="the garment photo, front view")
    a.add_argument("--back", help="an optional back-view photo")
    a.add_argument("--out", required=True, help="gallery root: the asset lands in <out>/<outfit_id>/")
    a.add_argument("--sex", default="female", choices=["male", "female"])
    a.add_argument("--group", default="young_adults",
                   help="age group of the neutral mannequin to settle on")
    a.add_argument("--tier", default="M", help="size tier of the neutral mannequin")
    a.add_argument("--kind", choices=["top", "skirt", "trousers"],
                   help="override what the photo reader decides")
    a.add_argument("--fabric", help="override the fabric guess (cotton, denim, silk, ...)")
    a.add_argument("--name", help="override the generated asset name")
    a.add_argument("--pixels", type=int, default=900, help="thumbnail width")
    a.add_argument("--samples", type=int, default=12, help="render samples for the thumbnail")
    a.add_argument("--cloth-substeps", type=int, dest="cloth_substeps",
                   help="override the cloth quality steps (agent repair path)")
    a.add_argument("--collision-margin", type=float, dest="collision_margin",
                   help="override the collision margin in metres (agent repair path)")
    args = a.parse_args(argv)

    from fitme.photo.pipeline import run

    report = run(args.front, args.out, back_path=args.back, sex=args.sex, group=args.group,
                 tier=args.tier, kind=args.kind, fabric=args.fabric, name=args.name,
                 pixels=args.pixels, samples=args.samples,
                 cloth_substeps=args.cloth_substeps, collision_margin=args.collision_margin)
    print(json.dumps(report, indent=1))
    return {"fitted": 0, "needs_review": 0, "rejected": 3}.get(report.get("outcome"), 1)


if __name__ == "__main__":
    sys.exit(main())
