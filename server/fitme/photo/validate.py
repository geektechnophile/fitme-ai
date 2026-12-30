"""Manifold geometry validation (task 6.4): is the finished cloth exportable?

Every edge of a clean piece is shared by one face (a hem, a neckline — a boundary) or
two (inside the cloth). An edge shared by more is non-manifold geometry that viewers and
printers choke on. Degenerate faces count as faults too. Pure numpy on the fine mesh of
each finished piece; run inside the build template and recorded with the outfit.
"""

from __future__ import annotations

import numpy as np


def mesh_report(vertices: np.ndarray, faces: np.ndarray) -> dict:
    """Topology of one mesh. Faces are (F, 3) or (F, 4) index rows; a quad with one
    point repeated is just how a triangle is stored."""
    faces = np.asarray(faces)
    if faces.ndim != 2 or len(faces) == 0:
        return {"vertices": int(len(vertices)), "faces": 0, "boundary_edges": 0,
                "non_manifold_edges": 0, "degenerate_faces": 0, "manifold": True}
    loops = [faces[:, [i, (i + 1) % faces.shape[1]]] for i in range(faces.shape[1])]
    edges = np.concatenate(loops)
    edges = edges[edges[:, 0] != edges[:, 1]]
    unique_per_row = np.array([len(set(r)) for r in faces])
    degenerate = int((unique_per_row < 3).sum())
    edges = np.sort(edges, axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    boundary = int((counts == 1).sum())
    non_manifold = int((counts > 2).sum())
    return {"vertices": int(len(vertices)), "faces": int(len(faces)),
            "boundary_edges": boundary, "non_manifold_edges": non_manifold,
            "degenerate_faces": degenerate,
            "manifold": non_manifold == 0 and degenerate == 0}


def report(outfit) -> dict:
    """Every piece of a finished outfit, summed into one verdict."""
    pieces = []
    for one in outfit.pieces:
        v = np.asarray(one.cloth.rest)
        r = mesh_report(v, one.cloth.faces)
        r["piece"] = one.spec.name
        pieces.append(r)
    ok = all(p["manifold"] for p in pieces)
    return {"manifold": ok, "pieces": pieces,
            "non_manifold_edges": sum(p["non_manifold_edges"] for p in pieces),
            "degenerate_faces": sum(p["degenerate_faces"] for p in pieces)}
