"""Mesh deliverables: turntable frames, a GLB, and the numbers the critic wants.

SwiftTailor hands back a garment mesh (`.obj`), which is the most useful thing
the studio produces — but a browser cannot look at an OBJ and the console has
no WebGL. So the mesh is rendered *server side* into a turntable of twelve
orthographic ink frames the viewer can step through with the same glyphs it
uses everywhere else, and also exported as GLB for anything that does have a
3D viewer.
"""

from __future__ import annotations

import json
import math
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import numpy as np

INK = "#1b1712"
PAPER = "#f7f1e1"
FILL = "#fdf8ea"
FOLD = "#a89a7d"


@dataclass
class Mesh:
    vertices: np.ndarray            # (N, 3) in centimetres
    faces: list[tuple[int, ...]]

    @property
    def height(self) -> float:
        span = self.vertices.max(axis=0) - self.vertices.min(axis=0)
        return float(span[1])

    @property
    def bbox(self) -> list[float]:
        lo = self.vertices.min(axis=0)
        hi = self.vertices.max(axis=0)
        return [round(float(v), 2) for v in (*lo, *hi)]

    def triangles(self) -> np.ndarray:
        tris: list[tuple[int, int, int]] = []
        for face in self.faces:
            if len(face) < 3:
                continue
            for i in range(1, len(face) - 1):
                tris.append((face[0], face[i], face[i + 1]))
        return np.asarray(tris, dtype=np.int64)


def load_obj(path: Path) -> Mesh:
    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, ...]] = []
    for line in Path(path).read_text(errors="ignore").splitlines():
        if line.startswith("v "):
            parts = line.split()
            vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
        elif line.startswith("f "):
            parts = line.split()[1:]
            index = []
            for token in parts:
                raw = token.split("/")[0]
                idx = int(raw)
                index.append(idx - 1 if idx > 0 else len(vertices) + idx)
            if len(index) >= 3:
                faces.append(tuple(index))
    if not vertices or not faces:
        raise ValueError(f"{path} holds no mesh (v={len(vertices)}, f={len(faces)})")
    return Mesh(np.asarray(vertices, dtype=float), faces)


