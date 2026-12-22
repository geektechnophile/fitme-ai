import sys
from PIL import Image,ImageDraw
from pathlib import Path
d=Path(sys.argv[1]); out=sys.argv[2]; cols=int(sys.argv[3]); names=sys.argv[4].split(',') if len(sys.argv)>4 else ['']
fs=[f for n in names for f in sorted(d.glob('*.png')) if n in f.stem]; fs=list(dict.fromkeys(fs)); ims=[Image.open(f).convert('RGB') for f in fs]
h=max(i.height for i in ims); w=max(i.width for i in ims); rows=-(-len(ims)//cols); W=Image.new('RGB',(w*cols,(h+16)*rows),'white'); D=ImageDraw.Draw(W)
for i,(m,f) in enumerate(zip(ims,fs)): W.paste(m,((i%cols)*w,(i//cols)*(h+16)+16)); D.text(((i%cols)*w+4,(i//cols)*(h+16)+2),f.stem,fill='black')
s=min(1,1900/W.width); W.resize((int(W.width*s),int(W.height*s)),Image.LANCZOS).save(out); print(len(ims),W.size)
