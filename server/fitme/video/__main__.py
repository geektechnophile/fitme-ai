"""Run one capture through the intake pipeline.

    python -m fitme.video capture.json --out ../lab/intake
    python -m fitme.video capture.json --out ../lab/intake --expected tape.json

`capture.json` is the mobile contract: video path, height (cm or in), body base, age.
`tape.json` is optional ground truth (the shopper's tape measurements, or the generating
body's, for validation): the report then includes the ±1–2 cm accuracy table.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    a = argparse.ArgumentParser(prog="fitme.video", description=__doc__)
    a.add_argument("capture", help="the capture contract as JSON")
    a.add_argument("--out", required=True, help="folder for frames, masks and the report")
    a.add_argument("--expected", help="tape measurements in cm, for the accuracy table")
    a.add_argument("--pose-weights", help="a local yolo11n-pose.pt, when one is around")
    args = a.parse_args(argv[1:])

    from fitme.video import pipeline, qc

    expected = json.loads(Path(args.expected).read_text()) if args.expected else None
    model = qc.yolo_weights(args.pose_weights)
    report = pipeline.run(args.capture, Path(args.out), expected=expected, model=model)
    report_file = Path(args.out) / "report.json"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(json.dumps(report, indent=1) + "\n")
    outcome = report["outcome"]
    print(json.dumps({k: report.get(k) for k in
                      ("outcome", "seconds", "silhouette_measurements", "accuracy_vs_expected",
                       "guidance", "error") if k in report}, indent=1))
    return {"fitted": 0, "rejected": 3}.get(outcome, 1)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
