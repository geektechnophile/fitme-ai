# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Where skin is left out though nothing covers it. holes.py NAMES"""
import os; os.environ['OMP_NUM_THREADS']='1'
import sys; sys.path.insert(0,LAB)
import bpy, numpy as np
from mathutils import Vector
from t_finish import load,S
from fitme.garment.finish import finish
from fitme.blender import seen as E
for f in sorted(S.glob('*.json')):
    k=f.stem
    if not any(x in k for x in sys.argv[1].split(',')): continue
    spec,b,c,v,r=load(k); o=finish(spec.ordered(),r['piece_of'],c,v,b)
    s=o.body.stature/1.7; W=E.Solid(s); W.add(-1,0,b.vertices,b.faces)
    for i,(one,pts) in enumerate(zip(o.pieces,o.points)):
        for j,(p,q) in enumerate(zip(one.parts,pts)): W.add(i,j,q,p.faces,~one.hidden[j])
    W.build(); ev=np.concatenate([np.concatenate(p) for p in o.points]); lo,hi=ev.min(0),ev.max(0)
    names=np.array(b.bones)[b.weight_idx[np.arange(len(b.vertices)),b.weight_val.argmax(1)]]
    for turn in E.VIEWS:
        st,way=E.rays(turn,lo,hi,E.STEP*s); d=Vector(way.tolist()); out=[]
        for x in st.tolist():
            h,n,t,_=W.tree.ray_cast(x,d)
            if h is None or W.piece[t]>=0 or o.bare[W.own[t,1]]: continue
            # follow
            at,gone,found,trace=h,0,False,[]
            for _ in range(8):
                at,m,u,far=W.tree.ray_cast(at+d*2e-5,d,0.12)
                if at is None: break
                gone+=far; trace.append((int(W.piece[u]),'out' if m.dot(d)>0 else 'in',round(gone*1000,1)))
            out.append((np.array(h)/b.stature,abs(n.dot(d)),names[b.faces[W.own[t,1]][0]],trace[:4]))
        if out:
            P=np.array([q[0] for q in out]); 
            un={}
            for q in out:
                key=(q[2],str([w[:2] for w in q[3][:2]])); un.setdefault(key,[]).append((round(q[1],2),q[3][:2]))
            print(k[:44],turn,'rays',len(out),'cm2 %.2f'%(len(out)*(E.STEP*s)**2*1e4))
            for key,l in sorted(un.items(),key=lambda z:-len(z[1]))[:5]: print('     ',key,len(l),l[len(l)//2])
