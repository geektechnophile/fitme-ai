"""Assembles every piece of an outfit on a wearer, from the skin outwards."""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import contextmanager

import numpy as np

from fitme.body.measure import Measurer
from fitme.body.model import Body
from fitme.body.pose import fitting_pose, posed
from fitme.garment.build import Sizer, make_pattern
from fitme.garment.drape import make_drapes
from fitme.garment.frame import BodyFrame
from fitme.garment.mesh import Cloth, Collider
from fitme.garment.spec import GarmentSpec
from fitme.pipeline_events import record as record_progress

EDGE = 0.0105  # target quad size as a share of stature


@dataclass
class Dressed:
    body: Body  # wearer in the fitting pose
    cloths: list[Cloth]
    fabrics: list[str]
    piece_of: list[int]  # index into spec.ordered() for every cloth



def placement_record(out: Dressed) -> dict:
    """Snapshot actual pre-simulation mesh bounds, not 2D unsewn placement data."""
    meshes = []
    for cloth, piece_index, fabric in zip(out.cloths, out.piece_of, out.fabrics, strict=True):
        points = np.asarray(cloth.start, dtype=float)
        if points.ndim != 2 or points.shape[1] != 3 or not len(points) or not np.isfinite(points).all():
            raise ValueError('Invalid initial cloth positions')
        meshes.append({'mesh': cloth.name, 'ordered_piece_index': int(piece_index),
                       'fabric_identifier': str(fabric), 'vertices': int(len(points)),
                       'faces': int(len(cloth.faces)), 'loose_sewing_edges': int(len(cloth.sewing_edges)),
                       'bounds_m': {'min': points.min(axis=0).tolist(), 'max': points.max(axis=0).tolist()},
                       'bounds_center_m': ((points.min(axis=0) + points.max(axis=0)) / 2).tolist()})
    return {'schema_version': '1.0', 'state': 'initial procedural cloth meshes before settling',
            'coordinate_system': 'fitting world coordinates in metres', 'meshes': meshes,
            'limitations': ['These meshes can be preconnected; this is not unsewn panel arrangement or a cutting marker.',
                            'Bounding boxes are not pattern placements, seam relationships or production validation.']}


def frame_for(body: Body) -> BodyFrame:
    """Pattern frame for a body given in its rest pose."""
    m = Measurer.of(body).measure(body.vertices, body.heads)
    return BodyFrame.of(posed(body, fitting_pose(body)), m)


@contextmanager
def _observed(path, operation, start, finish):
    """Log actual work without turning observations into production approvals."""
    record_progress(path, operation, 'running', start)
    try:
        yield
    except Exception as exc:
        record_progress(path, operation, 'failed', f'{type(exc).__name__}: {exc}')
        raise
    else:
        record_progress(path, operation, 'done', finish() if callable(finish) else finish)


def assemble(spec: GarmentSpec, cut_for: BodyFrame | list[BodyFrame], worn_by: BodyFrame,
             ease: dict[str, float] | None = None, detail: float = 1.0,
             extra_ease: float = 0.0, progress=None) -> Dressed:
    """Cut the outfit for one body and place it on another.

    With an automatic size tier `cut_for` is the size's mannequin (one per piece, so a shirt can be
    cut small while the trousers are cut medium); with custom tailoring it is the wearer. `ease`
    overrides the style's own ease, in metres; `extra_ease` adds room per part on top of whatever
    the base ease is (the walk's repair when a tight garment tore).
    """
    frames = [cut_for] * len(spec.pieces) if isinstance(cut_for, BodyFrame) else list(cut_for)
    if len(frames) != len(spec.ordered()):
        raise ValueError(f"{len(frames)} cut frames for {len(spec.ordered())} pieces")
    k = worn_by.stature / 1.7
    solid = Collider().add(worn_by.body.vertices, worn_by.body.faces)
    out = Dressed(worn_by.body, [], [], [])
    # Pattern construction depends only on the selected frame and piece. Build all
    # patterns first, then preserve the original layer-by-layer collider placement.
    prepared = []
    with _observed(progress, 'procedural_pattern_build', 'Building procedural patterns for the selected sizes',
                   lambda: f'{len(prepared)} garment pieces prepared; not validated cutting patterns'):
        for i, p in enumerate(spec.ordered()):
            frame = frames[i]
            sizer = Sizer(frame, ease, extra_ease)
            edge = EDGE * frame.stature / detail
            clear = (0.0065 + 0.0035 * (p.layer - 1)) * k + 0.0015
            patterns = make_drapes(p, sizer, edge) if p.kind == "drape" else [make_pattern(p, sizer, edge)]
            prepared.append((i, p, frame, clear, patterns))
    fabrics = []
    with _observed(progress, 'garment_placement', 'Positioning procedural garment pieces on the avatar',
                   lambda: f'{len(out.cloths)} cloth meshes positioned around the avatar'):
        for i, p, frame, clear, patterns in prepared:
            for pat in patterns:
                c = pat.cloth(frame, worn_by, clear, solid)
                if not np.isfinite(c.start).all() or not np.isfinite(c.rest).all():
                    raise ValueError(f"pattern for {p.name!r} has undefined points")
                c.name = f"{len(out.cloths):02d} {c.name}"[:60]
                out.cloths.append(c)
                fabrics.append(str(p.fabric))
                out.piece_of.append(i)
                solid = Collider().add(worn_by.body.vertices, worn_by.body.faces)
                for d in out.cloths:
                    solid.add(d.start, d.faces, margin=0.001 * k)
    sewing_count = sum(len(c.sewing_edges) for c in out.cloths)
    with _observed(progress, 'sewing_topology_check', 'Inspecting existing mesh sewing constraints',
                   lambda: (f'{sewing_count} loose sewing constraints present; sewing occurs only during simulation'
                            if sewing_count else 'No loose sewing constraints; preconnected mesh, no separate virtual sewing performed')):
        # This only observes topology. It does not certify seams or run a sewing stage.
        pass
    with _observed(progress, 'fabric_assignment', 'Selecting the fabric for each cloth mesh',
                   lambda: f'{len(out.fabrics)} fabric identifiers selected; solver presets are applied during simulation'):
        out.fabrics.extend(fabrics)
    return out
