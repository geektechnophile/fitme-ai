#!/usr/bin/env python3
"""Black-and-white 3D reconstruction of a drafted 2D pattern sheet.

The sheet sidecar (``<stem>.meta.json``) already knows every piece: its name,
its cut spec and its bounding box in millimetres.  That is enough to rebuild a
*low-poly garment shell* — a torso tube, sleeves, trouser legs, a skirt cone,
waist / collar bands and a sash — without any 3D authoring:

    python3 scripts/preview3d.py --stem 01_mens_oxford_shirt_M --out /tmp/shirt.svg
    python3 scripts/preview3d.py --stem cat_women_outerwear_hanbok_M --out /tmp/hanbok.svg

The mesh is monochrome and flat-shaded on purpose: it is a *technical* sketch of
the drafted volume next to the flat sheet, not a product render.  The viewer
draws the same mesh interactively (patterns/view3d.js) from
``GET /api/3d/<stem>``; ``to_svg()`` here is the headless / printable twin.
"""
import argparse
import glob
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATTERNS = os.path.join(ROOT, "patterns")

SEG_BODY = 28
SEG_LIMB = 14

# --------------------------------------------------------------------------
# tiny mesh container
# --------------------------------------------------------------------------


class Mesh:
    def __init__(self):
        self.verts = []
        self.faces = []
        self.parts = []

    # -- primitives --------------------------------------------------------
    def _add_verts(self, pts):
        base = len(self.verts)
        self.verts.extend(pts)
        return base

    def shell(self, rings, name="", cap_bottom=False, cap_top=False,
              cap_bottom_centre=None, cap_top_centre=None):
        """Quad-strip between consecutive *rings* (each a closed loop)."""
        n = len(rings[0])
        start = len(self.faces)
        bases = [self._add_verts(r) for r in rings]
        for bi, bj in zip(bases, bases[1:]):
            for j in range(n):
                k = (j + 1) % n
                self.faces.append([bi + j, bi + k, bj + k])
                self.faces.append([bi + j, bj + k, bj + j])
        if cap_bottom:
            centre = cap_bottom_centre or _centroid(rings[0])
            c = self._add_verts([centre])
            b = bases[0]
            for j in range(n):
                self.faces.append([c, b + (j + 1) % n, b + j])
        if cap_top:
            centre = cap_top_centre or _centroid(rings[-1])
            c = self._add_verts([centre])
            b = bases[-1]
            for j in range(n):
                self.faces.append([c, b + j, b + (j + 1) % n])
        if name:
            self.parts.append({"name": name, "start": start,
                               "count": len(self.faces) - start})
        return self

    def dome(self, centre, rx, ry, rz, name="", rings=7, seg=SEG_LIMB):
        """Half ellipsoid (top half) — a hood."""
        cx, cy, cz = centre
        rows = []
        for i in range(rings):
            t = i / float(rings - 1)
            k = math.cos(t * math.pi * 0.5)          # 1 -> 0
            y = cy + rz * math.sin(t * math.pi * 0.5)
            rows.append([(cx + rx * k * math.cos(2 * math.pi * j / seg),
                          y,
                          cz + ry * k * math.sin(2 * math.pi * j / seg))
                         for j in range(seg)])
        top = (cx, cy + rz, cz)
        return self.shell(rows, name=name, cap_bottom=False, cap_top=True,
                          cap_top_centre=top)

    # -- export ------------------------------------------------------------
    def snapshot(self, extra=None):
        xs = [p[0] for p in self.verts] or [0.0]
        ys = [p[1] for p in self.verts] or [0.0]
        zs = [p[2] for p in self.verts] or [0.0]
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        cz = 0.5 * (min(zs) + max(zs))
        pos = [[round(p[0] - cx, 1), round(p[1] - cy, 1), round(p[2] - cz, 1)]
               for p in self.verts]
        out = {
            "units": "mm",
            "positions": pos,
            "indices": [list(map(int, f)) for f in self.faces],
            "parts": self.parts,
            "triangle_count": len(self.faces),
            "vertex_count": len(pos),
            "height_mm": round(max(ys) - min(ys), 1),
            "width_mm": round(max(xs) - min(xs), 1),
        }
        if extra:
            out.update(extra)
        return out


