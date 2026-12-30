# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
import sys, os; sys.path.insert(0,SERVER); os.environ["CUDA_VISIBLE_DEVICES"]="-1"
from pathlib import Path
from fitme.body.sizes import mannequin
from fitme.garment.catalogue import entries
B=Path(LAB + '/bodies'); B.mkdir(exist_ok=True)
for g in dict.fromkeys(e.group for e in entries()):
    for s in ('male','female'):
        b=mannequin(g,s,'M'); b.save(B/f'{g}_{s}.npz'); print(g,s,round(b.stature,3),flush=True)
