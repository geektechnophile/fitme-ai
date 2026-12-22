# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Check the foot part and foot skin hiding. debug_foot.py NAMES"""
import os; os.environ['OMP_NUM_THREADS']='1'
import sys; sys.path.insert(0,LAB)
import bpy, numpy as np
from t_finish import load,S
from fitme.garment.finish import finish
for f in sorted(S.glob('*.json')):
    k=f.stem
    if not any(x in k for x in sys.argv[1].split(',')): continue
    spec,b,c,v,r=load(k); o=finish(spec.ordered(),r['piece_of'],c,v,b)
    print(k[:50], 'bare frac', round(float(o.bare.mean()),3))
    for i,one in enumerate(o.pieces):
        for j,(p,q) in enumerate(zip(one.parts,o.points[i])):
            if p.name in ('foot','cloth'):
                print('  piece',i,one.spec.name,'part',j,p.name,'faces',len(p.faces),'pts',len(q),
                      'hidden frac', round(float(one.hidden[j].mean()),3) if len(one.hidden)>j else None,
                      'z range', round(float(q[:,2].min()),3), round(float(q[:,2].max()),3))
    # foot skin vertices: are they hidden?
    names=np.array(b.bones)[b.weight_idx[np.arange(len(b.vertices)),b.weight_val.argmax(1)]]
    foot=np.array([n.startswith(('foot','toe')) for n in names])
    print('  foot verts', foot.sum(), 'of which hidden', int((foot & ~o.bare[b.faces].all(1)[:0]).sum()) if False else '')
    # check bare on faces touching foot verts
    fmask = foot[b.faces].any(1)
    print('  faces touching foot verts:', fmask.sum(), 'drawn:', int(o.bare[fmask].sum()))
