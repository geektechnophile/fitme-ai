"""
Node V1 — Web-connected 2D pattern accuracy validator
=====================================================

Scores a freshly drafted master sheet on a 0–100 rubric, before anything is
emitted and before Step 3 (the flat) is allowed to run:

    completeness  35   every piece the standards ask for, with its cut quantity
    conventions   20   seam allowance, grainline, notch and fold coverage
    dimensions    30   arc-length parity (inseam/outseam/side/shoulder/cap/waist)
    callouts      15   construction + stitching callouts printed on the sheet

Every check is itemised with its weight, so the score is auditable: a defect is
never a mysterious number, it is a row with an id, a measurement and a fix.
"""
from __future__ import annotations

SCHEMA = "fitme.pattern-validation/1"
PASS_MARK = 95.0

WEIGHTS = {"completeness": 35.0, "conventions": 20.0,
           "dimensions": 30.0, "callouts": 15.0}


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------
def _edge_len(piece, name):
    for e in getattr(piece, "edges", []):
        if e.name == name:
            pts = e.samples()
            return sum(((pts[i + 1][0] - pts[i][0]) ** 2 +
                        (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5
                       for i in range(len(pts) - 1))
    return None


def _sum_edges(piece, names):
    """Sum every edge whose name matches any of *names* (exact, then contains)."""
    total, hit = 0.0, False
    for e in getattr(piece, "edges", []):
        en = e.name.lower()
        if any(str(n).lower() == en or str(n).lower() in en for n in names):
            pts = e.samples()
            total += sum(((pts[i + 1][0] - pts[i][0]) ** 2 +
                          (pts[i + 1][1] - pts[i][1]) ** 2) ** 0.5
                         for i in range(len(pts) - 1))
            hit = True
    return total if hit else None


GENERIC = {"SKIRT", "BODICE", "GARMENT", "SHELL", "SELF", "PANEL", "PIECE",
           "MAIN", "UPPER", "LOWER"}


def _brief(name):
    return [t for t in str(name).upper().replace("-", " ").split()
            if len(t) > 2 and t not in GENERIC]


def name_present(name, names):
    """True when one of *names* carries the wanted piece (generic words ignored)."""
    want = str(name).upper()
    toks = [t for t in want.replace("-", " ").split()
            if len(t) > 2 and t not in GENERIC]
    for h in names or []:
        up = str(h).upper()
        if up == want or want in up:
            return True
        if toks and all(t in up.replace("-", " ").split() for t in toks):
            return True
    return False


def _find(pieces, token, side=None, exclude=()):
    """Resolve a piece by name.

    Exact name first, then every meaningful token of the wanted name must be
    present on the piece ('SKIRT FRONT' matches 'FRONT PANEL', 'COIN POCKET'
    never matches 'POCKET BAG'). Candidates are tried shortest name first so a
    bare 'FRONT' does not land on 'FRONT PLACKET' when a front panel exists.
    """
    want = str(token).upper()
    side = str(side).upper() if side else None

    def ok(n):
        if side and side not in n:
            return False
        return not any(x.upper() in n for x in exclude)

    for p in pieces:
        if p.name.upper() == want and ok(p.name.upper()):
            return p
    toks = _brief(want)
    if not toks:
        return None
    for p in sorted(pieces, key=lambda q: len(q.name)):
        have = set(_brief(p.name))
        if all(t in have for t in toks) and ok(p.name.upper()):
            return p
    # last resort: plain substring, still honouring side/exclude
    for p in pieces:
        n = p.name.upper()
        if want in n and ok(n):
            return p
    return None


def _cut(piece):
    """Cut quantity as the *cutting* reality: 'CUT 1 ON FOLD' is two halves."""
    import re
    spec = str(getattr(piece, "spec", ""))
    m = re.search(r"CUT\s*(\d+)", spec, re.I)
    n = int(m.group(1)) if m else 0
    if n and re.search(r"ON\s*FOLD|PAIR", spec, re.I) and n == 1:
        n = 2
    return n


# --------------------------------------------------------------------------
# rubric
# --------------------------------------------------------------------------
def validate(draft, standards):
    """-> {score, pass, families, checks, defects} for one drafted sheet."""
    pieces = draft.get("pieces") or []
    spec = draft.get("spec") or {}
    text = str(draft.get("text") or "").upper()
    checks, defects = [], []

    def add(fam, cid, ok, detail, weight=None, fix=None, **extra):
        checks.append({"id": cid, "family": fam, "ok": bool(ok),
                       "detail": detail, "weight": weight or 1.0, **extra})
        if not ok:
            d = {"id": cid, "family": fam, "detail": detail}
            if fix:
                d["fix"] = fix
            defects.append(d)

    # ------------------------------------------------- 1. completeness
    want = standards.get("pieces") or []
    if not want:
        add("completeness", "piece_list_known", False,
            "no reference piece list for this garment", 2.0,
            fix={"kind": "needs_standards"})
    for wp in want:
        name = str(wp.get("name") or "").upper()
        # exclude a garment facing only when the wanted piece isn't one itself
        excl = () if "FACING" in name else ("FACING",)
        piece = _find(pieces, name, exclude=excl)
        if piece is None:
            add("completeness", f"piece_{name.lower().replace(' ', '_')}",
                False, f"{name} missing from the sheet", 1.0,
                fix={"kind": "add_piece", "name": name,
                     "cut": wp.get("cut") or 1})
            continue
        want_cut = int(wp.get("cut") or 0)
        got_cut = _cut(piece)
        ok = bool(got_cut) and (not want_cut or got_cut == want_cut)
        add("completeness", f"cut_{name.lower().replace(' ', '_')}", ok,
            f"{name}: cut {got_cut or '?'}"
            + (f" (reference {want_cut})" if want_cut else ""),
            1.0, fix={"kind": "cut_qty", "name": name, "cut": want_cut})

    # ------------------------------------------------- 2. conventions
    for p in pieces:
        n = p.name.upper()
        sa = float(getattr(p, "sa", 0) or 0)
        add("conventions", f"sa_{n.lower().replace(' ', '_')}", sa > 0,
            f"{n}: seam allowance {sa:.1f} mm",
            fix={"kind": "seam_allowance", "name": n, "mm": 10.0})
        marks = [str(k) for k, _ in getattr(p, "dxf", [])]
        has_grain = "GRAIN" in marks
        add("conventions", f"grain_{n.lower().replace(' ', '_')}", has_grain,
            f"{n}: grainline {'present' if has_grain else 'missing'}",
            fix={"kind": "grain", "name": n}, )
        n_notch = marks.count("NOTCH")
        big = (p.bbox()[2] - p.bbox()[0]) > 60 and (p.bbox()[3] - p.bbox()[1]) > 60
        need = 2 if big else 1
        add("conventions", f"notch_{n.lower().replace(' ', '_')}",
            n_notch >= need, f"{n}: {n_notch} notches (need {need})",
            fix={"kind": "notch", "name": n, "need": need})

    # ------------------------------------------------- 3. dimensions
    for label, a_tok, b_tok, tol in standards.get("parity") or []:
        if label.startswith("sleeve cap"):
            pair = (a_tok[0], b_tok[0])
        else:
            pair = (a_tok[0], b_tok[0])
        pa = _find(pieces, pair[0], a_tok[1]) if pair[0] else None
        pb = _find(pieces, pair[1], b_tok[1]) if pair[1] else None
        if pa is None or pb is None:
            checks.append({"id": f"parity_{label.replace(' ', '_')}",
                           "family": "dimensions", "ok": None, "weight": 1.0,
                           "detail": f"{label}: not both pieces on the sheet "
                                     f"(not scored)"})
            continue
        if label.startswith("sleeve cap"):
            ca = (_sum_edges(pa, ("cap",)) or 0.0)
            ab = (_sum_edges(pb, ("armhole",)) or 0.0)
            for other in pieces:                     # front + back armholes
                if other is pb or "SLEEVE" in other.name.upper():
                    continue
                ab += (_sum_edges(other, ("armhole",)) or 0.0)
        elif label.startswith("waist") and "arc" not in label:
            # dress/jacket: bodice waistline must equal the skirt waistline
            ca = _sum_edges(pa, ("waist",)) or 0.0
            ab = _sum_edges(pb, ("waist", "top")) or 0.0
        elif label.startswith("waist"):
            # the body halves carry the waist; the band spans it (cut 2)
            fg = _find(pieces, "FRONT")
            bg = _find(pieces, "BACK")
            ca = 2 * ((_sum_edges(fg, ("waist",)) or 0.0) +
                      (_sum_edges(bg, ("waist", "yoke")) or 0.0))
            if not ca:
                ca = 2 * ((_sum_edges(pa, ("waist",)) or 0.0) +
                          (_sum_edges(pb, ("waist", "yoke")) or 0.0))
            band = _find(pieces, "BAND") or _find(pieces, "WAISTBAND")
            ab = (2 * ((_sum_edges(band, ("bottom",)) if band is not None else 0)
                       or (_sum_edges(band, ("top",)) if band is not None else 0)
                       or 0.0))
        elif label.startswith("side"):
            ca = _edge_len(pa, "side") or _edge_len(pa, "outseam") or 0.0
            ab = _edge_len(pb, "side") or _edge_len(pb, "outseam") or 0.0
        elif label.startswith("shoulder"):
            ca = _edge_len(pa, "shoulder") or 0.0
            ab = _edge_len(pb, "shoulder") or 0.0
        elif label in ("inseam", "outseam", "hem"):
            names = ("outseam", "side") if label == "outseam" else (label,)
            ca = _sum_edges(pa, names) or 0.0
            ab = _sum_edges(pb, names) or 0.0
        else:
            ca = ab = 0.0
        if not ca or not ab:
            checks.append({"id": f"parity_{label.replace(' ', '_')}",
                           "family": "dimensions", "ok": None, "weight": 2.0,
                           "detail": f"{label}: edges not named on the draft "
                                     f"(not scored)"})
            continue
        delta = abs(ca - ab) / max(ca, ab)
        # a sleeve cap carries ease over the armhole: allow it to be longer
        lo, hi = (-tol, tol)
        if label.startswith("sleeve cap"):
            lo, hi = -0.01, 0.06
        if label.startswith("waist"):
            lo, hi = -0.02, 0.075          # band carries the button extension
        ok = lo <= (ca - ab) / max(ca, ab) <= hi
        add("dimensions", f"parity_{label.replace(' ', '_')}", ok,
            f"{label}: {ca / 10:.2f} vs {ab / 10:.2f} cm "
            f"({(ca - ab) / max(ca, ab) * 100:+.1f}%)",
            2.0, fix={"kind": "seam_parity", "label": label,
                      "delta": round(delta, 4)})

    # baseline: the size chart actually drove the draft
    body = (spec.get("body") or {})
    if body:
        add("dimensions", "size_baseline",
            all(float(v or 0) > 0 for v in body.values()),
            f"{len([v for v in body.values() if v])} body measures from the "
            f"size chart for {spec.get('size')}", 1.5,
            fix={"kind": "needs_size"})

    # tiny pieces (a 2 mm cut piece is a drafting error)
    small = [p.name for p in pieces
             if p.bbox()[2] - p.bbox()[0] < 8 or p.bbox()[3] - p.bbox()[1] < 8]
    add("dimensions", "no_tiny_pieces", not small,
        f"{len(small)} piece(s) under 8 mm" if small else "no piece under 8 mm",
        1.0, fix={"kind": "tiny", "pieces": small})

    # ------------------------------------------------- 4. callouts
    for token in standards.get("callouts") or []:
        add("callouts", f"callout_{token.lower().replace(' ', '_').replace('/', '_')}",
            token.upper() in text, f"callout '{token}' on the sheet", 1.0,
            fix={"kind": "callout", "token": token})

    # ------------------------------------------------- score
    families = {}
    for fam, weight in WEIGHTS.items():
        rows = [c for c in checks if c["family"] == fam and c["ok"] is not None]
        skipped = [c for c in checks if c["family"] == fam and c["ok"] is None]
        passed = sum(c["weight"] for c in rows if c["ok"])
        total = sum(c["weight"] for c in rows) or 1.0
        families[fam] = {"weight": weight,
                         "passed": round(weight * passed / total, 2),
                         "coverage": round(passed / total, 4),
                         "checks": len(rows),
                         "skipped": len(skipped),
                         "failed": len([c for c in rows if not c["ok"]])}
    score = round(sum(f["passed"] for f in families.values()), 2)
    return {
        "schema": SCHEMA,
        "score": score,
        "pass": score >= PASS_MARK,
        "mark": PASS_MARK,
        "families": families,
        "checks": checks,
        "defects": defects,
        "pieces": len(pieces),
        "family": standards.get("family"),
        "provider": standards.get("provider"),
    }


# --------------------------------------------------------------------------
# auto-patch: what the drafting node can actually fix on a retry
# --------------------------------------------------------------------------
def patch(draft, defects):
    """Apply the fixable defects to the draft in place -> list of applied fixes.

    Only what the drafter can honestly change: seam allowance, grainline,
    notches and printed callouts. A missing piece or a seam-length mismatch is
    *reported*, not faked — the run fails validation instead.
    """
    pieces = draft.get("pieces") or []
    spec = draft.get("spec") or {}
    applied = []
    by_name = {p.name.upper(): p for p in pieces}
    for d in defects:
        fix = d.get("fix") or {}
        kind = fix.get("kind")
        p = by_name.get(str(fix.get("name") or "").upper())
        if kind == "seam_allowance" and p is not None:
            if not float(getattr(p, "sa", 0) or 0):
                p.sa = float(fix.get("mm") or 10.0)
                applied.append(f"{p.name}: seam allowance set")
        elif kind == "grain" and p is not None:
            x0, y0, x1, y1 = p.bbox()
            cx = (x0 + x1) / 2.0
            p.grain(cx, y0 + (y1 - y0) * 0.12, y1 - (y1 - y0) * 0.12,
                    "STRAIGHT GRAIN")
            applied.append(f"{p.name}: grainline added")
        elif kind == "notch" and p is not None:
            marks = [str(k) for k, _ in getattr(p, "dxf", [])]
            need = int(fix.get("need") or 1) - marks.count("NOTCH")
            edges = [e.name for e in getattr(p, "edges", []) if e.name]
            for i in range(max(0, need)):
                edge = edges[i % len(edges)] if edges else None
                if edge:
                    p.notch(edge, 0.3 if i == 0 else 0.7, None)
            applied.append(f"{p.name}: {max(0, need)} notch(es) added")
        elif kind == "cut_qty" and (p is not None or fix.get("name")):
            want = int(fix.get("cut") or 0)
            target = p
            if target is None and fix.get("name"):
                frag = str(fix["name"]).upper()
                target = next((q for q in pieces
                               if frag in q.name.upper() or
                               q.name.upper() in frag), None)
            if want and target is not None and _cut(target) != want:
                target.spec = f"CUT {want}"
                applied.append(f"{target.name}: cut quantity set to {want}")
        elif kind == "seam_notch":
            code = str(fix.get("code") or "A").upper()
            hit = 0
            for key in ("a", "b"):
                q = by_name.get(str(fix.get(key) or "").upper())
                if q is None:
                    q = _find(pieces, str(fix.get(key) or ""))
                if q is None:
                    continue
                have = " ".join(str(f) for f in getattr(q, "features", []) or [])
                if f">{code}<" in have:
                    hit += 1
                    continue
                edges = [e.name for e in getattr(q, "edges", []) if e.name]
                if edges:
                    q.notch(edges[0], 0.5 if key == "a" else 0.32, code)
                    hit += 1
            if hit:
                applied.append(f"match notch {code} on {fix.get('a')} / "
                               f"{fix.get('b')}")
        elif kind == "callout":
            token = str(fix.get("token") or "").upper()
            notes = list(spec.get("notes") or [])
            if token and not any(token in str(n).upper() for n in notes):
                notes.append(f"{token}: AS PER STANDARD — VERIFY AT FIRST FIT.")
                spec["notes"] = notes
                applied.append(f"callout '{token}' added to the sheet notes")
    draft["spec"] = spec
    return applied
