"""
Node 4b — Fact Verification
===========================

The critic asks *is the checklist satisfied*.  This node asks a harder
question: **is every number we claim actually in the drawing, and is every
number we drew actually sourced?**  It measures the finished layer graph in
millimetres and reconciles it against the facts that produced it:

    creation facts   body measurements came from the size chart, not invented
    piece facts      every piece has a name and a cut quantity
    dimensions       a stated cm value == the drawn bbox, within tolerance
    counts           belt loops 7, back pockets 2, buttons 2 x 2, vents 2 ...
    construction     the layer the fact implies actually exists (fly, yoke...)
    provenance       every researched number carries its source

A fact that the drawing has no measurable counterpart for is reported as
*unverifiable* and is **excluded** from the accuracy — it is never counted as a
pass.  A run only counts as complete when

    critic score  >= 0.95      (the checklist)
    accuracy      >= 0.95      (the facts, this node)
    verifiable    >= MIN_FACTS (a run with two facts to check proves nothing)

so a garment whose drawing disagrees with its own measurements cannot be
declared finished, however clean the checklist looks.
"""
from __future__ import annotations

MARK = 0.95                     # accuracy required to declare a run complete
DIM_TOL = 0.06                  # ±6 % on a drawn dimension
MIN_MM = 3.0                    # ...or 3 mm, whichever is larger
MIN_FACTS = 3                   # a run needs this many measurable facts

SOURCE_TAG = "web_research_baseline"


# --------------------------------------------------------------------------
# layer helpers
# --------------------------------------------------------------------------
def _maps(views):
    by_id, by_kind = {}, {}
    for v in views:
        for l in (v or {}).get("layers", []):
            by_id[l["id"]] = l
            by_kind.setdefault(l["kind"], []).append(l)
    return by_id, by_kind


def _one(by_id, name, prefer=("back", "front")):
    """The layer for *name* from a single view (both views draw the same cut)."""
    for v in prefer:
        lid = f"{v}.{name}"
        if lid in by_id:
            return [by_id[lid]]
    return _sel(by_id, name)


def _sel(by_id, *suffixes):
    """Layers whose id ends with one of *suffixes* ('front.belt_loops', ...).

    Scoping by id keeps counts honest: a shirt's drafted hardware and its
    researched buttons live in different layers and must not be summed.
    """
    return [l for lid, l in by_id.items()
            if any(lid == s or lid.endswith("." + s) for s in suffixes)]


