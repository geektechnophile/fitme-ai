# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""For foot skin not hidden by its foot part, which condition fails and where is it?"""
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
    k_=b.stature/1.7
    names=np.array(b.bones)[b.weight_idx[np.arange(len(b.vertices)),b.weight_val.argmax(1)]]
    foot=np.array([n.startswith(('foot','toe')) for n in names])
    p, n = b.vertices[foot], vertex_normals(b.vertices,b.faces)[foot]
    # combine both foot parts into one cover
    fps=[q for one,pts in zip(o.pieces,o.points) for part,q in zip(one.parts,pts) if part.name=='foot']
    # test each foot part separately, take union of hidden
    hidden=np.zeros(len(p),bool)
    for one,pts in zip(o.pieces,o.points):
        for part,q in zip(one.parts,pts):
            if part.name!='foot': continue
            cv=Cover(q,part.faces,q[:0])
            hidden |= cv.hides(p,n,k_,0.008,0.020)
    print(k[:50],'foot skin hidden frac',round(float(hidden.mean()),3))
    miss=p[~hidden]
    if len(miss):
        print('  unhidden foot skin:',len(miss),'z',np.round(np.percentile(miss[:,2],[0,50,100]),3),
              'y',np.round(np.percentile(miss[:,1],[0,50,100]),3),'x',np.round(np.percentile(miss[:,0],[0,50,100]),3))
        # nearest foot part distance
        allfp=np.concatenate(fps)
        d,_=cKDTree(allfp).query(miss)
        print('  dist to nearest foot part mm:',np.round(np.percentile(d*1000,[0,50,90,100]),1))
