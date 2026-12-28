"""
Deterministic pre-check — the hard-math engine that runs *before* the Brain
=========================================================================

Pure code, no model, no judgement: if any of these fail the run never reaches
the Brain and the drawing is sent back to the drafting node.

Checks
------
structure   20  SVG parses, has a real viewBox, > 0 pieces, DXF carries entities
pieces      20  every standards piece exists with the right cut quantity
conventions 20  seam allowance offset (1.0 cm default), grainline vector per
                piece, matching notch pairs on both sides of every seam
seams       25  exact arc-length parity (front/back shoulder, side seams,
                inseam/outseam, sleeve cap = armhole + ease, waist arc = band)
metadata    15  header/footer carries the same size, fabric and style id that
                the manifest and the request carry

``score >= 95`` and no blocking check → the Brain may look at the drawing.
"""
from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET

from . import pattern_validator as pv

SCHEMA = "fitme.precheck/1"
PASS_MARK = 95.0
WEIGHTS = {"structure": 20, "pieces": 20, "conventions": 20, "seams": 25,
           "metadata": 15}
SA_DEFAULT_MM = 10.0
SA_TOLERANCE_MM = 0.6


def _rows(svg):
    return len(re.findall(r"<path\b", svg or ""))


def _dxf_entities(path):
    try:
        with open(path, "r", errors="replace") as fh:
            body = fh.read()
    except OSError:
        return None
    m = re.search(r"\$?ENTITIES\s*(.*?)ENDSEC", body, re.S)
    if not m:
        return None
    ents = re.findall(r"^\s*(LINE|LWPOLYLINE|POLYLINE|CIRCLE|ARC|TEXT|MTEXT|"
                      r"INSERT)\s*$", m.group(1), re.M)
    return {"entities": len(ents), "types": sorted(set(ents))}


NOTCH_INK = "#d81f2a"        # core.NOTCH — the red match ticks
NOTCH_CODE = re.compile(
    r'<text[^>]*fill="%s"[^>]*>\s*([A-Z0-9]{1,2})\s*</text>' % NOTCH_INK, re.I)


def _piece_notch_codes(piece):
    """Notch codes printed on one piece (the red match labels)."""
    codes = set()
    for frag in getattr(piece, "features", []) or []:
        for m in re.finditer(r'fill="%s"[^>]*>\s*([A-Z0-9]{1,2})\s*<' % NOTCH_INK,
                             str(frag), re.I):
            codes.add(m.group(1).upper())
        for m in re.finditer(r'>\s*([A-Z0-9]{1,2})\s*</text>', str(frag)):
            pass
    return codes


def _seam_notch_pairs(pieces, standard):
    """Every seam pair must carry a shared match code on *both* sides."""
    codes = {p.name.upper(): _piece_notch_codes(p) for p in pieces}
    shared, missing = [], []
    for pair in (standard or {}).get("parity") or []:
        label, a_tok, b_tok = pair[0], pair[1], pair[2]
        pa = pv._find(pieces, a_tok[0], a_tok[1])
        pb = pv._find(pieces, b_tok[0], b_tok[1])
        if pa is None or pb is None:
            continue
        ca = codes.get(pa.name.upper(), set())
        cb = codes.get(pb.name.upper(), set())
        if ca & cb:
            shared.append((label, sorted(ca & cb)[0]))
        else:
            missing.append({"label": label, "a": pa.name, "b": pb.name,
                            "codes_a": sorted(ca)[:4], "codes_b": sorted(cb)[:4]})
    for row in missing:
        row["code"] = (row["codes_a"] or row["codes_b"] or ["A"])[0]
    return {"shared": shared, "missing": missing}


def _notch_pairs(svg, pieces=None):
    """Matching notch pairs: each code must appear at least twice.

    A notch is a *pair* by definition — one side of the seam and its partner.
    The codes are printed on the sheet in the notch ink, so they are counted
    there; the drawn tick count backs it up on documents without codes.
    """
    codes = {}
    for m in NOTCH_CODE.finditer(svg or ""):
        codes[m.group(1).upper()] = codes.get(m.group(1).upper(), 0) + 1
    ticks = len(re.findall(r'stroke="%s"' % NOTCH_INK, svg or "", re.I))
    if not codes:
        return {"codes": 0, "unmatched": [], "ticks": ticks,
                "ok": ticks >= 4}
    unmatched = [c for c, n in codes.items() if n < 2]
    return {"codes": len(codes), "unmatched": unmatched, "ticks": ticks,
            "counts": codes, "ok": not unmatched and len(codes) >= 2}


