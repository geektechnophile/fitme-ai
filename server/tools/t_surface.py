# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
import sys,time; sys.path.insert(0,SERVER)
import numpy as np
from fitme.body.model import Body
from fitme.garment.catalogue import entries,find
from fitme.garment.outfit import assemble,frame_for
from fitme.garment.surface import *
from fitme.garment.mesh import vertex_normals
b=Body.load(LAB + '/bodies/young_adults_male.npz'); fr=frame_for(b)
for id in ('young-adults-male-dress-shirt','young-adults-male-kurta-pajama','teens-female-camisole','young-adults-male-denim-jeans','kids-female-skirt-and-top'):
    d=assemble(find(id).spec,fr,fr)
    for c in d.cloths:
        t=time.time(); f,mix=refine(c); t1=time.time()-t
        s=np.asarray(mix.sum(1)).ravel(); 
        moved=np.linalg.norm(f.rest[:len(c.rest)]-c.rest,axis=1)
        ax=frames(f,f.rest)
        n=vertex_normals(f.rest,f.faces)
        # rotate cloth -> trim must rotate with it
        name=[k for k in f.grids if k!='front'][0]; sh=Sheet.of(f,name)
        x0,y0,x1,y1=sh.box; xy=np.stack([np.linspace(x0*.5,x1*.5,9),np.linspace(y0+.05,y1*.8,9)],1)
        at,rest=sh.fix(xy); p=Part('t','fabric',grid_faces(3,3),None,None,at,rest+[0,0,.01])
        got=p.place(f.rest,ax); back=sh.flat_at(sh.locate(xy)[0])
        R=np.array([[0,-1,0],[1,0,0],[0,0,1.]]); w=f.rest@R.T+[1,2,3]; g2=p.place(w,frames(f,w))
        print(id[-14:],c.name,len(c.rest),'->',len(f.rest),'faces',len(f.faces),f'{t1:.2f}s sums',round(s.min(),6),round(s.max(),6),'moved mm mean/max',(moved*1e3).mean().round(2),(moved*1e3).max().round(1),
          'missing grid ids',{k:int((g<0).sum()) for k,g in f.grids.items() if (g<0).any()},'xy err mm',round(1e3*np.abs(back-xy).max(),2),'turns with cloth mm',round(1e3*np.abs(g2-(got@R.T+[1,2,3])).max(),6),
          'axes ok',bool(np.allclose(np.einsum('nij,nkj->nik',ax,ax),np.eye(3),atol=1e-6)))
