"""
Vision channel — rasterise a sheet / flat and measure what the ink actually is
======================================================================

The Technical Designer Brain is a *multimodal* critic: it looks at the drawing,
not only at the numbers. This module produces the picture and a set of honest
image measurements that both engines can reason over:

* ``render(svg, png)`` — SVG -> PNG through ``@resvg/resvg-js`` when it is
  installed (``scripts/rasterize.js``), otherwise through a small pure-PIL
  rasteriser that understands the subset our generators emit (path / line /
  rect / circle / text, class styles, translate + rotate transforms);
* ``vector_stats(svg)`` — dashed stitch runs, grain arrows, notch marks, labels,
  dimension lines and *jaggedness* (how many path segments are shorter than a
  hair, the fingerprint of a broken mesh projection instead of a drawn curve);
* ``inspect_png(png)`` — ink coverage, largest empty band, left/right mirror
  symmetry, and line-work density measured on the rendered pixels.
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET

SCHEMA = "fitme.snapshot/1"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
RASTERIZE = os.path.join(ROOT, "scripts", "rasterize.js")

_NUM = re.compile(r"-?\d*\.?\d+(?:e-?\d+)?")


# --------------------------------------------------------------------------
# 1. render
# --------------------------------------------------------------------------
def render(svg_text, png_path, width=1400, timeout=90):
    """SVG text -> PNG file. Returns {png, engine, width, height, bytes}."""
    os.makedirs(os.path.dirname(png_path) or ".", exist_ok=True)
    node = shutil.which("node")
    if node and os.path.exists(RASTERIZE):
        tmp = png_path + ".src.svg"
        with open(tmp, "w") as fh:
            fh.write(svg_text)
        try:
            proc = subprocess.run([node, RASTERIZE, tmp, png_path, str(width)],
                                  capture_output=True, text=True, timeout=timeout)
            if proc.returncode == 0 and os.path.exists(png_path):
                info = {"png": png_path, "engine": "resvg", "width": width}
                try:
                    info.update(json.loads((proc.stdout or "").strip()
                                           .splitlines()[-1]))
                except (ValueError, IndexError):
                    pass
                return info
        except (subprocess.TimeoutExpired, OSError):
            pass
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return _pil_render(svg_text, png_path, width)


def _style_map(svg):
    """class -> {fill, stroke, stroke-width, dash, font-size} from <style>."""
    out = {}
    m = re.search(r"<style[^>]*>(.*?)</style>", svg or "", re.S)
    if not m:
        return out
    for block in re.finditer(r"\.([\w-]+)\s*\{([^}]*)\}", m.group(1)):
        cls, body = block.group(1), block.group(2)
        decl = {}
        for part in body.split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                decl[k.strip()] = v.strip()
        out[cls] = decl
    return out


def _color(value, default=None):
    if not value or value in ("none", "transparent"):
        return None
    v = value.strip()
    if v.startswith("#"):
        h = v[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        try:
            return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
        except ValueError:
            return default
    named = {"white": (255, 255, 255), "black": (0, 0, 0), "red": (200, 0, 0),
             "blue": (0, 0, 200), "green": (0, 120, 90), "grey": (120, 120, 120),
             "gray": (120, 120, 120), "none": None}
    return named.get(v.lower(), default)


def _xf_matrix(text):
    """translate()/rotate()/scale()/matrix() -> (a,b,c,d,e,f)."""
    a = d = 1.0
    b = c = e = f = 0.0
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text or ""):
        vals = [float(x) for x in _NUM.findall(args)]
        if name == "translate" and vals:
            e += vals[0]
            f += vals[1] if len(vals) > 1 else 0.0
        elif name == "scale" and vals:
            sx = vals[0]
            sy = vals[1] if len(vals) > 1 else sx
            a *= sx
            d *= sy
        elif name == "rotate" and vals:
            t = math.radians(vals[0])
            cx, cy = (vals[1], vals[2]) if len(vals) > 2 else (0.0, 0.0)
            ca, sa = math.cos(t), math.sin(t)
            # translate(-c) rotate translate(c)
            e += cx - (ca * cx - sa * cy)
            f += cy - (sa * cx + ca * cy)
            a, b, c, d = (ca * a, ca * b + sa * a, -sa * d + ca * c,
                          ca * d - sa * c) if False else (ca, sa, -sa, ca)
        elif name == "matrix" and len(vals) == 6:
            a, b, c, d, e, f = vals
    return (a, b, c, d, e, f)


def _apply(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _path_points(d):
    """Flatten path commands to a list of polylines (lists of (x, y))."""
    toks = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|-?\d*\.?\d+(?:e-?\d+)?", d or "")
    polys, cur = [], []
    x = y = 0.0
    start = (0.0, 0.0)
    cmd = None
    i = 0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    while i < len(toks):
        t = toks[i]
        if re.match(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                if cur:
                    cur.append(start)
                    polys.append(cur)
                    cur = []
                x, y = start
            continue
        if cmd is None:
            i += 1
            continue
        rel = cmd.islower()
        C = cmd.upper()
        if C == "M":
            nx, ny = num(), num()
            if rel:
                nx, ny = x + nx, y + ny
            if cur:
                polys.append(cur)
            cur = [(nx, ny)]
            x, y, start = nx, ny, (nx, ny)
            cmd = "l" if rel else "L"
        elif C == "L":
            nx, ny = num(), num()
            if rel:
                nx, ny = x + nx, y + ny
            cur.append((nx, ny))
            x, y = nx, ny
        elif C == "H":
            nx = num()
            if rel:
                nx += x
            cur.append((nx, y))
            x = nx
        elif C == "V":
            ny = num()
            if rel:
                ny += y
            cur.append((x, ny))
            y = ny
        elif C in ("C", "S"):
            if C == "C":
                x1, y1, x2, y2, nx, ny = (num() for _ in range(6))
            else:
                x1, y1 = x, y
                x2, y2, nx, ny = (num() for _ in range(4))
            if rel:
                x1, y1, x2, y2, nx, ny = (x + x1, y + y1, x + x2, y + y2,
                                          x + nx, y + ny)
            for k in range(1, 9):
                t2 = k / 8.0
                mt = 1 - t2
                cur.append((mt ** 3 * x + 3 * mt ** 2 * t2 * x1 +
                            3 * mt * t2 ** 2 * x2 + t2 ** 3 * nx,
                            mt ** 3 * y + 3 * mt ** 2 * t2 * y1 +
                            3 * mt * t2 ** 2 * y2 + t2 ** 3 * ny))
            x, y = nx, ny
        elif C in ("Q", "T"):
            if C == "Q":
                x1, y1, nx, ny = (num() for _ in range(4))
            else:
                x1, y1 = x, y
                nx, ny = num(), num()
            if rel:
                x1, y1, nx, ny = x + x1, y + y1, x + nx, y + ny
            for k in range(1, 9):
                t2 = k / 8.0
                mt = 1 - t2
                cur.append((mt * mt * x + 2 * mt * t2 * x1 + t2 * t2 * nx,
                            mt * mt * y + 2 * mt * t2 * y1 + t2 * t2 * ny))
            x, y = nx, ny
        elif C == "A":
            _rx, _ry, _rot, _la, _sw, nx, ny = (num() for _ in range(7))
            if rel:
                nx, ny = x + nx, y + ny
            cur.append((nx, ny))
            x, y = nx, ny
        else:
            i += 1
    if cur:
        polys.append(cur)
    return polys


def _pil_render(svg_text, png_path, width):
    """Fallback rasteriser: enough SVG for our own sheets, zero dependencies."""
    from PIL import Image, ImageDraw, ImageFont

    m = re.search(r'viewBox="([\d.\- ]+)"', svg_text or "")
    vb = [float(n) for n in m.group(1).split()] if m else [0, 0, 1200, 800]
    vw, vh = vb[2] or 1200.0, vb[3] or 800.0
    scale = float(width) / vw
    height = max(1, int(vh * scale))
    img = Image.new("RGB", (int(width), height), "white")
    draw = ImageDraw.Draw(img)
    styles = _style_map(svg_text)
    try:
        font = ImageFont.load_default()
    except Exception:                                   # noqa: BLE001
        font = None

    def style_of(el):
        cls = (el.get("class") or "").split()
        decl = {}
        for c in cls:
            decl.update(styles.get(c) or {})
        for k, v in el.attrib.items():
            if k in ("fill", "stroke", "stroke-width", "stroke-dasharray",
                     "font-size"):
                decl[k] = v
        return decl

    def width_of(decl):
        try:
            return max(1, int(float(decl.get("stroke-width", 1.0)) * scale))
        except ValueError:
            return 1

    root = None
    try:
        root = ET.fromstring(svg_text.encode("utf8"))
    except ET.ParseError:
        root = None
    if root is None:
        img.save(png_path)
        return {"png": png_path, "engine": "pil", "width": int(width),
                "height": height, "parsed": False}

    def walk(el, matrix):
        tag = el.tag.split("}")[-1]
        mx = matrix
        if el.get("transform"):
            t = _xf_matrix(el.get("transform"))
            mx = (matrix[0] * t[0] + matrix[2] * t[1],
                  matrix[1] * t[0] + matrix[3] * t[1],
                  matrix[0] * t[2] + matrix[2] * t[3],
                  matrix[1] * t[2] + matrix[3] * t[3],
                  matrix[0] * t[4] + matrix[2] * t[5] + matrix[4],
                  matrix[1] * t[4] + matrix[3] * t[5] + matrix[5])
        if tag in ("g", "svg"):
            for child in el:
                walk(child, mx)
            return
        decl = style_of(el)
        stroke = _color(decl.get("stroke"), (16, 20, 24))
        fill = _color(decl.get("fill"), None)
        w = width_of(decl)

        def pt(x, y):
            X, Y = _apply(mx, float(x), float(y))
            return (X * scale, Y * scale)

        if tag == "line":
            draw.line([pt(el.get("x1", 0), el.get("y1", 0)),
                       pt(el.get("x2", 0), el.get("y2", 0))],
                      fill=stroke or (16, 20, 24), width=w)
        elif tag == "rect":
            x, y = float(el.get("x", 0)), float(el.get("y", 0))
            rw, rh = float(el.get("width", 0)), float(el.get("height", 0))
            box = [pt(x, y), pt(x + rw, y), pt(x + rw, y + rh), pt(x, y + rh)]
            if fill:
                draw.polygon(box, fill=fill)
            if stroke:
                draw.line(box + [box[0]], fill=stroke, width=w)
        elif tag == "circle":
            cx, cy = float(el.get("cx", 0)), float(el.get("cy", 0))
            r = float(el.get("r", 1))
            X, Y = pt(cx, cy)
            r *= scale * abs(mx[0] or 1)
            draw.ellipse([X - r, Y - r, X + r, Y + r], outline=stroke,
                         fill=fill, width=w)
        elif tag == "text":
            txt = "".join(el.itertext()).strip()
            if txt:
                X, Y = pt(el.get("x", 0), el.get("y", 0))
                size = float(decl.get("font-size", 12) or 12) * scale
                if font is not None:
                    draw.text((X, Y - size), txt, fill=stroke or (16, 20, 24),
                              font=font)
        elif tag == "path":
            for poly in _path_points(el.get("d")):
                pts = [pt(x, y) for x, y in poly]
                if len(pts) < 2:
                    continue
                if fill and len(pts) > 2:
                    draw.polygon(pts, fill=fill)
                draw.line(pts, fill=stroke or (16, 20, 24), width=w,
                          joint="curve")

    walk(root, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
    img.save(png_path)
    return {"png": png_path, "engine": "pil", "width": int(width),
            "height": height, "parsed": True}


# --------------------------------------------------------------------------
# 2. vector inspection
# --------------------------------------------------------------------------
def _group_bbox(svg, gid):
    """bbox of `<g id="gid">…</g>` — the drawing of one view or piece."""
    m = re.search(r'<g[^>]*id="%s".*?</g>' % re.escape(gid), svg or "", re.S)
    if not m:
        return None
    nums = [float(n) for n in _NUM.findall(re.sub(r'id="[^"]*"', "", m.group(0)))]
    xs, ys = nums[0::2], nums[1::2]
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def vector_stats(svg_text):
    """Counts and shape quality read straight off the SVG.

    ``mesh_like_paths`` is the tell of a projected/voxelised surface: a long
    chain of straight segments where a drafted curve belongs. Our parametric
    output draws cubics/arcs; a mesh projection cannot.
    """
    svg = svg_text or ""
    paths = re.findall(r"<path[^>]*\bd=\"([^\"]+)\"", svg)
    dashed = len(re.findall(r'class="[^"]*stitch', svg)) + \
        len(re.findall(r"stroke-dasharray", svg))
    vb = re.search(r'viewBox="([\d.\- ]+)"', svg)
    diag = 1000.0
    if vb:
        v = [float(x) for x in vb.group(1).split()]
        diag = math.hypot(v[2], v[3]) if len(v) >= 4 else 1000.0
    hair, seg_total, mesh, curved = 0, 0, 0, 0
    for d in paths:
        polys = _path_points(d)
        cmds = re.findall(r"[A-Za-z]", d)
        has_curve = any(c in "CcQqSsAa" for c in cmds)
        curved += 1 if has_curve else 0
        verts = sum(len(p) for p in polys)
        lens = []
        for poly in polys:
            for a, b in zip(poly, poly[1:]):
                seg = math.hypot(b[0] - a[0], b[1] - a[1])
                seg_total += 1
                lens.append(seg)
                if seg < 0.15:
                    hair += 1
        # a projected mesh is a *dense* straight chain — many vertices, each
        # step a fraction of the page diagonal. A drafted straight seam is not.
        if not has_curve and verts >= 60 and lens:
            if (sum(lens) / len(lens)) < 0.004 * diag:
                mesh += 1
    try:
        well_formed = ET.fromstring(svg.encode("utf8")) is not None
    except ET.ParseError:
        well_formed = False
    fbox = _group_bbox(svg, "front.silhouette")
    bbox = _group_bbox(svg, "back.silhouette")
    sil_parity = None
    if fbox and bbox:
        fh, bh = fbox[3] - fbox[1], bbox[3] - bbox[1]
        if max(fh, bh) > 0:
            sil_parity = round(min(fh, bh) / max(fh, bh), 4)
    return {
        "silhouette_parity": sil_parity,
        "paths": len(paths),
        "lines": len(re.findall(r"<line\b", svg)),
        "rects": len(re.findall(r"<rect\b", svg)),
        "circles": len(re.findall(r"<circle\b", svg)),
        "texts": len(re.findall(r"<text\b", svg)),
        "dashed_runs": dashed,
        "grain_arrows": len(re.findall(r'class="[^"]*grain', svg)) +
        len(re.findall(r"GRAIN", svg)),
        "notches": len(re.findall(r'class="[^"]*notch', svg)) +
        len(re.findall(r"NOTCH", svg)),
        "groups": len(re.findall(r"<g\b", svg)),
        "segments": seg_total,
        "hair_segments": hair,
        "curved_paths": curved,
        "mesh_like_paths": mesh,
        "curve_ratio": round(curved / len(paths), 4) if paths else 0.0,
        "hair_ratio": round(hair / seg_total, 5) if seg_total else 0.0,
        "well_formed": bool(well_formed),
    }


# --------------------------------------------------------------------------
# 3. pixel inspection
# --------------------------------------------------------------------------
def inspect_png(png_path):
    """Ink coverage, panel layout and front/back scale parity on the pixels."""
    try:
        from PIL import Image
    except Exception:                                   # noqa: BLE001
        return {"ok": False, "reason": "PIL unavailable"}
    try:
        img = Image.open(png_path).convert("L")
    except Exception as err:                            # noqa: BLE001
        return {"ok": False, "reason": f"{type(err).__name__}: {err}"}
    w, h = img.size
    px = img.load()
    step = max(1, min(w, h) // 500)
    ink = n = 0
    col = [0] * w
    rows = [0] * h
    for y in range(0, h, step):
        for x in range(0, w, step):
            n += 1
            if px[x, y] < 200:
                ink += 1
                col[x] += 1
                rows[y] += 1
    coverage = ink / n if n else 0.0

    # vertical bands of ink = the drawings on the page (pieces or views).
    # The title block and footer are excluded: they are text bands, not views.
    top, bot = int(h * 0.07), int(h * 0.93)
    col = [0] * w
    for y in range(top, bot, step):
        for x in range(0, w, step):
            if px[x, y] < 200:
                col[x] += 1
    panels, start, gap = [], None, 0
    for x, c in enumerate(col):
        if c:
            if start is None:
                start = x
            gap = 0
        elif start is not None:
            gap += 1
            if gap > max(8, w // 60):
                panels.append((start, x - gap))
                start = None
                gap = 0
    if start is not None:
        panels.append((start, w - 1))

    def panel_box(x0, x1):
        ys = [y for y in range(top, bot, step) if any(px[x, y] < 200
                                                      for x in range(x0, x1 + 1, step))]
        if not ys:
            return None
        return {"x0": x0, "x1": x1, "y0": ys[0], "y1": ys[-1],
                "w": x1 - x0, "h": ys[-1] - ys[0]}

    boxes = [b for b in (panel_box(a, b) for a, b in panels[:24]) if b]
    # only two real drawings of similar width can be compared (front vs back);
    # a view split by a seam gap must not be mistaken for two views
    wide = [b for b in boxes if b["w"] >= 0.08 * w]
    scale_parity = None
    if len(wide) == 2:
        wr = min(wide[0]["w"], wide[1]["w"]) / max(wide[0]["w"], wide[1]["w"], 1)
        if wr >= 0.7 and max(wide[0]["h"], wide[1]["h"], 1) > 0:
            scale_parity = round(min(wide[0]["h"], wide[1]["h"]) /
                                 max(wide[0]["h"], wide[1]["h"]), 4)

    empty_rows = sum(1 for c in rows if c == 0)
    return {
        "ok": True,
        "width": w, "height": h,
        "ink_coverage": round(coverage, 5),
        "panel_count": len(boxes),
        "panel_scale_parity": scale_parity,
        "empty_row_ratio": round(empty_rows / h, 4),
        "inked_rows": h - empty_rows,
        "aspect": round(w / h, 4) if h else 0.0,
    }


def data_url(png_path):
    with open(png_path, "rb") as fh:
        return "data:image/png;base64," + base64.b64encode(fh.read()).decode()


def snapshot(svg_text, png_path, width=1400):
    """Render + measure in one call (what the brain receives as 'vision')."""
    info = render(svg_text, png_path, width)
    info["vector"] = vector_stats(svg_text)
    info["pixels"] = inspect_png(png_path)
    info["schema"] = SCHEMA
    return info


def png_bytes(png_path):
    with open(png_path, "rb") as fh:
        return io.BytesIO(fh.read()).getvalue()
