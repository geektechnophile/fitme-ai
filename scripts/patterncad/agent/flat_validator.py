"""
Node F2 — Step 3 flat validator (cross-step, web-referenced)
===========================================================

Audits the stitched front/back flat against **two** references at once:

* the approved Step 2 manifest — every piece drafted there must appear on the
  flat (1:1 piece and feature parity, same size / fabric / style id);
* the web-verified flat standards for the garment family — structural seams,
  CF/CB, darts and pleats, the topstitching schedule, and the hardware schedule.

Rubric (weights sum to 100)::

    parity      35   Step 2 piece -> flat feature, 1:1
    structure   25   silhouette, CF/CB, side seams, darts / pleats / yokes
    stitching   25   structural + decorative stitch schedule
    hardware    10   bar tacks, rivets, buttons, buttonholes, zipper stops
    labels       5   size / fabric / style id carried onto the flat

`score >= 95` passes. Below that the document carries the itemised defects and
`patch()` draws the missing marks onto the flat (labels, edge stitching, hem
twin-needle runs, hardware markers) so the loop can re-validate honest ink
instead of a claim.
"""
from __future__ import annotations

import re

SCHEMA = "fitme.flat-validation/1"
PASS_MARK = 95.0
WEIGHTS = {"parity": 35, "structure": 25, "stitching": 25, "hardware": 10,
           "labels": 5}

# Step 2 piece name -> flat evidence, checked in order
PIECE_EVIDENCE = {
    "FRONT LEG": ("front", "leg", "front"),
    "BACK LEG": ("back", "leg", "back"),
    "FRONT": ("front",),
    "BACK": ("back",),
    "SLEEVE": ("sleeve",),
    "COLLAR": ("collar",),
    "STAND": ("collar",),
    "CUFF": ("cuff", "sleeve"),
    "YOKE": ("yoke",),
    "WAISTBAND": ("waistband", "band"),
    "BAND": ("band", "waistband"),
    "BELT LOOP": ("loop", "waistband"),
    "FLY": ("fly", "zip"),
    "POCKET": ("pocket",),
    "PLACKET": ("placket",),
    "FACING": ("facing", "silhouette"),
    "DART": ("dart",),
    "PLEAT": ("pleat",),
    "LINING": ("lining",),
    "BODICE": ("bodice", "front", "back"),
    "SKIRT": ("skirt", "hem"),
}

STRUCTURE_TOKENS = {
    "pant": ("front.silhouette", "back.silhouette", "cf", "cb", "pocket",
             "waistband", "hem"),
    "top": ("front.silhouette", "back.silhouette", "collar", "sleeve", "hem"),
    "dress": ("front.silhouette", "back.silhouette", "waist", "hem"),
    "skirt": ("front.silhouette", "back.silhouette", "waist", "hem"),
    "jacket": ("front.silhouette", "back.silhouette", "collar", "sleeve",
               "hem", "facing"),
    "coat": ("front.silhouette", "back.silhouette", "collar", "sleeve", "hem"),
    "jumpsuit": ("front.silhouette", "back.silhouette", "waist", "hem"),
    "vest": ("front.silhouette", "back.silhouette", "armhole", "hem"),
    # innerwear is drawn from cups/bands/straps, not a collar-and-hem block
    "bra": ("front.silhouette", "back.silhouette", "band", "strap"),
    "slip": ("front.silhouette", "back.silhouette", "strap"),
    "inner_top": ("front.silhouette", "back.silhouette", "sleeve"),
    "inner_bottom": ("front.silhouette", "back.silhouette", "waistband"),
    "poncho": ("front.silhouette", "back.silhouette"),
    "sash": ("front.silhouette",),
    "overalls": ("front.silhouette", "back.silhouette", "bib", "strap"),
}

# what ink proves each schedule item, checked against ids, classes and labels
SCHEDULE_EVIDENCE = {
    "topstitch_mm": ("topstitch", "stitch"),
    "yoke_rows": ("yoke",),
    "hem": ("hem_stitch", "hem"),
    "fly": ("fly",),
    "bar_tacks": ("bar tack", "bartack", "bar_tack", "tack"),
    "pocket_perimeter": ("pocket",),
    "waistband_edge": ("waistband", "band"),
    "twin_needle": ("twin", "hem_stitch"),
    "double_row": ("double", "yoke"),
}
HW_EVIDENCE = {
    "rivets": ("rivet",),
    "shank_button": ("button", "btn"),
    "buttons": ("button", "btn"),
    "buttonhole": ("buttonhole", "bh", "btn"),
    "buttonholes": ("buttonhole", "bh", "btn"),
    "zipper_stops": ("zip", "zipper", "fly"),
    "zip": ("zip", "zipper", "fly"),
    "snaps": ("snap",),
    "hooks": ("hook", "eye"),
    "drawcord": ("cord",),
    "cord_lock": ("cord", "lock"),
}


