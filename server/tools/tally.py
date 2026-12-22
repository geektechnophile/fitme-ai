# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
import json,sys
from pathlib import Path
O=Path(sys.argv[1] if len(sys.argv)>1 else LAB + '/settled')
R=[(f.stem,json.load(open(f))) for f in sorted(O.glob('*.json'))]
bad=[]; t=0
for k,r in R:
    t+=r['seconds']
    skin=sum(x['penetration_count'] for x in r['report']); lay=sum(x['layer_penetration_count'] for x in r['report']); ex=any(x['exploded'] for x in r['report'])
    if ex or skin or lay: bad.append((k,ex,[(x['piece'][3:12],x['penetration_count'],x['penetration_mm'],x['layer_penetration_count'],x['stretch_p95'],x['stretch_max']) for x in r['report']]))
print(len(R),'settled, average',round(t/max(len(R),1)),'s; clean',len(R)-len(bad))
for b in bad: print(b)
