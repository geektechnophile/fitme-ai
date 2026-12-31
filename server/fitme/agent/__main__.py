"""The agent on the command line.

    python -m fitme.agent probe
    python -m fitme.agent run --workflow B --front shirt.jpg --out gallery --sex female
    python -m fitme.agent run --workflow A --video capture.mp4 --height 162 --body-base female --out jobs/fit
    python -m fitme.agent run --workflow C --avatar avatars/a1 --outfit polo --out jobs/fit
    python -m fitme.agent run --workflow C --avatar avatars/a1 --spec outfit.json --out jobs/fit --walk
    python -m fitme.agent profile --root . --slots 3,4

Exit codes follow the rest of the system: 0 = fitted, 3 = needs review / rejected
(guidance on stdout), 1 = broke, 2 = bad input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.agent", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("probe", help="which advisor is running and what the slots look like")

    run = sub.add_parser("run", help="run one workflow request")
    run.add_argument("--workflow", choices=["A", "B", "C"], help="override the routing")
    # workflow A
    run.add_argument("--video", help="A: the 360° capture (mp4/mov)")
    run.add_argument("--height", type=float, help="A: the shopper's stated height")
    run.add_argument("--height-unit", default="cm", choices=["cm", "in"])
    run.add_argument("--body-base", dest="body_base", choices=["male", "female"])
    run.add_argument("--age", type=float)
    # workflow B
    run.add_argument("--front", help="B: the garment photo, front view")
    run.add_argument("--back", help="B: an optional back-view photo")
    run.add_argument("--kind", choices=["top", "skirt", "trousers"])
    run.add_argument("--fabric")
    run.add_argument("--name")
    # workflow C
    run.add_argument("--avatar", help="C: the avatar folder (body.npz + measurements.json)")
    run.add_argument("--outfit", help="C: catalogue outfit id")
    run.add_argument("--spec", help="C: a spec JSON file (a photo-built outfit)")
    run.add_argument("--variant", default="")
    run.add_argument("--mode", default="auto_size_tier",
                     choices=["auto_size_tier", "custom_tailored"])
    run.add_argument("--ease", action="append", default=[], metavar="PART=CM")
    run.add_argument("--walk", action="store_true",
                     help="C: also bake and render the Output 3 ramp-walk video")
    run.add_argument("--seconds", type=float, default=60, help="C: walk length for Output 3")
    run.add_argument("--render-width", type=int, dest="render_width",
                     help="C: render width (default 1920)")
    run.add_argument("--render-height", type=int, dest="render_height",
                     help="C: render height (default 1080)")
    run.add_argument("--render-samples", type=int, dest="render_samples",
                     help="C: render samples per frame (default 8)")
    # shared
    run.add_argument("--out", required=True, help="folder for the run's artifacts")
    run.add_argument("--sex", choices=["male", "female"])
    run.add_argument("--group", default="young_adults")
    run.add_argument("--tier", default="M")
    run.add_argument("--max-retries", type=int, default=2)

    prof = sub.add_parser("profile", help="peak VRAM/RAM across the slots")
    prof.add_argument("--root", default=".", help="the data root (server/ in development)")
    prof.add_argument("--slots", default="3,4", help="comma-separated slot numbers")

    a = p.parse_args(argv)

    if a.command == "probe":
        from fitme.agent.llm import pick
        from fitme.agent.slots import SLOTS, lease_service

        llm = pick()
        print(json.dumps({"advisor": llm.name, "slots": SLOTS,
                          "gate_busy": lease_service().busy,
                          "peaks": lease_service().peak_report()}, indent=1))
        return 0

    if a.command == "profile":
        from fitme.agent.profile import profile

        slots = [int(s) for s in a.slots.split(",") if s.strip()]
        report = profile(Path(a.root), slots)
        print(json.dumps(report, indent=1))
        return 0 if report["within_budget"] else 3

    from fitme.agent.machine import Orchestrator, route

    request = {k: v for k, v in vars(a).items()
               if k not in ("command", "max_retries", "workflow", "walk")
               and v not in (None, [], "")}
    if a.walk:
        request["video"] = True  # workflow C's Output 3 stages
    if a.spec:
        request["spec"] = json.loads(Path(a.spec).read_text())
    ease = {}
    for one in a.ease:
        part, _, x = one.partition("=")
        ease[part] = float(x)
    if ease:
        request["ease"] = ease
    workflow = a.workflow or route(request)
    agent = Orchestrator(max_retries=a.max_retries)
    report = agent.run(workflow, request)
    print(json.dumps(report, indent=1))
    return {"fitted": 0, "needs_review": 3, "rejected": 3}.get(report["outcome"], 1)


if __name__ == "__main__":
    sys.exit(main())