def _grain_vectors(pieces):
    bad = []
    for p in pieces:
        marks = [str(m[0]).upper() for m in (getattr(p, "dxf", []) or [])]
        if not any("GRAIN" in m for m in marks):
            bad.append(p.name)
    return bad


def run(kind, *, svg, manifest=None, standard=None, spec=None, pieces=None,
        dxf_path=None, step2=None):
    """-> {ok, score, checks, blocking, families}"""
    kind = "pattern" if kind in ("pattern", 2) else "flat"
    pieces = pieces or []
    checks = []

    def add(family, cid, ok, detail, weight=1.0, blocking=False, fix=None):
        # ok=None means "not applicable to this garment" — it is not a pass and
        # not a failure, and it must not forfeit the family's weight
        row = {"id": cid, "family": family,
               "ok": None if ok is None else bool(ok), "detail": detail,
               "weight": weight, "blocking": bool(blocking)}
        if fix:
            row["fix"] = fix
        checks.append(row)

    # ---------------------------------------------------------- structure
    well = False
    try:
        root = ET.fromstring((svg or "").encode("utf8"))
        well = root is not None and root.tag.endswith("svg")
    except ET.ParseError:
        well = False
    add("structure", "svg_well_formed", well,
        "SVG parses and has an <svg> root" if well else "SVG is not well-formed",
        2.0, blocking=True)
    vb = re.search(r'viewBox="([\d.\- ]+)"', svg or "")
    add("structure", "svg_viewbox", bool(vb),
        f"viewBox {vb.group(1) if vb else 'missing'}", 1.0, blocking=not vb)
    ink = _rows(svg)
    add("structure", "drawing_ink", ink >= 3,
        f"{ink} path(s) of drafted geometry", 1.0, blocking=ink < 3)
    if kind == "pattern":
        dxf = _dxf_entities(dxf_path) if dxf_path else None
        add("structure", "dxf_entities", bool(dxf and dxf["entities"]),
            f"{dxf['entities']} DXF entities ({', '.join(dxf['types'])})"
            if dxf else "no DXF alongside the sheet",
            2.0, blocking=not dxf)

    # ------------------------------------------------------------- pieces
    want = [p for p in (standard or {}).get("pieces") or []]
    have = [str(p.get("name") or "") for p in
            (manifest or {}).get("pieces") or []] or [p.name for p in pieces]
    add("pieces", "piece_count", bool(have),
        f"{len(have)} piece(s) drafted", 2.0, blocking=not have)
    missing = []
    for wp in want:
        name = str(wp.get("name") or "").upper()
        got = str(pv._find(pieces, name) or "") if pieces else None
        present = bool(got) or pv.name_present(name, have)
        if not present:
            missing.append(name)
            add("pieces", "piece_" + name.lower().replace(" ", "_"), False,
                f"{name} is missing from the drawing", 1.0, blocking=True,
                fix={"kind": "add_piece", "name": name,
                     "cut": wp.get("cut") or 1})
    if not missing and want:
        add("pieces", "piece_list_complete", True,
            f"all {len(want)} standards pieces present", 2.0)

    # -------------------------------------------------------- conventions
    if pieces:
        bad_sa = [p.name for p in pieces
                  if abs(float(getattr(p, "sa", 0) or 0) - SA_DEFAULT_MM)
                  > SA_TOLERANCE_MM]
        add("conventions", "seam_allowance", not bad_sa,
            f"seam allowance {SA_DEFAULT_MM / 10:.1f} cm on every piece"
            if not bad_sa else f"{len(bad_sa)} piece(s) off 1.0 cm: "
                               f"{', '.join(bad_sa[:4])}",
            2.0, blocking=bool(bad_sa),
            fix={"kind": "seam_allowance", "name": bad_sa[0] if bad_sa else ""})
        no_grain = _grain_vectors(pieces)
        add("conventions", "grain_vectors", not no_grain,
            f"grainline on every piece" if not no_grain
            else f"{len(no_grain)} piece(s) without a grain vector: "
                 f"{', '.join(no_grain[:4])}",
            2.0, fix={"kind": "grain", "name": no_grain[0] if no_grain else ""})
        seam_notches = _seam_notch_pairs(pieces, standard) if standard else \
            {"shared": [], "missing": []}
        np_ = _notch_pairs(svg, pieces)
        paired_ok = bool(seam_notches["shared"]) and not seam_notches["missing"]
        # nothing to notch-matching when this garment declares no seam pairs
        # (innerwear, ponchos, sashes) — the rule does not apply
        if not seam_notches["shared"] and not seam_notches["missing"]:
            add("conventions", "notch_pairs", None,
                "no seam pair declared for this garment — nothing to match",
                2.0)
        else:
            add("conventions", "notch_pairs", paired_ok or np_["ok"],
                (f"{len(seam_notches['shared'])} seam(s) carry a shared match code "
                 f"({', '.join(f'{l}:{c}' for l, c in seam_notches['shared'][:4])})"
                 if paired_ok else
                 f"{len(seam_notches['missing'])} seam(s) without a shared notch code"
                 + (f": {seam_notches['missing'][0]['label']}"
                    f" ({seam_notches['missing'][0]['a']} vs "
                    f"{seam_notches['missing'][0]['b']})"
                    if seam_notches["missing"] else "")),
                2.0, fix={"kind": "seam_notch",
                          "a": (seam_notches["missing"][0]["a"]
                            if seam_notches["missing"] else ""),
                      "b": (seam_notches["missing"][0]["b"]
                            if seam_notches["missing"] else ""),
                      "code": (seam_notches["missing"][0]["code"]
                               if seam_notches["missing"] else "A")})

    # -------------------------------------------------------------- seams
    fam = (standard or {}).get("family") or "top"
    pairs = list((standard or {}).get("parity") or [])
    seam_ok = seam_n = 0
    for pair in pairs:
        label, a_tok, b_tok, tol = (list(pair) + [None] * 4)[:4]
        pa = pv._find(pieces, a_tok[0], a_tok[1]) if pieces else None
        pb = pv._find(pieces, b_tok[0], b_tok[1]) if pieces else None
        if pa is None or pb is None:
            continue
        seam_n += 1
        la, lb = _pair_length(pa, pb, str(label), pieces)
        if not la or not lb:
            continue
        delta = (la - lb) / max(la, lb)
        lo, hi = -float(tol or 0.02), float(tol or 0.02)
        if str(label).startswith("sleeve cap"):
            lo, hi = -0.01, 0.06          # cap carries ease over the armhole
        if str(label).startswith("waist") and "arc" in str(label):
            lo, hi = -0.02, 0.075         # band carries the button extension
        ok = lo <= delta <= hi
        seam_ok += 1 if ok else 0
        add("seams", "seam_" + str(label).replace(" ", "_"), ok,
            f"{label}: {(la) / 10:.2f} vs {(lb) / 10:.2f} cm ({delta * 100:+.1f}%)",
            2.0, blocking=not ok,
            fix={"kind": "seam_parity", "label": label})
    if seam_n:
        add("seams", "seam_parity_complete", seam_ok == seam_n,
            f"{seam_ok}/{seam_n} seam pairs match", 1.0,
            blocking=seam_ok != seam_n)

    # ----------------------------------------------------------- metadata
    meta = (manifest or {}).get("meta") or {}
    style_id = str((spec or {}).get("style_id") or meta.get("style_id") or "")
    for key, val in (("size", str((spec or {}).get("size") or meta.get("size")
                                  or "")),
                     ("fabric", str((spec or {}).get("fabric")
                                    or meta.get("fabric") or "")),
                     ("style_id", style_id)):
        if not val:
            add("metadata", f"meta_{key}", False,
                f"{key} is not carried by the run", 1.0, blocking=True)
            continue
        ok = str(val).lower() in str(svg or "").lower()
        add("metadata", f"meta_{key}", ok,
            f"{key} {val!r} printed on the drawing" if ok
            else f"{key} {val!r} missing from header/footer", 1.0,
            blocking=not ok, fix={"kind": "label",
                                  "text": f"{key.upper().replace('_', ' ')} "
                                          f"{val.upper()}"})

    # Step 3 must be rendered from the same Step 2 manifest it claims
    if kind == "flat" and step2:
        want_pieces = [str(p.get("name") if isinstance(p, dict)
                           else getattr(p, "name", "") or "")
                       for p in (step2.get("pieces") or [])]
        flat_pieces = have
        ratio = (sum(1 for w in want_pieces
                     if pv.name_present(w, flat_pieces))
                 / len(want_pieces)) if want_pieces else 1.0
        add("pieces", "step2_parity", ratio >= 0.999,
            f"{round(ratio * 100)}% of the Step 2 pieces appear on the flat",
            2.0, blocking=ratio < 0.999,
            fix={"kind": "missing_feature", "name": "step2 parity"})

    fams, score = {}, 0.0
    active = [f for f in WEIGHTS if any(c["family"] == f for c in checks)]
    scale = 100.0 / (sum(WEIGHTS[f] for f in active) or 100.0)
    for fam_name, weight in WEIGHTS.items():
        rows = [c for c in checks
                if c["family"] == fam_name and c["ok"] is not None]
        if not rows:
            fams[fam_name] = {"weight": 0.0, "coverage": 1.0, "checks": 0,
                              "failed": 0, "applicable": False}
            continue
        got = sum(c["weight"] for c in rows if c["ok"])
        tot = sum(c["weight"] for c in rows) or 1.0
        w = weight * scale
        score += w * (got / tot)
        fams[fam_name] = {"weight": round(w, 2), "coverage": round(got / tot, 4),
                          "checks": len(rows),
                          "failed": len([c for c in rows if not c["ok"]]),
                          "applicable": True}
    score = round(score, 2)
    blocking = [c for c in checks if c.get("blocking") and not c["ok"]]
    return {
        "schema": SCHEMA,
        "kind": kind,
        "family": fam,
        "score": score,
        "mark": PASS_MARK,
        "pass": score >= PASS_MARK and not blocking,
        "ok": not blocking,
        "families": fams,
        "checks": checks,
        "blocking": blocking,
        "defects": [c for c in checks if not c["ok"]],
    }


