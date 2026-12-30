# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""What the eye check's last few rays hit: first surface, what is behind it, and how far. debug_through.py NAMES"""
import os; os.environ['OMP_NUM_THREADS'] = '1'
import sys; sys.path.insert(0, LAB)
import bpy, numpy as np
from mathutils import Vector
from t_finish import load, S
from fitme.garment.finish import finish
from fitme.garment.check import border_vertices
from fitme.blender import seen as E
from scipy.spatial import cKDTree

for f in sorted(S.glob('*.json')):
    k = f.stem
    if not any(x in k for x in sys.argv[1].split(',')): continue
    spec, b, c, v, r = load(k)
    o = finish(spec.ordered(), r['piece_of'], c, v, b)
    s = b.stature / 1.7
    W = E.Solid(s); W.add(-1, 0, b.vertices, b.faces)
    for i, (one, pts) in enumerate(zip(o.pieces, o.points)):
        for j, (p, q) in enumerate(zip(one.parts, pts)):
            W.add(i, j, q, p.faces, ~one.hidden[j])
    W.build()
    sheet = [{j for j, p in enumerate(one.parts) if p.name == 'cloth'} for one in o.pieces]
    rims = []
    for one, pts in zip(o.pieces, o.points):
        if sheet[len(rims)]:
            rim = np.concatenate([pts[j][border_vertices(one.cloth)] for j in sheet[len(rims)]])
        else:
            rim = np.zeros((0, 3))
        rims.append(cKDTree(rim) if len(rim) else None)
    ev = np.concatenate([np.concatenate(p) for p in o.points]); lo, hi = ev.min(0), ev.max(0)
    names = np.array(b.bones)[b.weight_idx[np.arange(len(b.vertices)), b.weight_val.argmax(1)]]
    # which skin faces count as torso (the same rule seen.look uses)
    limb = np.array([n.startswith(("upperarm", "lowerarm", "wrist", "finger", "metacarpal",
                                   "upperleg", "lowerleg", "foot", "toe")) for n in names])
    torso_face = ~limb[b.faces].any(1)
    torso = np.ones(len(W.piece), bool)
    torso[W.piece < 0] = torso_face[W.own[W.piece < 0, 1]]
    top = len(o.pieces) - 1
    bare = np.ones(len(W.piece), bool)
    bare[W.piece < 0] = o.bare[W.own[W.piece < 0, 1]]
    print('==', k)
    for turn in E.VIEWS:
        st, way = E.rays(turn, lo, hi, E.STEP * s); d = Vector(way.tolist())
        for x in st.tolist():
            h, n, t, _ = W.tree.ray_cast(x, d)
            if h is None: continue
            first, drawn, first_tri = W.piece[t], True, t
            if first < 0: drawn = bool(bare[t])
            elif first == top or W.part[t] not in sheet[first]: continue
            at, gone, trace = h, 0.0, []
            for _ in range(6):
                at, m, u, far = W.tree.ray_cast(np.asarray(at) + d * 2e-5, d, 0.012 * s - gone)
                if at is None: break
                gone += far + 2e-5
                now, leaving = W.piece[u], m.dot(d) > 0
                trace.append((int(now), 'out' if leaving else 'in', int(W.part[u]), round(gone * 1000, 1)))
                if now > first and (first < 0 or not leaving and gone > 0.001):
                    rimq = rims[now].query(np.asarray(h))[0] if (drawn and rims[now] is not None) else 99
                    bone = str(names[b.faces[W.own[first_tri][1]][0]]) if first < 0 else '-'
                    tag = 'SKIN' if first < 0 else f'piece{first}'
                    print(f'  v{turn:3} {tag:6} {bone:12} -> piece{now} part{W.part[u]} '
                          f'gone{gone*1000:5.1f}mm rim{rimq*1000:6.1f}mm torso={torso[first_tri] if first < 0 else "-"} '
                          f'at {np.round(np.asarray(h) / b.stature, 3)} trace {trace[:3]}')
                    break
                if leaving and now == first and (first < 0 or W.part[u] in sheet[first]):
                    break
