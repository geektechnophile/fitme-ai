# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Re-cut the settled outfits with the current code, keeping the simulated points when the cut is the same."""
import sys,json; sys.path.insert(0,SERVER); sys.path.insert(0,LAB)
import numpy as np
from t_finish import J,S
from pathlib import Path
from fitme.body.model import Body
from fitme.garment.mesh import Cloth
from fitme.garment.outfit import assemble,frame_for
fr={}; same=diff=0
for f in sorted(S.glob('*.json')):
    k=f.stem; e,v,spec,sex=J[k]; g=(e.group,sex)
    if len(sys.argv)>1 and not any(x in k for x in sys.argv[1].split(',')): continue
    if g not in fr: fr={g:frame_for(Body.load(f'{LAB}/bodies/{e.group}_{sex}.npz'))}
    d=assemble(spec,fr[g],fr[g]); ok=True
    for i,c in enumerate(d.cloths):
        o=Cloth.load(S/f'{k}_cloth{i}.npz')
        ok&=len(o.rest)==len(c.rest) and np.abs(o.rest-c.rest).max()<1e-5 and (o.faces==c.faces).all()
    if ok:
        for i,c in enumerate(d.cloths): c.save(S/f'{k}_cloth{i}.npz')
        same+=1
    else:
        diff+=1; print('changed cut',k)
print('same',same,'different',diff)