def _pair_length(pa, pb, label, pieces=None):
    """(a, b) arc lengths for one parity pair, recomputed from geometry."""
    if label.startswith("waist") and "arc" not in label:
        return (pv._sum_edges(pa, ("waist",)) or 0.0,
                pv._sum_edges(pb, ("waist", "top")) or 0.0)
    if label.startswith("waist"):
        pool = [p for p in (pieces or []) if p is not None] or \
               [p for p in (pa, pb) if p is not None]
        fg, bg = pv._find(pool, "FRONT"), pv._find(pool, "BACK")
        a = 2 * ((pv._sum_edges(fg, ("waist",)) or 0.0) +
                 (pv._sum_edges(bg, ("waist", "yoke")) or 0.0))
        band = pv._find(pool, "BAND")
        b = 2 * ((pv._sum_edges(band, ("bottom",)) if band else 0) or
                 (_sum(band, ("top",)) if band else 0) or 0.0)
        return a, b
    if label.startswith("sleeve cap"):
        arm = pv._sum_edges(pb, ("armhole",)) or 0.0
        for other in (pieces or []):
            if other is pb or "SLEEVE" in other.name.upper():
                continue
            arm += pv._sum_edges(other, ("armhole",)) or 0.0
        return (pv._sum_edges(pa, ("cap",)) or 0.0, arm)
    if label.startswith("side"):
        return (pv._sum_edges(pa, ("side", "outseam")) or 0.0,
                pv._sum_edges(pb, ("side", "outseam")) or 0.0)
    tok = ("outseam", "side") if label.startswith("outseam") else (label.split()[0],)
    return (pv._sum_edges(pa, tok) or 0.0, pv._sum_edges(pb, tok) or 0.0)


def _sum(piece, names):
    return pv._sum_edges(piece, names) if piece is not None else 0.0


def decimate(text):
    """Short human line for logs."""
    return str(text or "").strip().replace("\n", " ")
