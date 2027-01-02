"""Enterprise-style 2D pattern generated from the authored pattern-first draft when present,
else the recorded flattened garment panels, drawn 1:1 on a landscape marker sheet.

Pieces are shelf-packed side by side on a 1 cm grid, each with a magenta
seam-allowance border (cut line, 0.8 cm offset), the dashed stitch line
on the recorded outline, notch triangles at the piece extremes, a
grainline arrow and a bold in-piece label with dimensions and cut
quantity. A legend and title block (style, scale, unit, sheet, sizes,
source hash) sit in the footer. Grading lines, fastening positions and
pocket/pleat/dart details are not recorded in panel outlines and are
never invented here — the sheet declares them not drawn. Flattened
outlines are regularized (simplified/smoothed, broadly-similar L/R pairs
symmetrized) and geometrically validated; authored drafts are drawn
as authored and validated structurally.
"""
from __future__ import annotations
import hashlib
import html
import json
import math
import re
from pathlib import Path

from .stage6_products import _panels
from .pattern_geometry import regularize_panels, validate_panels

WARNING = '2D PATTERN — FLATTENED GARMENT PANELS'
SEAM_ALLOWANCE_MM = 8.0  # 0.8 cm guide drawn around every piece (approximate offset)


def _notch_points(loop) -> list:
    """Extreme vertices of a loop (min/max x and y) — the join/notch marks."""
    pts = [(float(x), float(y)) for x, y in loop]
    if len(pts) < 3:
        return []
    seen: list[tuple[float, float]] = []
    for pick in (min(pts, key=lambda q: q[0]), max(pts, key=lambda q: q[0]),
                 min(pts, key=lambda q: q[1]), max(pts, key=lambda q: q[1])):
        if pick not in seen:
            seen.append(pick)
    return seen


def _offset_loop(loop, dist: float = SEAM_ALLOWANCE_MM) -> list[tuple[float, float]]:
    """Outward miter offset of a polygon loop by `dist` mm (clamped), used
    only as the dashed seam-allowance guide around the recorded outline."""
    pts = [(float(x), float(y)) for x, y in loop]
    if len(pts) < 3:
        return []
    cx = sum(q[0] for q in pts) / len(pts)
    cy = sum(q[1] for q in pts) / len(pts)

    def unit(ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy) or 1.0
        return dx / length, dy / length

    out = []
    for i, (x, y) in enumerate(pts):
        px, py = pts[i - 1]
        nx, ny = pts[(i + 1) % len(pts)]
        e1 = unit(px, py, x, y)
        e2 = unit(x, y, nx, ny)
        mx, my = -(e1[1] + e2[1]), e1[0] + e2[0]
        ml = math.hypot(mx, my)
        if ml < 1e-9:
            out.append((x, y))
            continue
        mx, my = mx / ml, my / ml
        if (x - cx) * mx + (y - cy) * my < 0:
            mx, my = -mx, -my
        cos_half = math.sqrt(max(0.0, (1 + e1[0] * e2[0] + e1[1] * e2[1]) / 2)) or 1.0
        miter = min(dist / max(cos_half, 0.35), 3 * dist)
        out.append((x + mx * miter, y + my * miter))
    return out


def _panels_from_doc(doc, layer_label=None):
    """Panels sampled from a pattern-first document's seamlines (the same
    sampling the pattern-first exporter uses). With a layer label the panel
    is attributed to that garment layer ('Shirt (cotton)' / 'Front')."""
    from fitme.pattern_first.export import _sample

    panels = []
    for piece in doc.get('pieces') or []:
        line = []
        edge_pts = {}
        for edge in piece.get('seamline') or []:
            pts = _sample(edge)
            if pts:
                edge_pts[edge.get('id')] = pts
                line.extend(pts[:-1])
        if len(line) < 3:
            continue
        pts = [(float(x), float(y)) for x, y in line]
        # Balance/mating notches recorded on the piece (edge + fraction of
        # edge length) become sheet notch points; internal lines (placket
        # button ticks, cuff-placket slash) become sheet markings.
        notch_points = []
        for notch in piece.get('notches') or []:
            epts = edge_pts.get(notch.get('edge'))
            if not epts or len(epts) < 2:
                continue
            try:
                frac = float(notch.get('fraction', 0.5))
            except (TypeError, ValueError):
                continue
            segs = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(epts, epts[1:])]
            total = sum(segs)
            if total <= 0:
                continue
            dist = min(max(frac, 0.0), 1.0) * total
            acc = 0.0
            placed = False
            for (a, b), seg in zip(zip(epts, epts[1:]), segs):
                if acc + seg >= dist:
                    t = 0.0 if seg <= 0 else (dist - acc) / seg
                    notch_points.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
                    placed = True
                    break
                acc += seg
            if not placed:
                notch_points.append(tuple(float(v) for v in epts[-1]))
        internal_paths = []
        for edge in piece.get('internal_lines') or []:
            try:
                ipts = [(float(x), float(y)) for x, y in _sample(edge)]
            except Exception:
                continue
            if len(ipts) >= 2:
                internal_paths.append(ipts)
        name = str(piece.get('name') or piece.get('id') or 'Piece')
        if layer_label:
            piece_field, panel_field, layer_field = layer_label, name, layer_label
        elif ' / ' in name:
            piece_field, panel_field = name.split(' / ', 1)
            layer_field = piece_field
        else:
            piece_field = panel_field = name
            layer_field = None
        grain = piece.get('grainline')
        rag_record = (doc.get('provenance') or {}).get('rag_agent') or {}
        panels.append({'piece': piece_field, 'panel_name': panel_field, 'layer': layer_field,
                       'rag_chunks': sorted({r.get('slug') for r in rag_record.get('retrieved') or [] if r.get('slug')}),
                       'inferred': bool((doc.get('provenance') or {}).get('inferred_from_panel_labels')),
                       'source_kind': 'drafted', 'loops': [pts],
                       'bounds': (min(q[0] for q in pts), min(q[1] for q in pts),
                                  max(q[0] for q in pts), max(q[1] for q in pts)),
                       'cut_quantity': piece.get('cut_qty') or 1,
                       'seam_allowance_mm': piece.get('seam_allowance_mm'),
                       'grainline_pts': grain if isinstance(grain, list) and len(grain) == 2 else None,
                       'notch_points': notch_points, 'internal_paths': internal_paths})
    return panels or None