def _centroid(ring):
    n = float(len(ring))
    return (sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n,
            sum(p[2] for p in ring) / n)


def ellipse(n, rx, ry, y, z0=0.0):
    return [(rx * math.cos(2 * math.pi * i / n), y,
             z0 + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


def move(pts, dx=0.0, dy=0.0, dz=0.0):
    return [(p[0] + dx, p[1] + dy, p[2] + dz) for p in pts]


def spin_z(pts, deg, centre=(0.0, 0.0, 0.0)):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    out = []
    for x, y, z in pts:
        x -= centre[0]
        y -= centre[1]
        out.append((centre[0] + x * ca - y * sa,
                    centre[1] + x * sa + y * ca, z))
    return out


# --------------------------------------------------------------------------
# piece classification
# --------------------------------------------------------------------------
SKIP = ("pocket", "placket", "facing", "loop", "fly", "shield", "yoke",
        "interfacing", "label", "tab", "patch", "welt", "zip", "button",
        "strap", "drawstring", "casing")


def classify(piece):
    name = str(piece.get("name") or "").strip()
    low = name.lower()
    spec = str(piece.get("spec") or "").upper()
    box = piece.get("bbox") or [0, 0, 0, 0]
    w = float(box[2]) if len(box) > 2 else 0.0
    h = float(box[3]) if len(box) > 3 else 0.0
    rec = {"name": name, "w": w, "h": h, "spec": spec}

    if not w or not h:
        return None
    if any(word in low for word in SKIP) and "pocket bag" not in low:
        return None
    if "sleeve" in low and "placket" not in low:
        rec["kind"] = "sleeve"
    elif "leg" in low or "trouser" in low:
        rec["kind"] = "leg"
    elif any(k in low for k in ("chima", "skirt", "kilt", "saree panel")):
        rec["kind"] = "band" if "waist" in low else "skirt"
    elif any(k in low for k in ("hood",)):
        rec["kind"] = "hood"
    elif any(k in low for k in ("collar", "stand", "neck band", "lapel")):
        rec["kind"] = "collar"
    elif any(k in low for k in ("waistband", "waist band", "waist elastic",
                                "elastic waist", "sash", "obi", "belt",
                                "hem band", "band")):
        rec["kind"] = "band"
    elif "cuff" in low:
        rec["kind"] = "cuff"
    elif "front" in low:
        rec["kind"] = "front"
    elif "back" in low:
        rec["kind"] = "back"
    elif any(k in low for k in ("bodice", "blouse", "top", "shirt", "jacket",
                                "robe", "kimono", "juban", "kurta", "tunic")):
        rec["kind"] = "front" if "back" not in low else "back"
    else:
        return None
    return rec


def _biggest(items):
    return max(items, key=lambda p: p["w"] * p["h"]) if items else None


def _torso_circumference(front, back):
    """Each torso piece is *half* a body, so the loop is 2*(front+back)."""
    wf = front["w"] if front else (back["w"] if back else 0.0)
    wb = back["w"] if back else wf
    return 2.0 * (wf + wb), max(front["h"] if front else 0.0,
                              back["h"] if back else 0.0)


# --------------------------------------------------------------------------
# garment assembly
# --------------------------------------------------------------------------
def _raw_pieces(meta):
    out = []
    for pc in meta.get("pieces", []):
        box = pc.get("bbox") or [0, 0, 0, 0]
        if len(box) > 3 and box[2] and box[3]:
            out.append({"name": str(pc.get("name") or ""), "w": float(box[2]),
                        "h": float(box[3])})
    return out


def build_mesh(meta):
    raw = _raw_pieces(meta)
    pieces = [p for p in (classify(pc) for pc in meta.get("pieces", [])) if p]
    if not pieces:
        pieces = []
    tallest = max((p["h"] for p in pieces), default=0.0)
    # a tiny "back" piece (a yoke, a collar stand) is not the body panel
    pieces = [p for p in pieces
              if p["kind"] not in ("front", "back") or p["h"] >= 0.45 * tallest]
    fronts = [p for p in pieces if p["kind"] == "front"]
    backs = [p for p in pieces if p["kind"] == "back"]
    sleeves = [p for p in pieces if p["kind"] == "sleeve"]
    legs = [p for p in pieces if p["kind"] == "leg"]
    skirts = [p for p in pieces if p["kind"] == "skirt"]
    bands = [p for p in pieces if p["kind"] == "band"]
    collars = [p for p in pieces if p["kind"] == "collar"]
    hoods = [p for p in pieces if p["kind"] == "hood"]

    front, back = _biggest(fronts), _biggest(backs)
    fam = str(meta.get("family") or "").lower()
    # a skirt / kilt sheet drafts plain FRONT + BACK panels — read them as the
    # skirt cone instead of a sleeveless torso
    if fam == "skirt" and not skirts and (front or back):
        skirts = [p for p in (front, back) if p]
        front = back = None
    short = fam in ("bra", "inner_bottom", "sash")
    waist_band = _biggest([b for b in bands if "waist" in b["name"].lower() or
                           "elastic" in b["name"].lower()])
    band = waist_band or _biggest(bands)

    mesh = Mesh()
    info = {"parts": [], "block": meta.get("family") or ""}

    # ---- skirt cone ------------------------------------------------------
    skirt_top = 0.0
    skirt = _biggest(skirts)
    if skirt:
        wf = min([s["w"] for s in skirts]) or skirt["w"]
        wb = max([s["w"] for s in skirts]) or skirt["w"]
        r_hem = 2.0 * (wf + wb) / (2.0 * math.pi)
        r_waist = r_hem * 0.52
        if band:
            r_waist = max(r_hem * 0.42, 2.0 * band["w"] / (2 * math.pi) * 0.62)
        h = max(s["h"] for s in skirts)
        rows = []
        for t in (0.0, 0.34, 0.68, 1.0):
            r = r_hem + (r_waist - r_hem) * t
            rows.append(ellipse(SEG_BODY, r, r * 0.80, h * t))
        mesh.shell(rows, name="skirt")
        info["parts"].append("skirt")
        skirt_top = h * 0.94

    # ---- torso -----------------------------------------------------------
    torso_h = 0.0
    if front or back:
        circ, h = _torso_circumference(front, back)
        r = circ / (2.0 * math.pi)
        ry = r * 0.62
        steps = ((0.00, 0.930), (0.18, 0.985), (0.42, 1.005),
                 (0.68, 0.995), (0.86, 1.010), (1.00, 0.975))
        rows = [ellipse(SEG_BODY, r * k, ry * k, h * t) for t, k in steps]
        if short:
            rows = [ellipse(SEG_BODY, r * 0.90, ry * 0.90, 0.0),
                    ellipse(SEG_BODY, r, ry, h * 0.42),
                    ellipse(SEG_BODY, r * 0.96, ry * 0.96, h)]
            mesh.shell(rows, name="body", cap_bottom=True, cap_top=True)
            torso_h = h
        else:
            mesh.shell(rows, name="body")
            # shoulder slope into the neck hole
            neck = r * 0.40
            rows = [ellipse(SEG_BODY, r * 0.975, ry * 0.975, h),
                    ellipse(SEG_BODY, neck * 2.10, ry * 0.86, h + 26),
                    ellipse(SEG_BODY, neck * 1.34, ry * 0.56, h + 52),
                    ellipse(SEG_BODY, neck * 0.99, ry * 0.40, h + 68)]
            mesh.shell(rows, name="shoulder")
            torso_h = h + 68
        info["parts"].append("body")
        y0 = skirt_top
        if skirts:                                   # composite: lift the top
            idx = set()
            for part in mesh.parts[-2:]:
                for i in range(part["start"], part["start"] + part["count"]):
                    idx.update(mesh.faces[i])
            for vi in idx:                           # shift each vertex once
                x, y, z = mesh.verts[vi]
                mesh.verts[vi] = (x, y + y0, z)
            torso_h += y0
        # sleeves hang from the shoulder line, ~24° out from vertical
        sh_y = torso_h - 74
        for piece in sleeves:
            r_top = piece["w"] * 0.115
            r_end = r_top * 0.58
            length = min(piece["h"] * 0.90, (torso_h - skirt_top) * 0.72)
            rows = []
            for t in (0.0, 0.30, 0.62, 0.86, 1.0):
                rr = r_top * (1.22 - (1.22 - 0.58) * t)
                rows.append(ellipse(SEG_LIMB, rr, rr * 0.86,
                                    -length * t + r_top * 0.15))
            for side in (+1, -1):
                sub = Mesh()
                sub.shell(rows, name="sleeve", cap_top=True, cap_bottom=True)
                pts = [sub.verts[i] for i in range(len(sub.verts))]
                pts = spin_z(pts, 24.0 * side)
                pts = move(pts, side * r * 0.66, sh_y, 0.0)
                base = mesh._add_verts(pts)
                for f in sub.faces:
                    mesh.faces.append([i + base for i in f])
                mesh.parts.append({"name": "sleeve", "start": len(mesh.faces)
                                   - len(sub.faces), "count": len(sub.faces)})
        if sleeves:
            info["parts"].append("sleeve")
    elif legs:
        torso_h = 0.0

    # ---- trousers --------------------------------------------------------
    if legs and not (front or back):
        wf = min(p["w"] for p in legs)
        wb = max(p["w"] for p in legs)
        r_leg = (wf + wb) / (2.0 * math.pi)
        length = max(p["h"] for p in legs) * 0.98
        hip_y = length * 0.94
        for side in (+1, -1):
            rows = []
            for t, k in ((0.00, 0.76), (0.30, 0.80), (0.62, 0.90),
                         (0.88, 0.98), (1.00, 1.00)):
                rr = r_leg * k
                rows.append(ellipse(SEG_LIMB, rr, rr * 0.92, hip_y * t))
            base = len(mesh.verts)
            mesh.shell(rows, name="leg")
            for i in range(base, len(mesh.verts)):
                x, y, z = mesh.verts[i]
                mesh.verts[i] = (x + side * r_leg * 0.92, y, z)
        # hip block: bridges the two legs into a seat
        rows = [ellipse(SEG_BODY, r_leg * 1.34, r_leg * 1.00, hip_y - 190),
                ellipse(SEG_BODY, r_leg * 1.56, r_leg * 1.12, hip_y - 60),
                ellipse(SEG_BODY, r_leg * 1.58, r_leg * 1.13, hip_y)]
        mesh.shell(rows, name="hip")
        torso_h = hip_y
        info["parts"].append("leg")
        if band:
            r_b = r_leg * 1.52
            bh = max(30.0, min(band["h"], 140.0))
            rows = [ellipse(SEG_BODY, r_b, r_b * 0.70, hip_y - 6),
                    ellipse(SEG_BODY, r_b * 0.99, r_b * 0.69, hip_y + bh)]
            mesh.shell(rows, name="waistband")
            torso_h = hip_y + bh

    # ---- waist / hem bands (sash, obi, waistband) -----------------------
    if band and (front or back):
        circ, h = _torso_circumference(front, back)
        r = circ / (2.0 * math.pi)
        low = band["name"].lower()
        if "hem" in low:
            y = skirt_top + 6.0
        elif any(k in low for k in ("sash", "obi", "belt")):
            y = skirt_top + (torso_h - skirt_top) * 0.56
        else:
            y = skirt_top + (torso_h - skirt_top) * 0.30
        bh = max(28.0, min(band["h"], 220.0))
        rows = [ellipse(SEG_BODY, r * 1.035, r * 0.64, y),
                ellipse(SEG_BODY, r * 1.045, r * 0.65, y + bh)]
        mesh.shell(rows, name="band")
        info["parts"].append("band")

    # ---- collar ----------------------------------------------------------
    if collars and (front or back):
        circ, _h = _torso_circumference(front, back)
        r = circ / (2.0 * math.pi)
        neck = r * 0.40
        ch = max(22.0, min(max(c["h"] for c in collars) * 0.42, 56.0))
        rows = [ellipse(SEG_BODY, neck * 1.02, neck * 0.45, torso_h - 10),
                ellipse(SEG_BODY, neck * 1.06, neck * 0.49, torso_h + ch)]
        mesh.shell(rows, name="collar")
        info["parts"].append("collar")

    # ---- hood ------------------------------------------------------------
    if hoods and (front or back):
        circ, _h = _torso_circumference(front, back)
        r = circ / (2.0 * math.pi)
        mesh.dome((0.0, torso_h - 66, -r * 0.40), r * 0.60, r * 0.50,
                  r * 0.74, name="hood")
        info["parts"].append("hood")

    # ---- fallback: capes, ponchos, shawls, sash strips ------------------
    if not mesh.faces and raw:
        panels = sorted(raw, key=lambda p: -(p["w"] * p["h"]))[:2]
        circ = 2.0 * sum(p["w"] for p in panels)
        r = circ / (2.0 * math.pi)
        ry = r * 0.70
        h = max(p["h"] for p in panels)
        rows = [ellipse(SEG_BODY, r, ry, 0.0),
                ellipse(SEG_BODY, r * 0.97, ry * 0.97, h * 0.45),
                ellipse(SEG_BODY, r * 0.74, ry * 0.74, h * 0.80),
                ellipse(SEG_BODY, r * 0.40, ry * 0.40, h)]
        mesh.shell(rows, name="drape")
        info["parts"].append("drape")

    return mesh, info


def mesh_for(meta):
    """-> dict ready to JSON-serialise for the viewer."""
    mesh, info = build_mesh(meta)
    return mesh.snapshot({
        "garment": meta.get("garment") or meta.get("title") or "",
        "audience": meta.get("audience") or "",
        "category": meta.get("category") or "",
        "size": str(meta.get("size") or ""),
        "stem": meta.get("stem") or "",
        "fabric": meta.get("fabric") or "",
        "blocks": info.get("parts", []),
    })


# --------------------------------------------------------------------------
# headless renderer (SVG) — the printable twin of the popup
# --------------------------------------------------------------------------
LIGHT = (0.44, 0.72, 0.53)


def _norm(v):
    m = math.sqrt(sum(c * c for c in v)) or 1.0
    return (v[0] / m, v[1] / m, v[2] / m)


def _view(pts, yaw, pitch):
    ca, sa = math.cos(yaw), math.sin(yaw)
    cb, sb = math.cos(pitch), math.sin(pitch)
    out = []
    for x, y, z in pts:
        x1 = x * ca + z * sa
        z1 = -x * sa + z * ca
        y2 = y * cb - z1 * sb
        z2 = y * sb + z1 * cb
        out.append((x1, y2, z2))
    return out


def to_svg(mesh, width=760, height=880, yaw_deg=34.0, pitch_deg=12.0,
           zoom=1.0, title=""):
    pts = [tuple(p) for p in mesh["positions"]]
    faces = mesh["indices"]
    if not pts or not faces:
        raise ValueError("empty mesh")
    span = max(mesh.get("height_mm") or 1.0, mesh.get("width_mm") or 1.0)
    scale = (min(width, height) * 0.86 / span) * zoom
    view = _view(pts, math.radians(yaw_deg), math.radians(pitch_deg))
    proj = [(width / 2 + p[0] * scale, height / 2 - p[1] * scale, p[2] * scale)
            for p in view]
    light = _norm(LIGHT)

    tris = []
    for f in faces:
        a, b, c = (view[f[0]], view[f[1]], view[f[2]])
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        n = _norm((u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2],
                   u[0] * v[1] - u[1] * v[0]))
        lum = abs(n[0] * light[0] + n[1] * light[1] + n[2] * light[2])
        depth = (proj[f[0]][2] + proj[f[1]][2] + proj[f[2]][2]) / 3.0
        g = int(round(70 + 180 * (0.18 + 0.82 * lum)))
        g = max(40, min(252, g))
        tris.append((depth, [(proj[f[0]][0], proj[f[0]][1]),
                             (proj[f[1]][0], proj[f[1]][1]),
                             (proj[f[2]][0], proj[f[2]][1])], g))
    tris.sort(key=lambda t: t[0])

    body = []
    for _d, tri, g in tris:
        pts_s = " ".join(f"{x:.1f},{y:.1f}" for x, y in tri)
        body.append(f'<polygon points="{pts_s}" fill="#{g:02x}{g:02x}{g:02x}" '
                    f'stroke="#1c1c1e" stroke-opacity=".13" stroke-width=".5"/>')

    label = (title or mesh.get("garment") or "GARMENT").upper()
    sub = " · ".join(x for x in (
        (mesh.get("audience") or "").title(), (mesh.get("category") or ""),
        ("SIZE " + mesh["size"]) if mesh.get("size") else "",
        f'{mesh.get("triangle_count", len(faces))} TRIANGLES') if x)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">'
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>'
        f'<g>{"".join(body)}</g>'
        f'<text x="32" y="46" font-family="-apple-system,Helvetica,Arial,'
        f'sans-serif" font-size="19" font-weight="700" fill="#1c1c1e">'
        f'{label}  ·  3D</text>'
        f'<text x="32" y="68" font-family="ui-monospace,Menlo,monospace" '
        f'font-size="10.5" fill="#8a8a8e">{sub}</text>'
        f'<text x="{width - 32}" y="{height - 24}" text-anchor="end" '
        f'font-family="ui-monospace,Menlo,monospace" font-size="10" '
        f'fill="#a1a1a6">B/W FLAT SHADE · YAW {yaw_deg:.0f}°</text>'
        f'</svg>')


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def load_meta(stem):
    path = os.path.join(PATTERNS, stem + ".meta.json")
    if not os.path.exists(path):
        raise SystemExit(f"no sidecar for {stem!r} — build the sheet first")
    with open(path) as fh:
        return json.load(fh)


