"""Seam-length QA gate: the cheapest way to catch a bad pattern before sewing.

For every ``stitch_pairs.json`` entry the two edges' arc lengths are compared.
The tolerance is 2.0 mm by default -- the industry rule of thumb for a seam that
will not pucker -- plus any ease the pair declares (a set-in sleeve cap
legitimately carries 10-25 mm).

A failure is not fatal: the run continues, the DXF/PDF are still produced, and
the offending pairs are listed for manual fixing in Seamly2D. That is how a
drafting problem is supposed to surface -- as a diagnostic, not a crash.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from pipeline.cad.svg import Pattern, SvgError, split_ref
from pipeline.schema import GarmentSpec, StitchGraph, StitchPair

__all__ = ["QaReport", "SeamCheck", "check_pattern"]

TOLERANCE_MM = 2.0


@dataclass
class SeamCheck:
    edge_a: str
    edge_b: str
    stitch: str
    flip: bool
    length_a_cm: float
    length_b_cm: float
    delta_mm: float
    tolerance_mm: float
    status: str  # "ok" | "warn" | "fail"
    declared_ease_mm: float = 0.0
    note: str = ""

    @property
    def eased(self) -> bool:
        """True when the difference is within the seam's own declared ease."""
        return self.declared_ease_mm > 0.0 and self.delta_mm <= self.declared_ease_mm + 0.05

    def as_dict(self) -> dict:
        return {
            "edge_a": self.edge_a,
            "edge_b": self.edge_b,
            "stitch": self.stitch,
            "flip": self.flip,
            "length_a_cm": round(self.length_a_cm, 4),
            "length_b_cm": round(self.length_b_cm, 4),
            "delta_mm": round(self.delta_mm, 3),
            "tolerance_mm": round(self.tolerance_mm, 3),
            "declared_ease_mm": round(self.declared_ease_mm, 3),
            "status": self.status,
            "eased": self.eased,
            "note": self.note,
        }


@dataclass
class QaReport:
    seams: list[SeamCheck] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    unpaired_edges: list[str] = field(default_factory=list)
    multiple_use_edges: list[str] = field(default_factory=list)
    panels: dict[str, dict] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not self.failures and not any(s.status == "fail" for s in self.seams)

    @property
    def counts(self) -> dict[str, int]:
        return {
            "ok": sum(1 for s in self.seams if s.status == "ok"),
            "warn": sum(1 for s in self.seams if s.status == "warn"),
            "fail": sum(1 for s in self.seams if s.status == "fail"),
            "unpaired_edges": len(self.unpaired_edges),
        }

    def as_dict(self) -> dict:
        return {
            "passed": self.passed,
            "counts": self.counts,
            "seams": [s.as_dict() for s in self.seams],
            "failures": self.failures,
            "warnings": self.warnings,
            "unpaired_edges": self.unpaired_edges,
            "multiple_use_edges": self.multiple_use_edges,
            "panels": self.panels,
        }

    def to_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.as_dict(), indent=2) + "\n", encoding="utf-8")
        return target

    def headline(self) -> str:
        counts = self.counts
        state = "PASS" if self.passed else "FAIL"
        return (
            f"seam QA {state}: {counts['ok']} ok / {counts['warn']} warn / "
            f"{counts['fail']} fail of {len(self.seams)} seams"
        )


def check_pattern(
    pattern: Pattern,
    graph: StitchGraph,
    spec: GarmentSpec | None = None,
    tolerance_mm: float = TOLERANCE_MM,
    flatten_tol: float = 0.01,
) -> QaReport:
    report = QaReport()

    known: set[str] = set()
    for panel_id, panel in pattern.panels.items():
        panel_edges = {f"{panel_id}:{eid}" for eid in panel.edge_ids()}
        known |= panel_edges
        report.panels[panel_id] = {
            "edges": panel.edge_ids(),
            "closed": panel.closed,
            "cut_count": panel.cut_count,
            "area_cm2": round(panel.area_cm2(), 2),
            "bbox_cm": [round(v, 2) for v in panel.bbox()],
        }
        if not panel.closed:
            report.failures.append(
                f"panel {panel_id!r} outline is not closed; a cut line cannot be offset"
            )
        if panel.area_cm2() < 5.0:
            report.warnings.append(
                f"panel {panel_id!r} has area {panel.area_cm2():.2f} cm2; check the geometry"
            )

    usage: dict[str, int] = {}
    for pair in graph.pairs:
        for ref in (pair.edge_a, pair.edge_b):
            usage[ref] = usage.get(ref, 0) + 1

    for ref, count in sorted(usage.items()):
        if count > 1:
            report.multiple_use_edges.append(ref)
            report.warnings.append(
                f"edge {ref} is sewn {count} times; only legitimate for a shared panel "
                "(e.g. two sleeves into one armhole)"
            )

    for reference in sorted(known - set(usage)):
        report.unpaired_edges.append(reference)

    for pair in graph.pairs:
        report.seams.append(
            _check_pair(pattern, pair, tolerance_mm, flatten_tol, report)
        )

    unpaired_by_panel = _group_by_panel(report.unpaired_edges)
    for panel_id, edges in unpaired_by_panel.items():
        report.warnings.append(
            f"panel {panel_id!r} has {len(edges)} unsewn edge(s): {', '.join(edges)}"
        )

    if spec is not None and pattern.warnings:
        report.warnings.extend(pattern.warnings)
    return report


def _check_pair(
    pattern: Pattern,
    pair: StitchPair,
    tolerance_mm: float,
    flatten_tol: float,
    report: QaReport,
) -> SeamCheck:
    try:
        len_a = pattern.edge(pair.edge_a).length(flatten_tol)
        len_b = pattern.edge(pair.edge_b).length(flatten_tol)
    except (KeyError, SvgError) as exc:
        report.failures.append(f"seam references an edge that does not exist: {exc}")
        return SeamCheck(
            pair.edge_a,
            pair.edge_b,
            pair.stitch.value,
            pair.flip,
            0.0,
            0.0,
            float("nan"),
            tolerance_mm + pair.ease_mm,
            "fail",
            pair.ease_mm,
            note=str(exc),
        )

    delta_mm = abs(len_a - len_b) * 10.0
    allowed = tolerance_mm + pair.ease_mm
    if delta_mm <= tolerance_mm:
        status = "ok"
        note = ""
    elif delta_mm <= allowed:
        status = "warn"
        note = (
            f"within the {pair.ease_mm:.1f} mm ease declared for this seam "
            f"({delta_mm:.1f} mm difference)"
        )
    else:
        status = "fail"
        note = (
            f"{delta_mm:.1f} mm difference exceeds {allowed:.1f} mm; "
            "fix the shorter/longer edge in Seamly2D or re-run Stage 2"
        )
        report.failures.append(f"seam {pair.edge_a} <-> {pair.edge_b}: {note}")

    return SeamCheck(
        pair.edge_a,
        pair.edge_b,
        pair.stitch.value,
        pair.flip,
        len_a,
        len_b,
        delta_mm,
        allowed,
        status,
        pair.ease_mm,
        note,
    )


def _group_by_panel(refs: Sequence[str]) -> dict[str, list[str]]:
    grouped: dict[str, list[str]] = {}
    for ref in refs:
        try:
            panel_id, edge_id = split_ref(ref)
        except SvgError:
            continue
        grouped.setdefault(panel_id, []).append(edge_id)
    return grouped
