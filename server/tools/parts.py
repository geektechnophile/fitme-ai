# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Close-up of one outfit with every part in its own colour. parts.py OUT NAME z0,z1 wide [cx] [pixels] [views]"""
import sys,time; sys.path.insert(0,LAB)
import bpy,numpy as np
from pathlib import Path
from shots import build,scene
import colorsys
out,name=sys.argv[1],sys.argv[2]; z=[float(x) for x in sys.argv[3].split(',')]; wide=float(sys.argv[4]); cx=float(sys.argv[5]) if len(sys.argv)>5 else 0.0; pix=int(sys.argv[6]) if len(sys.argv)>6 else 700
views=[float(x) for x in sys.argv[7].split(',')] if len(sys.argv)>7 else [0]
from fitme.blender.common import new_mesh
b,o,objs=build(name)
for x in objs[1:]: bpy.data.objects.remove(x)
objs=objs[:1]; n=0
names=['cloth','placket','collar stand','collar','button']
for i,(p,q) in enumerate(zip(o.pieces,o.points)):
    for part,pts in zip(p.parts,q):
        m=bpy.data.materials.new('m'); m.use_nodes=True; h=(names.index(part.name)/len(names)) if part.name in names else (hash(part.name)%97)/97
        bs=m.node_tree.nodes['Principled BSDF']; bs.inputs['Base Color'].default_value=(*colorsys.hsv_to_rgb(h,.55,.8),1); bs.inputs['Roughness'].default_value=.7
        ob=new_mesh(part.name,pts,part.faces,smooth=False); ob.data.materials.append(m); objs.append(ob); n+=1
scene(objs,views,(z[0]*b.stature,z[1]*b.stature),b.stature,pix,16,out,cx*b.stature,wide*b.stature)
print(n)
