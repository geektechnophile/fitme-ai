# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""One small picture (front and back) of every settled outfit that has none yet, forever until all are done."""
import sys,time,os; sys.path.insert(0,LAB)
import bpy, numpy as np
from pathlib import Path
from shots import build
from t_finish import S,J
import traceback
OUT=Path(sys.argv[1]); OUT.mkdir(parents=True,exist_ok=True); PIX=int(sys.argv[2]) if len(sys.argv)>2 else 560
flt=sys.argv[3].split(',') if len(sys.argv)>3 else ['']; once=len(sys.argv)>4; SKIP=os.environ.get('SKIP')
def shoot(k):
    b,o,objs=build(k); tall=b.stature; s=bpy.context.scene; half=.33*tall
    w=bpy.data.worlds.new('w'); w.use_nodes=True; w.node_tree.nodes['Background'].inputs[0].default_value=(.80,.82,.85,1); w.node_tree.nodes['Background'].inputs[1].default_value=.45; s.world=w
    for tilt,turn,power in ((52,-38,2.6),(65,48,.7)):
        l=bpy.data.lights.new('l','SUN'); l.energy,l.angle=power,np.radians(25); a=bpy.data.objects.new('l',l); a.rotation_euler=(np.radians(tilt),0,np.radians(turn)); s.collection.objects.link(a)
    for a in list(objs):
        c=a.copy(); s.collection.objects.link(c); c.rotation_euler=(0,0,np.pi); c.location=(half,0,0); a.location=(-half,0,0)
    s.render.engine='CYCLES'; s.cycles.samples=int(os.environ.get('SPP','8')); s.cycles.max_bounces=2; s.cycles.use_denoising=True; s.view_settings.view_transform='Standard'; s.render.threads_mode='FIXED'; s.render.threads=2
    cam=bpy.data.cameras.new('c'); cam.type='ORTHO'; c=bpy.data.objects.new('c',cam); s.collection.objects.link(c); s.camera=c
    z0,z1=-.02*tall,1.03*tall; c.location=(0,-20,(z0+z1)/2); c.rotation_euler=(np.pi/2,0,0); cam.ortho_scale=max(4*half,z1-z0)
    s.render.resolution_y=PIX; s.render.resolution_x=int(PIX*4*half/(z1-z0)); s.render.filepath=str(OUT/f'{k}.png'); bpy.ops.render.render(write_still=True)
while True:
    left=0
    for k in J:
        if not any(x in k for x in flt): continue
        if '-unisex-' in k and k.endswith('-male') and SKIP: continue
        if (OUT/f'{k}.png').exists(): continue
        if not (S/f'{k}.json').exists(): left+=1; continue
        t=time.time()
        try: shoot(k); print(k,round(time.time()-t,1),flush=True)
        except Exception: print(k,'FAILED'); traceback.print_exc(); (OUT/f'{k}.failed').write_text(traceback.format_exc())
    if not left or once: break
    time.sleep(20)
print('ALL DONE')