# --------------------------------------------------------------------------
# turntable frames
# --------------------------------------------------------------------------
def _project(points: np.ndarray, yaw: float, pitch: float) -> np.ndarray:
    """Rotate about Y then tip forward, and drop the third axis."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    return points @ (rx @ ry).T


def frame_svg(mesh: Mesh, *, yaw: float, size: tuple[int, int] = (420, 520),
              max_faces: int = 3200, pitch: float = -0.16) -> str:
    """One ink view: shaded front faces, silhouette contour, seams as creases.

    Not a wireframe. Every triangle that faces the viewer is filled with a tint
    from its normal (so the shell reads as a body, not a net), then only the
    contour between front and back faces and the creases above ~32° are stroked.
    That is the difference between "here is my mesh data" and "here is the
    garment".
    """
    width, height = size
    tris = mesh.triangles()
    if len(tris) > max_faces:
        step = max(1, len(tris) // max_faces)
        tris = tris[::step]

    centred = mesh.vertices - mesh.vertices.mean(axis=0)
    rotated = _project(centred, yaw, pitch)
    flat = rotated[:, :2]

    tri2d = flat[tris]
    cross = ((tri2d[:, 1, 0] - tri2d[:, 0, 0]) * (tri2d[:, 2, 1] - tri2d[:, 0, 1])
             - (tri2d[:, 2, 0] - tri2d[:, 0, 0]) * (tri2d[:, 1, 1] - tri2d[:, 0, 1]))
    front = cross < 0
    depth = rotated[tris][:, :, 2].mean(axis=1)

    normals = np.cross(rotated[tris[:, 1]] - rotated[tris[:, 0]],
                       rotated[tris[:, 2]] - rotated[tris[:, 0]])
    norm = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = normals / np.where(norm == 0, 1.0, norm)
    # normals point along ±z; take the component towards the viewer, absolute
    facing = np.abs(normals[:, 2])

    lo = flat.min(axis=0)
    hi = flat.max(axis=0)
    span_x = max(hi[0] - lo[0], 1e-6)
    span_y = max(hi[1] - lo[1], 1e-6)
    scale = min((width - 56) / span_x, (height - 56) / span_y)

    def px(x: float, y: float) -> tuple[float, float]:
        return (round((x - (lo[0] + hi[0]) / 2) * scale + width / 2, 2),
                round(height / 2 - (y - (lo[1] + hi[1]) / 2) * scale, 2))

    points = [px(x, y) for x, y in flat]

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}">',
           f'<rect width="100%" height="100%" fill="{PAPER}"/>']

    # ---- fills and strokes interleaved by depth, so a line that sits behind
    #      the body is covered by the body — painter's algorithm, one pass
    edges: dict[tuple[int, int], list[int]] = {}
    for index, tri in enumerate(tris):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            key = (int(min(a, b)), int(max(a, b)))
            edges.setdefault(key, []).append(index)

    crease_cos = math.cos(math.radians(32))
    layers: list[tuple[float, str]] = []

    for i in np.where(front)[0]:
        a, b, c = tris[i]
        (ax, ay), (bx, by), (cx, cy) = points[a], points[b], points[c]
        tint = _tint(0.03 + 0.03 * float(facing[i]))
        layers.append((float(depth[i]), f'<path d="M{ax:.1f} {ay:.1f}L{bx:.1f} {by:.1f}'
                                         f'L{cx:.1f} {cy:.1f}Z" fill="{tint}"/>'))

    for (a, b), faces in edges.items():
        visible = [f for f in faces if front[f]]
        if not visible:
            continue
        depth_here = float(min(depth[f] for f in visible)) - 1e-3
        head = (f"M{points[a][0]:.1f} {points[a][1]:.1f}"
                f"L{points[b][0]:.1f} {points[b][1]:.1f}")
        if len(faces) == 1:                                   # open rim
            weight = 1.1
        elif len(visible) < len(faces):                        # silhouette
            weight = 1.3
        else:
            dot = float(np.dot(normals[visible[0]], normals[visible[1]]))
            if dot >= crease_cos:
                continue
            weight = 0.55 + 0.5 * (1.0 - max(dot, 0.0))        # fold / seam
        layers.append((depth_here, f'<path d="{head}" fill="none" stroke="{INK}" '
                                   f'stroke-width="{weight:.2f}" stroke-linecap="round" '
                                   f'opacity="0.92"/>'))

    for _, markup in sorted(layers, key=lambda layer: layer[0]):
        out.append(markup)

    # a scale mark: 10 cm, so the garment reads as a real object
    bar = 10 * scale
    x0, y0 = 24, height - 24
    out.append(f'<line x1="{x0}" y1="{y0}" x2="{x0 + bar:.1f}" y2="{y0}" stroke="{INK}" '
               f'stroke-width="2"/>')
    out.append(f'<line x1="{x0}" y1="{y0 - 4}" x2="{x0}" y2="{y0 + 4}" stroke="{INK}" stroke-width="2"/>')
    out.append(f'<line x1="{x0 + bar:.1f}" y1="{y0 - 4}" x2="{x0 + bar:.1f}" y2="{y0 + 4}" '
               f'stroke="{INK}" stroke-width="2"/>')
    out.append("</svg>")
    return "\n".join(out)


def _tint(shade: float) -> str:
    """Paper, warmed towards ink by `shade` — flat, no gradients."""
    base = (0xFD, 0xF8, 0xEA)
    ink = (0x26, 0x20, 0x18)
    mix = [int(round(ink[i] * shade + base[i] * (1 - shade))) for i in range(3)]
    return "#%02x%02x%02x" % tuple(mix)


def turntable(mesh: Mesh, out_dir: Path, frames: int = 12, stem: str = "frame") -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for i in range(frames):
        yaw = 2 * math.pi * i / frames
        path = out_dir / f"{stem}-{i:02d}.svg"
        path.write_text(frame_svg(mesh, yaw=yaw))
        written.append(path)
    return written


# --------------------------------------------------------------------------
# GLB export
# --------------------------------------------------------------------------
def _pack_normals(vertices: np.ndarray, tris: np.ndarray) -> np.ndarray:
    normals = np.zeros_like(vertices)
    v0 = vertices[tris[:, 0]]
    v1 = vertices[tris[:, 1]]
    v2 = vertices[tris[:, 2]]
    face = np.cross(v1 - v0, v2 - v0)
    for i in range(3):
        np.add.at(normals, tris[:, i], face)
    length = np.linalg.norm(normals, axis=1, keepdims=True)
    length[length == 0] = 1.0
    return normals / length


def write_glb(mesh: Mesh, path: Path, *, name: str = "garment",
              scale: float = 0.01) -> Path:
    """Binary glTF with positions + normals + indices. 1 unit = 1 metre."""
    tris = mesh.triangles().astype(np.uint32).reshape(-1)
    positions = (mesh.vertices * scale).astype(np.float32)
    normals = _pack_normals(mesh.vertices, mesh.triangles()).astype(np.float32)

    pos_bytes = positions.tobytes()
    nrm_bytes = normals.tobytes()
    idx_bytes = tris.tobytes()
    padding = (4 - len(idx_bytes) % 4) % 4
    bin_chunk = pos_bytes + nrm_bytes + idx_bytes + b"\x00" * padding

    lo = positions.min(axis=0)
    hi = positions.max(axis=0)
    gltf = {
        "asset": {"version": "2.0", "generator": "fitme-studio"},
        "scene": 0,
        "scenes": [{"nodes": [0], "name": name}],
        "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{"name": name, "primitives": [{
            "attributes": {"POSITION": 0, "NORMAL": 1},
            "indices": 2, "mode": 4,
        }]}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": int(len(positions)),
             "type": "VEC3", "min": [float(v) for v in lo], "max": [float(v) for v in hi]},
            {"bufferView": 1, "componentType": 5126, "count": int(len(normals)), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5125, "count": int(len(tris)), "type": "SCALAR"},
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes), "target": 34962},
            {"buffer": 0, "byteOffset": len(pos_bytes), "byteLength": len(nrm_bytes),
             "target": 34962},
            {"buffer": 0, "byteOffset": len(pos_bytes) + len(nrm_bytes),
             "byteLength": len(idx_bytes), "target": 34963},
        ],
        "buffers": [{"byteLength": len(bin_chunk)}],
    }
    json_chunk = json.dumps(gltf, separators=(",", ":")).encode()
    json_chunk += b" " * ((4 - len(json_chunk) % 4) % 4)

    total = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(json_chunk), 0x4E4F534A))
        fh.write(json_chunk)
        fh.write(struct.pack("<II", len(bin_chunk), 0x004E4942))
        fh.write(bin_chunk)
    return path


def mesh_metrics(mesh: Mesh) -> dict[str, float]:
    tris = mesh.triangles()
    edges = {}
    for a, b, c in tris:
        for i, j in ((a, b), (b, c), (c, a)):
            key = (int(min(i, j)), int(max(i, j)))
            edges[key] = edges.get(key, 0) + 1
    boundary = sum(1 for count in edges.values() if count == 1)
    return {
        "vertices": int(len(mesh.vertices)),
        "triangles": int(len(tris)),
        "height_cm": round(mesh.height, 2),
        "boundary_edges": int(boundary),
        "closed": boundary == 0,
    }


def iter_frames(frames: Iterable[Path]) -> list[str]:
    return [p.name for p in frames]
