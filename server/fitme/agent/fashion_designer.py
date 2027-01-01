"""The Fashion Designer Architect: garment-construction validation before publish.

Decomposition-era addition (the user's "fashion designer architect" agentic
role): a pattern — the authored 2D pattern-first document — may only be
published on screen (blueprint SVG/JSON/DXF/PDF, stage documents) or consumed
by later fit activities once it passes accuracy validation. The validator
works like the existing QC gates: a deterministic report with an outcome
(`published` / `held`), faults grouped by professional role, and plain
guidance for fixing each fault. On top of the deterministic floor,
`publish_gate` also requires Edna approval (owner, 2027-01-01): Edna, the
fashion designer, must approve THIS garment's 2D pattern — piece geometry,
metadata, body measurements and points of measure — before the pattern may
publish or be fitted (recorded as `edna_approval` on the report). Edna can
only hold a deterministic pass further, never publish a faulty pattern;
`FITME_PATTERN_EDNA_APPROVAL=0` restores deterministic-only behaviour.

Roles and responsibilities encoded here:

* **Pattern maker** — drafting accuracy of the 2D pattern: closed seamlines,
  no degenerate/self-intersecting edges, seam-graph pairs that truly match,
  straight grainlines inside the piece, valid notches, safe seam allowances.
* **Fitter** — measurement accuracy: assembled garment circumferences at
  chest/waist/hip/bicep/neck vs the body measurements plus professional ease
  ranges for the garment category; lengths (sleeve, garment) vs the body and
  the document's own points of measure.
* **Designer (pose)** — the 2D front/back pose: assembled front and back
  silhouettes, hem balance front↔back, front/back width balance at chest,
  neckline scoops (front deeper than back, as anatomy requires), shoulder
  slope within human range, center lines straight.
* **Grader** — grade-rule sanity; a standard base size with no grade rules is
  flagged (the shirt draft is drafted per-person, so empty rules are right
  there and only warn for standard-size documents).

Composition: the pattern-maker core is the lab's deployed validator
(`fitme.pattern_first.validate` — schema, exact seamline connectivity,
sampled intersections, seam-graph ratios with declared ease), called lazily
exactly like the API's existing draft touchpoints. This module adds the
agent-owned checks that validator explicitly disclaims (grain direction,
notch placement, allowances) plus the measurement-accuracy and front/back
pose layers, per docs/quality/pattern_accuracy_gate.md point 5 ("the agent owns the
validation work"). Nothing is taken on trust from a stored report: seam
lengths and garment circumferences are recomputed from the document.

CLI: `python -m fitme.agent.fashion_designer pattern-first.json [--folder DIR]
[--measurements measurements.json] [--out report.json]` — exit 0 published,
3 held, 2 refused (unreadable/invalid document), 1 broke. `--probe` prints the
role table and ease ranges.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import sys
import time
from pathlib import Path

ROLES = {
    "pattern_maker": "Drafting accuracy: closed, true seamlines; matching seam pairs; "
                     "grain, notches and seam allowances a cutter can trust.",
    "fitter": "Measurement accuracy: garment ease over the body at every zone, and "
              "lengths against the body and the pattern's points of measure.",
    "designer": "Silhouette and balance of the 2D front/back pose: hem balance, "
                "front/back proportions, neckline scoops, shoulder slope.",
    "grader": "Size grading: increments must exist for standard sizes and stay "
              "within professional grading practice.",
}

# Total wearing+design ease (mm of circumference) a professional accepts per
# garment category and body zone. Below the minimum the garment cannot be worn
# as intended; above the maximum it will not fit as intended either.
EASE_RANGES_MM = {
    "shirt": {"chest": (90, 210), "waist": (110, 300), "hip": (100, 260),
              "bicep": (80, 190), "neck": (15, 60)},
    "skirt": {"waist": (30, 120), "hip": (60, 180)},
    "trousers": {"waist": (40, 140), "hip": (70, 200)},
    "dress": {"chest": (60, 160), "waist": (60, 200), "hip": (80, 220)},
    "default": {"chest": (60, 240), "waist": (60, 260), "hip": (70, 260),
                "bicep": (60, 200), "neck": (15, 70)},
}
_CATEGORY_KEYS = (("shirt", "shirt"), ("blouse", "shirt"), ("top", "shirt"),
                  ("skirt", "skirt"), ("trouser", "trousers"), ("pant", "trousers"),
                  ("dress", "dress"), ("gown", "dress"))


def ease_ranges(category: str) -> dict:
    text = (category or "").lower()
    for needle, key in _CATEGORY_KEYS:
        if needle in text:
            return EASE_RANGES_MM[key]
    return EASE_RANGES_MM["default"]


# ---- geometry over the pattern-first document (mm; line/cubic edges) --------


def _bezier(p, a, b, q, t):
    u = 1 - t
    return tuple(u ** 3 * p[i] + 3 * u * u * t * a[i] + 3 * u * t * t * b[i] + t ** 3 * q[i]
                 for i in range(2))


def edge_points(edge: dict, samples: int = 16) -> list[tuple[float, float]]:
    start = tuple(edge["start"])
    if edge["kind"] == "line":
        return [start, tuple(edge["end"])]
    a, b = (tuple(c) for c in edge["controls"])
    return [_bezier(start, a, b, tuple(edge["end"]), i / samples) for i in range(samples + 1)]


def edge_length(edge: dict) -> float:
    pts = edge_points(edge, samples=48)
    return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def piece_outline(piece: dict) -> list[tuple[float, float]]:
    pts: list[tuple[float, float]] = []
    for edge in piece["seamline"]:
        seg = edge_points(edge)
        pts.extend(seg[:-1] if pts else seg)
    return pts


def _bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _area(pts) -> float:
    total = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2


def width_at(outline, y: float):
    """Piece width (max x − min x) where the outline crosses scanline y."""
    xs = []
    for i in range(len(outline)):
        x1, y1 = outline[i]
        x2, y2 = outline[(i + 1) % len(outline)]
        if (y1 <= y < y2) or (y2 <= y < y1):
            xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
    return (max(xs) - min(xs)) if len(xs) >= 2 else None


def _tokens(piece: dict) -> set[str]:
    return set(re.split(r"[^a-z0-9]+", f"{piece.get('id', '')} {piece.get('name', '')}".lower())) - {""}


def _factor(piece: dict) -> float:
    """How many piece-widths make the garment width (fold doubles, cut qty counts)."""
    qty = piece.get("cut_qty") or 1
    return float(qty) * (2.0 if piece.get("fold_flag") else 1.0)


def classify(pieces):
    """Find the front/back/yoke/sleeve pieces by garment-token (trims excluded)."""
    def pick(must, exclude=()):
        cands = [p for p in pieces
                 if all(t in _tokens(p) for t in must)
                 and not any(t in _tokens(p) for t in exclude)]
        if not cands:
            return None
        return max(cands, key=lambda p: _area(piece_outline(p)))

    return {
        "front": pick(("front",), ("placket", "pocket", "collar")),
        "back": pick(("back",), ("armhole",)),
        "yoke": pick(("yoke",)),
        "sleeve": pick(("sleeve",)),
    }


def _edge(piece, *substrs):
    for edge in piece["seamline"]:
        if any(s in edge["id"] for s in substrs):
            return edge
    return None


def body_measurements_mm(doc: dict, folder=None, avatar_folder=None) -> dict[str, float]:
    """Body measurements in mm: provenance first (what the pattern was drafted
    from), then a folder/avatar measurements.json (units-aware)."""
    prov = ((doc.get("provenance") or {}).get("measurements") or {})
    out: dict[str, float] = {}
    for key, raw in prov.items():
        if isinstance(raw, dict) and isinstance(raw.get("value_mm"), (int, float)):
            out[key] = float(raw["value_mm"])
    if out:
        return out
    for loc in (folder, avatar_folder):
        if not loc:
            continue
        try:
            data = json.loads((Path(loc) / "measurements.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        meas = data.get("measurements") if isinstance(data, dict) else None
        if not isinstance(meas, dict):
            continue
        unit = ((data.get("units") or {}).get("length") or "cm")
        factor = {"mm": 1.0, "cm": 10.0, "m": 1000.0}.get(str(unit).lower(), 10.0)
        for key, value in meas.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[key] = float(value) * factor
        if out:
            break
    return out


# ---- the validation ----------------------------------------------------------


class _Report:
    def __init__(self):
        self.sections = {name: {"faults": [], "warnings": []}
                         for name in ("pattern_2d", "pose_front_back", "measurement_accuracy", "grading")}
        self.table: list[dict] = []

    def fault(self, section, role, check, message, guidance=None):
        self.sections[section]["faults"].append(
            {"role": role, "check": check, "message": message, "guidance": guidance or message})

    def warn(self, section, role, check, message):
        self.sections[section]["warnings"].append(
            {"role": role, "check": check, "message": message})

    def finish(self, doc, body_mm, category):
        faults = [f for s in self.sections.values() for f in s["faults"]]
        warnings = [w for s in self.sections.values() for w in s["warnings"]]
        return {
            "schema_version": "1.0",
            "validator": "fitme.agent.fashion_designer",
            "outcome": "published" if not faults else "held",
            "published": not faults,
            "category": category,
            "measurements_mm": {k: round(v, 1) for k, v in sorted(body_mm.items())},
            "measurement_table": self.table,
            "sections": self.sections,
            "faults": faults,
            "warnings": warnings,
            "guidance": [f["guidance"] for f in faults],
            "doc_sha256": hashlib.sha256(
                json.dumps(doc, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
        }


def validate_document(doc: dict, body_mm: dict[str, float] | None = None,
                      folder=None, avatar_folder=None) -> dict:
    """Validate one pattern-first document against garment-construction accuracy.

    `body_mm` overrides measurement resolution (provenance → folder files).
    Returns the fashion_check report; `published` is True only with no faults.
    """
    if not isinstance(doc, dict) or not isinstance(doc.get("pieces"), list) or not doc["pieces"]:
        raise ValueError("not a pattern-first document: no pieces")
    body = dict(body_mm) if body_mm is not None else body_measurements_mm(doc, folder, avatar_folder)
    pieces = [p for p in doc["pieces"] if isinstance(p, dict) and isinstance(p.get("seamline"), list)]
    rep = _Report()
    category = str(((doc.get("metadata") or {}).get("category") or ""))
    roles = classify(pieces)
    front, back, yoke, sleeve = roles["front"], roles["back"], roles["yoke"], roles["sleeve"]
    outlines = {id(p): piece_outline(p) for p in pieces}
    max_area = max((_area(o) for o in outlines.values()), default=0.0)

    # ---- pattern maker: drafting accuracy of the 2D pattern ------------------
    # Core: the lab's deployed validator (schema, seamline connectivity,
    # intersections, seam ratios with declared ease). Agent-owned extras the
    # lab disclaims (grain direction/placement, notch fractions, allowances,
    # cut quantities) follow below.
    try:
        from fitme.pattern_first.validate import validate as _lab_validate
    except ImportError:
        _lab_validate = None
    if _lab_validate is None:
        rep.fault("pattern_2d", "pattern_maker", "lab_validation_unavailable",
                  "the pattern-lab validator could not be loaded in this runtime "
                  "(jsonschema missing) — pattern accuracy cannot be verified",
                  "Install the lab validator dependencies (jsonschema) before publishing patterns.")
    else:
        lab = _lab_validate(doc)
        for err in lab.get("schema_errors") or []:
            rep.fault("pattern_2d", "pattern_maker", "lab_schema",
                      f"schema {err.get('path') or '/'}: {err.get('message')}")
        for piece_rep in lab.get("pieces") or []:
            for err in piece_rep.get("errors") or []:
                rep.fault("pattern_2d", "pattern_maker", "lab_piece",
                          f"{piece_rep.get('id')}: {err}")
        for seam_rep in lab.get("seams") or []:
            for err in seam_rep.get("errors") or []:
                rep.fault("pattern_2d", "pattern_maker", "lab_seam",
                          f"seam '{seam_rep.get('id')}': {err} (sides "
                          f"{float(seam_rep.get('length_a_mm') or 0):.1f} mm / "
                          f"{float(seam_rep.get('length_b_mm') or 0):.1f} mm)")

    for piece in pieces:
        name = piece.get("name") or piece.get("id") or "piece"
        outline = outlines[id(piece)]
        allowance = piece.get("seam_allowance_mm")
        if not isinstance(allowance, (int, float)) or allowance < 6:
            rep.fault("pattern_2d", "pattern_maker", "seam_allowance",
                      f"{name}: seam allowance {allowance} mm is below the 6 mm cutting minimum",
                      f"Give {name} at least 10 mm seam allowance everywhere a seam is sewn.")
        elif allowance < 10:
            rep.warn("pattern_2d", "pattern_maker", "seam_allowance",
                     f"{name}: seam allowance {allowance:g} mm is workable but tight for production (10 mm preferred)")
        qty = piece.get("cut_qty")
        if not isinstance(qty, int) or isinstance(qty, bool) or qty < 1:
            rep.fault("pattern_2d", "pattern_maker", "cut_qty",
                      f"{name}: cut quantity {qty!r} is not a positive whole number")
        grain = piece.get("grainline") or []
        if len(grain) == 2 and _area(outline) > 0.05 * max_area:
            (gx1, gy1), (gx2, gy2) = (tuple(grain[0]), tuple(grain[1]))
            x0, y0, x1, y1 = _bbox(outline)
            if not (x0 - 1 <= gx1 <= x1 + 1 and y0 - 1 <= gy1 <= y1 + 1
                    and x0 - 1 <= gx2 <= x1 + 1 and y0 - 1 <= gy2 <= y1 + 1):
                rep.fault("pattern_2d", "pattern_maker", "grainline_outside",
                          f"{name}: grainline leaves the piece outline")
            angle = abs(math.degrees(math.atan2(abs(gx2 - gx1), abs(gy2 - gy1) or 1e-9)))
            main = piece is front or piece is back or piece is yoke or piece is sleeve
            if main and angle > 8:
                rep.fault("pattern_2d", "pattern_maker", "grainline_angle",
                          f"{name}: grainline runs {angle:.1f}° off straight grain (>8°)",
                          f"Redraw the {name} grainline parallel to its center edge (straight grain).")
            elif main and angle > 4:
                rep.warn("pattern_2d", "pattern_maker", "grainline_angle",
                         f"{name}: grainline is {angle:.1f}° off straight grain")
        for notch in piece.get("notches") or []:
            frac = notch.get("fraction")
            if not isinstance(frac, (int, float)) or not 0.02 <= frac <= 0.98:
                rep.fault("pattern_2d", "pattern_maker", "notch_fraction",
                          f"{name}: notch on '{notch.get('edge')}' sits at fraction {frac} (ends cannot be matched)")

    # ---- fitter: measurement accuracy ----------------------------------------
    ranges = ease_ranges(category)
    def zone_check(zone, garment_mm):
        if garment_mm is None:
            rep.warn("measurement_accuracy", "fitter", f"{zone}_unmeasured",
                     f"{zone}: garment circumference could not be assembled from the pieces")
            rep.table.append({"zone": zone, "body_mm": round(body[zone], 1), "garment_mm": None,
                              "ease_mm": None, "ease_range_mm": list(ranges.get(zone, (0, 0))), "verdict": "unmeasured"})
            return
        lo, hi = ranges.get(zone, (60, 240))
        ease = garment_mm - body[zone]
        verdict = "pass"
        if ease < lo:
            verdict = "fault"
            rep.fault("measurement_accuracy", "fitter", f"{zone}_ease",
                      f"{zone}: garment {garment_mm:.0f} mm over a {body[zone]:.0f} mm body leaves "
                      f"{ease:.0f} mm ease (minimum {lo} mm for {category or 'this garment'})",
                      f"Widen the front and back pieces at the {zone} line by at least "
                      f"{(lo - ease) / 2:.0f} mm each so ease reaches {lo} mm.")
        elif ease > hi:
            verdict = "fault"
            rep.fault("measurement_accuracy", "fitter", f"{zone}_ease",
                      f"{zone}: garment {garment_mm:.0f} mm over a {body[zone]:.0f} mm body leaves "
                      f"{ease:.0f} mm ease (maximum {hi} mm)",
                      f"Take the front and back pieces in at the {zone} line by at least "
                      f"{(ease - hi) / 2:.0f} mm each so ease falls to {hi} mm.")
        elif ease < lo + 0.08 * (hi - lo) or ease > hi - 0.08 * (hi - lo):
            rep.warn("measurement_accuracy", "fitter", f"{zone}_ease_edge",
                     f"{zone}: ease {ease:.0f} mm is within range but close to its edge ({lo}–{hi} mm)")
        rep.table.append({"zone": zone, "body_mm": round(body[zone], 1), "garment_mm": round(garment_mm, 1),
                          "ease_mm": round(ease, 1), "ease_range_mm": [lo, hi], "verdict": verdict})

    have_body = bool(body)
    if front is None or back is None:
        if "shirt" in category.lower() or "top" in category.lower():
            rep.fault("pose_front_back", "designer", "missing_views",
                      "a shirt/top pattern must draft both front and back pieces to be validated")
        else:
            rep.warn("pose_front_back", "designer", "missing_views",
                     "no front/back piece pair identified; pose and circumference checks are limited")
    else:
        f_out, b_out = outlines[id(front)], outlines[id(back)]
        yoke_out = outlines[id(yoke)] if yoke else None
        fx0, fy0, fx1, fy1 = _bbox(f_out)
        bx0, by0, bx1, by1 = _bbox(b_out)
        f_h = fy1 - fy0
        levels = {"chest": None, "waist": fy0 + 0.52 * f_h, "hip": fy0 + 0.72 * f_h}
        if body.get("armhole_depth"):
            levels["chest"] = fy0 + min(body["armhole_depth"], 0.6 * f_h)
        else:
            levels["chest"] = fy0 + 0.34 * f_h

        def assembled_width(y, which):
            best = None
            cands = [(front, f_out)] if which == "front" else [(back, b_out)] + ([(yoke, yoke_out)] if yoke else [])
            for piece, outline in cands:
                x0, yy0, x1, yy1 = _bbox(outline)
                if yy0 - 1 <= y <= yy1 + 1:
                    w = width_at(outline, min(max(y, yy0 + 0.1), yy1 - 0.1))
                    if w is not None:
                        total = w * _factor(piece)
                        best = total if best is None else max(best, total)
            return best

        for zone in ("chest", "waist", "hip"):
            if zone not in body:
                continue
            fw, bw = assembled_width(levels[zone], "front"), assembled_width(levels[zone], "back")
            zone_check(zone, None if fw is None or bw is None else fw + bw)

        # neck circumference from the neckline curves
        if "neck" in body:
            fe = _edge(front, "neckline") or _edge(front, "neck")
            be = (_edge(yoke, "neckline") if yoke else None) or _edge(back, "neckline") or _edge(back, "neck")
            if fe is not None and be is not None:
                zone_check("neck", 2 * (edge_length(fe) + edge_length(be)))
            else:
                rep.warn("measurement_accuracy", "fitter", "neck_unmeasured",
                         "neck: neckline edges not identified on front/back pieces")

        # ---- designer: the 2D front/back pose --------------------------------
        front_len = f_h
        if yoke:
            yx0, yy0, yx1, yy1 = _bbox(yoke_out)
            back_len = max(by1, yy1) - min(by0, yy0)
        else:
            back_len = by1 - by0
        hem_diff = abs(front_len - back_len)
        if hem_diff > 25:
            rep.fault("pose_front_back", "designer", "hem_balance",
                      f"front/back pose: hem imbalance of {hem_diff:.0f} mm (front {front_len:.0f} mm vs back {back_len:.0f} mm)",
                      f"Level the hem: adjust the shorter back/front piece by {hem_diff:.0f} mm at the hem.")
        elif hem_diff > 12:
            rep.warn("pose_front_back", "designer", "hem_balance",
                     f"front/back pose: hems differ by {hem_diff:.0f} mm (front {front_len:.0f} vs back {back_len:.0f} mm)")
        fw_chest, bw_chest = assembled_width(levels["chest"], "front"), assembled_width(levels["chest"], "back")
        if fw_chest and bw_chest:
            ratio = fw_chest / bw_chest
            if not 0.8 <= ratio <= 1.25:
                rep.warn("pose_front_back", "designer", "front_back_balance",
                         f"front/back pose: front chest width is {ratio:.2f}× the back (proportion looks off)")
        fe = _edge(front, "neckline")
        be = (_edge(yoke, "neckline") if yoke else None) or _edge(back, "neckline")
        if fe is not None and be is not None:
            f_drop = max(p[1] for p in edge_points(fe)) - min(p[1] for p in edge_points(fe))
            b_drop = max(p[1] for p in edge_points(be)) - min(p[1] for p in edge_points(be))
            if f_drop <= b_drop:
                rep.fault("pose_front_back", "designer", "neckline_scoop",
                          f"front/back pose: front neck scoop ({f_drop:.0f} mm) must be deeper than the back ({b_drop:.0f} mm)",
                          "Deepen the front neckline or raise the back neckline so the front scoops lower.")
            if min(f_drop, b_drop) < 10:
                rep.warn("pose_front_back", "designer", "neckline_scoop",
                         "neckline scoop is very shallow on one side")
        se = _edge(front, "shoulder")
        if se is not None:
            (sx1, sy1), (sx2, sy2) = tuple(se["start"]), tuple(se["end"])
            if abs(sx2 - sx1) > 1:
                slope = math.degrees(math.atan2(abs(sy2 - sy1), abs(sx2 - sx1)))
                if not 8 <= slope <= 32:
                    rep.fault("pose_front_back", "designer", "shoulder_slope",
                              f"front pose: shoulder slope {slope:.0f}° is outside the human 8–32° range",
                              "Redraft the shoulder line to a natural slope (about 18–22°).")
                elif not 12 <= slope <= 28:
                    rep.warn("pose_front_back", "designer", "shoulder_slope",
                             f"front pose: shoulder slope {slope:.0f}° is at the edge of the natural range")
        for piece in (front, back, yoke):
            if piece is None:
                continue
            for edge in piece["seamline"]:
                if "center" in edge["id"] and abs(edge["end"][0] - edge["start"][0]) > 2:
                    rep.fault("pose_front_back", "designer", "center_line",
                              f"{piece.get('name')}: center edge '{edge['id']}' is not straight "
                              f"({abs(edge['end'][0] - edge['start'][0]):.1f} mm drift) — the pose will hang twisted",
                              f"Make '{edge['id']}' vertical so the garment hangs straight on the body.")

    if sleeve is not None:
        s_out = outlines[id(sleeve)]
        sx0, sy0, sx1, sy1 = _bbox(s_out)
        s_h = sy1 - sy0
        if "bicep" in body:
            widest = 0.0
            for i in range(21):
                w = width_at(s_out, sy0 + s_h * 0.4 * i / 20)
                widest = max(widest, w or 0.0)
            zone_check("bicep", 2 * widest if widest else None)
        if "sleeve_length" in body:
            delta = abs(s_h - body["sleeve_length"])
            rep.table.append({"zone": "sleeve_length", "body_mm": round(body["sleeve_length"], 1),
                              "garment_mm": round(s_h, 1), "ease_mm": round(s_h - body["sleeve_length"], 1),
                              "ease_range_mm": [-30, 30], "verdict": "pass" if delta <= 30 else "fault"})
            if delta > 30:
                rep.fault("measurement_accuracy", "fitter", "sleeve_length",
                          f"sleeve: drafted {s_h:.0f} mm against a {body['sleeve_length']:.0f} mm arm "
                          f"({s_h - body['sleeve_length']:+.0f} mm)",
                          f"Set the sleeve length to the arm measurement ±30 mm (now off by {delta:.0f} mm).")
            elif delta > 15:
                rep.warn("measurement_accuracy", "fitter", "sleeve_length",
                         f"sleeve: length differs from the arm by {delta:.0f} mm")

    if not have_body:
        rep.fault("measurement_accuracy", "fitter", "no_measurements",
                  "no body measurements are recorded for this pattern — accuracy cannot be verified",
                  "Draft against recorded body measurements (provenance or the avatar's measurements.json) "
                  "before the pattern can be published.")
    elif front is None or back is None:
        rep.warn("measurement_accuracy", "fitter", "circumferences_skipped",
                 "circumference checks need identified front and back pieces")

    # points of measure, recomputed where they map to the geometry
    for pom in doc.get("poms") or []:
        pid, base, tol = pom.get("id", ""), pom.get("base_mm"), float(pom.get("tolerance_mm", 10))
        if not isinstance(base, (int, float)):
            continue
        actual = None
        low = pid.lower()
        if "chest" in low and "chest" in body:
            actual = body["chest"]
        elif "sleeve" in low and sleeve is not None:
            x0, y0, x1, y1 = _bbox(outlines[id(sleeve)])
            actual = y1 - y0
        elif ("length" in low or "shirt" in low) and front is not None:
            x0, y0, x1, y1 = _bbox(outlines[id(front)])
            actual = y1 - y0
        if actual is None:
            rep.warn("measurement_accuracy", "fitter", "pom_unrecomputed",
                     f"POM '{pid}': not recomputed by the fashion check (recorded {base:g} mm)")
        elif abs(actual - base) > tol:
            rep.fault("measurement_accuracy", "fitter", "pom_mismatch",
                      f"POM '{pid}': recorded {base:g} mm but the drafted geometry measures {actual:.1f} mm "
                      f"(tolerance {tol:g} mm)",
                      f"Redraft or correct POM '{pid}' — geometry and record disagree by {abs(actual - base):.0f} mm.")

    # ---- grader ---------------------------------------------------------------
    rules = doc.get("grade_rules") or {}
    base_size = str(((doc.get("metadata") or {}).get("base_size") or ""))
    if not rules:
        if re.search(r"\b(xx[sl]|xs|s|m|l|xl|\d{2,3})\b", base_size.lower()) and "individual" not in base_size.lower():
            rep.warn("grading", "grader", "no_grade_rules",
                     f"base size '{base_size}' is a standard size but the document carries no grade rules")
    else:
        for zone, inc in rules.items():
            if not isinstance(inc, (int, float)) or not 0 < inc < 200:
                rep.fault("grading", "grader", "grade_increment",
                          f"grade rule '{zone}': increment {inc!r} mm is outside professional grading practice")

    return rep.finish(doc, body, category)


def validate_folder(folder, body_mm=None, avatar_folder=None) -> dict:
    folder = Path(folder)
    doc = json.loads((folder / "pattern-first.json").read_text(encoding="utf-8"))
    return validate_document(doc, body_mm, folder=folder, avatar_folder=avatar_folder)


from fitme.agent.contracts import GateVerdict


# ---- Edna approval of the 2D pattern (pipeline stage 2) ---------------------
#
# Owner rule (2027-01-01): a 2D pattern may only be published or fitted when
# Edna (the fashion designer) approves it for THIS garment — accurate piece
# geometry, complete metadata, and body measurements / points of measure
# that match the drafted shapes. The deterministic rules above remain the
# floor: Edna is only asked about a pattern they already pass, and can only
# hold it further. Unlike the stage-validation gate, an unreachable Edna
# does NOT approve — the pattern is held (edna_approval_unavailable) until
# Edna can judge it, unless the owner disables the requirement with
# FITME_PATTERN_EDNA_APPROVAL=0.

EDNA_PATTERN_APPROVAL_TIMEOUT_S = 30.0


def pattern_edna_required() -> bool:
    """Edna approval required to publish a 2D pattern (default on;
    FITME_PATTERN_EDNA_APPROVAL=0/false/no/off disables it)."""
    return os.environ.get("FITME_PATTERN_EDNA_APPROVAL", "1").strip().lower() not in (
        "0", "false", "no", "off")


def pattern_summary(doc: dict, report: dict) -> str:
    """Compact per-garment pattern summary for the Edna approval prompt:
    metadata, body measurements, the measurement table, and each piece's
    drafted geometry (size/area/perimeter/seam lengths/allowance/grain)."""
    meta = doc.get("metadata") or {}
    garment = meta.get("garment_id") or meta.get("name") or meta.get("title") or "unnamed garment"
    category = report.get("category") or meta.get("category") or "?"
    lines = [f"Garment: {garment}; category={category}; base_size={meta.get('base_size') or '?'}; "
             f"archetype={meta.get('archetype_block') or '?'}; revision={meta.get('revision_id') or '?'}; unit=mm"]
    fabric = meta.get("fabric_map") or {}
    if isinstance(fabric, dict) and fabric:
        lines.append("Fabric map: " + ", ".join(f"{k}={v}" for k, v in list(fabric.items())[:6])[:160])
    meas = report.get("measurements_mm") or {}
    if meas:
        lines.append("Body measurements (mm): "
                     + ", ".join(f"{k}={v:g}" for k, v in list(meas.items())[:12]))
    rows = report.get("measurement_table") or []
    if rows:
        lines.append("Measurement accuracy (zone: body -> garment, ease vs allowed range):")
        for row in rows[:10]:
            lines.append(f"  {row.get('zone')}: body {row.get('body_mm')} -> garment "
                         f"{row.get('garment_mm')} mm, ease {row.get('ease_mm')} mm "
                         f"(allowed {row.get('ease_range_mm')}) verdict={row.get('verdict')}")
    pieces = [pc for pc in doc.get("pieces") or []
              if isinstance(pc, dict) and isinstance(pc.get("seamline"), list)]
    lines.append(f"Pieces ({len(pieces)}):")
    for piece in pieces[:12]:
        name = piece.get("name") or piece.get("id") or "piece"
        try:
            outline = piece_outline(piece)
            x0, y0, x1, y1 = _bbox(outline)
            dims = f"{x1 - x0:.0f}x{y1 - y0:.0f} mm, area {_area(outline) / 100:.0f} cm2"
            perim = sum(edge_length(e) for e in piece["seamline"])
            seams = ", ".join(f"{e.get('id')}:{edge_length(e):.0f}" for e in piece["seamline"][:8])
        except Exception:
            dims, perim, seams = "unmeasurable", 0.0, "?"
        grain = piece.get("grainline") or []
        grain_txt = ""
        if len(grain) == 2:
            (gx1, gy1), (gx2, gy2) = tuple(grain[0]), tuple(grain[1])
            ang = abs(math.degrees(math.atan2(abs(gx2 - gx1), abs(gy2 - gy1) or 1e-9)))
            grain_txt = f", grain {ang:.0f}deg off straight"
        lines.append(
            f"  {name}: {dims}, perimeter {perim:.0f} mm; seams [{seams}]; "
            f"allowance {piece.get('seam_allowance_mm')} mm, cut_qty {piece.get('cut_qty')}"
            f"{' x2 fold' if piece.get('fold_flag') else ''}, "
            f"notches {len(piece.get('notches') or [])}{grain_txt}")
    if len(pieces) > 12:
        lines.append(f"  ... and {len(pieces) - 12} more pieces")
    poms = [pm for pm in (doc.get("poms") or []) if isinstance(pm, dict)]
    if poms:
        lines.append("Points of measure: " + "; ".join(
            f"{pm.get('id')}={pm.get('base_mm')}mm±{pm.get('tolerance_mm', 10)}" for pm in poms[:8]))
    rules = doc.get("grade_rules") or {}
    if isinstance(rules, dict) and rules:
        lines.append("Grade rules (mm): " + ", ".join(
            f"{k}={v:g}" for k, v in list(rules.items())[:8] if isinstance(v, (int, float))))
    faults = report.get("faults") or []
    lines.append(f"Deterministic fashion gate: "
                 f"{'published' if report.get('published') else 'held'}"
                 + (f"; faults: " + "; ".join(f"{f.get('role')}/{f.get('check')}"
                                                for f in faults[:8]) if faults else ""))
    return "\n".join(lines)[:2200]


def _parse_pattern_approval(text: str) -> tuple[str, str]:
    """Edna's approval answer -> validated|concerns|rejected|unavailable
    (`approved` maps to validated; anything unparseable is unavailable)."""
    if not text:
        return "unavailable", ""
    from fitme.agent.contracts import StageVerdict, extract_json_obj

    word = summary = ""
    data = extract_json_obj(text)
    if isinstance(data, dict):
        try:
            parsed = StageVerdict.model_validate(data)
            return parsed.verdict, parsed.summary.strip()[:300]
        except Exception:
            pass  # loose replies fall through to the synonym map
        word = str(data.get("verdict") or data.get("decision") or "").strip().lower()
        summary = str(data.get("summary") or data.get("reason") or "").strip()[:300]
    if not word:
        low = text.lower()[:800]
        if "reject" in low or "not approv" in low or "invalid" in low:
            word = "rejected"
        elif "concern" in low or "warning" in low or "needs review" in low:
            word = "concerns"
        elif "approved" in low or "validated" in low or "meets" in low:
            word = "approved"
        summary = text.strip()[:300]
    if word in ("approved", "validated", "valid", "pass", "passed", "ok"):
        return "validated", summary
    if word in ("concerns", "concern", "warning", "review", "needs_review"):
        return "concerns", summary
    if word in ("rejected", "reject", "fail", "failed", "invalid"):
        return "rejected", summary
    return "unavailable", summary or text.strip()[:300]


def edna_pattern_approval(doc: dict, report: dict, connector=None,
                          timeout: float = EDNA_PATTERN_APPROVAL_TIMEOUT_S) -> dict:
    """Ask Edna to approve this garment's 2D pattern. Never raises; the
    record rides on the fashion_check report as `edna_approval`."""
    record = {"pipeline_stage": 2, "called": False, "verdict": "unavailable",
              "summary": "", "ms": 0}
    started = time.time()
    try:
        conn = connector
        if conn is None:
            from fitme.agent.edna import get_connector

            conn = get_connector()
        reachable = bool(conn.available())
        if not reachable:
            try:
                reachable = bool(conn.wait_healthy(timeout=3.0))
            except Exception:
                reachable = False
    except Exception as e:
        record["summary"] = f"Edna unavailable: {type(e).__name__}: {e}"
        record["ms"] = int((time.time() - started) * 1000)
        return record
    if not reachable:
        record["summary"] = "Edna fashion designer unreachable"
        record["ms"] = int((time.time() - started) * 1000)
        return record
    question = (
        "You are Edna, the fashion designer, approving a 2D garment pattern "
        "(pipeline stage 2, pattern drafting) before it may be published or "
        "fitted. Judge ONLY this pattern summary for this garment: piece "
        "geometry accuracy (dimensions, areas, seam lengths that must match "
        "their pairs, grainlines, seam allowances), completeness of the "
        "metadata, and whether the body measurements and points of measure "
        "match the drafted shapes within professional ease for the category. "
        "Wrong shapes, missing measurements, or mismatched records must not "
        "be approved.\n" + pattern_summary(doc, report) +
        "\nAnswer as JSON with exactly two fields: \"verdict\": one of "
        "approved, concerns, rejected; \"summary\": one sentence of at most "
        "40 words saying why.")
    try:
        text = conn.chat_sync(question, [], timeout=timeout)
        verdict, summary = _parse_pattern_approval(
            text if isinstance(text, str) else str(text or ""))
    except Exception as e:
        verdict, summary = "unavailable", f"{type(e).__name__}: {e}"
    record.update(called=True, verdict=verdict, summary=summary[:300],
                  ms=int((time.time() - started) * 1000))
    return record


def _hold_for_edna(report: dict, approval: dict) -> None:
    """Turn a deterministic pass that Edna did not approve into a held
    report, with the approval fault in the pattern_2d section (role
    edna_approval) exactly like the deterministic faults."""
    verdict = approval.get("verdict") or "unavailable"
    check = {"unavailable": "edna_approval_unavailable",
             "concerns": "edna_approval_concerns",
             "rejected": "edna_approval_rejected"}.get(verdict, "edna_approval_unavailable")
    if verdict == "unavailable":
        message = ("Edna has not approved this 2D pattern (stage 2 requires Edna "
                   f"approval): {approval.get('summary') or 'Edna unavailable'}")
        guidance = ("Start/repair the Edna fashion designer (its LLM backend reachable) "
                    "and re-run the gate, or set FITME_PATTERN_EDNA_APPROVAL=0 to publish "
                    "on the deterministic gate alone.")
    else:
        message = (f"Edna fashion designer {verdict} this 2D pattern: "
                   f"{approval.get('summary') or 'standards not met'}")
        guidance = ("Revise the pattern per Edna's summary and re-run the gate; a "
                    "pattern only publishes with Edna approval.")
    fault = {"role": "edna_approval", "check": check,
             "message": message, "guidance": guidance}
    report.setdefault("sections", {}).setdefault(
        "pattern_2d", {"faults": [], "warnings": []})["faults"].append(fault)
    report.setdefault("faults", []).append(fault)
    report.setdefault("guidance", []).append(guidance)
    report["published"] = False
    report["outcome"] = "held"



SHEET_PRESENTATION_TIMEOUT_S = 90.0


def sheet_presentation_required() -> bool:
    """Edna vision review of the rendered pattern sheet (default on;
    FITME_SHEET_PRESENTATION=0/false/no/off disables it). Unlike pattern
    approval, an *unavailable* vision backend degrades to a recorded
    warning instead of holding the pattern — only an actual
    concerns/rejected verdict holds."""
    return os.environ.get("FITME_SHEET_PRESENTATION", "1").strip().lower() not in (
        "0", "false", "no", "off")


def _sheet_svg_for(folder):
    """The generated 1:1 pattern sheet for this job folder, or None."""
    try:
        from fitme.pipeline_docs.dimensioned_pattern import svg as _sheet_svg

        return _sheet_svg(folder)
    except Exception:
        return None


def _rasterize_sheet_png(svg_text: str, width: int = 1800) -> bytes | None:
    """Rasterize the pattern sheet SVG for the vision check (lazy
    cairosvg; None when the rasterizer/library is unavailable)."""
    try:
        import cairosvg

        return cairosvg.svg2png(bytestring=svg_text.encode("utf-8"), output_width=width)
    except Exception:
        return None


def _parse_sheet_verdict(text: str) -> tuple[str, str]:
    """Edna's sheet-presentation answer -> validated|concerns|rejected|
    unavailable. Only the explicit final VERDICT line counts — vision
    prose (description/OCR) full of incidental words is never guessed."""
    if not text:
        return "unavailable", ""
    matches = list(re.finditer(r"VERDICT:\s*(approved|concerns|rejected)", text, re.IGNORECASE))
    if not matches:
        return "unavailable", text.strip()[:300]
    last = matches[-1]
    word = last.group(1).lower()
    verdict = "validated" if word == "approved" else word
    tail = text[last.end():].strip(" \t\r\n\u2014\u2013-:.)")
    return verdict, (tail[:300] or text.strip()[:300])


def edna_sheet_presentation(folder, connector=None,
                            timeout: float = SHEET_PRESENTATION_TIMEOUT_S) -> dict:
    """Ask Edna (vision, analyze_image) to judge the RENDERED 2D pattern
    sheet: side-by-side layout without overlap, readable in-piece labels,
    magenta allowance border + dashed stitch line, grainlines/notches,
    1 cm grid, legend and title block. This is the one stage-2 check that
    looks at the actual drawing instead of a text summary. She may only
    hold it further (concerns/rejected); unavailable vision degrades
    honestly and never blocks. Never raises."""
    record = {"pipeline_stage": 2, "called": False, "verdict": "unavailable",
              "summary": "", "ms": 0}
    started = time.time()

    def done(**kw):
        record.update(kw)
        record["ms"] = int((time.time() - started) * 1000)
        return record

    if not folder:
        return done(verdict="skipped",
                    summary="no job folder \u2014 pattern sheet not recorded")
    svg_text = _sheet_svg_for(folder)
    if not svg_text:
        return done(verdict="skipped",
                    summary="no recorded panels in this folder \u2014 no pattern sheet to present")
    png = _rasterize_sheet_png(svg_text)
    if not png:
        return done(summary="pattern sheet rasterizer unavailable (cairosvg/libcairo) \u2014 presentation not checked")
    try:
        conn = connector
        if conn is None:
            from fitme.agent.edna import get_connector

            conn = get_connector()
        reachable = bool(conn.available())
        if not reachable:
            try:
                reachable = bool(conn.wait_healthy(timeout=3.0))
            except Exception:
                reachable = False
    except Exception as e:
        return done(summary=f"Edna unavailable: {type(e).__name__}: {e}")
    if not reachable:
        return done(summary="Edna fashion designer unreachable")
    call = getattr(conn, "call_sync", None)
    if not callable(call):
        return done(summary="Edna connector has no analyze_image transport")
    question = (
        "You are Edna, the fashion designer, reviewing the PRESENTATION of a "
        "generated enterprise 2D garment pattern sheet (pipeline stage 2). "
        "Judge ONLY the drawing quality in this image: pieces laid side by "
        "side without overlapping; every piece carries a readable bold label "
        "inside it; a magenta seam-allowance border and a dashed stitch line "
        "are visible; grainline arrows and notch marks are present; a 1 cm "
        "grid covers the layout; a legend box and a title block (style, "
        "scale, unit, sheet, seam allowance, sizes) are present and legible "
        "in the footer; no text is clipped or overlapping. Overlapping pieces, "
        "illegible labels, or a missing legend/title block must not be "
        "approved.\n"
        "End your answer with a final line exactly of the form "
        "VERDICT: approved (or VERDICT: concerns, or VERDICT: rejected) "
        "followed by one sentence of at most 40 words saying why.")
    try:
        result = call("analyze_image",
                      {"image_base64": base64.b64encode(png).decode("ascii"),
                       "mime": "image/png", "question": question},
                      timeout=timeout)
        text = result.get("answer", "") if isinstance(result, dict) else str(result or "")
        verdict, summary = _parse_sheet_verdict(text if isinstance(text, str) else str(text or ""))
    except Exception as e:
        verdict, summary = "unavailable", f"{type(e).__name__}: {e}"
    return done(called=True, verdict=verdict, summary=summary[:300])


def _hold_for_sheet(report: dict, record: dict) -> None:
    """Hold a deterministic+Edna-approved pattern whose SHEET presentation
    Edna did not approve (role sheet_presentation, like edna_approval)."""
    verdict = record.get("verdict") or "unavailable"
    check = {"concerns": "sheet_presentation_concerns",
             "rejected": "sheet_presentation_rejected"}.get(
                 verdict, "sheet_presentation_unavailable")
    message = (f"Edna fashion designer {verdict} this 2D pattern sheet presentation: "
               f"{record.get('summary') or 'presentation standards not met'}")
    guidance = ("Revise the pattern sheet (layout, labels, legend/title block) per "
                "Edna's summary and re-run the gate; or set "
                "FITME_SHEET_PRESENTATION=0 to skip the vision presentation check.")
    fault = {"role": "sheet_presentation", "check": check,
             "message": message, "guidance": guidance}
    report.setdefault("sections", {}).setdefault(
        "pattern_2d", {"faults": [], "warnings": []})["faults"].append(fault)
    report.setdefault("faults", []).append(fault)
    report.setdefault("guidance", []).append(guidance)
    report["published"] = False
    report["outcome"] = "held"


def publish_gate(doc: dict, folder=None, avatar_folder=None, body_mm=None,
                 edna_connector=None) -> tuple[bool, dict]:
    """The publish decision: deterministic validation (cached in
    folder/fashion_check.json by document hash) AND Edna approval of this
    garment's 2D pattern (stage 2). The pattern may be shown or fitted only
    when both pass; the approval record rides on the report as
    `edna_approval`. `FITME_PATTERN_EDNA_APPROVAL=0` disables the Edna
    requirement (recorded as skipped)."""
    digest = hashlib.sha256(json.dumps(doc, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    cache = Path(folder) / "fashion_check.json" if folder else None
    if cache is not None and cache.is_file():
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if cached.get("doc_sha256") == digest:
                approval = cached.get("edna_approval") or {}
                # A terminal approval (or a deterministic hold, where no
                # approval was requested) may be served from cache; a
                # missing/unavailable approval never is — ask Edna again.
                terminal = (approval.get("verdict") in ("validated", "concerns", "rejected")
                            or (approval.get("verdict") == "skipped"
                                and not cached.get("published")))
                sheet_missing = (sheet_presentation_required()
                                 and "sheet_presentation" not in cached)
                if (terminal or not pattern_edna_required()) and not sheet_missing:
                    cached.setdefault(
                        "gate_verdict",
                        GateVerdict.VALIDATED.value if cached.get("published")
                        else GateVerdict.CONCERNS.value)
                    return bool(cached.get("published")), cached
        except Exception:
            pass
    report = validate_document(doc, body_mm, folder=folder, avatar_folder=avatar_folder)
    if os.environ.get("FITME_EDNA_ADVISORY", "").strip().lower() in ("1", "true", "yes"):
        # Advisory only (stitching/construction opinion from the Edna garment
        # service): attached to the report, never changes the verdict.
        try:
            from fitme.agent.edna import fashion_advice

            report["edna_advice"] = fashion_advice(report)
        except Exception as e:  # the gate must never fail because Edna is down
            report["edna_advice"] = f"unavailable: {type(e).__name__}: {e}"
    # Stage 2 Edna approval: only a deterministic pass is worth Edna's time
    # (she can only hold it further, never publish a faulty pattern).
    if not pattern_edna_required():
        report["edna_approval"] = {
            "pipeline_stage": 2, "called": False, "verdict": "skipped",
            "summary": "FITME_PATTERN_EDNA_APPROVAL=0 — deterministic fashion gate only",
            "ms": 0}
    elif report.get("published"):
        approval = edna_pattern_approval(doc, report, connector=edna_connector)
        report["edna_approval"] = approval
        if approval["verdict"] != "validated":
            _hold_for_edna(report, approval)
    else:
        report["edna_approval"] = {
            "pipeline_stage": 2, "called": False, "verdict": "skipped",
            "summary": "deterministic fashion gate held this pattern; Edna approval not requested",
            "ms": 0}
    # Stage 2 sheet presentation (vision): Edna judges the RENDERED pattern
    # sheet — the one check that sees the actual drawing. Only an actual
    # concerns/rejected verdict holds; unavailable vision/raster degrades
    # to a recorded warning and never blocks an otherwise-valid pattern.
    if not sheet_presentation_required():
        report["sheet_presentation"] = {
            "pipeline_stage": 2, "called": False, "verdict": "skipped",
            "summary": "FITME_SHEET_PRESENTATION=0 \u2014 vision sheet review disabled",
            "ms": 0}
    elif report.get("published"):
        presentation = edna_sheet_presentation(folder, connector=edna_connector)
        report["sheet_presentation"] = presentation
        if presentation["verdict"] in ("concerns", "rejected"):
            _hold_for_sheet(report, presentation)
        elif presentation["verdict"] == "unavailable":
            section = report.setdefault("sections", {}).setdefault(
                "pattern_2d", {"faults": [], "warnings": []})
            section.setdefault("warnings", []).append({
                "role": "sheet_presentation",
                "check": "sheet_presentation_unavailable",
                "message": ("Pattern sheet presentation was not checked: "
                            f"{presentation.get('summary') or 'unavailable'}"),
                "guidance": ("Install/repair the vision backend (cairosvg + "
                             "libcairo, Edna analyze_image reachable) to enable "
                             "the sheet presentation check.")})
    else:
        report["sheet_presentation"] = {
            "pipeline_stage": 2, "called": False, "verdict": "skipped",
            "summary": "pattern already held; sheet presentation not requested",
            "ms": 0}
    # One gate vocabulary across the backend (P2): the fashion gate's
    # published/held maps onto the same GateVerdict as the stage gate.
    report["gate_verdict"] = (
        GateVerdict.VALIDATED.value if report.get("published")
        else GateVerdict.CONCERNS.value)
    if cache is not None:
        try:
            tmp = cache.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            tmp.replace(cache)
        except OSError:
            pass
    return bool(report["published"]), report


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.agent.fashion_designer",
                                description="Validate a 2D pattern (front/back pose + measurements) before publish.")
    p.add_argument("pattern", nargs="?", help="pattern-first.json to validate")
    p.add_argument("--folder", help="job folder holding pattern-first.json + measurements.json (default: the pattern's folder)")
    p.add_argument("--measurements", help="explicit body measurements.json (avatar format)")
    p.add_argument("--out", help="report path (default: <folder>/fashion_check.json)")
    p.add_argument("--no-write", action="store_true", help="print only, do not write the report file")
    p.add_argument("--probe", action="store_true", help="print the role table and ease ranges, then stop")
    a = p.parse_args(argv)
    if a.probe:
        print(json.dumps({"roles": ROLES, "ease_ranges_mm": EASE_RANGES_MM}, indent=1))
        return 0
    if not a.pattern and not a.folder:
        p.error("give a pattern-first.json or --folder, or --probe")
    try:
        folder = Path(a.folder) if a.folder else Path(a.pattern).resolve().parent
        doc = json.loads((folder / "pattern-first.json" if not a.pattern else Path(a.pattern)).read_text(encoding="utf-8"))
        body = None
        if a.measurements:
            body = body_measurements_mm({}, folder=Path(a.measurements).resolve().parent)
            # explicit file: parse it directly regardless of provenance
            data = json.loads(Path(a.measurements).read_text(encoding="utf-8"))
            meas = data.get("measurements", data)
            unit = ((data.get("units") or {}).get("length") or "cm")
            factor = {"mm": 1.0, "cm": 10.0, "m": 1000.0}.get(str(unit).lower(), 10.0)
            body = {k: float(v) * factor for k, v in meas.items() if isinstance(v, (int, float))}
        # Through the publish gate (no folder -> no cache write; the CLI
        # writes the report itself below): deterministic checks + Edna
        # stage-2 approval, exactly like the pipeline callers.
        report = publish_gate(doc, body_mm=body)[1]
    except (OSError, ValueError, json.JSONDecodeError) as e:
        print(f"the pattern was refused: {e}", file=sys.stderr)
        return 2
    except Exception as e:
        print(f"the fashion check broke: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if not a.no_write:
        out = Path(a.out) if a.out else folder / "fashion_check.json"
        try:
            out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError as e:
            print(f"warning: could not write {out}: {e}", file=sys.stderr)
    print(json.dumps({"outcome": report["outcome"], "published": report["published"],
                      "edna_approval": report.get("edna_approval"),
                      "sheet_presentation": report.get("sheet_presentation"),
                      "faults": report["faults"], "warnings": report["warnings"],
                      "measurement_table": report["measurement_table"]}, indent=1, ensure_ascii=False))
    return 0 if report["published"] else 3


if __name__ == "__main__":
    sys.exit(main())
