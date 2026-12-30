"""Experimental panel triangulation and explicit seam-edge topology.

This is a geometry prototype, not yet integrated into the fitting simulator.
It does not arrange panels on an avatar or provide a cloth solver. Coordinates
are in metres in the returned arrays. Only simple single-loop panels are
supported; invalid or ambiguous geometry is rejected.
"""
from dataclasses import dataclass
from math import ceil, isfinite

import numpy as np

from fitme.garment.pattern2d import Pattern
from fitme.garment.stitch_plan import _curve, make_stitch_plan


@dataclass(frozen=True)
class PatternMesh:
    vertices: np.ndarray  # (N, 2) panel-local coordinates in metres
    triangles: np.ndarray  # (F, 3)
    triangle_panels: tuple[str, ...]
    sewing_edges: np.ndarray  # (S, 2), vertices in explicit seam direction
    sewing_ids: tuple[str, ...]


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def _triangulate(points):
    """Ear clipping on a simple boundary; retain collinear boundary vertices."""
    area = sum(_cross((0, 0), a, b) for a, b in zip(points, points[1:]+points[:1], strict=True))
    if abs(area) < 1e-9:
        raise ValueError('panel has zero area')
    direction = 1 if area > 0 else -1
    active = list(range(len(points)))
    triangles = []
    eps = 1e-10
    while len(active) > 3:
        clipped = False
        for k, b in enumerate(active):
            a, c = active[k-1], active[(k+1) % len(active)]
            if direction * _cross(points[a], points[b], points[c]) <= eps:
                continue
            def inside(p):
                return all(direction * _cross(points[x], points[y], points[p]) >= -eps
                           for x, y in ((a, b), (b, c), (c, a)))
            if any(inside(p) for p in active if p not in (a, b, c)):
                continue
            triangles.append((a, b, c))
            del active[k]
            clipped = True
            break
        if not clipped:
            raise ValueError('panel triangulation failed (degenerate or unsupported boundary)')
    if direction * _cross(*(points[i] for i in active)) <= eps:
        raise ValueError('panel triangulation ended with degenerate triangle')
    triangles.append(tuple(active))
    return triangles


def mesh_pattern(pattern: Pattern, spacing_mm: float = 20., tolerance_mm: float = 1.) -> PatternMesh:
    """Triangulate panel boundaries with vertices at all explicit stitch points.

    Input seam direction and ease must be established by the caller. The
    resulting loose sewing edges describe constraints; no welding or simulation
    has been performed. Curves are approximated with piecewise-linear chords.
    """
    if not isfinite(spacing_mm) or spacing_mm < 0.1:
        raise ValueError('spacing_mm must be finite and at least 0.1')
    plan = make_stitch_plan(pattern, spacing_mm, tolerance_mm)
    params = {}
    for pair in plan:
        for side in (pair.first, pair.second):
            params.setdefault((side.panel, side.edge), set()).add(side.t)
    verts, triangles, face_panels, lookup = [], [], [], {}
    for panel in pattern.panels:
        local_points, local_refs = [], []
        for edge in panel.edges:
            n = max(1, ceil(edge.length / spacing_mm))
            if n > 100000:
                raise ValueError('edge requires too many samples')
            ts = sorted(set(np.linspace(0, 1, n+1)) | params.get((panel.id, edge.id), set()))
            # Suppress near-coincident samples but preserve all seam aliases.
            unique = []
            aliases = []
            for t in ts:
                if unique and abs(t-unique[-1]) < 1e-10:
                    aliases[-1].append(t)
                else:
                    unique.append(t)
                    aliases.append([t])
            coords = _curve(edge, np.asarray(unique))
            for t, coord, group in zip(unique, coords, aliases, strict=True):
                if t >= 1-1e-10:
                    # Its endpoint is the next edge's start; bind after loop.
                    local_refs.append((edge.id, group, None))
                else:
                    idx = len(local_points)
                    local_points.append(tuple(coord))
                    local_refs.append((edge.id, group, idx))
        offset = len(verts)
        if len(local_points) > 1500:
            raise ValueError('panel has too many boundary vertices')
        for j, (edge_id, group, idx) in enumerate(local_refs):
            if idx is None:
                # Next reference is the start of the next edge (cyclic).
                next_ref = local_refs[(j+1) % len(local_refs)]
                if next_ref[2] is None:
                    raise ValueError('empty boundary edge')
                idx = next_ref[2]
            for t in group:
                lookup[(panel.id, edge_id, round(float(t), 12))] = offset + idx
        tris = _triangulate(local_points)
        verts.extend(local_points)
        triangles.extend(tuple(offset+i for i in tri) for tri in tris)
        face_panels.extend([panel.id] * len(tris))
    stitch_edges, seam_ids = [], []
    for pair in plan:
        a, b = (lookup[(side.panel, side.edge, round(side.t, 12))] for side in (pair.first, pair.second))
        if a == b:
            # Dart apex: the two boundary endpoints are already the same vertex.
            continue
        stitch_edges.append((a, b))
        seam_ids.append(pair.seam)
    return PatternMesh(np.asarray(verts, dtype=float)/1000, np.asarray(triangles, dtype=np.int64).reshape(-1, 3),
                       tuple(face_panels), np.asarray(stitch_edges, dtype=np.int64).reshape(-1, 2), tuple(seam_ids))