def check_catalog(verbose=False):
    """Mesh every catalog garment once: 0 failures or the door is closed."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from patterncad import blocks, catalog, garments      # noqa: WPS433

    bad, n, tris = [], 0, []
    for aud in catalog.audiences():
        for cat in catalog.categories(aud):
            for name in catalog.garments(aud, cat):
                n += 1
                try:
                    spec = garments.resolve(name, aud, cat)
                    pieces = []
                    for part in spec["parts"]:
                        pieces += blocks.build_part(part, spec["body"],
                                                    spec["fabric"])
                    meta = {"family": spec["family"], "pieces": [
                        {"name": pc.name, "spec": pc.spec,
                         "bbox": [0, 0, pc.bbox()[2] - pc.bbox()[0],
                                  pc.bbox()[3] - pc.bbox()[1]]}
                        for pc in pieces]}
                    mesh, _info = build_mesh(meta)
                    if not mesh.faces:
                        raise ValueError("empty mesh")
                    tris.append(len(mesh.faces))
                except Exception as err:                 # noqa: BLE001
                    bad.append((aud, cat, name, f"{type(err).__name__}: {err}"))
    tris.sort()
    mid = tris[len(tris) // 2] if tris else 0
    print(f"3D checked {n} garments · {len(bad)} failed · "
          f"triangles {tris[0] if tris else 0}–{tris[-1] if tris else 0} "
          f"(median {mid})")
    if verbose:
        for row in bad:
            print("  FAIL", " / ".join(row))
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stem", help="sheet stem in patterns/ (default: newest)")
    ap.add_argument("--out", help="write SVG here (default: stdout)")
    ap.add_argument("--yaw", type=float, default=34.0)
    ap.add_argument("--pitch", type=float, default=12.0)
    ap.add_argument("--width", type=int, default=760)
    ap.add_argument("--height", type=int, default=880)
    ap.add_argument("--json", action="store_true", help="dump the mesh JSON")
    ap.add_argument("--check", action="store_true",
                    help="mesh every catalog garment and report failures")
    args = ap.parse_args(argv)

    if args.check:
        return check_catalog()

    stem = args.stem
    if not stem:
        metas = sorted(glob.glob(os.path.join(PATTERNS, "*.meta.json")),
                       key=os.path.getmtime)
        if not metas:
            raise SystemExit("no sheets in patterns/ — run build_all.py first")
        stem = os.path.basename(metas[-1])[:-len(".meta.json")]
    mesh = mesh_for(load_meta(stem))
    if args.json:
        print(json.dumps(mesh))
        return 0
    svg = to_svg(mesh, width=args.width, height=args.height,
                 yaw_deg=args.yaw, pitch_deg=args.pitch)
    if args.out:
        with open(args.out, "w") as fh:
            fh.write(svg)
        print(f"wrote {args.out}  ({mesh['triangle_count']} triangles)")
    else:
        sys.stdout.write(svg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
