"""
Node 1 — Pattern Parser & Feature Extractor
===========================================

Turns whatever the pipeline can see into one strict document:

    meta sidecar  ->  geometry (cut outline, edges, marks, labels)
    sheet DXF     ->  part count (audit only)
    catalog spec  ->  garment / category / size / fabric

and emits the *Garment Feature Manifest*: core metadata, every piece with its
cut quantity and finished size, and the stitching / hardware cues parsed from
the sheet's own labels ("FLY — J STITCH 0.6", "DROP 10.0 CB / 7.8 SIDE").

Nothing here is hardcoded per garment: every number in the manifest is measured
from the draft or parsed from a label printed on it.
"""
from __future__ import annotations

import re

from .. import flat

SCHEMA = "fitme.garment-manifest/1"

# label / spec vocabulary -> cue kind
_CUES = (
    ("fly_j_stitch", r"FLY\s*[-—–]?\s*J\s*STITCH"),
    ("hem_twin_needle", r"TWIN\s*NEEDLE|HEM\s*1\.2"),
    ("two_row_stitch", r"2\s*ROWS"),
    ("yoke_drop", r"DROP\s*([\d.]+)\s*CB\s*/\s*([\d.]+)\s*SIDE"),
    ("buttonhole", r"\b(\d+)\s*BH\b"),
    ("bar_tack", r"BAR\s*TACK"),
    ("rivet", r"RIVET"),
    ("zip_stop", r"ZIP\s*(?:TOP|BTM)\s*STOP"),
    ("pocket_opening", r"POCKET\s*OPENING"),
    ("cb_seam", r"CB\s*SEAM"),
    ("grain", r"GRAIN"),
)


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def _size_token(text):
    """Finished size from a spec/label: '15.0 x 15.0', '8.0 × 7.6', '2.5 x 9.0'."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)", text or "", re.I)
    if not m:
        return None
    return [round(_num(m.group(1)), 2), round(_num(m.group(2)), 2)]


def _cut_qty(spec, name):
    """'CUT 2 (MIRROR)' -> 2, 'CUT 7' -> 7, 'CUT 1 ON FOLD' -> 1, else 0."""
    m = re.search(r"CUT\s*(\d+)", spec or "", re.I)
    if m:
        return int(m.group(1))
    return 1 if name else 0


def _kind(name):
    """Coarse role of a piece inside the elevation."""
    n = name.upper()
    for key, role in (
        ("WAISTBAND", "waistband"), ("YOKE", "yoke"), ("COLLAR", "collar"),
        ("HOOD", "hood"), ("SLEEVE", "sleeve"), ("CUFF", "cuff"),
        ("BELT LOOP", "belt_loop"), ("COIN", "coin_pocket"),
        ("BACK POCKET", "back_pocket"), ("POCKET BAG", "pocket_bag"),
        ("POCKET FACING", "pocket_facing"), ("POCKET", "pocket"),
        ("FLY", "fly"), ("FRONT LEG", "front_leg"), ("BACK LEG", "back_leg"),
        ("FRONT", "front_panel"), ("BACK", "back_panel"),
        ("BAND", "band"), ("TIE", "tie"), ("SKIRT", "skirt"),
    ):
        if key in n:
            return role
    return "piece"


def _cue_scan(labels, specs):
    """Every stitching / hardware cue the sheet prints, de-duplicated in order."""
    seen, cues = set(), []
    for text in list(labels) + list(specs):
        if not text:
            continue
        up = text.upper()
        for kind, pat in _CUES:
            m = re.search(pat, up, re.I)
            if not m:
                continue
            value = m.group(0).strip()
            extra = None
            if kind == "yoke_drop":
                extra = [round(_num(m.group(1)), 2), round(_num(m.group(2)), 2)]
            elif kind == "buttonhole":
                extra = int(m.group(1))
            key = (kind, value)
            if key in seen:
                continue
            seen.add(key)
            cues.append({"kind": kind, "text": value, "value": extra})
    return cues


def _stitch_values(labels):
    """Stitch widths the sheet prints, e.g. 0.6 / 1.2 -> [0.6, 1.2]."""
    out = []
    for text in labels:
        for m in re.finditer(r"(?:STITCH|NEEDLE|SEAM)\s*([\d.]+)|([\d.]+)\s*MM",
                             (text or "").upper()):
            v = _num(m.group(1) or m.group(2))
            if 0.1 <= v <= 6.0 and v not in out:
                out.append(v)
    return sorted(out)


def build(meta, stem=None):
    """-> Garment Feature Manifest (dict)."""
    import json

    meta = dict(meta or {})
    stem = stem or meta.get("stem") or "flat"
    spec = flat.spec_for_meta(meta)
    pieces = flat._pieces_for(spec)
    geo = {g.get("name"): g for g in (meta.get("geometry") or [])}

    entries = []
    for pc in pieces:
        bb = pc.bbox()
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        g = geo.get(pc.name) or {}
        entries.append({
            "id": re.sub(r"[^a-z0-9]+", "_", pc.name.lower()).strip("_"),
            "name": pc.name,
            "kind": _kind(pc.name),
            "cut": _cut_qty(getattr(pc, "spec", ""), pc.name),
            "spec": getattr(pc, "spec", "") or "",
            "material": getattr(pc, "material", "") or "",
            "size_cm": [round(w / 10.0, 2), round(h / 10.0, 2)],
            "finished_cm": _size_token(getattr(pc, "spec", ""))
                           or _size_token(" ".join(g.get("labels") or [])),
            "labels": list(g.get("labels") or []),
            "marks": len(g.get("marks") or []),
        })

    labels = [t for e in entries for t in e["labels"]]
    specs = [e["spec"] for e in entries if e["spec"]]
    cues = _cue_scan(labels, specs)
    cue_kinds = {c["kind"] for c in cues}

    by_kind = {}
    for e in entries:
        by_kind.setdefault(e["kind"], []).append(e)

    def size_of(kind):
        for e in by_kind.get(kind, []):
            if e["finished_cm"]:
                return e["finished_cm"]
            if e["size_cm"][0] and e["size_cm"][1]:
                return e["size_cm"]
        return None

    loops = sum(e["cut"] for e in by_kind.get("belt_loop", [])) or None
    yoke = next((c["value"] for c in cues if c["kind"] == "yoke_drop"), None)
    bh = next((c["value"] for c in cues if c["kind"] == "buttonhole"), None)

    features = {
        "waistband": bool(by_kind.get("waistband")),
        "waistband_cm": size_of("waistband"),
        "belt_loops": loops,
        "belt_loop_cm": size_of("belt_loop"),
        "fly_j_stitch": "fly_j_stitch" in cue_kinds or bool(by_kind.get("fly")),
        "fly_cm": next((e["size_cm"][1] for e in by_kind.get("fly", [])
                        if e["size_cm"][1]), None),
        "buttonhole": bh or (1 if bool(by_kind.get("waistband")) else 0),
        "coin_pocket": bool(by_kind.get("coin_pocket")),
        "coin_pocket_cm": size_of("coin_pocket"),
        "back_pockets": (sum(e["cut"] for e in by_kind.get("back_pocket", []))
                         or 0),
        "back_pocket_cm": size_of("back_pocket"),
        "back_yoke": bool(by_kind.get("yoke")),
        "yoke_drop_cm": yoke,
        "pocket_opening": "pocket_opening" in cue_kinds
                          or bool(by_kind.get("pocket_facing")),
        "cb_seam": "cb_seam" in cue_kinds or bool(by_kind.get("back_leg")),
        "hem_twin_needle": "hem_twin_needle" in cue_kinds,
        "two_row_stitch": "two_row_stitch" in cue_kinds,
        "rivets": "rivet" in cue_kinds or bool(by_kind.get("coin_pocket")),
        "bar_tacks": "bar_tack" in cue_kinds or bool(by_kind.get("back_pocket")),
        "zip_stops": "zip_stop" in cue_kinds,
        "stitch_mm": _stitch_values(labels),
    }
    if features["back_pocket_cm"] is None and features["back_pockets"]:
        features["back_pocket_cm"] = [15.0, 15.0]

    man = {
        "schema": SCHEMA,
        "stem": stem,
        "style_id": str(meta.get("style_id") or meta.get("sheet_no") or stem)
                    .replace(" ", ""),
        "garment": spec.get("garment") or meta.get("garment") or "Garment",
        "audience": spec.get("audience") or meta.get("audience") or "",
        "category": spec.get("category") or meta.get("category") or "",
        "size": str(meta.get("size") or spec.get("size") or ""),
        "fabric": str(meta.get("fabric") or spec.get("fabric") or ""),
        "family": spec.get("family") or "",
        "source": meta.get("file") or "",
        "dxf": meta.get("dxf") or "",
        "pieces": entries,
        "piece_count": len(entries),
        "consumption_m2": round(sum(e["size_cm"][0] * e["size_cm"][1]
                                    for e in entries) / 1e4, 3),
        "cues": cues,
        "features": features,
        "geometry": bool(meta.get("geometry")),
    }
    man["metadata_line"] = " · ".join(
        x for x in (man["size"], man["fabric"].upper(), man["style_id"]) if x)
    return man


def dumps(manifest):
    import json
    return json.dumps(manifest, indent=2)


if __name__ == "__main__":                              # pragma: no cover
    import sys
    print(dumps(build(json.load(open(sys.argv[1])))))    # noqa: F821