def refine_interior(mesh: PatternMesh, max_edge_mm: float = 40., max_rounds: int = 20) -> PatternMesh:
    """Conformingly split long interior edges without altering boundary stitches.

    This adds panel-internal vertices and triangles; it does not add or remove
    sewing constraints. It is purely 2D mesh refinement, not a physics solver.
    """
    if not isfinite(max_edge_mm) or max_edge_mm <= 0:
        raise ValueError('max_edge_mm must be positive and finite')
    if type(max_rounds) is not int or not 1 <= max_rounds <= 50:
        raise ValueError('max_rounds must be an integer between 1 and 50')
    vertices = [tuple(p) for p in mesh.vertices]
    faces = [tuple(int(i) for i in face) for face in mesh.triangles]
    panels = list(mesh.triangle_panels)
    if len(faces) != len(panels):
        raise ValueError('triangle panel count mismatch')
    target = max_edge_mm / 1000.
    for _ in range(max_rounds):
        counts = {}
        for a, b, c in faces:
            for x, y in ((a, b), (b, c), (c, a)):
                key = tuple(sorted((x, y)))
                counts[key] = counts.get(key, 0) + 1
        if any(count > 2 for count in counts.values()):
            raise ValueError('non-manifold mesh')
        selected = [key for key, count in counts.items() if count == 2 and
                    np.linalg.norm(np.subtract(vertices[key[0]], vertices[key[1]])) > target]
        if not selected:
            return PatternMesh(np.asarray(vertices), np.asarray(faces, dtype=np.int64).reshape(-1, 3),
                               tuple(panels), mesh.sewing_edges.copy(), mesh.sewing_ids)
        if len(faces) * 6 > 300000:
            raise ValueError('mesh refinement exceeds safety limit')
        midpoints = {}
        for a, b in selected:
            midpoints[(a, b)] = len(vertices)
            vertices.append(tuple((np.asarray(vertices[a]) + vertices[b]) / 2))
        new_faces, new_panels = [], []
        for face, panel in zip(faces, panels, strict=True):
            pieces = [face]
            original_edges = (tuple(sorted((face[0], face[1]))),
                              tuple(sorted((face[1], face[2]))),
                              tuple(sorted((face[2], face[0]))))
            for key in original_edges:
                if key not in midpoints:
                    continue
                a, b = key
                next_pieces = []
                for tri in pieces:
                    if a not in tri or b not in tri:
                        next_pieces.append(tri)
                        continue
                    # Preserve the orientation of the original triangle.
                    for i in range(3):
                        u, v, w = tri[i], tri[(i+1)%3], tri[(i+2)%3]
                        if {u, v} == {a, b}:
                            middle = midpoints[key]
                            next_pieces.extend(((u, middle, w), (middle, v, w)))
                            break
                pieces = next_pieces
            new_faces.extend(pieces)
            new_panels.extend([panel] * len(pieces))
        faces, panels = new_faces, new_panels
    raise ValueError('mesh refinement did not converge within max_rounds')