def _pattern_ir_panels(folder):
    # Panels from the folder's verified pattern_ir.json (qc PASS, no
    # Edna hold) - the single source every renderer draws from.
    try:
        from fitme.pattern_first.job import load_pattern_ir
        doc = load_pattern_ir(folder)
        return _panels_from_doc(doc) if doc else None
    except Exception:
        return None


def _draft_panels(folder):
    """Panels from the authored pattern-first.json source draft, or None
    when absent/invalid."""
    path = Path(folder) / 'pattern-first.json'
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4_000_000:
            return None
        from fitme.pattern_first.validate import validate as _validate_doc

        doc = json.loads(path.read_text(encoding='utf-8'))
        if _validate_doc(doc).get('status') != 'PASS':
            return None
        return _panels_from_doc(doc)
    except Exception:
        return None


def _matches_layer(piece_text, label):
    """Does a flattened panel's component label belong to a drafted layer?
    Flattened labels look like 'SHIRT (COTTON)' or '00 shirt'."""
    name = str(label or '').split('(')[0].strip().upper()
    text = re.sub(r'[^A-Z0-9 ]', ' ', str(piece_text or '').upper())
    text = re.sub(r'^\s*\d+\s*', '', text).strip()
    return bool(name) and name in text


def _panel_kind(panel, source_file=None):
    kind = panel.get('source_kind')
    if kind in ('drafted', 'flattened'):
        return kind
    return 'drafted' if source_file == 'pattern-first.json' else 'flattened'


def _regularize_mixed(panels, source_file=None):
    """Regularize only the flattened panels; drafted panels stay as authored.
    Returns (panels2, adjustments) with order preserved."""
    idx = [i for i, p in enumerate(panels) if _panel_kind(p, source_file) == 'flattened']
    if not idx:
        return list(panels), []
    sub, adjustments = regularize_panels([panels[i] for i in idx])
    out = list(panels)
    for i, replaced in zip(idx, sub):
        out[i] = replaced
    return out, adjustments


def _resolved_panels(folder, panels=None, generated=None):
    """(panels, source_label, source_file): the authored pattern-first
    draft wins; else drafted pieces from generated pattern-first blocks for
    the layers they cover plus flattened panels for the rest; else the
    flattened fit panels."""
    if panels is not None:
        return panels, None, None
    from_ir = _pattern_ir_panels(folder)
    if from_ir:
        return from_ir, 'pattern_ir.json (verified numbered draft)', 'pattern_ir.json'
    drafted = _draft_panels(folder)
    if drafted:
        return drafted, 'pattern-first.json (authored source draft)', 'pattern-first.json'
    flat = _panels(folder)
    if generated:
        gen_panels = []
        for label, doc in generated:
            try:
                gen_panels.extend(_panels_from_doc(doc, layer_label=label) or [])
            except Exception:
                continue
        if gen_panels:
            labels = [label for label, _doc in generated]
            kept = [p for p in (flat or [])
                    if not any(_matches_layer(p.get('piece'), label) for label in labels)]
            for panel in kept:
                panel.setdefault('source_kind', 'flattened')
            if kept:
                return (gen_panels + kept,
                        'pattern-first generated draft + flattened garment panels',
                        'pattern-first-generated')
            return (gen_panels,
                    'pattern-first generated draft (deterministic blocks from the garment spec)',
                    'pattern-first-generated')
    if flat:
        for panel in flat:
            panel.setdefault('source_kind', 'flattened')
        return flat, 'pattern.svg (flattened fit panels)', 'pattern.svg'
    return None, 'pattern.svg (flattened fit panels)', 'pattern.svg'


def _draft_grainline_text(gpts) -> str:
    try:
        (ax, ay), (bx, by) = gpts
        ang = abs(math.degrees(math.atan2(abs(by - ay), abs(bx - ax) or 1e-9)))
    except Exception:
        return 'vertical \u2014 warp (as laid)'
    if abs(ang - 90) <= 5:
        return 'vertical \u2014 warp (as drafted)'
    if ang <= 5:
        return 'horizontal \u2014 weft (as drafted)'
    return f'drafted grainline {ang:.0f}\u00b0 from horizontal'


