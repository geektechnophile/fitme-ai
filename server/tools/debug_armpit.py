# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Armpit skin: distance to cloth, and does hides() hide it?"""
import os; os.environ['OMP_NUM_THREADS']='1'
import sys; sys.path.insert(0,LAB)
import bpy, numpy as np
from scipy.spatial import cKDTree
from t_finish import load,S
from fitme.garment.finish import finish, Cover
from fitme.garment.mesh import vertex_normals
for f in sorted(S.glob('*.json')):
    k=f.stem
    if not any(x in k for x in sys.argv[1].split(',')): continue
    spec,b,c,v,r=load(k); o=finish(spec.ordered(),r['piece_of'],c,v,b)
    k_=b.stature/1.7
    print(k[:50],'stature',round(b.stature,3),'k',round(k_,3))
    # armpit skin: chest side, z 0.55-0.65 of stature, |x| 0.05-0.15
    z=b.vertices[:,2]/b.stature
    pit=(z>0.55)&(z<0.68)&(np.abs(b.vertices[:,0])>0.04)&(np.abs(b.vertices[:,0])<0.16)
    p=b.vertices[pit]; n=vertex_normals(b.vertices,b.faces)[pit]
    print('  armpit verts',len(p))
    # nearest cloth (piece 0 = top)
    cloth=np.concatenate([q for part,q in zip(o.pieces[0].parts,o.points[0]) if part.name=='cloth'])
    d,_=cKDTree(cloth).query(p)
    print('  dist to top cloth mm:',np.round(np.percentile(d*1000,[0,25,50,75,100]),1))
    # does the top cloth cover hide them?
    cv=Cover(cloth,o.pieces[0].parts[0].faces,cloth[:0])
    h=cv.hides(p,n,k_,0.008,0.020)
    print('  hidden by top cloth:',round(float(h.mean()),3))
    # check conditions
    dist,i=cv.tree.query(p,k=48,distance_upper_bound=0.035*k_,workers=-1)
    near=np.isfinite(dist); i=np.where(near,i,0)
    gap,way=cv.tree.data[i]-p[:,None],cv.normal[i]
    above=np.einsum("ijk,ijk->ij",gap,way)
    beside=np.linalg.norm(gap-above[:,:,None]*way,axis=2)
    same=np.einsum("ik,ijk->ij",n,way)>0.3
    print('  near',round(float(near.any(1).mean()),3),'same',round(float((near&same).any(1).mean()),3),
          'above<5mm',round(float((near&same&(above<0.005*k_)).any(1).mean()),3),
          'beside<10mm',round(float((near&same&(above<0.005*k_)&(beside<0.010*k_)).any(1).mean()),3))
    print('  min above mm',round(float(np.where(near,above,np.inf).min(1).mean())*1000,1),
          'min beside mm',round(float(np.where(near,beside,np.inf).min(1).mean())*1000,1))