def place_panels(mesh: PatternMesh, placements: dict[str, tuple]) -> np.ndarray:
    """Rigidly place each 2D panel in 3D using (origin, x-axis, y-axis) in metres.

    Axes must be orthonormal so placement cannot silently change pattern size.
    Placement is explicit; this function does not fit or arrange around an avatar.
    """
    if set(placements) != set(mesh.triangle_panels):
        raise ValueError('one placement is required for each panel')
    result = np.full((len(mesh.vertices), 3), np.nan)
    owners = {}
    for face, panel in zip(mesh.triangles, mesh.triangle_panels, strict=True):
        for vertex in face:
            v = int(vertex)
            if v in owners and owners[v] != panel:
                raise ValueError('panels unexpectedly share a mesh vertex')
            owners[v] = panel
    if len(owners) != len(mesh.vertices):
        raise ValueError('mesh contains unused vertices')
    for panel, placement in placements.items():
        vectors = np.asarray(placement, dtype=float)
        if vectors.shape != (3, 3) or not np.isfinite(vectors).all():
            raise ValueError(f'{panel}: expected finite origin and two axes')
        origin, x, y = vectors
        if not np.isclose(np.linalg.norm(x), 1, atol=1e-8, rtol=0) or \
           not np.isclose(np.linalg.norm(y), 1, atol=1e-8, rtol=0) or \
           not np.isclose(np.dot(x, y), 0, atol=1e-8, rtol=0):
            raise ValueError(f'{panel}: placement axes must be orthonormal')
        indices = np.array([i for i, name in owners.items() if name == panel], dtype=int)
        xy = mesh.vertices[indices]
        result[indices] = origin + xy[:, :1]*x + xy[:, 1:]*y
    return result


def improve_triangulation(mesh: PatternMesh, max_flips: int = 100000) -> PatternMesh:
    """Flip non-boundary diagonals toward Delaunay while retaining stitches.

    Only convex, same-panel quadrilaterals may be flipped. This does not change
    vertices or boundary edges; no simulation or fit is performed.
    """
    from collections import deque

    if type(max_flips) is not int or max_flips < 1:
        raise ValueError('max_flips must be a positive integer')
    faces = [tuple(int(i) for i in face) for face in mesh.triangles]
    if len(faces) != len(mesh.triangle_panels):
        raise ValueError('triangle panel count mismatch')
    adjacency = {}
    def edges(face):
        a, b, c = face
        return (tuple(sorted((a, b))), tuple(sorted((b, c))), tuple(sorted((c, a))))
    for i, face in enumerate(faces):
        for edge in edges(face):
            adjacency.setdefault(edge, set()).add(i)
    if any(len(ids) > 2 for ids in adjacency.values()):
        raise ValueError('non-manifold mesh')
    locked = {tuple(sorted((int(a), int(b)))) for a, b in mesh.sewing_edges}
    queue = deque(adjacency)
    flips = 0
    while queue:
        edge = queue.popleft()
        adjacent = adjacency.get(edge, set())
        if edge in locked or len(adjacent) != 2:
            continue
        i, j = sorted(adjacent)
        if mesh.triangle_panels[i] != mesh.triangle_panels[j]:
            continue
        a, b = edge
        c = next(v for v in faces[i] if v not in edge)
        d = next(v for v in faces[j] if v not in edge)
        if c == d or tuple(sorted((c, d))) in adjacency:
            continue
        p = mesh.vertices
        # Opposite vertices and the proposed diagonal must both lie across
        # each other; otherwise the quadrilateral is not strictly convex.
        if _cross(p[a], p[b], p[c]) * _cross(p[a], p[b], p[d]) >= -1e-24 or \
           _cross(p[c], p[d], p[a]) * _cross(p[c], p[d], p[b]) >= -1e-24:
            continue
        # In-circle determinant, translated to d, normalized by orientation.
        va, vb, vc = p[a]-p[d], p[b]-p[d], p[c]-p[d]
        det = (np.dot(va, va)*(vb[0]*vc[1]-vb[1]*vc[0]) -
               np.dot(vb, vb)*(va[0]*vc[1]-va[1]*vc[0]) +
               np.dot(vc, vc)*(va[0]*vb[1]-va[1]*vb[0]))
        if det * np.sign(_cross(p[a], p[b], p[c])) <= 1e-18:
            continue
        orientation = np.sign(_cross(*(p[v] for v in faces[i])))
        if orientation * _cross(*(p[v] for v in faces[j])) <= 0:
            raise ValueError('inconsistent triangle orientation')
        new = [(c, d, a), (d, c, b)]
        new = [f if _cross(*(p[v] for v in f))*orientation > 0 else (f[0], f[2], f[1]) for f in new]
        for index in (i, j):
            for old_edge in edges(faces[index]):
                ids = adjacency[old_edge]
                ids.remove(index)
                if not ids:
                    del adjacency[old_edge]
        faces[i], faces[j] = new
        for index in (i, j):
            for new_edge in edges(faces[index]):
                adjacency.setdefault(new_edge, set()).add(index)
                queue.append(new_edge)
        flips += 1
        if flips > max_flips:
            raise ValueError('triangulation improvement exceeded safety limit')
    return PatternMesh(mesh.vertices.copy(), np.asarray(faces, dtype=np.int64).reshape(-1, 3),
                       mesh.triangle_panels, mesh.sewing_edges.copy(), mesh.sewing_ids)