def measurements(folder, panels=None, source_label=None, source_file=None, generated=None):
    if panels is None:
        panels, source_label, source_file = _resolved_panels(folder, generated=generated)
    if not panels:
        return None
    kinds = [_panel_kind(p, source_file) for p in panels]
    for panel, kind in zip(panels, kinds):
        panel.setdefault('source_kind', kind)
    drafted_all = all(k == 'drafted' for k in kinds)
    any_flat = any(k == 'flattened' for k in kinds)
    panels_r, adjustments = _regularize_mixed(panels, source_file)
    if source_file == 'pattern-first-generated':
        blob = (json.dumps(generated, sort_keys=True, ensure_ascii=False, default=str).encode('utf-8')
                if generated else
                json.dumps([[p.get('piece'), p.get('panel_name'), p.get('bounds')] for p in panels], default=str).encode('utf-8'))
        try:
            blob += b'\n' + (Path(folder) / 'pattern.svg').read_bytes()
        except OSError:
            pass
        revision = hashlib.sha256(blob).hexdigest()
    else:
        path = Path(folder) / (source_file or 'pattern.svg')
        try:
            revision = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            return None
    rows = []
    for n, p in enumerate(panels_r, 1):
        x0, y0, x1, y1 = p['bounds']
        perimeter = sum(math.hypot(b[0]-a[0], b[1]-a[1])
                        for loop in p['loops'] for a,b in zip(loop, loop[1:]+loop[:1]))
        gpts = p.get('grainline_pts')
        rows.append({'index': n, 'component': p['piece'], 'panel': p['panel_name'],
                     'width_mm': round(x1-x0, 2), 'height_mm': round(y1-y0, 2),
                     'total_outline_length_mm': round(perimeter, 2),
                     'outline_count': len(p['loops']),
                     'cut_quantity': int(p.get('cut_quantity') or 1),
                     'grainline': _draft_grainline_text(gpts) if gpts else 'vertical \u2014 warp (as laid)',
                     'notches': sum(len(_notch_points(loop)) for loop in p['loops']),
                     'source': kinds[n - 1],
                     'rag_chunks': p.get('rag_chunks') or [],
                     'seam_allowance_mm': float(p.get('seam_allowance_mm') or SEAM_ALLOWANCE_MM),
                     'seam_allowance': float(p.get('seam_allowance_mm') or SEAM_ALLOWANCE_MM)})
    if source_file == 'pattern-first.json':
        first_limitation = 'Pieces are drawn from the authored pattern-first source draft (structurally validated); curves are sampled from the authored seamlines.'
    elif drafted_all:
        first_limitation = 'Pieces are drafted by deterministic pattern-first blocks generated from the garment spec and the recorded body measurements; curves are sampled from the drafted seamlines.'
    elif any_flat and kinds.count('drafted'):
        first_limitation = ('Pieces marked drafted are generated by deterministic pattern-first blocks from the garment spec and body measurements; '
                            'pieces marked flattened come from the recorded garment panels because no draft block covers that layer. '
                            'Calibrate the drafted pieces against the garment before cutting.')
    else:
        first_limitation = 'Generated by flattening the recorded garment panels; linked or connected topology can distort a piece outline.'
    _rag_slugs = []
    for panel in panels_r:
        for slug in panel.get('rag_chunks') or []:
            if slug not in _rag_slugs:
                _rag_slugs.append(slug)
    limitations = [
        first_limitation,
        'Validate seam allowances, grain direction, notches and cut quantities for your fabric before cutting.',
        'Measurements reflect coordinates rounded to 0.01 mm in the recorded source.',
        'The magenta border is an approximate 0.8 cm seam-allowance offset of the recorded outline (dashed stitch line); cut on the border only where your construction calls for that allowance, and verify it for your fabric.',
        'Grading lines, button/zipper positions and pocket/pleat/dart details are not recorded in the panel outlines; take them from the garment spec/construction sheet and mark them on the printed pattern.',
        'Check garment construction, size and a physical prototype before making an independently approved pattern.']
    if _rag_slugs:
        limitations.insert(1, f"Drafted pieces were generated and checked by the pattern-first RAG agent (knowledge chunks: {', '.join(_rag_slugs[:4])}); parameter choices and validation are recorded in the pattern document provenance (rag_agent).")
    if any(p.get('inferred') for p in panels_r):
        limitations.append('Some drafted layers were inferred from the recorded panel labels in pattern.svg because this job carries no outfit spec; verify the layer identification against the garment.')
    if any_flat:
        limitations.append('Flattened outlines are regularized for this sheet (smoothed, simplified to 2.5 mm, broadly-similar L/R pairs symmetrized \u2014 see geometry_validation.pair_adjustments); the recorded source file remains canonical.')
    method = 'Axis-aligned extents and sum of polygon-loop lengths; extents are not POM or individual seam lengths.'
    if any_flat:
        method += ' Flattened outlines regularized as described in limitations before measuring; drafted outlines measured as drafted.'
    return {'status':WARNING, 'source':source_label or source_file or 'pattern.svg',
            'source_file': source_file,
            'source_sha256':revision, 'units':'mm', 'panels':rows,
            'regularized': any_flat,
            'mixed_sources': bool(any_flat and kinds.count('drafted')),
            'drafted_pieces': kinds.count('drafted'),
            'flattened_pieces': kinds.count('flattened'),
            'rag_chunks': _rag_slugs,
            'geometry_validation': validate_panels(panels_r, adjustments),
            'measurement_method':method,
            'limitations':limitations}

def _style_name(folder, panels):
    """Best available garment/style name for the title block (recorded only)."""
    try:
        spec = json.loads((Path(folder) / 'spec.json').read_text(encoding='utf-8'))
        for key in ('name', 'title', 'outfit', 'garment_id'):
            value = spec.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    except Exception:
        pass
    for p in panels or []:
        piece = str(p.get('piece') or '').strip()
        if piece and piece != 'Unlabelled':
            return piece
    return 'Recorded garment'


