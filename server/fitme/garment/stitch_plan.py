"""Experimental sampled sewing constraints from explicitly authored 2D seams.

Coordinates are in mm. This does not create a cloth mesh or perform simulation.
The caller must establish sewing directions and intended ease before using a
plan; neither can be deduced safely from pattern geometry alone.
"""
from dataclasses import dataclass
from math import ceil, isfinite

import numpy as np

from fitme.garment.pattern2d import Pattern


@dataclass(frozen=True)
class StitchSide:
    panel: str
    edge: str
    t: float  # parameter in the edge's original direction, not arc fraction
    xy_mm: tuple[float, float]


@dataclass(frozen=True)
class StitchPair:
    seam: str
    first: StitchSide
    second: StitchSide


def _curve(edge, t):
    start, end = np.array(edge.start), np.array(edge.end)
    if edge.controls is None:
        return start*(1-t[:, None]) + end*t[:, None]
    c1, c2 = (np.array(p) for p in edge.controls)
    u = t[:, None]
    return (1-u)**3*start + 3*(1-u)**2*u*c1 + 3*(1-u)*u**2*c2 + u**3*end


def _points(refs, edges, fractions):
    # Fine sampling determines inverse arc length; coordinates are evaluated on
    # the exact cubic at the resulting parameter, not on the sampled polyline.
    lengths = np.array([edges[(r.panel, r.edge)].length for r in refs])
    bounds = np.concatenate(([0.0], np.cumsum(lengths)))
    samples = []
    for ref in refs:
        t = np.linspace(0., 1., 2049)
        pts = _curve(edges[(ref.panel, ref.edge)], t)
        arc = np.concatenate(([0.], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))))
        samples.append((t, arc))
    result = []
    for distance in fractions * bounds[-1]:
        i = min(int(np.searchsorted(bounds, distance, side='right')-1), len(refs)-1)
        ref = refs[i]
        edge = edges[(ref.panel, ref.edge)]
        t, arc = samples[i]
        local = (distance-bounds[i])/lengths[i]
        if ref.reversed:
            local = 1-local
        param = float(np.interp(np.clip(local, 0, 1)*arc[-1], arc, t))
        xy = _curve(edge, np.array([param]))[0]
        result.append(StitchSide(ref.panel, ref.edge, param, (float(xy[0]), float(xy[1]))))
    return result


def make_stitch_plan(pattern: Pattern, spacing_mm: float = 10., tolerance_mm: float = 1.) -> tuple[StitchPair, ...]:
    """Pair points by sewn arc fraction; reject invalid or unexplained ease.

    ``reversed`` on each EdgeRef is the explicitly authored sewing direction.
    Unequal edge lengths are supported only when accounted for by intended ease.
    No seam allowance, 3D placement, or implicit sewing is added.
    """
    if not isfinite(spacing_mm) or spacing_mm <= 0 or spacing_mm < .1:
        raise ValueError('spacing_mm must be finite and at least 0.1')
    report = pattern.check(tolerance_mm)
    if not pattern.seams:
        raise ValueError('pattern has no explicit seams')
    invalid = [s['id'] for s in report['seams'] if not s['within_tolerance']]
    if invalid:
        raise ValueError('seam length/ease mismatch: ' + ', '.join(invalid))
    edges = {(panel.id, edge.id): edge for panel in pattern.panels for edge in panel.edges}
    pairs = []
    for seam, result in zip(pattern.seams, report['seams'], strict=True):
        n = max(1, ceil(max(result['first_mm'], result['second_mm']) / spacing_mm))
        if n > 100000:
            raise ValueError('seam requires too many samples')
        fractions = np.linspace(0., 1., n+1)
        first = _points(seam.first, edges, fractions)
        second = _points(seam.second, edges, fractions)
        pairs.extend(StitchPair(seam.id, a, b) for a, b in zip(first, second, strict=True))
    return tuple(pairs)
