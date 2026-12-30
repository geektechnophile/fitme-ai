# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Which hides() condition fails for foot skin?"""
import os; os.environ['OMP_NUM_THREADS']='1'
import sys; sys.path.insert(0,LAB)
import bpy, numpy as np
from scipy.spatial import cKDTree
from t_finish import load,S
from fitme.garment.finish import finish, Cover
from fitme.garment.mesh import vertex_normals
for f in sorted(S.glob('*.json')):
    k=f.stem
    if not any(x in k for x in sys.argv[1].split(',')): continue
    spec,b,c,v,r=load(k); o=finish(spec.ordered(),r['piece_of'],c,v,b)
    k_ = b.stature/1.7
    print(k[:50],'stature',round(b.stature,3),'k',round(k_,3),'slack*k mm',round(0.008*k_*1000,1),'beside mm',round(0.010*k_*1000,1),'bound mm',round(0.035*k_*1000,1))
    names=np.array(b.bones)[b.weight_idx[np.arange(len(b.vertices)),b.weight_val.argmax(1)]]
    foot=np.array([n.startswith(('foot','toe')) for n in names])
    p, n = b.vertices[foot], vertex_normals(b.vertices,b.faces)[foot]
    for one,pts in zip(o.pieces,o.points):
        for part,q in zip(one.parts,pts):
            if part.name!='foot': continue
            cv=Cover(q,part.faces,q[:0])
            dist,i=cv.tree.query(p,k=48,distance_upper_bound=0.035*k_,workers=-1)
            near=np.isfinite(dist); i=np.where(near,i,0)
            gap,way=cv.tree.data[i]-p[:,None],cv.normal[i]
            above=np.einsum("ijk,ijk->ij",gap,way)
            beside=np.linalg.norm(gap-above[:,:,None]*way,axis=2)
            same=np.einsum("ik,ijk->ij",n,way)>0.3
            cond = near & same & (above>-0.008*k_) & (beside<0.010*k_)
            print('  foot part: near frac',round(float(near.any(1).mean()),3),
                  'same',round(float((near&same).any(1).mean()),3),
                  'above',round(float((near&same&(above>-0.008*k_)).any(1).mean()),3),
                  'beside',round(float(cond.any(1).mean()),3),
                  'min beside mm', round(float(np.where(near,beside,np.inf).min(1).mean())*1000,1))
            print('  hides() frac', round(float(cv.hides(p,n,k_,0.008,0.020).mean()),3))