def svg(folder, generated=None):
    """Enterprise-style 1:1 marker sheet: pieces shelf-packed side by side
    on a 1 cm grid (landscape), each with a magenta seam-allowance border
    (cut line), the dashed stitch line on the recorded outline, notch
    triangles, a grainline arrow and a bold in-piece label. Legend and
    title block sit in the footer; grading/fastenings/pockets are NOT
    recorded in panel outlines and are declared as such, never invented."""
    panels, source_label, source_file = _resolved_panels(folder, generated=generated)
    doc = measurements(folder, panels, source_label, source_file, generated=generated) if panels else None
    if not doc or not panels:
        return None
    panels, _adjustments = _regularize_mixed(panels, source_file)
    esc = lambda v: html.escape(str(v), quote=True)
    sa = SEAM_ALLOWANCE_MM
    style_name = _style_name(folder, panels).upper()

    # --- shelf-pack pieces side by side (tallest first), keep numbering ---
    items = []
    for p, info in zip(panels, doc['panels'], strict=True):
        lo_x, lo_y, hi_x, hi_y = p['bounds']
        w, h = hi_x - lo_x, hi_y - lo_y
        items.append({'p': p, 'info': info, 'w': w, 'h': h,
                      'cell_w': w + 2 * sa + 26, 'cell_h': h + 2 * sa + 26})
    total_area = sum(i['cell_w'] * i['cell_h'] for i in items)
    target_w = max(max(i['cell_w'] for i in items), math.sqrt(total_area) * 1.5)
    target_w = min(target_w, 2600.0)
    x = y = 0.0
    row_h = 0.0
    used_w = 0.0
    for it in sorted(items, key=lambda i: -i['cell_h']):
        if x > 0 and x + it['cell_w'] > target_w:
            x = 0.0
            y += row_h
            row_h = 0.0
        it['px'] = x + sa + 13
        it['py'] = y + sa + 13
        x += it['cell_w']
        row_h = max(row_h, it['cell_h'])
        used_w = max(used_w, x)
    packed_h = y + row_h

    margin = 20.0
    header_h = 66.0
    ruler_h = 16.0
    layout_y = header_h + ruler_h
    footer_h = 150.0
    page_width = max(used_w + 2 * margin, 800.0)
    height = layout_y + packed_h + footer_h + 12
    layout_x1 = page_width - margin
    layout_y1 = layout_y + packed_h

    # --- 1 cm grid over the layout area + centimetre ruler ---
    minor, major = [], []
    gx = margin
    while gx <= layout_x1 + 0.01:
        (major if round(gx) % 100 == 0 else minor).append(
            f'M {gx:.0f} {layout_y:.0f} V {layout_y1:.0f}')
        gx += 10
    gy = layout_y
    while gy <= layout_y1 + 0.01:
        (major if round(gy) % 100 == 0 else minor).append(
            f'M {margin:.0f} {gy:.0f} H {layout_x1:.0f}')
        gy += 10
    grid = ''
    if minor:
        grid += f'<path class="grid-minor" d="{" ".join(minor)}"/>'
    if major:
        grid += f'<path class="grid-major" d="{" ".join(major)}"/>'
    ruler = []
    cm = 0
    while margin + cm * 100 <= layout_x1 + 0.01:
        tx = margin + cm * 100
        ruler.append(f'M {tx:.0f} {header_h + 5:.0f} V {header_h + 12:.0f}')
        ruler.append(f'<text class="ruler-text" x="{tx:.0f}" y="{header_h + 15:.0f}" '
                     f'text-anchor="middle">{cm}</text>')
        cm += 10

    # --- pieces ---
    parts = []
    for it in items:
        p, info, w, h = it['p'], it['info'], it['w'], it['h']
        lo_x, lo_y = p['bounds'][0], p['bounds'][1]
        ox = margin + it['px']
        oy = layout_y + it['py']
        stitch, allow, notches = [], [], []
        for loop in p['loops']:
            stitch.append('M' + ' L'.join(
                f'{ox + px - lo_x:.2f} {oy + py - lo_y:.2f}' for px, py in loop) + ' Z')
            off = _offset_loop(loop)
            if off:
                allow.append('M' + ' L'.join(
                    f'{ox + px - lo_x:.2f} {oy + py - lo_y:.2f}' for px, py in off) + ' Z')
        # Notches: the drafted piece's recorded balance/mating notches when
        # present (single front / double back distinction survives), else
        # the loop-extreme triangles used for flattened panels.
        _loop0 = p['loops'][0] if p['loops'] else [(lo_x, lo_y)]
        _ccx = ox + sum(q[0] for q in _loop0) / len(_loop0) - lo_x
        _ccy = oy + sum(q[1] for q in _loop0) / len(_loop0) - lo_y
        notch_src = [(float(x), float(y)) for x, y in (p.get('notch_points') or [])]
        if not notch_src:
            notch_src = [pt for loop in p['loops'] for pt in _notch_points(loop)]
        for vx, vy in notch_src:
            sx, sy = ox + vx - lo_x, oy + vy - lo_y
            dx, dy = sx - _ccx, sy - _ccy
            dl = math.hypot(dx, dy) or 1.0
            dx, dy = dx / dl, dy / dl
            ax, ay = sx + dx * 6, sy + dy * 6
            bx, by = sx - dx * 1.5 - dy * 4, sy - dy * 1.5 + dx * 4
            gx2, gy2 = sx - dx * 1.5 + dy * 4, sy - dy * 1.5 - dx * 4
            notches.append(f'M {ax:.2f} {ay:.2f} L {bx:.2f} {by:.2f} L {gx2:.2f} {gy2:.2f} Z')
        internal_svg = ''.join(
            '<path class="internal" d="M' + ' L'.join(
                f'{ox + ix - lo_x:.2f} {oy + iy - lo_y:.2f}' for ix, iy in path) + '"/>'
            for path in (p.get('internal_paths') or []))
        panel = str(info['panel'] or '').strip()
        piece = str(info['component'] or '').strip()
        name = panel if panel and panel != 'Unlabelled' else piece
        if not name or name == 'Unlabelled':
            name = 'Piece'
        sub = piece if piece and piece != 'Unlabelled' and piece.lower() != name.lower() else ''
        name_txt = f"{info['index']}. {name}".upper()
        fs = min(28.0, max(7.0, (w - 26) / max(0.62 * len(name_txt), 1)))
        fs = min(fs, max(7.0, h * 0.18))
        dim_txt = f"Width {w:.2f} mm \u00d7 Height {h:.2f} mm"
        dim_fs = min(max(6.0, min(9.0, fs * 0.45)), max(5.5, (w - 18) / max(0.55 * len(dim_txt), 1)))
        cx = ox + w * 0.55
        cy = oy + h * 0.52
        lines = [(name_txt, fs, 'piece-name')]
        if sub:
            lines.append((sub.upper()[:40], dim_fs + 1.5, 'piece-sub'))
        lines.append((f"(cut {int(info.get('cut_quantity') or 1)}x \u00b7 {info.get('source') or 'flattened'})", dim_fs + 0.5, 'piece-sub'))
        if h >= 140:
            lines.append((f"seam allow. {float(info.get('seam_allowance_mm') or SEAM_ALLOWANCE_MM):.0f} mm", dim_fs + 0.5, 'piece-sub'))
        lines.append((dim_txt, dim_fs, 'piece-sub'))
        yy = cy - sum(s for _, s, _ in lines) * 0.72
        label_svg = []
        for txt, s, cls in lines:
            yy += s
            label_svg.append(f'<text class="{cls}" x="{cx:.2f}" y="{yy:.2f}" '
                             f'font-size="{s:.1f}" text-anchor="middle">{esc(txt[:64])}</text>')
            yy += s * 0.45
        ah = max(5.0, fs * 0.4)
        gpts = p.get('grainline_pts')
        if gpts:
            (gax, gay), (gbx, gby) = gpts
            gdx, gdy = float(gbx) - float(gax), float(gby) - float(gay)
            gdl = math.hypot(gdx, gdy) or 1.0
            gdx, gdy = gdx / gdl, gdy / gdl
            gcx = ox + (float(gax) + float(gbx)) / 2 - lo_x
            gcy = oy + (float(gay) + float(gby)) / 2 - lo_y
            ghalf = min(w, h) * 0.42
            gx1, gy1 = gcx - gdx * ghalf, gcy - gdy * ghalf
            gx2, gy2 = gcx + gdx * ghalf, gcy + gdy * ghalf
            gpx, gpy = -gdy, gdx
            grain = (f'M {gx1:.2f} {gy1:.2f} L {gx2:.2f} {gy2:.2f} '
                     f'M {gx1 + gdx * ah + gpx * ah * 0.55:.2f} {gy1 + gdy * ah + gpy * ah * 0.55:.2f} L {gx1:.2f} {gy1:.2f} '
                     f'L {gx1 + gdx * ah - gpx * ah * 0.55:.2f} {gy1 + gdy * ah - gpy * ah * 0.55:.2f} '
                     f'M {gx2 - gdx * ah + gpx * ah * 0.55:.2f} {gy2 - gdy * ah + gpy * ah * 0.55:.2f} L {gx2:.2f} {gy2:.2f} '
                     f'L {gx2 - gdx * ah - gpx * ah * 0.55:.2f} {gy2 - gdy * ah - gpy * ah * 0.55:.2f}')
        else:
            gx_line = ox + w * 0.26
            gy1, gy2 = oy + h * 0.06, oy + h * 0.94
            grain = (f'M {gx_line:.2f} {gy1:.2f} V {gy2:.2f} '
                     f'M {gx_line - ah * 0.55:.2f} {gy1 + ah:.2f} L {gx_line:.2f} {gy1:.2f} '
                     f'L {gx_line + ah * 0.55:.2f} {gy1 + ah:.2f} '
                     f'M {gx_line - ah * 0.55:.2f} {gy2 - ah:.2f} L {gx_line:.2f} {gy2:.2f} '
                     f'L {gx_line + ah * 0.55:.2f} {gy2 - ah:.2f}')
        parts.append(
            f'<g><title>{esc(name_txt)}</title>'
            + (f'<path class="allow" d="{" ".join(allow)}"/>' if allow else '')
            + f'<path class="stitch" d="{" ".join(stitch)}"/>'
            + (f'<path class="notch" d="{" ".join(notches)}"/>' if notches else '')
            + f'<path class="grain" d="{grain}"/>'
            + internal_svg
            + ''.join(label_svg)
            + '</g>')

    # --- header ---
    if doc.get('mixed_sources'):
        _hdr_from = 'Enterprise 2D pattern: pieces tagged drafted come from deterministic pattern-first blocks generated from the garment spec and body measurements; pieces tagged flattened are the recorded garment panels, regularized.'
    elif doc.get('drafted_pieces') and not doc.get('flattened_pieces'):
        _hdr_from = 'Enterprise 2D pattern from deterministic pattern-first drafted blocks (generated from the garment spec and body measurements).'
    else:
        _hdr_from = 'Enterprise 2D pattern from the recorded garment panels, regularized.'
    header = (
        f'<rect x="0" y="0" width="{page_width:.0f}" height="{header_h + 2:.0f}" class="hdr-bg"/>'
        f'<text x="{margin:.0f}" y="26" class="hdr-title">2D PATTERN \u2014 {esc(style_name[:56])}</text>'
        f'<text x="{margin:.0f}" y="45" class="hdr-sub">{esc(_hdr_from)} Drawn true size (1:1) on a 1 cm grid, pieces laid out side by side as on the fabric. Magenta border = seam-allowance / cut line; dashed black = stitch line; triangles = notches; double arrow = grainline; red dashed = internal marks (button ticks, placket slash).</text>'
        f'<text x="{margin:.0f}" y="59" class="hdr-sub">Print at 100% and verify the grid and scale bar (each square = 1 cm). Per-piece seam allowances are printed on the pieces and listed in measurements.json; hems, cuffs and yokes may use different allowances. Grading lines and details not in the drafted block are not drawn \u2014 mark them from the garment spec before cutting.</text>')

    # --- footer: legend (left) + title block (right) ---
    fy = layout_y1 + 10
    leg_w = (page_width - 2 * margin) * 0.55
    tb_x = margin + leg_w + 12
    tb_w = page_width - margin - tb_x
    legend_rows = [
        ('allow', 'SEAM ALLOWANCE BORDER \u2014 cut on this line (0.8 cm guide around every piece)'),
        ('stitch', 'STITCH LINE \u2014 drafted or recorded seamline; join pieces on this line'),
        ('notch', 'NOTCH \u2014 match notches when joining; edges between notches are the fitting lines'),
        ('grain', 'Grainline shown \u2014 warp direction as laid (double arrow on every piece)'),
        ('grid', 'GRID \u2014 1 cm squares; the sheet is 1:1 true size, verify with a ruler'),
    ]
    leg = [f'<rect x="{margin:.0f}" y="{fy:.0f}" width="{leg_w:.0f}" height="{footer_h - 8:.0f}" class="box"/>',
           f'<text x="{margin + 6:.0f}" y="{fy + 13:.0f}" class="leg-b">LEGEND</text>']
    ry = fy + 26
    for kind, txt in legend_rows:
        if kind == 'allow':
            sample = f'<path d="M {margin + 6:.0f} {ry - 2:.0f} H {margin + 38:.0f}" class="allow"/>'
        elif kind == 'stitch':
            sample = f'<path d="M {margin + 6:.0f} {ry - 2:.0f} H {margin + 38:.0f}" class="stitch"/>'
        elif kind == 'notch':
            sample = (f'<path d="M {margin + 22:.0f} {ry - 6:.0f} L {margin + 16:.0f} {ry + 2:.0f} '
                      f'L {margin + 28:.0f} {ry + 2:.0f} Z" class="notch"/>')
        elif kind == 'grain':
            sample = (f'<path d="M {margin + 6:.0f} {ry - 2:.0f} H {margin + 38:.0f} '
                      f'M {margin + 11:.0f} {ry - 5:.0f} L {margin + 6:.0f} {ry - 2:.0f} L {margin + 11:.0f} {ry + 1:.0f} '
                      f'M {margin + 33:.0f} {ry - 5:.0f} L {margin + 38:.0f} {ry - 2:.0f} L {margin + 33:.0f} {ry + 1:.0f}" class="grain"/>')
        else:
            sample = (f'<rect x="{margin + 6:.0f}" y="{ry - 6:.0f}" width="32" height="9" class="grid-sw"/>'
                      f'<path d="M {margin + 14:.0f} {ry - 6:.0f} V {ry + 3:.0f} M {margin + 22:.0f} {ry - 6:.0f} V {ry + 3:.0f} '
                      f'M {margin + 30:.0f} {ry - 6:.0f} V {ry + 3:.0f}" class="grid-major"/>')
        leg.append(sample)
        leg.append(f'<text x="{margin + 44:.0f}" y="{ry + 1:.0f}" class="leg">{esc(txt)}</text>')
        ry += 17
    leg.append(f'<text x="{margin + 6:.0f}" y="{ry + 2:.0f}" class="leg">NOT drawn unless drafted above: grading lines (base size only), pockets, pleats, darts \u2014 mark them from the garment spec.</text>')
    _sy = ry + 14
    leg.append(f'<path d="M {margin + 6:.0f} {_sy:.0f} H {margin + 106:.0f}" class="scale-bar"/>')
    for _sx, _sl in ((0, '0'), (50, '50'), (100, '100 mm')):
        leg.append(f'<path d="M {margin + 6 + _sx:.0f} {_sy - 3:.0f} V {_sy + 3:.0f}" class="scale-bar"/>')
        leg.append(f'<text x="{margin + 6 + _sx:.0f}" y="{_sy + 13:.0f}" class="leg" text-anchor="middle">{_sl}</text>')
    leg.append(f'<text x="{margin + 118:.0f}" y="{_sy + 3:.0f}" class="leg">SCALE BAR \u2014 100 mm at 1:1 (verify after printing)</text>')
    legend_svg = ''.join(leg)

    sha = str(doc.get('source_sha256') or '')
    tb_rows = [
        ('STYLE', style_name[:40]),
        ('SCALE', '1:1 TRUE SIZE (MM) \u2014 PRINT AT 100%'),
        ('UNIT', 'MM \u00b7 GRID 1 CM'),
        ('SHEET', '1 OF 1'),
        ('SEAM ALLOWANCE', '0.8 CM (8 MM)'),
        ('SIZES', 'BASE SIZE (AS MEASURED) \u2014 NO GRADE RULES, NOT GRADED'),
        ('SOURCE', f"{source_file} \u00b7 {sha[:10]}" + ('\u2026' if len(sha) > 10 else '')),
    ]
    tb = [f'<rect x="{tb_x:.0f}" y="{fy:.0f}" width="{tb_w:.0f}" height="{footer_h - 8:.0f}" class="box"/>']
    ty = fy + 15
    for lab, val in tb_rows:
        tb.append(f'<text x="{tb_x + 6:.0f}" y="{ty:.0f}" class="tb-label">{esc(lab)}</text>')
        tb.append(f'<text x="{tb_x + 62:.0f}" y="{ty:.0f}" class="tb-val">{esc(val)}</text>')
        tb.append(f'<path d="M {tb_x + 58:.0f} {ty - 8:.0f} V {ty + 3:.0f}" class="box-line"/>')
        ty += 17
    tb.append(f'<path d="M {tb_x:.0f} {fy + 18:.0f} H {tb_x + tb_w:.0f}" class="box-line"/>')
    titleblock_svg = ''.join(tb)

    style = ('<style>'
             '.grid-minor{stroke:#eae5d5;stroke-width:.25;fill:none}'
             '.grid-major{stroke:#dcd4bd;stroke-width:.4;fill:none}'
             '.grid-sw{fill:#fbf9f2;stroke:#c9bfa4;stroke-width:.4}'
             '.stitch{fill:#ffffff;fill-rule:evenodd;stroke:#161616;stroke-width:.55;stroke-dasharray:3.2 1.7}'
             '.allow{fill:none;stroke:#c2187a;stroke-width:.6}'
             '.notch{fill:#161616}'
             '.grain{fill:none;stroke:#161616;stroke-width:.6}'
             '.piece-name{font-family:Arial,sans-serif;font-weight:bold;fill:#141414;paint-order:stroke;stroke:#ffffff;stroke-width:3.5px;stroke-linejoin:round}'
             '.piece-sub{font-family:Arial,sans-serif;fill:#2b2b2b;paint-order:stroke;stroke:#ffffff;stroke-width:2.5px;stroke-linejoin:round}'
             '.hdr-bg{fill:#ffffff}'
             '.hdr-title{font-family:Arial,sans-serif;font-size:15px;font-weight:bold;fill:#8f1d1d}'
             '.hdr-sub{font-family:Arial,sans-serif;font-size:6.8px;fill:#333333}'
             '.ruler-text{font-family:Arial,sans-serif;font-size:5px;fill:#6b5b3e}'
             '.internal{fill:none;stroke:#8f1d1d;stroke-width:.55;stroke-dasharray:2.4 1.5}'
             '.scale-bar{stroke:#161616;stroke-width:.7;fill:none}'
             '.layout-edge{fill:none;stroke:#b09a63;stroke-width:.6}'
             '.box{fill:#ffffff;stroke:#8a8a8a;stroke-width:.5}'
             '.box-line{stroke:#9a9a9a;stroke-width:.35;fill:none}'
             '.leg{font-family:Arial,sans-serif;font-size:6.2px;fill:#222222}'
             '.leg-b{font-family:Arial,sans-serif;font-size:7px;font-weight:bold;fill:#222222}'
             '.tb-label{font-family:Arial,sans-serif;font-size:6.2px;font-weight:bold;fill:#222222}'
             '.tb-val{font-family:Arial,sans-serif;font-size:6.2px;fill:#222222}'
             '</style>')
    _aria = esc(str(source_label or 'recorded panels'))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_width:.2f}mm" height="{height:.2f}mm" '
            f'viewBox="0 0 {page_width:.2f} {height:.2f}" role="img" aria-label="2D pattern sheet (1:1) \u2014 {_aria}">'
            f'<title>2D pattern sheet (1:1) \u2014 {_aria}</title>{style}'
            f'<rect width="{page_width:.2f}" height="{height:.2f}" fill="#fdfcf7"/>'
            + grid
            + f'<rect x="{margin:.0f}" y="{layout_y:.0f}" width="{layout_x1 - margin:.2f}" height="{packed_h:.2f}" class="layout-edge"/>'
            + ''.join(ruler)
            + ''.join(parts)
            + header + legend_svg + titleblock_svg
            + '</svg>')


