# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
import sys; sys.path.insert(0,LAB)
import numpy as np
from t_finish import load
np.set_printoptions(linewidth=220,precision=2,suppress=True)
for k,ci in (('infant-toddler-unisex-bodysuit-male',0),('young-adults-male-polo-shirt-male',0)):
    spec,b,c,v,r=load(k); c=c[ci]; x=v[ci]
    print('==',k,c.name,{a:round(float(q),3) for a,q in c.dims.items()})
    for g in ('front_left','back','sleeve.L'):
        i=c.grids[g]; R=c.rest[i]; X=x[i]; S=c.start[i]
        up=np.linalg.norm(np.diff(X,axis=0),axis=2)/np.linalg.norm(np.diff(R,axis=0),axis=2)
        ac=np.linalg.norm(np.diff(X,axis=1),axis=2)/np.linalg.norm(np.diff(R,axis=1),axis=2)
        us=np.linalg.norm(np.diff(S,axis=0),axis=2)/np.linalg.norm(np.diff(R,axis=0),axis=2)
        print(g,'up/down stretch (rows from bottom, every 3rd col)'); print(up[::max(len(up)//12,1),::max(up.shape[1]//10,1)])
        print(g,'across stretch'); print(ac[::max(len(ac)//12,1),::max(ac.shape[1]//10,1)])
        print(g,'START up/down'); print(us[::max(len(us)//12,1),::max(us.shape[1]//10,1)])
