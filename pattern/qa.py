"""Quality assurance for cut shapes and seam matching.

The interesting part is that nothing here trusts the drafting engine's own numbers.
Each check re-derives the quantity from a different representation:

* seam lengths are measured **twice** - once from the analytic edges, once from the
  flattened boundary that actually gets exported - and the report shows the gap, so a
  curve-flattening artefact cannot masquerade as a seam error;
* seam allowance width is measured as the *distance from the stitch line to the cut
  line* on the rendered geometry, not read back from the parameter that produced it;
* the cut polygon is tested for validity, holes and containment of the stitch line,
  which is what catches a mitre spike folding through the panel.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from shapely.geometry import Point

from .blocks import Draft, SeamPair
from .panel import Panel

PASS_MM = 0.5
WARN_MM = 2.0  # the requirement's 2 mm seam tolerance


@dataclass
class SeamCheck:
    label: str
    a_analytic: float
    b_analytic: float
    a_flat: float
    b_flat: float
    ease_mm: float
    flat_gap: float
    verdict: str

    @property
    def net_mm(self) -> float:
        return (self.b_analytic - self.a_analytic) - self.ease_mm


@dataclass
class PanelCheck:
    name: str
    cut_valid: bool
    holes: int
    contains_stitch: bool
    sa_min: float
    sa_max: float
    sa_error_max: float
    area_mm2: float
    cut_area_mm2: float
    perimeter_mm: float
    verdict: str


@dataclass
class QAReport:
    spec_id: str
    tolerance_mm: float
    seams: list[SeamCheck] = field(default_factory=list)
    panels: list[PanelCheck] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def failures(self) -> list[str]:
        out = [f"seam {s.label}: {s.net_mm:+.3f} mm" for s in self.seams if s.verdict == "FAIL"]
        out += [f"panel {p.name}" for p in self.panels if p.verdict == "FAIL"]
        return out

    @property
    def passed(self) -> bool:
        return not self.failures

    def counts(self) -> dict[str, int]:
        ok = sum(1 for s in self.seams if s.verdict == "PASS")
        warn = sum(1 for s in self.seams if s.verdict == "WARN")
        fail = sum(1 for s in self.seams if s.verdict == "FAIL")
        pok = sum(1 for p in self.panels if p.verdict != "FAIL")
        return {
            "seams_pass": ok,
            "seams_warn": warn,
            "seams_fail": fail,
            "seams_total": len(self.seams),
            "panels_ok": pok,
            "panels_total": len(self.panels),
        }

    def to_dict(self) -> dict:
        return {
            "spec_id": self.spec_id,
            "tolerance_mm": self.tolerance_mm,
            "passed": self.passed,
            "counts": self.counts(),
            "seams": [
                {
                    "label": s.label,
                    "a_mm": round(s.a_analytic, 4),
                    "b_mm": round(s.b_analytic, 4),
                    "ease_mm": round(s.ease_mm, 4),
                    "net_mm": round(s.net_mm, 6),
                    "flat_gap_mm": round(s.flat_gap, 6),
                    "verdict": s.verdict,
                }
                for s in self.seams
            ],
            "panels": [
                {
                    "name": p.name,
                    "cut_valid": p.cut_valid,
                    "holes": p.holes,
                    "contains_stitch": p.contains_stitch,
                    "sa_min_mm": round(p.sa_min, 3),
                    "sa_max_mm": round(p.sa_max, 3),
                    "sa_error_max_mm": round(p.sa_error_max, 6),
                    "area_mm2": round(p.area_mm2, 1),
                    "cut_area_mm2": round(p.cut_area_mm2, 1),
                    "perimeter_mm": round(p.perimeter_mm, 2),
                    "verdict": p.verdict,
                }
                for p in self.panels
            ],
            "warnings": self.warnings,
        }


def _pair_lengths(pair: SeamPair, panels: dict[str, Panel], flat: bool) -> tuple[float, float]:
    def measure(refs) -> float:
        total = 0.0
        for ref in refs:
            panel = panels[ref.panel]
            if flat:
                tags = set(ref.tags)
                boundary = panel.boundary(0.005)
                seg_tags = panel.segment_tags(0.005)
                length = 0.0
                for i, tag in enumerate(seg_tags):
                    if tag in tags:
                        a = boundary[i % len(boundary)]
                        b = boundary[(i + 1) % len(boundary)]
                        length += ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
                total += length * ref.count
            else:
                total += panel.length_of(ref.tags) * ref.count
        return total

    return measure(pair.a), measure(pair.b)


def check_seams(draft: Draft, tolerance_mm: float = WARN_MM) -> list[SeamCheck]:
    panels = draft.by_name()
    out: list[SeamCheck] = []
    for pair in draft.pairs:
        a, b = _pair_lengths(pair, panels, flat=False)
        af, bf = _pair_lengths(pair, panels, flat=True)
        net = (b - a) - pair.ease
        mag = abs(net)
        verdict = "PASS" if mag <= PASS_MM else ("WARN" if mag <= tolerance_mm else "FAIL")
        out.append(
            SeamCheck(
                label=pair.label,
                a_analytic=a,
                b_analytic=b,
                a_flat=af,
                b_flat=bf,
                ease_mm=pair.ease,
                flat_gap=max(abs(af - a), abs(bf - b)),
                verdict=verdict,
            )
        )
    return out


def check_panel(panel: Panel) -> PanelCheck:
    stitch = panel.stitch_polygon(0.01)
    cut = panel.cut_polygon(0.01)
    exterior = cut.exterior

    # seam allowance width, measured geometry -> geometry
    errors: list[float] = []
    sas = [panel.sa_of(t) for t in set(panel.tags)]
    for tag in set(panel.tags):
        sa = panel.sa_of(tag)
        if sa <= 0.05:
            continue
        for frac in (0.2, 0.35, 0.5, 0.65, 0.8):
            p, _ = panel.point_at_arc_fraction(tag, frac)
            d = exterior.distance(Point(p))
            errors.append(abs(d - sa))

    sa_error = max(errors) if errors else 0.0
    holes = len(list(cut.interiors)) if cut.geom_type == "Polygon" else 0
    contains = bool(cut.buffer(1e-6).contains(stitch)) if not cut.is_empty else False
    sa_min, sa_max = (min(sas), max(sas)) if sas else (0.0, 0.0)

    verdict = "PASS"
    if not cut.is_valid or holes or not contains or sa_error > 0.05:
        verdict = "FAIL"
    elif sa_error > 0.02:
        verdict = "WARN"
    return PanelCheck(
        name=panel.name,
        cut_valid=bool(cut.is_valid),
        holes=holes,
        contains_stitch=contains,
        sa_min=sa_min,
        sa_max=sa_max,
        sa_error_max=sa_error,
        area_mm2=panel.area(0.01),
        cut_area_mm2=float(cut.area),
        perimeter_mm=sum(e.length() for e in panel.edges),
        verdict=verdict,
    )


def run_qa(draft: Draft, tolerance_mm: float = WARN_MM) -> QAReport:
    report = QAReport(spec_id=draft.spec.id, tolerance_mm=tolerance_mm)
    report.seams = check_seams(draft, tolerance_mm)
    report.panels = [check_panel(p) for p in draft.panels]
    for w in draft.spec.compatibility_warnings():
        report.warnings.append(w)
    report.warnings.extend(draft.notes)
    for s in report.seams:
        if s.flat_gap > 0.25:
            report.warnings.append(
                f"flattening gap {s.flat_gap:.3f} mm on {s.label} - check export tolerance"
            )
    return report


def summary_line(report: QAReport) -> str:
    c = report.counts()
    return (
        f"seam QA {'PASS' if report.passed else 'FAIL'}: "
        f"{c['seams_pass']} pass / {c['seams_warn']} warn / {c['seams_fail']} fail "
        f"of {c['seams_total']} seams, {c['panels_ok']}/{c['panels_total']} panels ok"
    )
