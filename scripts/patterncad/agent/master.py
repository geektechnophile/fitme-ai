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

import tempfile

from .. import garments, blocks, kit
from . import (standards, pattern_validator, augment, flat_validator,
               precheck, snapshot, brain as brain_mod)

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
                   ".flat-validation-report.json", ".brain-step2.png",
                   ".brain-step3.png"):
        path = os.path.join(out_dir, stem + suffix)
        if os.path.exists(path):
            os.remove(path)


def _apply_fixes(draft, fixes):
    """Feed deterministic + brain fixes through the same repair channel."""
    if not fixes:
        return []
    rows = [{"fix": f} if "fix" not in f else f for f in fixes]
    applied = augment.apply(draft, rows, draft.get("standards"))
    applied += pattern_validator.patch(draft, rows)
    return applied


def _tmp_dxf(pieces):
    handle, path = tempfile.mkstemp(prefix="fitme-", suffix=".dxf")
    os.close(handle)
    kit.write_dxf(path, pieces)
    return path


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
                fabric=None, brain=None, use_brain=True):
    """Draft, pre-check, then let the Brain look at the sheet — both must pass."""
    out_dir = out_dir or PATTERNS
    spec = garments.resolve(garment, audience, category, size)   # fresh resolve
    if fabric:
        spec["fabric"] = fabric        # the user's fabric choice drives labels
    style_id = style_id or f"FM-{spec['audience'][:2].upper()}-{slug(spec['garment'])[:12].upper()}"
    spec["style_id"] = style_id
    # never reuse a cached artefact: clear this stem before the gate starts
    _fresh(out_dir, f"gen_{spec['audience']}_{spec['category']}_"
                    f"{slug(spec['garment'])}_{slug(spec['size'])}")
    st = standard or standards.lookup(spec, spec["garment"])
    pieces = _draft(spec)
    br = brain if brain is not None else (brain_mod.Brain() if use_brain else None)

    attempts, doc, pre, crit, sheet, text = [], None, None, None, None, None
    png_path = os.path.join(out_dir, f"gen_{spec['audience']}_{spec['category']}_"
                                    f"{slug(spec['garment'])}_{slug(spec['size'])}"
                                    f".brain-step2.png")
    for i in range(1, max_retries + 1):
        sheet, text = _sheet_face(spec, pieces, style_id)
        manifest = {"pieces": [{"name": p.name, "spec": p.spec,
                                "material": p.material} for p in pieces],
                    "meta": {"size": str(spec["size"]), "fabric": spec["fabric"],
                             "style_id": style_id, "garment": spec["garment"]}}
        draft = {"spec": spec, "pieces": pieces, "text": text,
                 "style_id": style_id, "standards": st}
        doc = pattern_validator.validate(draft, st)
        dxf = _tmp_dxf(pieces)
        try:
            pre = precheck.run("pattern", svg=text, standard=st, pieces=pieces,
                               manifest=manifest, spec=spec, dxf_path=dxf)
        finally:
            if os.path.exists(dxf):
                os.remove(dxf)

        det_ok = bool(doc["pass"] and pre["pass"])
        if not det_ok:
            crit = None
            fixes = [c["fix"] for c in pre.get("blocking") or [] if "fix" in c]
            applied = _apply_fixes(draft, fixes)
            applied += augment.apply(draft, doc["defects"], st)
            applied += pattern_validator.patch(draft, doc["defects"])
            attempts.append({"attempt": i, "deterministic": doc["score"],
                             "precheck": pre["score"], "brain": None,
                             "score": round(min(doc["score"], pre["score"]), 2),
                             "pass": False, "stage": "deterministic",
                             "defects": [d["id"] for d in doc["defects"]] +
                                        [c["id"] for c in pre["blocking"]],
                             "fixes": len(applied)})
            if not applied:
                break
            continue

        snap = snapshot.snapshot(text, png_path, width=1400)
        crit = br.critique("pattern", svg=text, png_path=png_path,
                           manifest=manifest, standard=st, spec=spec,
                           deterministic=doc, snap=snap, attempt=i) \
            if br is not None else None
        brain_score = crit["total_score"] if crit else doc["score"]
        score = round(min(doc["score"], pre["score"], brain_score), 2)
        passed = det_ok and (crit is None or crit["passed"])
        attempts.append({"attempt": i, "deterministic": doc["score"],
                         "precheck": pre["score"], "brain": brain_score,
                         "score": score, "pass": passed,
                         "stage": "brain" if crit else "deterministic",
                         "defects": [_defect_id(d) for d in
                                     (crit or {}).get("defects") or []],
                         "engine": (crit or {}).get("engine")})
        if passed:
            break
        fixes = brain_mod.fixes(crit, standards=st, pieces=pieces,
                                kind="pattern") if crit else []
        fixes += [c["fix"] for c in pre.get("blocking") or [] if "fix" in c]
        applied = _apply_fixes(draft | {"standards": st}, fixes)
        applied += augment.apply(draft, doc["defects"], st)
        applied += pattern_validator.patch(draft, doc["defects"])
        if not applied:
            break

    score = attempts[-1]["score"] if attempts else 0.0
    passed = bool(attempts and attempts[-1]["pass"])
    report = {
        "schema": pattern_validator.SCHEMA,
        "step": 2,
        "state": STATE_PASS if passed else STATE_FAIL,
        "garment": spec["garment"],
        "audience": spec["audience"],
        "category": spec["category"],
        "size": str(spec["size"]),
        "fabric": spec["fabric"],
        "style_id": style_id,
        "family": (doc or {}).get("family"),
        "score": score,
        "deterministic_score": (doc or {}).get("score"),
        "precheck_score": (pre or {}).get("score"),
        "brain_score": (crit or {}).get("total_score"),
        "engines": {"deterministic": (doc or {}).get("score"),
                    "precheck": (pre or {}).get("score"),
                    "brain": (crit or {}).get("total_score"),
                    "brain_engine": (crit or {}).get("engine"),
                    "brain_model": (crit or {}).get("model")},
        "mark": pattern_validator.PASS_MARK,
        "pass": passed,
        "retries_used": max(0, len(attempts) - 1),
        "attempts": attempts,
        "deterministic": {"schema": pattern_validator.SCHEMA,
                          "score": (doc or {}).get("score"),
                          "mark": pattern_validator.PASS_MARK,
                          "pass": (doc or {}).get("pass"),
                          "families": (doc or {}).get("families"),
                          "checks": (doc or {}).get("checks")},
        "precheck": pre,
        "brain": _brain_block(crit, png_path),
        "families": (doc or {}).get("families"),
        "checks": (doc or {}).get("checks"),
        "defects": [d for d in ((crit or {}).get("defects") or [])] +
                   [d for d in (doc or {}).get("defects") or []][:12],
        "blocking": (pre or {}).get("blocking") or [],
        "pieces": [{"name": p.name, "spec": p.spec, "material": p.material}
                   for p in pieces],
        "sources": st.get("sources") or [],
        "provider": st.get("provider"),
        "web_validated": bool(st.get("web_validated")),
        "generated": _now(),
    }
    if not passed:
        report["state_stage"] = attempts[-1]["stage"] if attempts else "deterministic"
    return {"spec": spec, "pieces": pieces, "report": report, "standards": st,
            "style_id": style_id, "sheet": sheet, "sheet_text": text,
            "brain": crit, "snapshot": png_path if os.path.exists(png_path) else None}


