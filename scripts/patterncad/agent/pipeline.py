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
from . import assembly, critic, manifest_node, render, research, verify

_CACHE = {}


def _graphs(spec, man, hints):
    out = []
    for view in ("front", "back"):
        out.append(assembly.build(spec, man, view, hints))
    return out


def run(meta, stem=None, retries=critic.MAX_RETRIES, cache_key=None,
        force_research=False, research_doc=None, research_write=True):
    """Full autonomous run -> dict(front, back, both, report, manifest, score).

    Node 0 runs first: :mod:`research` decides whether this garment type is
    under-specified locally, looks the missing construction facts up (cited,
    structured, no images) and hands them to the parser/assembly nodes.
    """
    stem = stem or meta.get("stem") or "flat"
    if cache_key is not None and not force_research and cache_key in _CACHE:
        return _CACHE[cache_key]

    man = manifest_node.build(meta, stem)
    rdoc = research_doc or research.research(
        meta, man, stem, force=force_research, write=research_write)
    man = research.apply(man, rdoc)
    spec = flat.spec_for_meta(meta)
    hints, attempts, best = None, [], None

    for attempt in range(1, retries + 1):
        graphs = _graphs(spec, man, hints)
        if not any(graphs):
            break
        live = [g for g in graphs if g]
        ver = verify.check(live, man, spec)
        views = [render.view_svg(g, man, v)
                 for g, v in zip(graphs, ("front", "back")) if g]
        doc = render.document(views, man)
        report = critic.validate(graphs, man, doc)
        done = bool(report["pass"] and ver["complete"])
        attempts.append({"attempt": attempt, "score": report["score"],
                         "accuracy": ver["accuracy"],
                         "defects": [d["id"] for d in report["defects"]],
                         "unverified": [f["id"] for f in ver["failures"]],
                         "complete": done,
                         "hints": (hints or {}).get("force", [])})
        key = (1 if done else 0, ver["accuracy"], report["score"])
        if best is None or key >= best[0]:
            best = (key, report, graphs, views, doc, ver)
        if done or attempt == retries:
            break
        if report["pass"]:
            # the checklist is clean and only a fact disagrees with the
            # drawing: redrawing the same numbers cannot fix that, so stop
            # instead of burning retries on an identical result
            break
        hints = critic.repair(report, attempt)

    if best is None:
        raise RuntimeError(f"{stem}: no draftable panel")

    _key, report, graphs, views, _doc, ver = best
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
        "verdict": ("PASS" if (report["pass"] and ver["complete"]) else
                    "INCOMPLETE" if report["pass"] else "PASS-WITH-DEFECTS"),
        "complete": bool(report["pass"] and ver["complete"]),
        "accuracy": ver["accuracy"],
        "verification": ver,
        "verified": verify.summary(ver),
        "mode": {g["view"]: g.get("mode") for g in graphs if g},
        "research": research.summary(rdoc, man),
    })

    both = render.document(views, man, score=rep["score"])
    front = render.single(graphs[0], man, "front", score=rep["score"]) \
        if graphs[0] else both
    back = render.single(graphs[1], man, "back", score=rep["score"]) \
        if graphs[1] else both
    result = {"front": front, "back": back, "both": both, "report": rep,
              "manifest": man, "score": rep["score"], "research": rdoc,
              "verification": ver, "complete": rep["complete"]}
    if cache_key is not None:
        _CACHE[cache_key] = result
    return result


def render_view(meta, view="front", stem=None, cache_key=None):
    """One elevation, ready to serve (runs the whole loop on a cold cache)."""
    res = run(meta, stem=stem, cache_key=cache_key)
    return res.get(view) or res["front"]


def audit(meta, stem=None, cache_key=None, force_research=False):
    return run(meta, stem=stem, cache_key=cache_key,
               force_research=force_research)["report"]


def research_only(meta, stem=None, force=False, write=True):
    """Node 0 on its own (CLI / debugging) -> reference-research document."""
    man = manifest_node.build(meta, stem or meta.get("stem") or "flat")
    doc = research.research(meta, man, stem, force=force, write=write)
    return doc, research.apply(man, doc)


def export(meta, out_dir, stem=None, force_research=False,
           allow_incomplete=False):
    """Write flat-front-back.svg + qa-audit.json — only for a complete run.

    A run that misses the checklist mark or the 95 % fact-verification mark is
    *not* exported: it returns (None, None, report) and the caller decides what
    to tell the user.  ``allow_incomplete`` writes anyway, for debugging.
    """
    stem = stem or meta.get("stem") or "flat"
    res = run(meta, stem=stem, force_research=force_research)
    if not res["report"]["complete"] and not allow_incomplete:
        return None, None, res["report"]
    os.makedirs(out_dir, exist_ok=True)
    svg_path = os.path.join(out_dir, f"{stem}.flat-front-back.svg")
    qa_path = os.path.join(out_dir, f"{stem}.qa-audit.json")
    with open(svg_path, "w") as fh:
        fh.write(res["both"])
    with open(qa_path, "w") as fh:
        json.dump(res["report"], fh, indent=2)
    return svg_path, qa_path, res["report"]
