"""
Node 4 — Autonomous QA Critic & Self-Correction Loop
====================================================

Deterministic checklist validator: every item the manifest declares is looked
for in the rendered layer graph, and every dimension is compared back to the
manifest in millimetres.  Defects come out as a structured list which the
pipeline feeds back into nodes 2 and 3 (``repair`` turns them into hints).
"""
from __future__ import annotations

MAX_RETRIES = 4
PASS_MARK = 0.95
TOL = 0.14                      # ±14 % on a finished dimension


def _layers(views):
    out = {}
    for v in views:
        for l in (v or {}).get("layers", []):
            out[l["id"]] = l
    return out


def _by_kind(views):
    out = {}
    for v in views:
        for l in (v or {}).get("layers", []):
            out.setdefault(l["kind"], []).append(l)
    return out


def _count(kind_map, kind):
    return sum(int(l.get("count") or 0) for l in kind_map.get(kind, []))


def _near(value, target):
    if not target:
        return True
    return abs(value - target) <= max(0.6, target * TOL)


def _box(layer):
    b = layer.get("bbox")
    if not b:
        return None
    return [b[2] - b[0], b[3] - b[1]]


def validate(views, man, doc):
    """-> report dict with per-item pass/fail and the overall score."""
    feats = man.get("features") or {}
    layers = _layers(views)
    kinds = _by_kind(views)
    items = []

    def add(cid, ok, detail, layer=None, critical=True):
        items.append({"id": cid, "ok": bool(ok), "detail": detail,
                      "layer": layer, "critical": critical})

    # -- core --------------------------------------------------------------
    add("silhouette_present",
        all(k in layers for k in ("front.silhouette", "back.silhouette")),
        "front + back outer silhouette", "front.silhouette")
    add("pieces_parsed", bool(man.get("pieces")),
        f"{len(man.get('pieces') or [])} pieces in manifest")
    add("metadata_matches_header",
        (man.get("size") or "~") in doc and
        ((man.get("fabric") or "~").upper() in doc.upper()),
        f"footer carries {man.get('size')!r} / {man.get('fabric')!r}")
    add("view_labels",
        ("FRONT" in doc.upper() and "BACK" in doc.upper()),
        "FRONT / BACK view tags")

    # -- trousers / denim make-up -----------------------------------------
    if feats.get("waistband"):
        add("waistband_present",
            any("waistband" in k for k in layers),
            "waistband band + seam", "front.waistband")
        add("buttonhole_present",
            feats.get("buttonhole") is None or
            any('rx="5"' in l["svg"] for l in kinds.get("waistband", [])),
            f"{feats.get('buttonhole')} BH on the overlap")
    if feats.get("belt_loops"):
        want = int(feats["belt_loops"])
        got = _count(kinds, "belt_loops")
        add("belt_loop_count", got == want,
            f"{got} loops rendered, manifest says {want}")
    if feats.get("fly_j_stitch"):
        add("fly_j_stitch_present", "front.fly" in layers,
            "J-stitch column at the centre front", "front.fly")
    if feats.get("coin_pocket"):
        ok = "front.coin_pocket" in layers
        dim = None
        if ok:
            bb = _box(layers["front.coin_pocket"])
            if bb:
                dim = [round(bb[0] / 10.0, 2), round(bb[1] / 10.0, 2)]
        target = feats.get("coin_pocket_cm")
        add("coin_pocket_present", ok, "coin pocket inside the right scoop",
            "front.coin_pocket")
        if ok and target and dim:
            add("coin_pocket_size", _near(dim[0], target[0]),
                f"{dim[0]} × {dim[1]} cm vs {target[0]} × {target[1]} cm")
    if feats.get("pocket_opening"):
        add("front_pocket_opening_present", "front.pockets" in layers,
            "curved scoop opening + topstitch", "front.pockets")
    if feats.get("rivets"):
        got = _count(kinds, "rivets")
        add("rivets_present", got >= 2, f"{got} rivets", "front.rivets")
    if feats.get("hem_twin_needle"):
        rows = [l for l in kinds.get("hem_stitch", [])]
        add("hem_twin_needle_present", bool(rows) and
            all(int(l.get("count") or 0) >= 2 for l in rows),
            "two stitch rows above the hem", "front.hem_stitch")
    if feats.get("back_yoke"):
        ok = "back.yoke" in layers
        add("back_yoke_present", ok, "angled yoke seam + double row",
            "back.yoke")
        if ok and feats.get("yoke_drop_cm"):
            bb = _box(layers["back.yoke"])
            if bb:
                drop = round(bb[1] / 10.0, 2)
                add("yoke_drop_matches",
                    _near(drop, float(feats["yoke_drop_cm"][0])),
                    f"{drop} cm CB vs {feats['yoke_drop_cm'][0]} cm")
    if feats.get("back_pockets"):
        want = int(feats["back_pockets"])
        got = sum(int(l.get("count") or 0) for l in kinds.get("pockets", [])
                  if l["id"].startswith("back."))
        add("back_pockets_count", got == want,
            f"{got} patch pockets, manifest says {want}", "back.pockets")
        target = feats.get("back_pocket_cm")
        bl = next((l for l in kinds.get("pockets", [])
                   if l["id"].startswith("back.")), None)
        if bl is not None and target:
            bb = _box(bl)
            if bb:
                add("back_pocket_size", _near(bb[0] / 10.0, target[0]),
                    f"{round(bb[0] / 10.0, 2)} × {round(bb[1] / 10.0, 2)} cm "
                    f"vs {target[0]} × {target[1]} cm")
    if feats.get("cb_seam"):
        add("cb_seam_present", "back.cb_seam" in layers,
            "centre-back seam, double row", "back.cb_seam")
    if feats.get("zip_stops"):
        add("zip_stops_present", "front.hardware" in layers,
            "zip stop boxes", "front.hardware")

    # -- tops --------------------------------------------------------------
    if kinds.get("sleeves"):
        add("sleeves_present", True, "sleeves drawn from the sleeve piece")
    if not any(feats.get(k) for k in ("waistband", "back_yoke", "sleeves")):
        add("construction_layers", len(layers) >= 3,
            f"{len(layers)} layers rendered")

    # -- node 0: researched construction facts -----------------------------
    res = man.get("research") or {}
    if res.get("triggered"):
        filled = res.get("filled") or {}
        srcs = [s for s in res.get("sources") or [] if s.get("url")]
        web = [v for v in filled.values()
               if v.get("source") == "web_research_baseline"]
        local = [v for v in filled.values() if v.get("source") == "local_profile"]
        grounded = all(v.get("url") for v in web)
        add("research_grounded",
            grounded and (bool(srcs) or not web) and len(web) + len(local) == len(filled),
            f"{len(filled)} fact(s): {len(web)} web ({len(srcs)} cited),"
            f" {len(local)} local profile"
            + ("" if grounded else " — a web fact has no source URL"))
        det = man.get("researched_details") or {}
        btn = det.get("buttons") or {}
        if btn.get("count"):
            want = int(btn["count"])
            got = sum(l["svg"].count('class="btn"') // 2
                      for l in kinds.get("hardware", []))
            add("researched_button_count", got >= want,
                f"{got} buttons drawn, reference says {want}", "front.hardware")
        pk = det.get("pockets")
        if pk:
            want = sum(int(p.get("count") or 1) for p in pk)
            got = _count(kinds, "pockets")
            add("researched_pocket_count", got >= want,
                f"{got} pockets drawn, reference says {want}", "front.pockets")

    total = len(items)
    passed = sum(1 for i in items if i["ok"])
    score = (passed / total) if total else 0.0
    defects = [{"id": i["id"], "detail": i["detail"], "layer": i["layer"]}
               for i in items if not i["ok"]]
    return {
        "items": items, "total": total, "passed": passed,
        "score": round(score, 4), "pass": score >= PASS_MARK,
        "defects": defects,
        "layers": sorted(layers),
    }


def repair(report, attempt):
    """Defect list -> hints for nodes 2/3 (patch only what failed)."""
    hints = {"attempt": attempt, "force": [], "scale": {}}
    for d in report.get("defects", []):
        cid = d["id"]
        if cid in ("coin_pocket_present", "coin_pocket_size"):
            hints["force"].append("coin_pocket")
        elif cid in ("back_yoke_present", "yoke_drop_matches"):
            hints["force"].append("yoke")
        elif cid in ("back_pockets_count", "back_pocket_size"):
            hints["force"].append("back_pockets")
        elif cid == "belt_loop_count":
            hints["force"].append("belt_loops")
        elif cid == "hem_twin_needle_present":
            hints["force"].append("hem_stitch")
        elif cid == "rivets_present":
            hints["force"].append("rivets")
        elif cid == "fly_j_stitch_present":
            hints["force"].append("fly")
        elif cid == "cb_seam_present":
            hints["force"].append("cb_seam")
        elif cid == "front_pocket_opening_present":
            hints["force"].append("pockets")
        elif cid == "zip_stops_present":
            hints["force"].append("hardware")
    hints["force"] = sorted(set(hints["force"]))
    return hints
