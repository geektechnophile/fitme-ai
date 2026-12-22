# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
import sys,json; sys.path.insert(0,LAB)
import numpy as np
from t_finish import load,S
from fitme.garment.check import *
for f in sorted(S.glob('*.json')):
    r=json.load(open(f))
    if not any(x['penetration_count'] or x['layer_penetration_count'] for x in r['report']): continue
    k=f.stem; spec,b,c,v,r=load(k); st=b.stature
    if len(sys.argv)>1 and not any(q in k for q in sys.argv[1].split(',')): continue
    if (S/f'{k}_raw0.npy').exists(): v=[np.load(S/f'{k}_raw{i}.npy').astype(float) for i in range(len(c))]
    chk=Checker(c,b.faces,st); surf=chk.surfaces(v,b.vertices)
    names=[b.bones[i] for i in b.weight_idx[np.arange(len(b.vertices)),b.weight_val.argmax(1)]]
    from scipy.spatial import cKDTree
    T=cKDTree(b.vertices)
    print(k,'stature',round(st,2))
    for i,x in enumerate(v):
        d,n=surf[0].depth(x); bad=np.flatnonzero(d<-INSIDE_SKIN); bad=bad[~surf[0].pinched(x[bad],n[bad])]
        gname={}
        for g,ids in c[i].grids.items():
            for rr in range(ids.shape[0]):
                for cc in range(ids.shape[1]):
                    if ids[rr,cc]>=0: gname.setdefault(int(ids[rr,cc]),f'{g}[{rr}/{ids.shape[0]},{cc}/{ids.shape[1]}]')
        for q in bad: print('   skin ',c[i].name,gname.get(int(q)),np.round(x[q]/st,3),'depth',round(d[q]*1000,1),names[T.query(x[q])[1]])
        for j,s in enumerate(surf[1:i+1]):
            g,m=s.depth(x); hit=np.flatnonzero((g<-INSIDE_LAYER)&(g>-.03)); hit=hit[~s.pinched(x[hit],m[hit],.008)]
            for q in hit: print('   layer',c[i].name,'in',c[j].name,gname.get(int(q)),np.round(x[q]/st,3),'depth',round(g[q]*1000,1),names[T.query(x[q])[1]])