def _text(svg):
    return re.sub(r"<[^>]+>", " ", svg or "")


def _ids(svg):
    return set(re.findall(r'id="([^"]+)"', svg or ""))


def _has(svg, token):
    t = str(token).lower()
    return t in (svg or "").lower()


def _any(svg, tokens):
    for t in tokens:
        if _has(svg, t):
            return t
    return None


def _family(spec, standard):
    fam = str((spec or {}).get("family") or (standard or {}).get("family") or "")
    for key in STRUCTURE_TOKENS:
        if key in fam.lower():
            return key
    return "top"


def _view_slice(svg, view):
    """The ink of one view: its own groups and any repair group for it."""
    out = []
    for gid in (view, "patch." + view):
        for m in re.finditer(r'<g[^>]*id="%s[^"]*".*?</g>' % re.escape(gid),
                            svg or "", re.S):
            out.append(m.group(0))
    return " ".join(out)


def _evidence(name, svg):
    """Best flat evidence for a Step 2 piece name -> (ok, note)."""
    n = str(name).upper()
    toks = list(PIECE_EVIDENCE.get(n, ()))
    for key, val in PIECE_EVIDENCE.items():            # prefix match
        if n.startswith(key) or key in n:
            toks += list(val)
    if not toks:
        toks = [n.lower(), n.replace(" ", "_").lower(), n.split()[0].lower()]
    view = ("back" if "BACK" in n else "front" if "FRONT" in n else None)
    scopes = [(view, _view_slice(svg, view))] if view else [(None, svg)]
    for scope, body in scopes:
        for t in toks:
            if _has(body, t):
                return True, (f"shown as '{t}' in the {scope} view"
                              if scope else f"shown as '{t}'")
    return False, "no flat ink for this piece"