def json_document(folder, generated=None):
    result=measurements(folder, generated=generated)
    return json.dumps(result, ensure_ascii=False, indent=2)+'\n' if result else None


def overview(folder, generated=None):
    """Screen-readable card layout, preserving each recorded outline's aspect ratio.

    Every card is scaled independently to fit; only the separate 1:1 export
    is print-scale.
    """
    panels, source_label, source_file = _resolved_panels(folder, generated=generated)
    doc = measurements(folder, panels, source_label, source_file, generated=generated) if panels else None
    if not doc:
        return None
    panels, _adjustments = _regularize_mixed(panels, source_file)
    esc = lambda v: html.escape(str(v), quote=True)
    width, card_width, card_height, gap, margin = 1280, 600, 490, 28, 26
    columns = 2
    rows = (len(panels) + columns - 1) // columns
    height = 180 + rows * (card_height + gap) + 30
    if doc.get('mixed_sources'):
        _ov_title = '2D PATTERN \u2014 DRAFTED + FLATTENED PIECES'
        _ov_from = 'Drafted pieces come from deterministic pattern-first blocks; flattened pieces are the recorded garment panels, regularized \u2014 each card tags its source.'
    elif doc.get('drafted_pieces') and not doc.get('flattened_pieces'):
        _ov_title = '2D PATTERN \u2014 PATTERN-FIRST DRAFTED BLOCKS'
        _ov_from = 'Generated 2D pattern from deterministic pattern-first blocks drafted from the garment spec and body measurements \u2014 each piece labelled with dimensions and a grainline.'
    else:
        _ov_title = '2D PATTERN \u2014 FLATTENED GARMENT PANELS'
        _ov_from = 'Generated 2D pattern from the garment panels flattened to 2D \u2014 each piece labelled with dimensions and a grainline.'
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="2D pattern overview from flattened garment panels">',
           '<title>2D pattern overview — flattened garment panels</title>',
           '<defs><marker id="arrow" markerWidth="7" markerHeight="7" refX="3.5" refY="3.5" orient="auto-start-reverse" markerUnits="strokeWidth"><path d="M 0 0 L 7 3.5 L 0 7 Z" fill="#276797"/></marker></defs>',
           '<rect width="100%" height="100%" fill="#f4f6f8"/><g font-family="Arial,sans-serif">',
           f'<text x="30" y="39" font-size="23" font-weight="bold" fill="#9d2424">{_ov_title}</text>',
           f'<text x="30" y="67" font-size="16" fill="#273a49">{_ov_from}</text>',
           '<text x="30" y="92" font-size="15" fill="#273a49">Dimensions are bounding extents in millimetres. Each panel is scaled separately here for readability; the 1:1 export is print-scale.</text>',
           '<text x="30" y="116" font-size="15" fill="#273a49">Screen view (enlarged for reading): dashed magenta = seam allowance, triangles = notches, double arrow = grainline. Download the original-size 1:1 pattern for print.</text>',
           f'<text x="30" y="142" font-size="12" fill="#526576">Source SHA-256: {esc(doc["source_sha256"])}</text>']
    for i, (panel, info) in enumerate(zip(panels, doc['panels'], strict=True)):
        x = margin + (i % columns) * (card_width + gap)
        y = 170 + (i // columns) * (card_height + gap)
        lo_x, lo_y, hi_x, hi_y = panel['bounds']
        w, h = hi_x-lo_x, hi_y-lo_y
        scale = min(465.0 / w, 275.0 / h)
        pw, ph = w*scale, h*scale
        px, py = x+76+(465-pw)/2, y+115+(275-ph)/2
        paths = []
        allow_paths = []
        notch_paths = []
        for loop in panel['loops']:
            paths.append('M' + ' L'.join(f'{px+(a-lo_x)*scale:.3f} {py+(b-lo_y)*scale:.3f}' for a,b in loop) + ' Z')
            # View markings (scaled with the piece): the seam-allowance guide
            # offset outside the outline, same magenta dashed treatment as
            # the 1:1 sheet's cut border, but drawn bold for screen reading.
            off = _offset_loop(loop)
            if off:
                allow_paths.append('M' + ' L'.join(f'{px+(a-lo_x)*scale:.3f} {py+(b-lo_y)*scale:.3f}' for a,b in off) + ' Z')
        _notch_src = [(float(x), float(y)) for x, y in (panel.get('notch_points') or [])]
        if not _notch_src:
            _notch_src = [pt for loop in panel['loops'] for pt in _notch_points(loop)]
        if _notch_src and panel['loops']:
            _loop0 = panel['loops'][0]
            ccx = px + (sum(q[0] for q in _loop0) / len(_loop0) - lo_x) * scale
            ccy = py + (sum(q[1] for q in _loop0) / len(_loop0) - lo_y) * scale
            for vx, vy in _notch_src:
                sx, sy = px + (vx - lo_x) * scale, py + (vy - lo_y) * scale
                dx, dy = sx - ccx, sy - ccy
                dl = math.hypot(dx, dy) or 1.0
                dx, dy = dx / dl, dy / dl
                tipx, tipy = sx + dx * 11, sy + dy * 11
                bx, by = sx - dx * 2, sy - dy * 2
                notch_paths.append(
                    f'M {tipx:.2f} {tipy:.2f} L {bx - dy * 5.5:.2f} {by + dx * 5.5:.2f} '
                    f'L {bx + dy * 5.5:.2f} {by - dx * 5.5:.2f} Z')
        internal_paths_svg = ''.join(
            '<path d="M' + ' L'.join(f'{px + (ix - lo_x) * scale:.2f} {py + (iy - lo_y) * scale:.2f}'
                                     for ix, iy in path)
            + '" stroke="#8f1d1d" stroke-width="1.6" stroke-dasharray="5 3" fill="none"/>'
            for path in (panel.get('internal_paths') or []))
        # Grainline: the piece's recorded direction (lengthwise on long
        # strips, warp-vertical on body pieces), matching the 1:1 sheet.
        if panel.get('grainline_pts'):
            (gax, gay), (gbx, gby) = panel['grainline_pts']
            gx1, gy1 = px + (float(gax) - lo_x) * scale, py + (float(gay) - lo_y) * scale
            gx2, gy2 = px + (float(gbx) - lo_x) * scale, py + (float(gby) - lo_y) * scale
        else:
            gx1 = gx2 = px + pw * 0.5
            gy1, gy2 = py + ph * 0.10, py + ph * 0.90
        grain = (f'<path d="M {gx1:.2f} {gy1:.2f} L {gx2:.2f} {gy2:.2f}" '
                 f'stroke="#161616" stroke-width="2.2" fill="none" marker-start="url(#arrow)" marker-end="url(#arrow)"/>')
        title = f"{i+1:02d}  {info['panel']}"
        component = info['component']
        out.extend([f'<g><title>{esc(title)} — {esc(component)}</title>',
          f'<rect x="{x}" y="{y}" width="{card_width}" height="{card_height}" rx="6" fill="#fff" stroke="#bbc8d2" stroke-width="1.5"/>',
          f'<text x="{x+20}" y="{y+32}" font-size="21" font-weight="bold" fill="#162c3d">{esc(title[:52])}</text>',
          f'<text x="{x+20}" y="{y+56}" font-size="15" fill="#4d6172">{esc(component[:65])}</text>',
          f'<path d="{" ".join(paths)}" fill="#f8fafb" fill-rule="evenodd" stroke="#172b3a" stroke-width="2.4" stroke-linejoin="round"/>',
          (f'<path d="{" ".join(allow_paths)}" fill="none" stroke="#c2187a" stroke-width="2" stroke-dasharray="7 4"/>' if allow_paths else ''),
          (f'<path d="{" ".join(notch_paths)}" fill="#161616"/>' if notch_paths else ''),
          grain, internal_paths_svg,
          f'<path d="M {px:.3f} {py-14:.3f} V {py-42:.3f} M {px+pw:.3f} {py-14:.3f} V {py-42:.3f}" stroke="#286d9d" stroke-width="1" fill="none"/>',
          f'<path d="M {px:.3f} {py-30:.3f} H {px+pw:.3f}" stroke="#286d9d" stroke-width="1.3" marker-start="url(#arrow)" marker-end="url(#arrow)" fill="none"/>',
          f'<text x="{px+pw/2:.3f}" y="{py-37:.3f}" text-anchor="middle" font-size="16" font-weight="bold" fill="#195a86">{w:.2f} mm</text>',
          f'<path d="M {px-14:.3f} {py:.3f} H {px-44:.3f} M {px-14:.3f} {py+ph:.3f} H {px-44:.3f}" stroke="#286d9d" stroke-width="1" fill="none"/>',
          f'<path d="M {px-30:.3f} {py:.3f} V {py+ph:.3f}" stroke="#286d9d" stroke-width="1.3" marker-start="url(#arrow)" marker-end="url(#arrow)" fill="none"/>',
          f'<text transform="translate({px-37:.3f} {py+ph/2:.3f}) rotate(-90)" text-anchor="middle" font-size="16" font-weight="bold" fill="#195a86">{h:.2f} mm</text>',
          f'<text x="{x+20}" y="{y+443}" font-size="14" fill="#263e50">Width × height: {w:.2f} × {h:.2f} mm · outline: {info["total_outline_length_mm"]:.2f} mm</text>',
          f'<text x="{x+20}" y="{y+466}" font-size="14" fill="#88402f">Cut: {info.get("cut_quantity", "?")}x \u00b7 {esc(str(info.get("source", "?")))} \u00b7 grain: {esc(str(info.get("grainline", "?")))} \u00b7 notches: {info.get("notches", "?")} \u00b7 seam allowance guide: {info.get("seam_allowance_mm", "?")} mm</text></g>'])
    return ''.join(out)+'</g></svg>'