def _size(layer):
    b = (layer or {}).get("bbox")
    if not b:
        return None
    return (abs(b[2] - b[0]), abs(b[3] - b[1]))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _flat(v):
    """`28.5` or `[10.0, 7.8]` -> the value the drafter actually used."""
    if isinstance(v, (list, tuple)):
        vals = [_num(x) for x in v]
        vals = [x for x in vals if x is not None]
        return max(vals) if vals else None
    return _num(v)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def check(views, man, spec=None):
    """-> verification document for one rendered run."""
    man = man or {}
    spec = spec or {}
    feats = man.get("features") or {}
    details = man.get("researched_details") or {}
    by_id, by_kind = _maps(views)
    rows, unverifiable = [], []

    def add(fid, kind, ok, detail, expected=None, measured=None, unit="mm",
            layer=None, tol=None):
        rows.append({"id": fid, "kind": kind, "ok": bool(ok),
                     "detail": detail, "expected": expected,
                     "measured": None if measured is None else round(measured, 2),
                     "unit": unit, "layer": layer,
                     "tol": None if tol is None else round(tol, 2)})

    def skip(fid, kind, why):
        unverifiable.append({"id": fid, "kind": kind, "why": why})

    def dim(fid, cm_value, layer_id, axis, label, scale=10.0):
        """A stated cm fact vs the drawn bbox of its layer."""
        want = _flat(cm_value)
        if want is None:
            skip(fid, "dimension", f"no {label} value in the manifest")
            return
        want *= scale
        got = _size(by_id.get(layer_id))
        if got is None:
            skip(fid, "dimension", f"{layer_id} has no measurable bbox")
            return
        got = got[1] if axis == "h" else got[0]
        tol = max(MIN_MM, want * DIM_TOL)
        add(fid, "dimension", abs(got - want) <= tol,
            f"{label} {round(want, 1)} mm vs drawn {round(got, 1)} mm"
            f" (±{round(tol, 1)} mm)", round(want, 1), got, layer=layer_id,
            tol=tol)

    def count(fid, want, got, label, layer=None):
        want, got = int(want or 0), int(got or 0)
        if not want:
            skip(fid, "count", f"no {label} count in the manifest")
            return
        add(fid, "count", want == got,
            f"{label}: manifest {want}, drawing {got}", want, got, unit="pc",
            layer=layer, tol=0)

    def lcount(fid, want, layers, label, divisor=1):
        got = sum(int(l.get("count") or 0) for l in layers)
        count(fid, want, got / max(1, divisor), label,
              layer=(layers or [{}])[0].get("id"))

    def present(fid, kind, ok, detail, layer=None):
        add(fid, "construction", ok, detail, None, None, unit="", layer=layer)

    # ---------------------------------------------------------------- A. the
    # body measurements the drafter used must come from the size chart.
    body = spec.get("body") or {}
    try:
        from .. import measure
        chart = measure.chart(spec.get("audience") or "men",
                              spec.get("size") or "M") or {}
    except Exception:                                   # noqa: BLE001
        chart = {}
    for key in ("chest", "waist", "hip", "shoulder", "inseam", "length"):
        if key not in body:
            continue
        got, want = _num(body.get(key)), _num(chart.get(key))
        if want is None:
            skip(f"baseline_{key}", "baseline", f"{key} not in the size chart")
            continue
        add(f"baseline_{key}", "baseline", got is not None and
            abs(got - want) < 0.01,
            f"body {key} {got} == size chart {want} (mm)", want, got,
            unit="mm", tol=0)

    # ------------------------------------------------------- B. piece facts
    pieces = man.get("pieces") or []
    named = [p for p in pieces if str(p.get("name") or "").strip()]
    cut = [p for p in pieces if int(p.get("cut") or 0) > 0]
    add("pieces_named", "piece", bool(pieces) and len(named) == len(pieces),
        f"{len(named)}/{len(pieces)} pieces carry a name",
        len(pieces), len(named), unit="pc")
    add("pieces_cut_qty", "piece", bool(pieces) and len(cut) == len(pieces),
        f"{len(cut)}/{len(pieces)} pieces carry a cut quantity",
        len(pieces), len(cut), unit="pc")
    if man.get("piece_count"):
        add("piece_count", "piece",
            int(man["piece_count"]) == len(pieces),
            f"manifest says {man['piece_count']}, list holds {len(pieces)}",
            int(man["piece_count"]), len(pieces), unit="pc")

    # ------------------------------------------------ C. stated dimensions
    wb = features = feats
    wb_size = _size(by_id.get("back.waistband")) or _size(by_id.get("front.waistband"))
    wb_cm = wb.get("waistband_cm")
    if wb_cm and wb_size:
        want = _flat((wb_cm[1] if isinstance(wb_cm, (list, tuple)) else wb_cm))
        if want:
            want *= 10.0
            tol = max(MIN_MM, want * DIM_TOL)
            add("waistband_height", "dimension", abs(wb_size[1] - want) <= tol,
                f"waistband height {round(want, 1)} mm vs drawn "
                f"{round(wb_size[1], 1)} mm (±{round(tol, 1)} mm)",
                round(want, 1), wb_size[1], layer="back.waistband", tol=tol)
    else:
        skip("waistband_height", "dimension", "no waistband on the draft")

    if feats.get("coin_pocket_cm") and by_id.get("front.coin_pocket"):
        cp = feats["coin_pocket_cm"]
        got = _size(by_id["front.coin_pocket"])
        for axis, want_cm in (("w", cp[0] if len(cp) > 0 else None),
                              ("h", cp[1] if len(cp) > 1 else None)):
            want = _num(want_cm)
            if not want or not got:
                continue
            want *= 10.0
            got_mm = got[0] if axis == "w" else got[1]
            tol = max(MIN_MM, want * DIM_TOL)
            add(f"coin_pocket_{axis}", "dimension",
                abs(got_mm - want) <= tol,
                f"coin pocket {axis} {round(want, 1)} mm vs drawn "
                f"{round(got_mm, 1)} mm (±{round(tol, 1)} mm)",
                round(want, 1), got_mm, layer="front.coin_pocket", tol=tol)

    if feats.get("back_pocket_cm") and by_id.get("back.pockets"):
        bp = feats["back_pocket_cm"]
        got = _size(by_id["back.pockets"])
        for axis, want_cm in (("w", bp[0] if len(bp) > 0 else None),
                              ("h", bp[1] if len(bp) > 1 else None)):
            want = _num(want_cm)
            if not want or not got:
                continue
            want *= 10.0
            got_mm = got[0] if axis == "w" else got[1]
            tol = max(MIN_MM, want * DIM_TOL)
            add(f"back_pocket_{axis}", "dimension",
                abs(got_mm - want) <= tol,
                f"back pocket {axis} {round(want, 1)} mm vs drawn "
                f"{round(got_mm, 1)} mm (±{round(tol, 1)} mm)",
                round(want, 1), got_mm, layer="back.pockets", tol=tol)

    # a researched yoke is its own layer; the draft's own yoke is measured
    # against the drafted drop, never against the researched one
    res_yoke = ("back.researched_yoke" if "back.researched_yoke" in by_id
                else "front.researched_yoke"
                if "front.researched_yoke" in by_id else None)
    if details.get("yoke_drop_cm") and res_yoke:
        dim("yoke_drop", details["yoke_drop_cm"], res_yoke, "h",
            "researched yoke drop")
    elif feats.get("yoke_drop_cm"):
        dim("yoke_drop", feats["yoke_drop_cm"], "back.yoke", "h", "yoke drop")
    elif details.get("yoke_drop_cm"):
        dim("yoke_drop", details["yoke_drop_cm"], "back.yoke", "h",
            "yoke drop")

    # ------------------------------------- D. researched dimensions & counts
    for key, lid, axis, label in (
            ("side_slit_length_cm", "front.researched_slits", "h",
             "side slit length"),
            ("side_slit_length_cm", "back.researched_slits", "h",
             "side slit length (back)"),
            ("placket_length_cm", "front.researched_hardware", "h",
             "placket length"),
            ("overlap_width_cm", "front.researched_overlap", "w",
             "front overlap"),
            ("collar_width_cm", "front.researched_collar", "w",
             "collar width")):
        if details.get(key) is None:
            continue
        dim(key + "@" + lid, details[key], lid, axis, label)

    btn = details.get("buttons") or {}
    if btn:
        lcount("researched_buttons", btn.get("count"),
               _one(by_id, "researched_hardware", ("front",)), "buttons")
    if details.get("cuff_buttons"):
        # cuff buttons are drawn by the sleeve block, not by node 0, so the
        # fact has no researched layer to measure -- say so instead of passing
        skip("researched_cuff_buttons", "count",
             f"{details['cuff_buttons']} per cuff: drawn by the sleeve block,"
             " not a researched layer")
    pockets = details.get("pockets") or []
    if pockets:
        lcount("researched_pockets",
               sum(int(p.get("count") or 1) for p in pockets),
               _one(by_id, "researched_pockets", ("front",)), "pockets")
    for key, layer, prefer in (("vents", "vents", ("back", "front")),
                               ("darts", "darts", ("back", "front")),
                               ("pleats", "pleats", ("back", "front")),
                               ("side_slits", "slits", ("front", "back"))):
        if details.get(key):
            lcount("researched_" + key, details[key],
                   _one(by_id, "researched_" + layer, prefer), key)

    # ------------------------------- D2. cut quantities vs sleeves/collar drawn
    # A cut quantity is a *pattern* fact, not always a drawn count: two sleeves
    # are both visible, but a two-piece collar reads as one collar on the flat.
    # So sleeves are counted, a collar is only required to be present.
    sleeve_cut = sum(int(p.get("cut") or 0) for p in pieces
                     if "SLEEVE" in str(p.get("name") or "").upper())
    sleeve_layers = [by_id[k] for k in ("front.sleeves", "back.sleeves")
                     if k in by_id][:1]
    if sleeve_cut:
        # one cut quantity shows up in both elevations: read a single view
        lcount("sleeves_drawn", sleeve_cut, sleeve_layers,
               "sleeves cut vs drawn")
    elif not sleeve_layers:
        skip("sleeves_drawn", "count", "no sleeve cut on the sheet")

    collar_cut = sum(int(p.get("cut") or 0) for p in pieces
                     if "COLLAR" in str(p.get("name") or "").upper())
    collar_layer = by_id.get("front.collar") or by_id.get("back.collar")
    if collar_cut:
        present("collar_drawn", "collar", bool(collar_layer),
                f"collar cut {collar_cut}x, collar drawn", "front.collar")
    elif not collar_layer:
        skip("collar_drawn", "count", "no collar cut on the sheet")

    # ------------------------------------------------- E. construction cues
    if feats.get("fly_j_stitch"):
        present("fly_drawn", "fly", bool(by_kind.get("fly")),
                "fly J-stitch layer drawn", "front.fly")
    if feats.get("cb_seam"):
        present("cb_seam_drawn", "cb_seam", bool(by_kind.get("cb_seam")),
                "centre-back seam drawn", "back.cb_seam")
    if feats.get("coin_pocket"):
        present("coin_pocket_drawn", "coin_pocket",
                bool(by_kind.get("coin_pocket")), "coin pocket drawn",
                "front.coin_pocket")
    if feats.get("back_yoke") or details.get("back_yoke"):
        present("yoke_drawn", "yoke", bool(by_kind.get("yoke")),
                "back yoke drawn", "back.yoke")
    if feats.get("hem_twin_needle"):
        rows_ = _sel(by_id, "hem_stitch") or []
        n = max([int(l.get("count") or 0) for l in rows_] or [0])
        present("hem_twin_needle_rows", "hem_stitch", n >= 2,
                f"{n} hem stitch row(s)", "front.hem_stitch")
    if feats.get("rivets"):
        n = sum(int(l.get("count") or 0) for l in _sel(by_id, "rivets"))
        present("rivets_drawn", "rivets", n >= 2, f"{n} rivets", "front.rivets")
    if feats.get("belt_loops"):
        lcount("belt_loop_count", feats["belt_loops"],
               _sel(by_id, "belt_loops"), "belt loops")
    if feats.get("back_pockets"):
        lcount("back_pocket_count", feats["back_pockets"],
               _sel(by_id, "back.pockets"), "back pockets")

    # ------------------------------------------------------ F. provenance
    res = man.get("research") or {}
    filled = res.get("filled") or {}
    for key, fact in filled.items():
        src = (fact or {}).get("source")
        url = (fact or {}).get("url")
        ok = src in (SOURCE_TAG, "local_profile") and \
            (src != SOURCE_TAG or bool(url))
        add(f"source_{key}", "provenance", ok,
            f"{key}={fact.get('value')} tagged {src}"
            + (f" · {url}" if url else ""), src, None, unit="")
    if details:
        add("research_details_sourced", "provenance",
            bool(res.get("sources")),
            f"{len(details)} researched detail(s) backed by "
            f"{len(res.get('sources') or [])} source(s)", None, None, unit="")

    total = len(rows)
    passed = sum(1 for r in rows if r["ok"])
    accuracy = (passed / total) if total else 0.0
    failures = [r for r in rows if not r["ok"]]
    by_kind = {}
    for r in rows:
        agg = by_kind.setdefault(r["kind"], {"total": 0, "passed": 0})
        agg["total"] += 1
        agg["passed"] += 1 if r["ok"] else 0
    return {
        "schema": "fitme.fact-verification/1",
        "rows": rows,
        "total": total,
        "passed": passed,
        "failed": len(failures),
        "accuracy": round(accuracy, 4),
        "mark": MARK,
        "min_facts": MIN_FACTS,
        "complete": bool(accuracy >= MARK and total >= MIN_FACTS),
        "coverage_ok": total >= MIN_FACTS,
        "tolerance": {"pct": DIM_TOL, "floor_mm": MIN_MM},
        "by_kind": by_kind,
        "failures": failures,
        "unverifiable": unverifiable,
    }


def summary(doc):
    """Compact form for the audit report / API."""
    doc = doc or {}
    return {
        "accuracy": doc.get("accuracy"),
        "passed": doc.get("passed"),
        "total": doc.get("total"),
        "failed": doc.get("failed"),
        "complete": doc.get("complete"),
        "mark": doc.get("mark"),
        "failures": [{"id": f["id"], "detail": f["detail"]}
                     for f in doc.get("failures") or []],
        "unverifiable": [u["id"] for u in doc.get("unverifiable") or []],
    }


def dumps(doc):
    """Human-readable table for the CLI."""
    out = []
    for r in doc.get("rows") or []:
        flag = "ok  " if r["ok"] else "FAIL"
        out.append(f"  {flag} {r['id']:34s} {r['detail']}")
    for u in doc.get("unverifiable") or []:
        out.append(f"  --   {u['id']:34s} unverifiable: {u['why']}")
    out.append(f"  accuracy {round(100 * (doc.get('accuracy') or 0), 1)}%"
               f"  ({doc.get('passed')}/{doc.get('total')} facts,"
               f" mark {round(100 * (doc.get('mark') or 0))}%)")
    return "\n".join(out)
