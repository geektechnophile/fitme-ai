"""``Draft`` <-> ``panels.json``: the file contract between the drafter and the CAD stage.

The interesting decision is to store **analytic** edges (line and cubic with their four
control points) rather than sampled polylines. A round trip therefore cannot cost a
single micron: the CAD stage re-derives every length with the same quadrature the QA
report used, which is why ``fitme cad`` on a two-day-old ``panels.json`` still reports
0.000000 mm.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..contracts import PanelsArtifact, read_json, write_json
from ..contracts.spec import GarmentSpec
from .blocks import Draft, SeamPair, SeamRef
from .measure import Body, Ease, Fabric
from .measure import body as load_body
from .panel import Panel

# --------------------------------------------------------------------------- #
# edges
# --------------------------------------------------------------------------- #


def edge_to_json(edge) -> dict[str, Any]:  # noqa: ANN001 - Line | Cubic
    kind = type(edge).__name__
    if kind == "Line":
        return {"kind": "line", "p0": list(edge.p0), "p1": list(edge.p1)}
    return {
        "kind": "cubic",
        "p0": list(edge.p0),
        "c0": list(edge.c0),
        "c1": list(edge.c1),
        "p1": list(edge.p1),
    }


def edge_from_json(data: dict[str, Any]):  # noqa: ANN201 - Line | Cubic
    from .geom import Cubic, Line

    if data["kind"] == "line":
        return Line(tuple(data["p0"]), tuple(data["p1"]))
    return Cubic(tuple(data["p0"]), tuple(data["c0"]), tuple(data["c1"]), tuple(data["p1"]))


def panel_to_json(panel: Panel) -> dict[str, Any]:
    return {
        "name": panel.name,
        "label": panel.label,
        "size": panel.size,
        "edges": [edge_to_json(e) for e in panel.edges],
        "tags": list(panel.tags),
        "sa": {k: float(v) for k, v in panel.sa.items()},
        "default_sa": float(panel.default_sa),
        "cut_count": panel.cut_count,
        "on_fold": panel.on_fold,
        "grain": panel.grain,
        "notch_specs": [[tag, float(frac)] for tag, frac in panel.notch_specs],
        "markings": [[[list(p) for p in pts], label] for pts, label in panel.markings],
        "notes": list(panel.notes),
        # measured here, so a reader does not have to trust its own flattening
        "lengths": {tag: round(v, 4) for tag, v in panel.lengths().items()},
    }


def panel_from_json(data: dict[str, Any]) -> Panel:
    return Panel(
        name=data["name"],
        edges=[edge_from_json(e) for e in data["edges"]],
        tags=list(data["tags"]),
        sa={k: float(v) for k, v in data["sa"].items()},
        default_sa=float(data.get("default_sa", 10.0)),
        cut_count=int(data.get("cut_count", 2)),
        on_fold=bool(data.get("on_fold", False)),
        grain=data.get("grain", "vertical"),
        label=data.get("label", ""),
        size=data.get("size", ""),
        notes=list(data.get("notes", [])),
        notch_specs=[(str(t), float(f)) for t, f in data.get("notch_specs", [])],
        markings=[([tuple(p) for p in pts], label) for pts, label in data.get("markings", [])],
    )


# --------------------------------------------------------------------------- #
# pairs
# --------------------------------------------------------------------------- #


def pair_to_json(pair: SeamPair) -> dict[str, Any]:
    return {
        "label": pair.label,
        "ease": float(pair.ease),
        "a": [{"panel": r.panel, "tags": list(r.tags), "count": r.count} for r in pair.a],
        "b": [{"panel": r.panel, "tags": list(r.tags), "count": r.count} for r in pair.b],
    }


def pair_from_json(data: dict[str, Any]) -> SeamPair:
    return SeamPair(
        label=data["label"],
        a=[SeamRef(r["panel"], list(r["tags"]), int(r.get("count", 1))) for r in data["a"]],
        b=[SeamRef(r["panel"], list(r["tags"]), int(r.get("count", 1))) for r in data["b"]],
        ease=float(data.get("ease", 0.0)),
    )


# --------------------------------------------------------------------------- #
# draft
# --------------------------------------------------------------------------- #


def draft_to_artifact(draft: Draft) -> PanelsArtifact:
    return PanelsArtifact(
        spec=draft.spec.model_dump(),
        avatar=draft.spec.avatar,
        panels=[panel_to_json(p) for p in draft.panels],
        pairs=[pair_to_json(p) for p in draft.pairs],
        measures={k: round(v, 3) for k, v in draft.measures.items()},
        notes=list(draft.notes),
    )


def draft_from_artifact(payload: dict[str, Any]) -> Draft:
    """Rebuild a ``Draft`` from ``panels.json`` alone - no drafting, no model."""
    spec = GarmentSpec.model_validate(payload["spec"])
    avatar = payload.get("avatar") or spec.avatar
    measured: Body = load_body(avatar)
    fabric = Fabric(gsm=spec.fabric_gsm, stretch_pct=spec.stretch_pct)
    return Draft(
        spec=spec,
        body=measured,
        ease=Ease.from_spec(spec.ease_cm, fabric),
        panels=[panel_from_json(p) for p in payload["panels"]],
        pairs=[pair_from_json(p) for p in payload["pairs"]],
        notes=list(payload.get("notes", [])),
        measures={k: float(v) for k, v in payload.get("measures", {}).items()},
    )


def write_panels(draft: Draft, out_dir) -> dict[str, Path]:  # noqa: ANN001 - Path-like
    """Write ``panels.json`` (geometry) and ``stitch_pairs.json`` (the seam contract)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    panels_path = write_json(out / "panels.json", draft_to_artifact(draft).to_json())
    pairs_path = write_json(out / "stitch_pairs.json", stitch_pairs_payload(draft))
    return {"panels": panels_path, "pairs": pairs_path}


