"""Build 3D cloth meshes from a verified pattern_ir document.

This is the inversion of the old flow: the flat pattern (pattern_ir)
is drafted first from measurements + bounded parameters, and Blender's
cloth mesh is built *from* it. Each IR piece is sampled into a regular
quad grid over its polygon (fold/mirror pieces are mirrored to full
panels), placed on the body with ``BodyFrame.surface`` (front/back) or
the arm tubes (sleeves), and the IR seam graph becomes loose sewing
edges. Small pieces (collar, stand, cuffs) stay pattern-only in v1 and
are not draped.

Callers must treat any failure here as non-fatal: templates fall back
to the procedural ``assemble()`` path. Nothing here is implied to be a
validated fit — placement is a surface approximation, settle checks
still gate the result.
"""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree

from .mesh import Cloth, tube_ring


def _sampled_loop(piece):
    """Ordered boundary points (mm) of an IR piece from its seamline."""
    from fitme.pattern_first.export import _sample
    points = []
    for edge in piece['seamline']:
        pts = _sample(edge)
        points.extend(pts[:-1] if points else pts)
    return [(float(x), float(y)) for x, y in points]


def _full_loop(points):
    """Mirror a half-piece loop (x >= 0) to a full loop via polygon union.

    Stitching mirrored points by hand creates a sliver along the fold
    that shapely rejects; the union of the two half polygons is simple."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    poly = unary_union([Polygon(points), Polygon([(-x, y) for x, y in points])])
    if poly.is_empty:
        raise ValueError('IR half-piece polygon is empty')
    if poly.geom_type == 'MultiPolygon':
        poly = max(poly.geoms, key=lambda p: p.area)
    if not poly.is_valid:
        poly = poly.buffer(0)
        if poly.geom_type == 'MultiPolygon':
            poly = max(poly.geoms, key=lambda p: p.area)
    return [(float(x), float(y)) for x, y in poly.exterior.coords[:-1]]


def _grid(points_mm, spacing_mm):
    """Regular lattice over a polygon loop. Returns ids (rows, cols), xy mm."""
    from shapely.geometry import Polygon
    poly = Polygon(points_mm)
    if not poly.is_valid or poly.is_empty or poly.area <= 0:
        raise ValueError('IR piece polygon is invalid for cloth building')
    minx, miny, maxx, maxy = poly.bounds
    xs = np.arange(minx, maxx + 0.5 * spacing_mm, spacing_mm)
    ys = np.arange(miny, maxy + 0.5 * spacing_mm, spacing_mm)
    try:
        from shapely import contains_xy
        inside = contains_xy(poly, *np.meshgrid(xs, ys)[::-1][::-1]) if False else None
    except Exception:
        inside = None
    if inside is None:
        gx, gy = np.meshgrid(xs, ys)
        inside = np.array([[poly.contains(_pt(x, y)) or poly.touches(_pt(x, y))
                            for x, y in zip(row_x, row_y)]
                           for row_x, row_y in zip(gx, gy)])
    ids = np.full((len(ys), len(xs)), -1, dtype=np.int64)
    flat_mm = []
    for r in range(len(ys)):
        for c in range(len(xs)):
            if inside[r, c]:
                ids[r, c] = len(flat_mm)
                flat_mm.append((xs[c], ys[r]))
    if not len(flat_mm):
        raise ValueError('IR piece polygon contains no cloth grid points')
    return ids, np.asarray(flat_mm, dtype=float), xs, ys


def _pt(x, y):
    from shapely.geometry import Point
    return Point(float(x), float(y))


def _faces(ids):
    faces = []
    for r in range(ids.shape[0] - 1):
        for c in range(ids.shape[1] - 1):
            quad = (ids[r, c], ids[r, c + 1], ids[r + 1, c + 1], ids[r + 1, c])
            if min(quad) >= 0:
                faces.append(quad)
    if not faces:
        raise ValueError('IR piece polygon produced no cloth faces')
    return np.asarray(faces, dtype=np.int64)


def _resample(points, n=24):
    pts = np.asarray(points, dtype=float)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    total = seg.sum()
    if total <= 0:
        return pts[:1]
    dist = np.concatenate([[0], np.cumsum(seg)])
    targets = np.linspace(0, total, n)
    return np.stack([np.interp(targets, dist, pts[:, k]) for k in range(2)], 1)


def _edge_points(piece, edge_id, mirror=False, n=24):
    from fitme.pattern_first.export import _sample
    edge = next(e for e in piece['seamline'] if e['id'] == edge_id)
    pts = _resample(_sample(edge), n)
    if mirror:
        pts = pts * [-1, 1]
    return pts


def _nearest(tree, points_mm):
    _d, idx = tree.query(points_mm, workers=-1)
    return idx


def dressed_from_ir(doc, cut_frame, worn_frame, *, piece_index=0, fabric='cotton', spacing_mm=20.0):
    """Dressed cloths built from a verified pattern_ir document."""
    from fitme.pattern_first.qc_pattern import is_verified
    from fitme.garment.outfit import Dressed

    if not is_verified(doc):
        raise ValueError('pattern_ir is not verified (qc_pattern / Edna stage validation)')
    pieces = {p['id']: p for p in doc['pieces']}
    for required in ('front', 'back', 'sleeve'):
        if required not in pieces:
            raise ValueError(f'pattern_ir lacks a {required} piece for cloth building')
    stature = worn_frame.stature
    rest_clear = 0.004 * stature / 1.7
    spacing = float(spacing_mm)

    # Full panels: front/back are half pieces (mirror), sleeve mirrored for the far arm.
    panel_defs = [
        ('front', _full_loop(_sampled_loop(pieces['front']))),
        ('back', _full_loop(_sampled_loop(pieces['back']))),
        ('sleeve.L', _sampled_loop(pieces['sleeve'])),
        ('sleeve.R', [(-x, y) for x, y in reversed(_sampled_loop(pieces['sleeve']))]),
    ]
    grids = {}
    all_flat, all_faces, panel_of = [], [], []
    offsets = {}
    for name, loop in panel_defs:
        ids, flat_mm, xs, ys = _grid(loop, spacing)
        offsets[name] = sum(len(f) for f in all_flat)
        grids[name] = (ids, flat_mm, xs, ys)
        all_flat.append(flat_mm)
        faces = _faces(ids)
        all_faces.append(faces + offsets[name])
        panel_of.extend([name] * len(faces))
    flat_mm_all = np.concatenate(all_flat)
    faces_all = np.concatenate(all_faces)
    panels = [name for name, _loop in panel_defs]
    panel_idx = np.array([panels.index(p) for p in panel_of], dtype=np.int64)

    def place(frame, clearance):
        out = np.full((len(flat_mm_all), 3), np.nan)
        st = frame.stature
        cl = clearance if clearance is not None else 0.004 * st / 1.7
        for name, (ids, flat_mm, xs, ys) in grids.items():
            off = offsets[name]
            xy_m = flat_mm / 1000.0
            if name in ('front', 'back'):
                back = name == 'back'
                neck_z = frame.neck_back_z if back else frame.neck_front_z
                z = neck_z - xy_m[:, 1]
                y = frame.surface(xy_m[:, 0], z, back)
                y = y + cl if back else y - cl
                out[off:off + len(xy_m)] = np.stack([xy_m[:, 0], y, z], 1)
            else:
                side = '.L' if name.endswith('.L') else '.R'
                tube = frame.arm[side]
                k_per_m = (len(tube.centre) - 1) / max(frame.arm_len * 1.03, 1e-9)
                sleeve_len_m = max((ys.max() - ys.min()) / 1000.0, 1e-9)
                rings = {}
                for i, (x_mm, y_mm) in enumerate(flat_mm):
                    row = int(round((y_mm - ys[0]) / spacing)) if len(ys) > 1 else 0
                    width_mm = 0.0
                    if 0 <= row < ids.shape[0]:
                        cols = np.nonzero(ids[row] >= 0)[0]
                        if len(cols):
                            width_mm = float(xs[cols.max()] - xs[cols.min()]) or spacing
                    width_mm = max(width_mm, spacing)
                    key = row
                    if key not in rings:
                        from fitme.garment.build import even_ring_3d
                        k = min((y_mm / 1000.0) * k_per_m, len(tube.centre) - 1.0)
                        ring = tube_ring(tube, float(k), width_mm / 1000.0, cl)
                        rings[key] = even_ring_3d(ring, 145, 0.5)
                    ring = rings[key]
                    frac = (x_mm - xs.min()) / max(width_mm, 1e-9)
                    idx = int(round((0.5 + frac) * 144)) % 145
                    out[off + i] = ring[idx]
        if not np.isfinite(out).all():
            rows = np.nonzero(~np.isfinite(out).all(axis=1))[0]
            raise ValueError(f'IR cloth placement produced undefined points at rows {rows[:10]} of {len(out)}')
        return out

    # Sleeve rows are cached per lattice row above; rows keyed by rounded index.
    rest_frame = cut_frame if cut_frame is not None else worn_frame
    rest = place(rest_frame, None)
    start = place(worn_frame, rest_clear)

    # Sewing edges from the IR seam graph, paired in flat pattern space.
    flat_m = flat_mm_all / 1000.0
    trees = {name: cKDTree(grids[name][1] / 1000.0) for name, *_ in panel_defs}

    def pair(panel_a, samples_a, panel_b, samples_b):
        ia = _nearest(trees[panel_a], samples_a / 1000.0) + offsets[panel_a]
        ib = _nearest(trees[panel_b], samples_b / 1000.0) + offsets[panel_b]
        return list(zip(ia.tolist(), ib.tolist()))

    front_p, back_p, sleeve_p = pieces['front'], pieces['back'], pieces['sleeve']
    sewing = []
    sewing += pair('front', _edge_points(front_p, 'side_seam'), 'back', _edge_points(back_p, 'side_seam'))
    sewing += pair('front', _edge_points(front_p, 'side_seam', mirror=True), 'back', _edge_points(back_p, 'side_seam', mirror=True))
    sewing += pair('front', _edge_points(front_p, 'shoulder_width'), 'back', _edge_points(back_p, 'shoulder_width'))
    sewing += pair('front', _edge_points(front_p, 'shoulder_width', mirror=True), 'back', _edge_points(back_p, 'shoulder_width', mirror=True))
    sewing += pair('sleeve.L', _edge_points(sleeve_p, 'sleeve_cap_front'), 'front', _edge_points(front_p, 'front_armhole'))
    sewing += pair('sleeve.R', _edge_points(sleeve_p, 'sleeve_cap_front', mirror=True), 'front', _edge_points(front_p, 'front_armhole', mirror=True))
    sewing += pair('sleeve.L', _edge_points(sleeve_p, 'sleeve_cap_back'), 'back', _edge_points(back_p, 'back_armhole'))
    sewing += pair('sleeve.R', _edge_points(sleeve_p, 'sleeve_cap_back', mirror=True), 'back', _edge_points(back_p, 'back_armhole', mirror=True))
    sewing_arr = np.unique(np.sort(np.asarray(sewing, dtype=np.int64).reshape(-1, 2), axis=1), axis=0) \
        if sewing else np.empty((0, 2), dtype=np.int64)

    loops, grids_out, flats_out = {}, {}, {}
    for name, (ids, flat_mm, xs, ys) in grids.items():
        off = offsets[name]
        def row_ids(r):
            return (ids[r][ids[r] >= 0] + off)
        top = next(r for r in range(ids.shape[0]) if (ids[r] >= 0).any())
        bottom = next(r for r in reversed(range(ids.shape[0])) if (ids[r] >= 0).any())
        if name == 'front':
            loops['hem_front'] = row_ids(bottom)
            loops['neck_front'] = row_ids(top)
            centre = int(np.argmin(np.abs(xs)))
            col = ids[:, centre]
            loops['front_edge.R'] = col[col >= 0] + off
            loops['front_edge.L'] = loops['front_edge.R']
            mid = len(xs) // 2
            loops['shoulder.R'] = row_ids(top)
            loops['shoulder.L'] = row_ids(top)
            grids_out['front_right'] = np.where(ids[:, mid:] >= 0, ids[:, mid:] + off, -1)
            grids_out['front_left'] = np.where(ids[:, :mid + 1] >= 0, ids[:, :mid + 1] + off, -1)
            flats_out['front_right'] = np.stack(np.meshgrid(xs[mid:], ys, indexing='xy')[-2:], -1) / 1000.0 \
                if False else _lattice_xy(xs[mid:], ys)
            flats_out['front_left'] = _lattice_xy(xs[:mid + 1], ys)
        elif name == 'back':
            loops['hem_back'] = row_ids(bottom)
            loops['neck_back'] = row_ids(top)
            mid = len(xs) // 2
            grids_out['back_right'] = np.where(ids[:, mid:] >= 0, ids[:, mid:] + off, -1)
            grids_out['back_left'] = np.where(ids[:, :mid + 1] >= 0, ids[:, :mid + 1] + off, -1)
            flats_out['back_right'] = _lattice_xy(xs[mid:], ys)
            flats_out['back_left'] = _lattice_xy(xs[:mid + 1], ys)
        else:
            loops[f'armhole{name[-2:]}'] = row_ids(top)
            loops[f'cuff{name[-2:]}'] = row_ids(bottom)
            grids_out[f'sleeve{name[-2:]}'] = np.where(ids >= 0, ids + off, -1)
            flats_out[f'sleeve{name[-2:]}'] = _lattice_xy(xs, ys)

    # Contract keys finish()/details() read on procedural cloths.
    f_ids, _f_flat, _f_xs, f_ys = grids['front']
    waist_y = f_ys.min() + 0.55 * (f_ys.max() - f_ys.min())
    w_row = int(np.argmin(np.abs(f_ys - waist_y)))
    loops['waist'] = f_ids[w_row][f_ids[w_row] >= 0] + offsets['front']
    loops['hem.L'] = loops['hem_front']
    loops['hem.R'] = loops['hem_front']
    neck = loops['neck_front']
    loops['neck_front.L'] = neck[:len(neck) // 2 + 1]
    loops['neck_front.R'] = neck[len(neck) // 2:]
    pin = np.zeros(len(rest))
    for key in ('shoulder.L', 'shoulder.R'):
        if key in loops:
            pin[loops[key]] = 1.0

    doc_params = doc.get('parameters') or {}
    length_m = float(np.ptp(flat_mm_all[:, 1]) / 1000.0)
    dims = {
        'length': length_m,
        'front_hem': float(2 * max(grids['front'][2].max(), 0) / 1000.0),
        'neck_drop_front': float(doc_params.get('front_neck_depth_mm', 85)) / 1000.0,
        'armhole_depth': float(np.ptp(grids['front'][1][:, 1]) / 1000.0),
        'waist_drop': float((f_ys.max() - waist_y) / 1000.0),
    }
    cloth = Cloth(
        name=str((doc.get('metadata') or {}).get('garment_id') or 'IR garment')[:60],
        faces=faces_all, panel=panel_idx, panels=panels,
        flat=flat_m[faces_all], rest=rest, start=start,
        pin=pin, loops=loops, grids=grids_out, flats=flats_out,
        dims=dims, edge=spacing / 1000.0, sewing_edges=sewing_arr)
    from .mesh import validate_sewing_edges
    validate_sewing_edges(cloth)
    return Dressed(worn_frame.body, [cloth], [fabric], [int(piece_index)])


def ir_dressed_for_spec(spec, folder, cut_frame, worn_frame):
    """(dressed, doc, used) for a spec with the folder's verified pattern_ir.json.

    Only single-piece top specs build cloth from IR in v1; anything else
    returns (None, doc, False) so the caller keeps the procedural path.
    Build failures raise — the caller logs and falls back explicitly.
    """
    from fitme.pattern_first.job import load_pattern_ir
    doc = load_pattern_ir(folder)
    if doc is None:
        return None, None, False
    ordered = spec.ordered()
    if len(ordered) != 1 or getattr(ordered[0], 'kind', None) != 'top':
        return None, doc, False
    piece = ordered[0]
    fabric = piece.fabric.value if hasattr(piece.fabric, 'value') else str(piece.fabric)
    dressed = dressed_from_ir(doc, cut_frame, worn_frame, piece_index=0, fabric=fabric)
    return dressed, doc, True


def _lattice_xy(xs, ys):
    gx, gy = np.meshgrid(np.asarray(xs, float) / 1000.0, np.asarray(ys, float) / 1000.0)
    return np.stack([gx, gy], -1)
