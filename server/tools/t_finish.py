# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Finish settled outfits and report what happens. t_finish.py FILTER [--render out.png]"""
import sys,time,json,traceback; sys.path.insert(0,SERVER)
import numpy as np
from pathlib import Path
from collections import Counter
from fitme.body.model import Body
from fitme.garment.catalogue import entries
from fitme.garment.mesh import Cloth
from fitme.garment.finish import finish
import re
S=Path(LAB + '/settled')
def key(e,v,sex): return re.sub(r'[^a-z0-9]+','-',f"{e.id} {v} {sex}".lower()).strip('-')
J={key(e,v,sex):(e,v,s,sex) for e in entries() if e.wave==1 for v,s in e.variants for sex in e.genders()}
def load(k):
    e,v,spec,sex=J[k]; r=json.load(open(S/f'{k}.json')); n=len(r['report'])
    return spec,Body.load(S/f'{k}_body.npz'),[Cloth.load(S/f'{k}_cloth{i}.npz') for i in range(n)],[np.load(S/f'{k}_v{i}.npy').astype(float) for i in range(n)],r
if __name__=='__main__':
    flt=sys.argv[1] if len(sys.argv)>1 else ''
    err=Counter()
    for f in sorted(S.glob('*.json')):
        k=f.stem
        if flt and not any(x in k for x in flt.split(',')): continue
        t=time.time()
        try:
            spec,b,c,v,r=load(k); o=finish(spec.ordered(),r['piece_of'],c,v,b)
            print(k,round(time.time()-t,1),'s',[(p.spec.name[:14],dict(Counter(x.name for x in p.parts)),p.picture.size,int(sum(h.sum() for h in p.hidden))) for p in o.pieces],[(x['penetration_count'],x['layer_penetration_count'],x['stretch_p95']) for x in o.report],flush=True)
        except Exception as x:
            tb=traceback.extract_tb(x.__traceback__)[-1]; err[(repr(x)[:120],Path(tb.filename).name,tb.lineno)]+=1
            print(k,'FAILED',repr(x)[:200],flush=True)
            if err[(repr(x)[:120],Path(tb.filename).name,tb.lineno)]==1: traceback.print_exc()
    print(err)
