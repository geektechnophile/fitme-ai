# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Run the eye check on settled builds. look.py [NAMES]"""
import os; os.environ['OMP_NUM_THREADS']=os.environ['OPENBLAS_NUM_THREADS']='1'
import sys,time,json; sys.path.insert(0,LAB)
import bpy
from t_finish import load,S
from fitme.garment.finish import finish
from fitme.blender.seen import look
OUTF=sys.argv[2] if len(sys.argv)>2 else LAB + '/look.json'
flt=sys.argv[1].split(',') if len(sys.argv)>1 else ['']
done=json.load(open(OUTF)) if __import__('os').path.exists(OUTF) else {}
for f in sorted(S.glob('*.json')):
    k=f.stem
    if not any(x in k for x in flt): continue
    spec,b,c,v,r=load(k); t=time.time(); o=finish(spec.ordered(),r['piece_of'],c,v,b); t1=time.time(); rep=look(o)
    done[k]=rep
    flag='  <<<' if any(x['clipping'] or x['missing'] for x in rep) else ''
    print(k,f'drawn {o.bare.mean():.2f}',f'{t1-t:.1f}+{time.time()-t1:.1f}s',[(x['piece'][:12],x['skin_through_cm2'],x['layer_through_cm2'],x['hole_cm2'],x['details_seen'],x['pattern_seen']) for x in rep],flag,flush=True)
    for x in rep:
        if x['clipping']: print('      ',x['piece'],'skin',x['skin_through_at'],'layer',x['layer_through_at'])
    json.dump(done,open(OUTF,'w'))
