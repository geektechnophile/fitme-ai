"""The measurement chart (body vs finished vs ease) as JSON and CSV."""

from __future__ import annotations

from pathlib import Path

from ..drafter.blocks import Draft
from ..drafter.panel import Panel

# --------------------------------------------------------------------------- #
# measurement chart
# --------------------------------------------------------------------------- #


def measurements(draft: Draft, report) -> dict:
    panels = []
    for p in draft.panels:
        panels.append(
            {
                "name": p.name,
                "label": p.label,
                "cut": p.cut_note(),
                "area_mm2": round(p.area(), 1),
                "cut_area_mm2": round(p.cut_polygon().area, 1),
                "edges": {k: round(v, 2) for k, v in p.lengths().items()},
            }
        )
    return {
        "spec_id": draft.spec.id,
        "garment": draft.spec.name,
        "avatar": draft.body.label,
        "body_mm": draft.body.as_dict(),
        "ease_mm": {
            "bust": round(draft.ease.bust, 2),
            "waist": round(draft.ease.waist, 2),
            "hip": round(draft.ease.hip, 2),
            "cap": round(draft.ease.cap, 2),
        },
        "finished_mm": {k: round(v, 2) for k, v in draft.measures.items()},
        "panels": panels,
        "seam_qa": report.to_dict(),
    }


def write_chart_csv(chart: dict, path: Path) -> Path:
    rows = [("body", "bust_chest", chart["body_mm"]["bust_chest"])]
    rows += [("body", k, v) for k, v in chart["body_mm"].items() if isinstance(v, (int, float))]
    rows += [("finished", k, v) for k, v in chart["finished_mm"].items()]
    rows += [("seam", s["label"], s["net_mm"]) for s in chart["seam_qa"]["seams"]]
    with path.open("w", encoding="utf-8") as fh:
        fh.write("category,measure,value\n")
        for cat, name, value in rows:
            fh.write(f"{cat},{name},{value}\n")
    return path


def panel_outline(panel: Panel, tol: float = 0.02) -> list[tuple[float, float]]:
    """Every point of one panel's cut line, in sheet coordinates."""
    return panel.cut_boundary(tol)


__all__ = ["measurements", "panel_outline", "write_chart_csv"]
