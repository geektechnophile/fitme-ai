"""Inspect FBX geometry; this does not recover sewing patterns or verify fit.

Install the optional ufbx==0.0.13 package into a separate developer environment.
No file is uploaded; the script prints a JSON report to stdout.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np


def _bounds(points):
    if points.size == 0:
        return None
    if not np.isfinite(points).all():
        raise ValueError('geometry contains non-finite coordinates')
    return {'min': points.min(axis=0).tolist(), 'max': points.max(axis=0).tolist(),
            'extent': np.ptp(points, axis=0).tolist()}


def inspect_scene(scene):
    """Summarise mesh instances in the FBX's declared coordinates and units."""
    unit = float(scene.settings.unit_meters)
    if not math.isfinite(unit) or unit <= 0:
        raise ValueError('FBX unit scale must be finite and positive')
    result = {'unit_meters': unit, 'axes': {
        k: getattr(scene.settings.axes, k).name for k in ('right', 'up', 'front')},
        'animation_stacks': len(scene.anim_stacks), 'meshes': [],
        'limitations': ['A mesh and UV coordinates do not establish pattern outlines, seam '
                        'pairings, body measurements, ease, or sewing instructions.',
                        'Bounding boxes include transforms and declared units, which may '
                        'not reflect intended real-world export scale.']}
    for mesh in scene.meshes:
        vertices = np.asarray(list(mesh.vertices), dtype=float).reshape((-1, 3))
        uv = mesh.vertex_uv
        uv_points = (np.asarray(list(uv.values), dtype=float).reshape((-1, 2))
                     if uv.exists else np.empty((0, 2)))
        report = {'name': mesh.name, 'vertices': mesh.num_vertices, 'faces': mesh.num_faces,
                  'triangles': mesh.num_triangles, 'uv_sets': len(mesh.uv_sets),
                  'material_count': len(mesh.materials), 'skin_deformers': len(mesh.skin_deformers),
                  'blend_deformers': len(mesh.blend_deformers), 'local_bounds': _bounds(vertices),
                  'uv_bounds': _bounds(uv_points), 'instances': []}
        for node in mesh.instances:
            matrix = node.geometry_to_world
            basis = np.array([matrix.c0, matrix.c1, matrix.c2], dtype=float)
            offset = np.asarray(matrix.c3, dtype=float)
            world = (vertices @ basis + offset) * unit
            bounds = _bounds(world)
            extent = max(bounds['extent']) if bounds else 0
            report['instances'].append({'node': node.name, 'transform': [list(c) for c in matrix],
                                        'world_bounds_m': bounds,
                                        'scale_warning': extent > 10 or (0 < extent < .01)})
        result['meshes'].append(report)
    return result


def inspect_file(path):
    try:
        import ufbx
    except ImportError as exc:
        raise RuntimeError('Install optional dependency: python -m pip install ufbx==0.0.13') from exc
    path = Path(path)
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    scene = ufbx.load_file(str(path))
    return {'file': path.name, 'sha256': digest, **inspect_scene(scene)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('files', nargs='+', type=Path)
    args = parser.parse_args()
    print(json.dumps([inspect_file(path) for path in args.files], indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