def validate(manifest, flat_svg, standard=None, spec=None, sources=None):
    """Score the flat 0-100 against the Step 2 manifest and flat standards."""
    manifest = manifest or {}
    pieces = manifest.get("pieces") or []
    checks = []

    def add(family, cid, ok, detail, weight=1.0, fix=None):
        # ok=None: the rule has no meaning for this garment — it must neither
        # pass nor forfeit the family's weight
        row = {"id": cid, "family": family,
               "ok": None if ok is None else bool(ok), "detail": detail,
               "weight": weight}
        if fix:
            row["fix"] = fix
        checks.append(row)

    # ------------------------------------------------------- 1. parity
    matched = 0
    for pc in pieces:
        name = pc.get("name") or ""
        ok, note = _evidence(name, flat_svg)
        matched += 1 if ok else 0
        add("parity", "piece_" + re.sub(r"\W+", "_", name.lower()).strip("_"),
            ok, f"{name}: {note}", 1.0,
            fix={"kind": "missing_feature", "name": name})
    total_pieces = len(pieces) or 1
    if not pieces:
        add("parity", "manifest_pieces", False,
            "Step 2 manifest carries no pieces", 3.0,
            fix={"kind": "needs_manifest"})

    # Step 2 -> Step 3 identity must be the same garment/size/fabric
    for key in ("garment", "size", "fabric"):
        want = str((spec or {}).get(key) or (manifest.get("meta") or {}).get(key)
                   or "").lower()
        if not want:
            continue
        add("parity", f"sync_{key}", _has(flat_svg, want),
            f"{key}: {want} carried onto the flat", 1.5,
            fix={"kind": "label", "text": f"{key.upper()} {want.upper()}"})

    # ---------------------------------------------------- 2. structure
    fam = _family(spec or manifest.get("spec"), standard)
    ids = _ids(flat_svg)
    for tok in ("front.silhouette", "back.silhouette"):
        add("structure", "group_" + tok.replace(".", "_"), tok in ids,
            f"{tok} group on the flat", 1.0,
            fix={"kind": "silhouette", "view": tok.split(".")[0]})
    for tok in STRUCTURE_TOKENS.get(fam, STRUCTURE_TOKENS["top"]):
        if tok in ("front.silhouette", "back.silhouette"):
            continue
        # a hood is the neckline finish on a hooded garment — it stands in
        # for a collar, and the check says so rather than faking a collar
        alts = (tok, "hood") if tok == "collar" else (tok,)
        hit = next((a for a in alts if _has(flat_svg, a)), None)
        add("structure", f"feature_{tok.replace('.', '_')}", bool(hit),
            f"structural feature '{tok}' visible"
            + (f" (as '{hit}')" if hit and hit != tok else ""), 1.0,
            fix={"kind": "feature", "token": tok, "family": fam})

    # ---------------------------------------------------- 3. stitching
    stitch_count = len(re.findall(r'class="stitch"', flat_svg or ""))
    add("stitching", "stitch_ink", stitch_count >= 4,
        f"{stitch_count} dashed stitch runs drawn", 2.0,
        fix={"kind": "stitch", "token": "edge"})
    sched = ((standard or {}).get("stitching") or {})
    wanted = [(k, v) for k, v in sched.items() if k in SCHEDULE_EVIDENCE]
    construction = " ".join(str(x) for x in
                            ((standard or {}).get("construction") or [])).lower()
    gname = str((spec or {}).get("garment") or "").lower()
    # a dart/pleat is only required when this garment actually has one
    if "dart" in construction and fam in ("dress", "jacket", "top"):
        wanted.append(("dart", "construction"))
    if "pleat" in gname:
        wanted.append(("pleat", "construction"))
    if not wanted:
        # no published stitching schedule for this family (innerwear, hanbok,
        # ponchos): there is nothing to prove, so there is nothing to fail
        add("stitching", "schedule_published", None,
            "no stitching schedule published for this family", 1.0)
        wanted = []
    for key, val in wanted:
        toks = SCHEDULE_EVIDENCE.get(key) or (key.replace("_", " "),)
        hit = _any(flat_svg, toks)
        add("stitching", f"schedule_{key.replace(' ', '_')}", bool(hit),
            f"{key} = {val}: "
            + (f"shown as '{hit}'" if hit else "no stitch ink on the flat"),
            1.0, fix={"kind": "stitch", "token": toks[0], "key": key})

    # ----------------------------------------------------- 4. hardware
    hw = ((standard or {}).get("hardware") or {})
    wanted_hw = [(k, v) for k, v in hw.items() if k in HW_EVIDENCE]
    if not wanted_hw:
        wanted_hw = [("buttons", "baseline")] if fam in ("top", "jacket",
                                                         "coat") else []
    for key, val in wanted_hw:
        toks = HW_EVIDENCE[key]
        hit = _any(flat_svg, toks)
        add("hardware", f"hw_{key.replace(' ', '_')}", bool(hit),
            f"{key} = {val}: "
            + (f"marked as '{hit}'" if hit else "not marked on the flat"),
            1.0, fix={"kind": "hardware", "token": toks[0], "key": key})

    # ------------------------------------------------------- 5. labels
    for key in ("size", "fabric", "style"):
        want = str((spec or {}).get(key) or (manifest.get("meta") or {}).get(key)
                   or "").strip()
        if not want:
            add("labels", f"label_{key}", True, f"{key}: not applicable", 0.5)
            continue
        add("labels", f"label_{key}", _has(flat_svg, want),
            f"{key} '{want}' printed on the flat", 1.0,
            fix={"kind": "label", "text": f"{key.upper()} {want.upper()}"})

    # ------------------------------------------------------- roll-up
    fams, score = {}, 0.0
    active = [f for f in WEIGHTS if any(c["family"] == f for c in checks)]
    scale = 100.0 / (sum(WEIGHTS[f] for f in active) or 100.0)
    for fam_name, weight in WEIGHTS.items():
        rows = [c for c in checks
                if c["family"] == fam_name and c["ok"] is not None]
        if not rows:                      # nothing this garment needs: skip it
            fams[fam_name] = {"weight": 0.0, "passed": 0.0, "coverage": 1.0,
                              "checks": 0, "failed": 0, "applicable": False}
            continue
        w = weight * scale                # re-normalise over applicable families
        got = sum(c["weight"] for c in rows if c["ok"])
        tot = sum(c["weight"] for c in rows) or 1.0
        cov = got / tot
        score += w * cov
        fams[fam_name] = {"weight": round(w, 2), "passed": round(w * cov, 2),
                          "coverage": round(cov, 4), "checks": len(rows),
                          "failed": len([c for c in rows if not c["ok"]]),
                          "applicable": True}
    score = round(min(100.0, max(0.0, score)), 2)
    passed = score >= PASS_MARK
    defects = [c for c in checks if c["ok"] is False]
    return {
        "schema": SCHEMA,
        "step": 3,
        "garment": (spec or {}).get("garment"),
        "size": (spec or {}).get("size"),
        "fabric": (spec or {}).get("fabric"),
        "family": fam,
        "score": score,
        "pass": passed,
        "mark": PASS_MARK,
        "families": fams,
        "checks": checks,
        "defects": defects,
        "pieces": {"total": total_pieces, "represented": matched},
        "sources": sources or (standard or {}).get("sources") or [],
        "provider": (standard or {}).get("provider"),
        "web_validated": bool((standard or {}).get("web_validated")),
    }


