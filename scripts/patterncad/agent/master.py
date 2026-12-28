"""
Master generation orchestrator — Step 2 -> gate -> Step 3 -> gate
=================================================================

Nothing here is cached and nothing is generated on boot: a run only exists
because a user asked for one garment, one size, one fabric.

    Step 2  drafting node  -> fresh parametric sheet (SVG + DXF + sidecar)
            accuracy validator (web-connected standards)  -> score / 100
            score < 95  -> structured defect report -> augment + patch -> retry
            still < 95  -> FAILED VALIDATION, no master sheet is written
    Step 3  flat node reads the *approved* Step 2 manifest (same stem, same
            size / fabric / style id) -> stitched front + back flat
            flat validator re-audits piece parity + web flat standards
            < 95 -> patch the missing ink -> retry -> PASSED (>=95%) / FAILED

Both audit reports are written next to the sheet:
``<stem>.pattern-validation-report.json`` and ``<stem>.flat-validation-report.json``.
"""
from __future__ import annotations

import json
import os
import re
import time

from .. import garments, blocks, kit
from . import standards, pattern_validator, augment, flat_validator

PASS_MARK = 95.0
MAX_RETRIES = 3

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
PATTERNS = os.path.join(ROOT, "patterns")

STATE_IDLE = "IDLE — AWAITING GARMENT SELECTION"
STATE_RUNNING = "GENERATING & VALIDATING"
STATE_PASS = "PASSED (>=95%)"
STATE_RETRY = "RETRYING"
STATE_FAIL = "FAILED VALIDATION"


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _fresh(out_dir, stem):
    """Delete any earlier artefact for this stem — never reuse a cached sheet."""
    for suffix in (".svg", ".dxf", ".meta.json", ".flat-front-back.svg",
                   ".qa-audit.json", ".pattern-validation-report.json",
                   ".flat-validation-report.json"):
        path = os.path.join(out_dir, stem + suffix)
        if os.path.exists(path):
            os.remove(path)


def _draft(spec):
    pieces = []
    for part in spec.get("parts") or []:
        pieces += blocks.build_part(part, spec["body"], spec["fabric"])
    return pieces


def _sheet_face(spec, pieces, style_id):
    """Draft the sheet and return it with the ink the validator will read."""
    import build_catalog

    sheet = build_catalog.build_sheet(spec, pieces)
    title = (f"{spec['garment']} — {spec['audience'].title()} {spec['size']} "
             f"· {style_id}")
    return sheet, sheet.svg(title)


# --------------------------------------------------------------------------
def build_step2(audience, category, garment, size=None, out_dir=None,
                max_retries=MAX_RETRIES, style_id=None, standard=None,
                fabric=None):
    """Draft + validate the master 2D sheet. Returns (result dict, sheet, pieces)."""
    out_dir = out_dir or PATTERNS
    spec = garments.resolve(garment, audience, category, size)   # fresh resolve
    if fabric:
        spec["fabric"] = fabric        # the user's fabric choice drives labels
    style_id = style_id or f"FM-{spec['audience'][:2].upper()}-{slug(spec['garment'])[:12].upper()}"
    st = standard or standards.lookup(spec, spec["garment"])
    pieces = _draft(spec)

    attempts, doc, sheet = [], None, None
    for i in range(1, max_retries + 1):
        sheet, text = _sheet_face(spec, pieces, style_id)
        doc = pattern_validator.validate(
            {"spec": spec, "pieces": pieces, "text": text, "style_id": style_id},
            st)
        attempts.append({"attempt": i, "score": doc["score"],
                         "pass": doc["pass"],
                         "defects": [d["id"] for d in doc["defects"]]})
        if doc["pass"]:
            break
        fixed = augment.apply({"spec": spec, "pieces": pieces},
                              doc["defects"], st)
        fixed += pattern_validator.patch({"spec": spec, "pieces": pieces},
                                         doc["defects"])
        if not fixed:
            break

    report = {
        "schema": pattern_validator.SCHEMA,
        "step": 2,
        "state": STATE_PASS if doc["pass"] else STATE_FAIL,
        "garment": spec["garment"],
        "audience": spec["audience"],
        "category": spec["category"],
        "size": str(spec["size"]),
        "fabric": spec["fabric"],
        "style_id": style_id,
        "family": doc.get("family"),
        "score": doc["score"],
        "mark": pattern_validator.PASS_MARK,
        "pass": doc["pass"],
        "retries_used": max(0, len(attempts) - 1),
        "attempts": attempts,
        "families": doc["families"],
        "checks": doc["checks"],
        "defects": doc["defects"],
        "pieces": [{"name": p.name, "spec": p.spec, "material": p.material}
                   for p in pieces],
        "sources": st.get("sources") or [],
        "provider": st.get("provider"),
        "web_validated": bool(st.get("web_validated")),
        "generated": _now(),
    }
    return {"spec": spec, "pieces": pieces, "report": report, "standards": st,
            "style_id": style_id, "sheet": sheet, "sheet_text": text}


