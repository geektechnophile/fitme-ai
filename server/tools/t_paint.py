# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
import sys,time; sys.path.insert(0,SERVER)
import numpy as np
from PIL import Image
from fitme.garment.paint import *
from fitme.garment.spec import Look,Fabric
t=time.time(); tiles=[]
for pat,c1,c2,fab,across in (('stripe','#a9c4e0','#f2f2f2','cotton',False),('stripe','#f4f4f1','#24304a','cotton',True),('check','#a9c4e0','#f4f4f1','linen',False),('dots','#d8798f','#f4f4f1','cotton',False),
  ('floral','#dfa02f','#f4f4f1','cotton',False),('floral','#24304a','#d8798f','cotton',False),('zari','#6d1f33','#c79a3b','silk',False),('heather','#a8512f','#efe6d2','wool',False),('solid','#34496b','#fff000','denim',False),('solid','#b9a98a','#fff000','linen',False)):
    b=(0,0,.24,.24); c=Canvas(b,DENSITY,(int((.24+2*MARGIN)*DENSITY)+2,)*2); c.cloth(Look(colour=c1,pattern=pat,pattern_colour=c2),Fabric(fab),across,1.0,1)
    tiles.append(Image.fromarray((np.clip(c.rgb,0,1)*255).astype('uint8')))
c=Canvas((-.2,-.2,.2,.2),DENSITY,(int(.424*DENSITY)+2,)*2); L=Look(colour='#dfa02f',pattern='print',pattern_colour='#24304a'); c.cloth(L,Fabric.cotton,False,1,1)
xx,yy=np.meshgrid(c.x,c.y); col,m=emblem(xx,yy,1/DENSITY,L,.12); c.rgb=mix(c.rgb,col,m[...,None]); c.blend(c.lines([[(-.18,-.18),(.18,-.18),(.18,.18)]],.0012,(.0035,.0015)),rgb('#c98a3c'))
em=Image.fromarray((np.clip(c.rgb,0,1)*255).astype('uint8')).resize(tiles[0].size)
tiles.append(em)
for k,s,b in (('plain',700,.25),('twill',420,.55),('knit',520,.3),('fleece',260,.7),('grain',300,.35),('rib',1,1),('gather',1,1)):
    im,m=weave(k,s,b); tiles.append(im.resize(tiles[0].size)); print(k,round(m*1000),'mm')
w,h=tiles[0].size; W=Image.new('RGB',(w*6,h*3))
for i,x in enumerate(tiles): W.paste(x,((i%6)*w,(i//6)*h))
W.resize((w*6*2//3,h*3*2//3)).save(LAB + '/paint.png'); print(round(time.time()-t,1),'s')
