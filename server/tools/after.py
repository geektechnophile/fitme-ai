# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""What is still inside the skin or an inner layer: raw simulation, after fit()'s clean-up, and after finish()."""
import sys,json; sys.path.insert(0,LAB)
import numpy as np
from t_finish import load,S
from fitme.garment.check import *
from fitme.garment.finish import finish
flt=sys.argv[1].split(',') if len(sys.argv)>1 else ['']
def left(chk,v,b):
    surf=chk.surfaces(v,b.vertices); out=[]
    for i,x in enumerate(v):
        d,n=surf[0].depth(x); bad=np.flatnonzero(d<-INSIDE_SKIN); sq=surf[0].pinched(x[bad],n[bad]); lay=0; worst=0
        for s in surf[1:i+1]:
            g,m=s.depth(x); hit=np.flatnonzero((g<-INSIDE_LAYER)&(g>-.03)); hit=hit[~s.pinched(x[hit],m[hit],.008)]; lay+=len(hit); worst=max(worst,-g[hit].min()*1000 if len(hit) else 0)
        out.append((int((~sq).sum()),int(sq.sum()),round(float(-d[bad].min()*1000),1) if len(bad) else 0,lay,round(float(worst),1)))
    return out
for f in sorted(S.glob('*.json')):
    k=f.stem
    if not any(x in k for x in flt): continue
    spec,b,c,v,r=load(k); chk=Checker(c,b.faces,b.stature)
    raw=[np.load(S/f'{k}_raw{i}.npy').astype(float) for i in range(len(c))] if (S/f'{k}_raw0.npy').exists() else None
    o=finish(spec.ordered(),r['piece_of'],c,v,b)
    print(k,'\n   (shown, pinched, mm, layer, mm) raw',left(chk,raw,b) if raw else '-','\n   cleaned',left(chk,v,b),'\n   finished',[(x['penetration_count'],x['pinched_count'],x['penetration_mm'],x['layer_penetration_count']) for x in o.report],flush=True)