def stitch_pairs_payload(draft: Draft) -> dict[str, Any]:
    """The seam contract: every pair, both arc lengths, ease and verdict.

    Written by the drafter, read by anyone who wants to cut and sew the panels: the
    ``length_mm`` on each ref is the analytic seam length on that panel, so a seamer can
    check the two sides before a needle is threaded.
    """
    from .qa import check_seams

    checks = check_seams(draft)
    by_label = {c.label: c for c in checks}
    panels = draft.by_name()
    rows = []
    for pair in draft.pairs:
        check = by_label.get(pair.label)
        row = pair_to_json(pair)
        refs = {}
        for side in ("a", "b"):
            for ref in row[side]:
                # per-cut length; ``count`` says how many of that piece are sewn in
                ref["length_mm"] = round(panels[ref["panel"]].length_of(list(ref["tags"])), 4)
            refs[side] = sum(r["length_mm"] * r.get("count", 1) for r in row[side])
        row["a_length_mm"] = round(check.a_analytic, 4) if check else round(refs["a"], 4)
        row["b_length_mm"] = round(check.b_analytic, 4) if check else round(refs["b"], 4)
        row["ease_mm"] = round(pair.ease, 4)
        row["net_mm"] = round(check.net_mm, 6) if check else None
        row["verdict"] = check.verdict if check else "UNKNOWN"
        rows.append(row)
    worst = max((abs(c.net_mm) for c in checks), default=0.0)
    return {
        "artifact": "stitch_pairs",
        "version": 1,
        "spec_id": draft.spec.id,
        "worst_mm": round(worst, 6),
        "passed": all(c.verdict == "PASS" for c in checks) if checks else True,
        "pairs": rows,
    }


def read_panels(path) -> Draft:  # noqa: ANN001 - Path-like
    return draft_from_artifact(read_json(path))


__all__ = [
    "draft_from_artifact",
    "draft_to_artifact",
    "edge_from_json",
    "edge_to_json",
    "panel_from_json",
    "panel_to_json",
    "pair_from_json",
    "pair_to_json",
    "read_panels",
    "stitch_pairs_payload",
    "write_panels",
]