def build_step3(step2, out_dir=None, max_retries=MAX_RETRIES,
                force_research=False):
    """Render + validate the stitched flat from the approved Step 2 manifest."""
    from . import pipeline as agent_pipeline

    out_dir = out_dir or PATTERNS
    spec, st, pieces = step2["spec"], step2["standards"], step2["pieces"]
    stem = step2["stem"]
    meta_path = os.path.join(out_dir, stem + ".meta.json")
    with open(meta_path) as fh:
        meta = json.load(fh)

    base = agent_pipeline.run(meta, stem=stem, force_research=force_research)
    svg = base["both"]
    attempts, doc = [], None
    sources = list(st.get("sources") or [])
    for i in range(1, max_retries + 1):
        doc = flat_validator.validate(meta, svg, st, spec, sources=sources)
        attempts.append({"attempt": i, "score": doc["score"],
                         "pass": doc["pass"],
                         "defects": [d["id"] for d in doc["defects"]]})
        if doc["pass"]:
            break
        svg, applied = flat_validator.patch(svg, doc, spec, meta)
        if not applied:
            break

    svg_path = qa_path = None
    if doc["pass"]:
        svg_path = os.path.join(out_dir, stem + ".flat-front-back.svg")
        with open(svg_path, "w") as fh:
            fh.write(svg)
        qa_path = os.path.join(out_dir, stem + ".qa-audit.json")
        with open(qa_path, "w") as fh:
            json.dump(base["report"], fh, indent=2)

    report = {
        "schema": flat_validator.SCHEMA,
        "step": 3,
        "state": STATE_PASS if doc["pass"] else STATE_FAIL,
        "garment": spec["garment"],
        "size": str(spec["size"]),
        "fabric": spec["fabric"],
        "style_id": step2["style_id"],
        "family": doc.get("family"),
        "score": doc["score"],
        "mark": flat_validator.PASS_MARK,
        "pass": doc["pass"],
        "step2_score": step2["report"]["score"],
        "step2_stem": stem,
        "retries_used": max(0, len(attempts) - 1),
        "attempts": attempts,
        "families": doc["families"],
        "checks": doc["checks"],
        "defects": doc["defects"],
        "pieces": doc.get("pieces"),
        "sources": sources,
        "provider": st.get("provider"),
        "web_validated": bool(st.get("web_validated")),
        "flat": os.path.basename(svg_path) if svg_path else None,
        "generated": _now(),
    }
    return {"report": report, "svg": svg, "svg_path": svg_path,
            "qa_path": qa_path, "base": base}


# --------------------------------------------------------------------------
def generate(audience="men", category="outerwear", garment=None, size=None,
             fabric=None, out_dir=None, max_retries=MAX_RETRIES,
             force_research=False, style_id=None, standard=None):
    """One on-demand run: Step 2 gate, then Step 3 gate. No defaults, no cache."""
    out_dir = out_dir or PATTERNS
    started = time.time()
    if not garment:
        raise ValueError("a garment must be selected — nothing is generated by default")

    step2 = build_step2(audience, category, garment, size, out_dir,
                        max_retries, style_id, standard=standard, fabric=fabric)
    spec = step2["spec"]
    stem = (f"gen_{spec['audience']}_{spec['category']}_{slug(spec['garment'])}"
            f"_{slug(spec['size'])}")
    step2["stem"] = stem
    _fresh(out_dir, stem)

    # ---- Step 2 gate -----------------------------------------------------
    if not step2["report"]["pass"]:
        _write_report(out_dir, stem, "pattern", step2["report"])
        return {"state": STATE_FAIL, "step": 2, "stem": stem,
                "score": step2["report"]["score"],
                "pattern_report": step2["report"], "flat_report": None,
                "blocked": "step 3 not run — step 2 did not reach 95",
                "report": step2["report"], "flat": None, "sheet": None,
                "elapsed": round(time.time() - started, 2)}

    sheet = _sheet(step2, stem, out_dir)
    _write_report(out_dir, stem, "pattern", step2["report"])

    # ---- Step 3 gate (only reachable when Step 2 passed) ------------------
    step3 = build_step3(step2, out_dir, max_retries, force_research)
    _write_report(out_dir, stem, "flat", step3["report"])
    state = STATE_PASS if step3["report"]["pass"] else STATE_FAIL
    return {"state": state, "step": 3,
            "stem": stem, "score": step3["report"]["score"],
            "step2_score": step2["report"]["score"],
            "report": step3["report"], "pattern_report": step2["report"],
            "flat_report": step3["report"],
            "flat": step3["report"]["flat"], "sheet": os.path.basename(sheet),
            "elapsed": round(time.time() - started, 2)}


def _sheet(step2, stem, out_dir):
    """Emit the master sheet (only after the Step 2 gate passed)."""
    spec, pieces = step2["spec"], step2["pieces"]
    title = (f"{spec['garment']} — {spec['audience'].title()} {spec['size']} "
             f"· {step2['style_id']}")
    sheet = step2["sheet"]
    kit.emit(sheet, out_dir, stem, title, pieces, meta={
        "garment": spec["garment"],
        "audience": spec["audience"],
        "category": spec["category"],
        "family": spec["family"],
        "sheet_no": "GEN",
        "size": str(spec["size"]),
        "fabric": spec["fabric"],
        "style_id": step2["style_id"],
        "closure": spec.get("closure"),
        "notes": "; ".join((spec.get("notes") or [])[:3]),
        "catalog": False,
        "generated": True,
        "stem_key": stem,
        "validated": True,
        "validation_score": step2["report"]["score"],
    })
    from .. import manifest as manifest_mod
    manifest_mod.write(out_dir)
    return os.path.join(out_dir, stem + ".svg")


def _write_report(out_dir, stem, kind, report):
    name = ("pattern-validation-report.json" if kind == "pattern"
            else "flat-validation-report.json")
    path = os.path.join(out_dir, f"{stem}.{name}")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=2)
    return path
