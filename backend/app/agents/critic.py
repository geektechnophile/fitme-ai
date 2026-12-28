"""Critic agent — renders the deliverables, then grades the run.

Two jobs in one place, because the grade depends on the renders: a pattern sheet
that came out blank, a turntable where every frame is the same silhouette, a
mesh that is a 2D sheet in disguise — those are visible problems, and the sheet
is exactly what the user is about to look at. So this agent draws the pattern,
draws the turntable, and scores the result from what it drew plus what the
upstream stages reported.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .. import garments
from ..render import mesh as meshmod
from ..render import pattern as patternmod
from .base import Agent

PATH_RX = re.compile(r"<path ")


def _ink_density(svg: str, size: tuple[int, int] = (420, 520)) -> float:
    """Rough share of the frame covered by drawn triangles.

    Parsing every path would be slow and pointless: the frame is a filled shell,
    so the silhouette area is what matters. Estimating from the bounding box of
    the drawn coordinates plus the path count is enough to tell 'garment' from
    'empty page' or 'noise'.
    """
    coords = re.findall(r"M(-?\d+\.?\d*) (-?\d+\.?\d*)", svg)
    if len(coords) < 8:
        return 0.0
    xs = [float(a) for a, _ in coords]
    ys = [float(b) for _, b in coords]
    box = max(1.0, (max(xs) - min(xs)) * (max(ys) - min(ys)))
    return min(1.0, box / (size[0] * size[1]))


class CriticAgent(Agent):
    stage = "critic"
    label = "critic"

    def __init__(self, *args: Any, frames: int = 12, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.frames = max(4, min(frames, 24))

    def run(self, *, spec: dict[str, Any], spec_path: Path, mesh: meshmod.Mesh,
            pattern_metrics: dict[str, Any], mesh_metrics: dict[str, Any],
            render_dir: Path, gim_path: Path | None) -> dict[str, Any]:
        self.start("grading the run")
        brief = self.report.brief
        render_dir = Path(render_dir)
        render_dir.mkdir(parents=True, exist_ok=True)

        subtitle = (f"{brief.garment} · {brief.audience} · size {brief.size} · "
                    f"{brief.fabric}" if brief else "garment")
        sheet = render_dir / "pattern.svg"
        sheet.write_text(patternmod.sheet_svg(
            spec, title=brief.garment if brief else "pattern",
            subtitle=subtitle, engine=self.report.engine, metrics=pattern_metrics))

        frames = meshmod.turntable(mesh, render_dir, frames=self.frames)
        densities = [_ink_density(f.read_text()) for f in frames]
        spread = max(densities) - min(densities) if densities else 0.0

        # silhouette must actually change as the turntable turns
        first = frames[0].read_text()
        mid = frames[len(frames) // 2].read_text()
        distinct = first[:4000] != mid[:4000]

        issues: list[str] = []
        score = 100.0

        panels = int(pattern_metrics.get("panels", 0))
        stitches = int(pattern_metrics.get("stitches", 0))
        if panels < 2:
            issues.append("fewer than two panels — cannot make a garment")
            score -= 25
        if stitches < 1:
            issues.append("no stitches — panels are loose pieces")
            score -= 15

        # The critic does not trust the pattern agent's verdict: the draft is
        # audited again here, from the spec, against the request. A skirt graded
        # 100/100 for a nursing bra is exactly the failure this is for.
        if brief:
            for problem in garments.audit(brief.garment, garments.spans(spec)):
                issues.append(problem)
                score -= 35

        tris = int(mesh_metrics.get("triangles", 0))
        if tris < 200:
            issues.append(f"mesh is coarse ({tris} triangles)")
            score -= 12
        boundary = int(mesh_metrics.get("boundary_edges", 0))
        if tris and boundary > tris * 0.8:
            issues.append(f"{boundary} boundary edges — the panels did not sew shut")
            score -= 8
        height = float(mesh_metrics.get("height_cm", 0))
        if not (15 <= height <= 400):
            issues.append(f"height {height:.0f} cm is out of range")
            score -= 15
        # a bra is not half a metre tall, whatever the panels are called
        if brief and garments.is_small(brief.garment) and height > 45:
            issues.append(f"the sewn mesh stands {height:.0f} cm tall — "
                          f"that is not a {brief.garment}")
            score -= 25

        if min(densities) < 0.06:
            issues.append("a turntable frame is nearly blank")
            score -= 10
        if not distinct:
            issues.append("turntable frames are identical — projection failed")
            score -= 10

        if gim_path is None or not Path(gim_path).exists():
            # The stand-in writes a GIM because it can; the real pipeline keeps
            # its geometry image in memory and ships only the mesh. Absence is
            # only a defect when the stage was supposed to write one.
            if self.report.engine == "mock":
                issues.append("no geometry image was written")
                score -= 8
            else:
                self.note("no geometry image attached — the upstream pipeline "
                          "does not save it")
        else:
            size = Path(gim_path).stat().st_size
            if size < 1024:
                issues.append("geometry image looks empty")
                score -= 6

        score = max(0.0, min(100.0, score))
        verdict = "pass" if score >= 85 else "review" if score >= 60 else "fail"

        self.report.score = round(score, 1)
        self.report.verdict = verdict
        for issue in issues:
            self.note(issue)
            self.info(f"note · {issue}")

        if verdict == "pass":
            self.ok(f"{score:.0f}/100 · pass · {panels} panels, {tris} triangles, "
                    f"{len(frames)} frames", score=round(score, 1), frames=len(frames),
                    coverage=round(sum(densities) / max(1, len(densities)), 3))
        elif verdict == "review":
            self.info(f"{score:.0f}/100 · review · {'; '.join(issues) or 'minor deviations'}",
                      score=round(score, 1))
        else:
            self.fail(f"{score:.0f}/100 · fail · {'; '.join(issues)}", score=round(score, 1))

        return {
            "score": round(score, 1), "verdict": verdict, "issues": issues,
            "pattern_svg": sheet, "frames": frames,
            "coverage": round(sum(densities) / max(1, len(densities)), 3),
            "spread": round(spread, 3),
        }
