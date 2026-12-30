"""Assembles every piece of an outfit on a wearer, from the skin outwards."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fitme.body.measure import Measurer
from fitme.body.model import Body
from fitme.body.pose import fitting_pose, posed
from fitme.garment.build import Sizer, make_pattern
from fitme.garment.drape import make_drapes
from fitme.garment.frame import BodyFrame
from fitme.garment.mesh import Cloth, Collider
from fitme.garment.spec import GarmentSpec

EDGE = 0.0105  # target quad size as a share of stature


@dataclass
class Dressed:
    body: Body  # wearer in the fitting pose
    cloths: list[Cloth]
    fabrics: list[str]
    piece_of: list[int]  # index into spec.ordered() for every cloth


def frame_for(body: Body) -> BodyFrame:
    """Pattern frame for a body given in its rest pose."""
    m = Measurer.of(body).measure(body.vertices, body.heads)
    return BodyFrame.of(posed(body, fitting_pose(body)), m)


def assemble(spec: GarmentSpec, cut_for: BodyFrame | list[BodyFrame], worn_by: BodyFrame,
             ease: dict[str, float] | None = None, detail: float = 1.0,
             extra_ease: float = 0.0) -> Dressed:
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
    for i, p in enumerate(spec.ordered()):
        frame = frames[i]
        sizer = Sizer(frame, ease, extra_ease)
        edge = EDGE * frame.stature / detail
        clear = (0.0065 + 0.0035 * (p.layer - 1)) * k + 0.0015
        patterns = make_drapes(p, sizer, edge) if p.kind == "drape" else [make_pattern(p, sizer, edge)]
        for pat in patterns:
            c = pat.cloth(frame, worn_by, clear, solid)
            if not np.isfinite(c.start).all() or not np.isfinite(c.rest).all():
                raise ValueError(f"pattern for {p.name!r} has undefined points")
            c.name = f"{len(out.cloths):02d} {c.name}"[:60]
            out.cloths.append(c)
            out.fabrics.append(str(p.fabric))
            out.piece_of.append(i)
            solid = Collider().add(worn_by.body.vertices, worn_by.body.faces)
            for d in out.cloths:
                solid.add(d.start, d.faces, margin=0.001 * k)
    return out