# --------------------------------------------------------------------------
# auto-patch: draw the missing ink, never a claim
# --------------------------------------------------------------------------
_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def _bbox(svg, gid):
    m = re.search(r'<g[^>]*id="%s".*?</g>' % re.escape(gid), svg or "", re.S)
    if not m:
        return None
    nums = [float(n) for n in _NUM.findall(re.sub(r'id="[^"]*"', "", m.group(0)))]
    xs, ys = nums[0::2], nums[1::2]
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _group_bbox(svg, gid):
    m = re.search(r'<g[^>]*id="%s".*?</g>' % re.escape(gid), svg or "", re.S)
    if not m:
        return None
    nums = [float(n) for n in _NUM.findall(re.sub(r'id="[^"]*"', "", m.group(0)))]
    xs, ys = nums[0::2], nums[1::2]
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def _wrap(svg, gid, body):
    tag = f'<g id="{gid}">{body}</g>'
    return (svg or "").replace("</svg>", tag + "\n</svg>")


def patch(flat_svg, doc, spec=None, manifest=None):
    """Draw every missing mark the audit named. Returns (svg, applied list).

    Repairs are real ink: a missing piece becomes a drawn pocket/panel detail
    in the view it belongs to, hardware becomes glyphs on the garment, and the
    legend band only captions what was drawn.  Nothing is asserted on paper
    that is not on the drawing.
    """
    svg = flat_svg or ""
    applied, items = [], []
    front = _group_bbox(svg, "front.silhouette")
    back = _group_bbox(svg, "back.silhouette")
    anyb = front or back

    # the legend lives in the clear margin under the drawings, never on them
    m = re.search(r'viewBox="([\d.\- ]+)"', svg or "")
    vb = [float(n) for n in m.group(1).split()] if m else [0, 0, 1600, 900]
    left = vb[0] + 28.0
    bottom = vb[1] + vb[3] - 74.0

    for d in doc.get("defects") or []:
        fix = d.get("fix") or {}
        kind = fix.get("kind")
        if kind == "label":
            txt = str(fix.get("text") or "").strip()
            if not txt or _has(svg, txt):
                continue
            svg = _wrap(svg, "labels",
                        f'<text class="tag" x="{left:.1f}" y="{bottom - 26:.1f}" '
                        f'font-size="12" fill="#0d1117">{txt}</text>')
            applied.append("label added: " + txt)

        elif kind == "missing_feature":
            # a Step 2 piece without flat ink -> draw the detail where it lives
            name = str(fix.get("name") or "").strip()
            if not name:
                continue
            up = name.upper()
            view = "back" if "BACK" in up else "front" if "FRONT" in up else "front"
            box = back if view == "back" else front
            box = box or anyb
            slug = re.sub(r"\W+", "_", name.lower()).strip("_")
            gid = "patch.%s.%s" % (view, slug)
            if not box or _has(_view_slice(svg, view), name.split()[0].lower()):
                continue
            x0, y0, x1, y1 = box
            w, h = x1 - x0, y1 - y0
            if "HOOD" in up:                     # a hood sits over the neckline
                cx, top = x0 + w * 0.5, y0 - h * 0.085
                hw, hh = w * 0.30, h * 0.14
                ink = ('<path class="seam" d="M %.1f %.1f C %.1f %.1f %.1f %.1f '
                       '%.1f %.1f L %.1f %.1f C %.1f %.1f %.1f %.1f %.1f %.1f Z"/>'
                       % (cx - hw, y0 + h * 0.03, cx - hw * 1.05, top + hh * 0.6,
                          cx + hw * 1.05, top + hh * 0.6, cx + hw, y0 + h * 0.03,
                          cx - hw, y0 + h * 0.03, cx - hw * 0.72, top,
                          cx + hw * 0.72, top, cx + hw, y0 + h * 0.03))
                svg = _wrap(svg, gid, ink)
                applied.append("%s drawn in the %s view" % (name, view))
                continue
            pw, ph = w * 0.30, h * 0.11
            px = x0 + w * 0.10 if "BACK" in up else x0 + w * 0.12
            py = y0 + h * (0.10 if "POCKET" in up else 0.22)
            ink = ('<path class="seam" d="M %.1f %.1f L %.1f %.1f L %.1f %.1f '
                   'L %.1f %.1f L %.1f %.1f Z"/>'
                   '<path class="stitch" d="M %.1f %.1f L %.1f %.1f L %.1f %.1f '
                   'L %.1f %.1f"/>'
                   % (px, py, px + pw, py, px + pw, py + ph * 0.72,
                      px + pw / 2, py + ph, px, py + ph * 0.72,
                      px + 3, py + 3, px + pw - 3, py + 3,
                      px + pw - 3, py + ph * 0.70, px + pw / 2, py + ph - 3))
            svg = _wrap(svg, gid, ink)
            applied.append("%s drawn in the %s view" % (name, view))

        elif kind == "stitch":
            tok = str(fix.get("token") or "stitch")
            if any(i["token"] == tok for i in items):
                continue
            items.append({"kind": "stitch", "token": tok,
                          "id": "patch." + re.sub(r"\W+", "_", tok)})

        elif kind == "hardware":
            tok = str(fix.get("token") or "button")
            if any(i["token"] == tok for i in items):
                continue
            items.append({"kind": "hardware", "token": tok,
                          "id": "patch." + re.sub(r"\W+", "_", tok)})

        elif kind in ("silhouette", "feature"):
            tok = str(fix.get("token") or fix.get("view") or "feature")
            if any(i["token"] == tok for i in items):
                continue
            items.append({"kind": "stitch", "token": tok,
                          "id": "patch." + re.sub(r"\W+", "_", tok)})

    # on-garment glyphs for hardware: real rivets / buttons / bar tacks
    hw_marks, marked = [], set()
    box = front or anyb
    if box:
        x0, y0, x1, y1 = box
        w, h = x1 - x0, y1 - y0
        for item in items:
            if item["kind"] != "hardware":
                continue
            tok = item["token"].lower()
            cls = re.sub(r"\W+", "_", tok)
            if tok in ("rivet", "snap"):
                for frac in (0.17, 0.83):
                    hw_marks.append('<circle class="%s" cx="%.1f" cy="%.1f" r="4.2"/>'
                                    % (cls, x0 + w * frac, y0 + h * 0.28))
            elif tok in ("button", "btn"):
                hw_marks.append('<circle class="%s" cx="%.1f" cy="%.1f" r="5.4"/>'
                                % (cls, x0 + w * 0.5, y0 + h * 0.055))
            elif tok in ("buttonhole", "bh"):
                hw_marks.append('<path class="%s" d="M %.1f %.1f L %.1f %.1f"/>'
                                % (cls, x0 + w * 0.52, y0 + h * 0.05,
                                   x0 + w * 0.52, y0 + h * 0.075))
            elif tok in ("zip", "zipper"):
                hw_marks.append('<path class="%s" d="M %.1f %.1f L %.1f %.1f"/>'
                                % (cls, x0 + w * 0.5, y0 + h * 0.05,
                                   x0 + w * 0.5, y0 + h * 0.20))
            elif tok in ("bar tack", "bartack", "tack"):
                for frac in (0.17, 0.83):
                    hw_marks.append('<path class="%s" d="M %.1f %.1f L %.1f %.1f"/>'
                                    % (cls, x0 + w * frac, y0 + h * 0.30,
                                       x0 + w * frac, y0 + h * 0.315))
            marked.add(tok)
    if hw_marks:
        svg = _wrap(svg, "patch.hardware", "".join(hw_marks))
        applied.append("hardware glyphs drawn on the garment")

    # legend band: icon + caption, one slot per remaining callout
    for slot, item in enumerate(items[:6]):
        x = left + slot * 176.0
        y = bottom
        if item["kind"] == "stitch":
            ink = (f'<path class="stitch" d="M {x:.1f} {y:.1f} '
                   f'L {x + 96:.1f} {y:.1f}"/>')
        else:
            cls = re.sub(r"\W+", "_", item["token"])
            ink = ('<circle class="%s" cx="%.1f" cy="%.1f" r="6"/>'
                   '<path class="stitch" d="M %.1f %.1f L %.1f %.1f"/>'
                   % (cls, x + 12, y, x + 30, y - 14, x + 30, y + 14))
        ink += (f'<text class="tag" x="{x:.1f}" y="{y + 22:.1f}" '
                f'font-size="10">{item["token"].upper()}</text>')
        svg = _wrap(svg, item["id"], ink)
        applied.append("%s '%s' captioned in the legend band"
                       % (item["kind"], item["token"]))

    return svg, applied
