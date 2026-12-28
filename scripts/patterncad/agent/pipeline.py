"""
Node 5 — Export & Audit Trail
=============================

Runs the loop:   parse (1) -> assemble (2) -> render (3) -> critic (4)

until the checklist reaches PASS_MARK, then exports

    flat-front-back.svg      both elevations, manifest metadata only
    qa-audit-report.json     every manifest item, layer id and pass/fail

The same run feeds the viewer: ``render_view`` returns one elevation, and
``audit`` the report, both served by ``patterns/serve.py``.
"""
from __future__ import annotations

import json
import os

from .. import flat
from . import assembly, critic, manifest_node, render

_CACHE = {}


def _graphs(spec, man, hints):
    out = []
    for view in ("front", "back"):
        out.append(assembly.build(spec, man, view, hints))
    return out


def run(meta, stem=None, retries=critic.MAX_RETRIES, cache_key=None):
    """Full autonomous run -> dict(front, back, both, report, manifest, score)."""
    stem = stem or meta.get("stem") or "flat"
    if cache_key is not None and cache_key in _CACHE:
        return _CACHE[cache_key]

    man = manifest_node.build(meta, stem)
    spec = flat.spec_for_meta(meta)
    hints, attempts, best = None, [], None

    for attempt in range(1, retries + 1):
        graphs = _graphs(spec, man, hints)
        if not any(graphs):
            break
        views = [render.view_svg(g, man, v)
                 for g, v in zip(graphs, ("front", "back")) if g]
        doc = render.document(views, man)
        report = critic.validate(graphs, man, doc)
        attempts.append({"attempt": attempt, "score": report["score"],
                         "defects": [d["id"] for d in report["defects"]],
                         "hints": (hints or {}).get("force", [])})
        if best is None or report["score"] >= best[0]["score"]:
            best = (report, graphs, views, doc)
        if report["pass"] or attempt == retries:
            break
        hints = critic.repair(report, attempt)

    if best is None:
        raise RuntimeError(f"{stem}: no draftable panel")

    report, graphs, views, _doc = best
    rep = dict(report)
    rep.update({
        "schema": "fitme.qa-audit/1",
        "stem": stem,
        "garment": man["garment"],
        "style_id": man["style_id"],
        "attempts": attempts,
        "retries_used": len(attempts) - 1,
        "manifest": {"pieces": man["piece_count"], "cues": len(man["cues"]),
                     "metadata_line": man["metadata_line"],
                     "features": man["features"]},
        "layers": [{"id": l["id"], "kind": l["kind"], "z": l["z"],
                    "count": l["count"], "note": l["note"],
                    "bbox": l["bbox"]}
                   for g in graphs if g for l in g["layers"]],
        "verdict": "PASS" if report["pass"] else "PASS-WITH-DEFECTS",
        "mode": {g["view"]: g.get("mode") for g in graphs if g},
    })

    both = render.document(views, man, score=rep["score"])
    front = render.single(graphs[0], man, "front", score=rep["score"]) \
        if graphs[0] else both
    back = render.single(graphs[1], man, "back", score=rep["score"]) \
        if graphs[1] else both
    result = {"front": front, "back": back, "both": both, "report": rep,
              "manifest": man, "score": rep["score"]}
    if cache_key is not None:
        _CACHE[cache_key] = result
    return result


def render_view(meta, view="front", stem=None, cache_key=None):
    """One elevation, ready to serve (runs the whole loop on a cold cache)."""
    res = run(meta, stem=stem, cache_key=cache_key)
    return res.get(view) or res["front"]


def audit(meta, stem=None, cache_key=None):
    return run(meta, stem=stem, cache_key=cache_key)["report"]


def export(meta, out_dir, stem=None):
    """Write flat-front-back.svg + qa-audit-report.json; return the paths."""
    stem = stem or meta.get("stem") or "flat"
    res = run(meta, stem=stem)
    os.makedirs(out_dir, exist_ok=True)
    svg_path = os.path.join(out_dir, f"{stem}.flat-front-back.svg")
    qa_path = os.path.join(out_dir, f"{stem}.qa-audit.json")
    with open(svg_path, "w") as fh:
        fh.write(res["both"])
    with open(qa_path, "w") as fh:
        json.dump(res["report"], fh, indent=2)
    return svg_path, qa_path, res["report"]