def to_cloth(mesh: PatternMesh, placements: dict[str, tuple], name: str = 'Pattern cloth'):
    """Convert a placed pattern mesh into the existing quad-based Cloth format.

    Each triangle becomes three quads using shared midpoints and a centroid.
    Pattern coordinates remain the source of per-face UV/flat coordinates, and
    explicit stitch pairs are retained as loose sewing edges. Placement and
    collision handling still have to be supplied by the caller.
    """
    from fitme.garment.mesh import Cloth

    if not isinstance(name, str) or not name:
        raise ValueError('cloth name must be non-empty')
    positions = place_panels(mesh, placements)
    points_3d = [tuple(p) for p in positions]
    points_2d = [tuple(p) for p in mesh.vertices]
    mids = {}
    faces, panel_numbers = [], []
    panels = list(dict.fromkeys(mesh.triangle_panels))
    for tri, panel in zip(mesh.triangles, mesh.triangle_panels, strict=True):
        a, b, c = (int(i) for i in tri)
        ab, bc, ca = [], [], []
        for x, y, output in ((a, b, ab), (b, c, bc), (c, a, ca)):
            key = tuple(sorted((x, y)))
            if key not in mids:
                mids[key] = len(points_3d)
                points_3d.append(tuple((positions[x] + positions[y]) / 2))
                points_2d.append(tuple((mesh.vertices[x] + mesh.vertices[y]) / 2))
            output.append(mids[key])
        center = len(points_3d)
        points_3d.append(tuple(np.mean(positions[[a, b, c]], axis=0)))
        points_2d.append(tuple(np.mean(mesh.vertices[[a, b, c]], axis=0)))
        faces.extend(((a, ab[0], center, ca[0]), (b, bc[0], center, ab[0]),
                      (c, ca[0], center, bc[0])))
        panel_numbers.extend([panels.index(panel)] * 3)
    faces = np.asarray(faces, dtype=np.int64).reshape(-1, 4)
    positions = np.asarray(points_3d, dtype=float)
    flat = np.asarray(points_2d, dtype=float)[faces]
    sewing = np.asarray(mesh.sewing_edges, dtype=np.int64).reshape(-1, 2)
    if sewing.size and (np.any(sewing < 0) or np.any(sewing >= len(mesh.vertices)) or
                        np.any(sewing[:, 0] == sewing[:, 1])):
        raise ValueError('invalid sewing edge indices')
    return Cloth(name, faces, np.asarray(panel_numbers, dtype=int), panels, flat,
                 positions.copy(), positions.copy(), np.zeros(len(positions)),
                 sewing_edges=sewing.copy())
