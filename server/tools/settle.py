# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Settle wave 1 on the M mannequins. settle.py <part> <parts> [filter]"""
import sys, os, json, time, traceback
sys.path.insert(0,SERVER); os.environ["CUDA_VISIBLE_DEVICES"]="-1"; os.environ["OMP_NUM_THREADS"]="1"
import numpy as np
from pathlib import Path
from fitme.body.model import Body
from fitme.garment.catalogue import entries
from fitme.garment.outfit import assemble, frame_for
OUT=Path(LAB + '/settled'); BOD=Path(LAB + '/bodies'); BOD.mkdir(exist_ok=True)
part,parts=int(sys.argv[1]),int(sys.argv[2]); flt=sys.argv[3] if len(sys.argv)>3 else ''
jobs=[(e,v,s,sex) for e in entries() if e.wave==1 for v,s in e.variants for sex in e.genders()]
import re
def key(e,v,sex): return re.sub(r'[^a-z0-9]+','-',f"{e.id} {v} {sex}".lower()).strip('-')
fl=[x for x in flt.split(',') if x]
jobs=[j for j in jobs if not fl or any(x in key(j[0],j[1],j[3]) for x in fl)]
jobs.sort(key=lambda j:next((i for i,x in enumerate(fl) if x in key(j[0],j[1],j[3])),0))
SIM=dict(cloth_substeps=10,collision_margin=0.003)
frames={}
for i,(e,v,spec,sex) in enumerate(jobs):
    if i%parts!=part: continue
    k=key(e,v,sex); f=OUT/f'{k}.json'
    if f.exists(): continue
    try:
        b=Body.load(BOD/f'{e.group}_{sex}.npz')
        if (e.group,sex) not in frames: frames={(e.group,sex):frame_for(b)}
        fr=frames[e.group,sex]; t=time.time(); d=assemble(spec,fr,fr); ta=time.time()-t
        from fitme.blender.cloth import fit
        import fitme.garment.check as chk
        if not hasattr(chk.Checker,'_t'): chk.Checker._t=chk.Checker.tidy
        RAW=[]
        def tidy(self,layers,skin): RAW[:]=[x.copy() for x in layers]; return chk.Checker._t(self,layers,skin)
        chk.Checker.tidy=tidy
        r=fit(d.body,d.cloths,d.fabrics,SIM); rep=r['report']
        for n,x in enumerate(RAW): np.save(OUT/f'{k}_raw{n}.npy',x.astype(np.float32))
        r['standing'].save(OUT/f'{k}_body.npz')
        for n,c in enumerate(d.cloths): c.save(OUT/f'{k}_cloth{n}.npz'); np.save(OUT/f'{k}_v{n}.npy',r['settled'][n].astype(np.float32))
        json.dump(dict(id=e.id,variant=v,sex=sex,group=e.group,seconds=r['seconds'],assemble=ta,report=rep,fabrics=d.fabrics,piece_of=d.piece_of),open(f,'w'))
        print(k,r['seconds'],'s',[(x['piece'][:12],x['exploded'],x['penetration_count'],x['penetration_mm'],x['layer_penetration_count'],x['stretch_p95']) for x in rep],flush=True)
    except Exception as x:
        print(k,'FAILED',repr(x)[:300],flush=True); traceback.print_exc()
