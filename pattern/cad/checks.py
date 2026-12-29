"""Verify the cut shapes - the CAD stage checks its own output.

The drafter proves the *seams* match. This proves the thing that actually goes under
the scissors: the cut polygon is valid, has no holes, still contains the stitch line,
and is offset by the allowance the fabric asked for. A mitre that folds through a tight
concave radius shows up here as a 0 mm allowance, which is precisely the class of bug
that ruins a panel.
"""

from __future__ import annotations

from pathlib import Path

from shapely.geometry import Point

from ..contracts import CutCheck
from ..drafter.blocks import Draft
from ..drafter.panel import Panel
from .allowances import cut_polygon


def verify_panel(panel: Panel, tol: float = 0.01) -> CutCheck:
    stitch = panel.stitch_polygon(tol)
    cut = cut_polygon(panel, tol)
    exterior = cut.exterior if cut.geom_type == "Polygon" else None

    errors: list[float] = []
    for tag in set(panel.tags):
        allowance = panel.sa_of(tag)
        if allowance <= 0.05 or exterior is None:
            continue
        for frac in (0.2, 0.35, 0.5, 0.65, 0.8):
            point, _ = panel.point_at_arc_fraction(tag, frac)
            errors.append(abs(exterior.distance(Point(point)) - allowance))

    sa_error = max(errors) if errors else 0.0
    holes = len(list(cut.interiors)) if cut.geom_type == "Polygon" else 0
    contains = bool(cut.buffer(1e-6).contains(stitch)) if not cut.is_empty else False
    widths = [panel.sa_of(t) for t in set(panel.tags)] or [0.0]

    verdict = "PASS"
    if not cut.is_valid or holes or not contains or sa_error > 0.05:
        verdict = "FAIL"
    elif sa_error > 0.02:
        verdict = "WARN"
    return CutCheck(
        panel=panel.name,
        cut_valid=bool(cut.is_valid),
        holes=holes,
        contains_stitch=contains,
        sa_min=min(widths),
        sa_max=max(widths),
        sa_error_max=sa_error,
        notches=len(panel.notch_specs),
        grainline=panel.grain != "none",
        verdict=verdict,
    )


def verify_draft(draft: Draft) -> list[CutCheck]:
    return [verify_panel(p) for p in draft.panels]


def write_cut_report(draft: Draft, path: Path) -> Path:
    import json

    checks = verify_draft(draft)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "artifact": "cut_report",
                "version": 1,
                "spec_id": draft.spec.id,
                "passed": all(c.verdict != "FAIL" for c in checks),
                "panels": [c.to_json() for c in checks],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return path


__all__ = ["verify_draft", "verify_panel", "write_cut_report"]