def build_step3(step2, out_dir=None, max_retries=MAX_RETRIES,
                force_research=False, brain=None, use_brain=True):
    """Render + audit the stitched flat from the approved Step 2 manifest."""
    from . import pipeline as agent_pipeline

    out_dir = out_dir or PATTERNS
    spec, st, pieces = step2["spec"], step2["standards"], step2["pieces"]
    stem = step2["stem"]
    meta_path = os.path.join(out_dir, stem + ".meta.json")
    with open(meta_path) as fh:
        meta = json.load(fh)

    base = agent_pipeline.run(meta, stem=stem, force_research=force_research)
    svg = base["both"]
    br = brain if brain is not None else (brain_mod.Brain() if use_brain else None)
    png_path = os.path.join(out_dir, stem + ".brain-step3.png")
    attempts, doc, pre, crit = [], None, None, None
    sources = list(st.get("sources") or [])
    for i in range(1, max_retries + 1):
        doc = flat_validator.validate(meta, svg, st, spec, sources=sources)
        pre = precheck.run("flat", svg=svg, manifest=meta, standard=st, spec=spec,
                           step2=step2)
        det_ok = bool(doc["pass"] and pre["pass"])
        if not det_ok:
            crit = None
            svg, applied = flat_validator.patch(svg, doc, spec, meta)
            pre_fixes = [c["fix"] for c in pre.get("blocking") or [] if "fix" in c]
            if pre_fixes:
                svg, more = flat_validator.patch(
                    svg, {"defects": [{"fix": f} for f in pre_fixes]}, spec, meta)
                applied += more
            applied += [f"precheck: {c['id']}" for c in pre["blocking"]]
            attempts.append({"attempt": i, "deterministic": doc["score"],
                             "precheck": pre["score"], "brain": None,
                             "score": round(min(doc["score"], pre["score"]), 2),
                             "pass": False, "stage": "deterministic",
                             "defects": [d["id"] for d in doc["defects"]] +
                                        [c["id"] for c in pre["blocking"]],
                             "fixes": len(applied)})
            if not applied:
                break
            continue

        snap = snapshot.snapshot(svg, png_path, width=1400)
        crit = br.critique("flat", svg=svg, png_path=png_path, manifest=meta,
                           standard=st, spec=spec, deterministic=doc, snap=snap,
                           step2=step2, attempt=i) if br is not None else None
        brain_score = crit["total_score"] if crit else doc["score"]
        score = round(min(doc["score"], pre["score"], brain_score), 2)
        passed = det_ok and (crit is None or crit["passed"])
        attempts.append({"attempt": i, "deterministic": doc["score"],
                         "precheck": pre["score"], "brain": brain_score,
                         "score": score, "pass": passed,
                         "stage": "brain" if crit else "deterministic",
                         "defects": [_defect_id(d) for d in
                                     (crit or {}).get("defects") or []],
                         "engine": (crit or {}).get("engine")})
        if passed:
            break
        fixes = brain_mod.fixes(crit, standards=st, pieces=pieces,
                                kind="flat") if crit else []
        applied = []
        if fixes:
            svg, applied = flat_validator.patch(
                svg, {"defects": [{"fix": f} for f in fixes]}, spec, meta)
        svg, more = flat_validator.patch(svg, doc, spec, meta)
        applied += more
        if not applied:
            break

    score = attempts[-1]["score"] if attempts else 0.0
    passed = bool(attempts and attempts[-1]["pass"])

    svg_path = qa_path = None
    if passed:
        svg_path = os.path.join(out_dir, stem + ".flat-front-back.svg")
        with open(svg_path, "w") as fh:
            fh.write(svg)
        qa_path = os.path.join(out_dir, stem + ".qa-audit.json")
        with open(qa_path, "w") as fh:
            json.dump(base["report"], fh, indent=2)

    report = {
        "schema": flat_validator.SCHEMA,
        "step": 3,
        "state": STATE_PASS if passed else STATE_FAIL,
        "garment": spec["garment"],
        "size": str(spec["size"]),
        "fabric": spec["fabric"],
        "style_id": step2["style_id"],
        "family": (doc or {}).get("family"),
        "score": score,
        "deterministic_score": (doc or {}).get("score"),
        "precheck_score": (pre or {}).get("score"),
        "brain_score": (crit or {}).get("total_score"),
        "engines": {"deterministic": (doc or {}).get("score"),
                    "precheck": (pre or {}).get("score"),
                    "brain": (crit or {}).get("total_score"),
                    "brain_engine": (crit or {}).get("engine"),
                    "brain_model": (crit or {}).get("model")},
        "mark": flat_validator.PASS_MARK,
        "pass": passed,
        "step2_score": step2["report"]["score"],
        "step2_stem": stem,
        "retries_used": max(0, len(attempts) - 1),
        "attempts": attempts,
        "deterministic": {"schema": flat_validator.SCHEMA,
                          "score": (doc or {}).get("score"),
                          "mark": flat_validator.PASS_MARK,
                          "pass": (doc or {}).get("pass"),
                          "families": (doc or {}).get("families"),
                          "checks": (doc or {}).get("checks")},
        "precheck": pre,
        "brain": _brain_block(crit, png_path),
        "families": (doc or {}).get("families"),
        "checks": (doc or {}).get("checks"),
        "defects": [d for d in ((crit or {}).get("defects") or [])] +
                   [d for d in (doc or {}).get("defects") or []][:12],
        "blocking": (pre or {}).get("blocking") or [],
        "pieces": doc.get("pieces"),
        "sources": sources,
        "provider": st.get("provider"),
        "web_validated": bool(st.get("web_validated")),
        "flat": os.path.basename(svg_path) if svg_path else None,
        "generated": _now(),
    }
    if not passed:
        report["state_stage"] = attempts[-1]["stage"] if attempts else "deterministic"
    return {"report": report, "svg": svg, "svg_path": svg_path,
            "qa_path": qa_path, "base": base, "brain": crit,
            "snapshot": png_path if os.path.exists(png_path) else None}


def _defect_id(d):
    return str(d.get("id") or d.get("piece_or_view") or d.get("issue") or "defect")


def _brain_block(crit, png_path):
    if not crit:
        return None
    return {
        "schema": crit.get("schema"),
        "engine": crit.get("engine"),
        "model": crit.get("model"),
        "model_note": crit.get("model_note"),
        "llm_error": crit.get("llm_error"),
        "total_score": crit.get("total_score"),
        "subscores": crit.get("subscores"),
        "passed": crit.get("passed"),
        "mark": crit.get("mark"),
        "defects": crit.get("defects"),
        "web_sources_used": crit.get("web_sources_used"),
        "rounds": crit.get("rounds"),
        "usage": crit.get("usage"),
        "snapshot": os.path.basename(png_path) if png_path
                    and os.path.exists(png_path) else None,
        "image_state": crit.get("image_state"),
        "checked": crit.get("checked"),
    }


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
