"""Experimental measurement-driven shirt block; independent of the current 3D mesh.

This is a planning draft, not a verified pattern or representation of a simulated
outfit. Construction, markings, offsets and measurements require sample fitting.
"""
from __future__ import annotations
import hashlib
import json
import math
from . import SCHEMA_ID, DRAFT_STATUS
from .validate import edge_length, validate

BASELINE = 'industry_baseline_default'
DEFAULTS = {'chest': 960, 'waist': 840, 'hip': 980, 'shoulder_width': 440,
            'back_length': 440, 'armhole_depth': 235, 'sleeve_length': 610,
            'bicep': 320, 'wrist': 180, 'neck': 390}
# Bounds reject implausible input rather than silently producing broken geometry.
BOUNDS = {'chest':(500,1800),'waist':(450,1800),'hip':(500,1900),'shoulder_width':(250,700),
          'back_length':(250,700),'armhole_depth':(130,400),'sleeve_length':(300,900),
          'bicep':(180,650),'wrist':(100,400),'neck':(200,700)}


def line(name,a,b): return {'id':name,'kind':'line','start':list(a),'end':list(b)}
def cubic(name,a,b,c,d): return {'id':name,'kind':'cubic','start':list(a),'controls':[list(b),list(c)],'end':list(d)}


def split(edge,t):
    def mix(a,b): return [a[i]*(1-t)+b[i]*t for i in range(2)]
    a,b,c,d=edge['start'],*edge['controls'],edge['end']
    ab,bc,cd=mix(a,b),mix(b,c),mix(c,d); abc,bcd=mix(ab,bc),mix(bc,cd); centre=mix(abc,bcd)
    return cubic('back_armhole_lower',a,ab,abc,centre),cubic('back_armhole_upper',centre,bcd,cd,d)


def fraction_at_length(edge,target):
    lo,hi=0.0,1.0
    for _ in range(48):
        mid=(lo+hi)/2
        left,_=split(edge,mid)
        if edge_length(left)<target: lo=mid
        else: hi=mid
    return (lo+hi)/2


def piece(name,edges,qty,grain,fold=False,mirror=False,notches=None,internal=None):
    return {'id':name.lower().replace(' ','_'),'name':name,'seamline':edges,
            'seam_allowance_mm':10.0,'grainline':[list(grain[0]),list(grain[1])],
            'notches':notches or [],'internal_lines':internal or [],'fold_flag':fold,
            'mirror_flag':mirror,'cut_qty':qty,'fabric_role':'main'}


def rectangle(name,width,height,qty,fold=False,mirror=False):
    edges=[line('top',(0,0),(width,0)),line('right',(width,0),(width,height)),
           line('bottom',(width,height),(0,height)),line('center_fold' if fold else 'left',(0,height),(0,0))]
    return piece(name,edges,qty,((width/2,height*.2),(width/2,height*.8)),fold,mirror)


def seam(name,a,b,kind='flat',lo=1.0,hi=1.0,tol=.1):
    return {'id':name,'edge_a':[{'piece':p,'edge':e} for p,e in a],
            'edge_b':[{'piece':p,'edge':e} for p,e in b],
            'seam_type':kind,'expected_ratio_min':lo,'expected_ratio_max':hi,'tolerance_mm':tol}


def draft(measurements, garment_name='Cotton shirt', ease_extra_mm=0.0, seam_allowance_mm=10.0):
    """Measurements dict maps name to {value_mm, source}; missing inputs use M examples.

    ease_extra_mm (0-60) widens the baseline block; seam_allowance_mm (4-20)
    is stamped on every piece. Both are bounded agent-selectable parameters
    (see fitme.pattern_first.rag_draft); geometry is unchanged otherwise."""
    if not (0 <= ease_extra_mm <= 60):
        raise ValueError('ease_extra_mm outside supported draft range')
    if not (4 <= seam_allowance_mm <= 20):
        raise ValueError('seam_allowance_mm outside supported draft range')
    values={}; provenance={}
    for key,default in DEFAULTS.items():
        raw=measurements.get(key,{})
        value=raw.get('value_mm') if isinstance(raw,dict) else None
        if value is None: value,src=default,BASELINE
        else: src=raw.get('source','recorded_unverified')
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not BOUNDS[key][0] <= value <= BOUNDS[key][1]:
            raise ValueError(f'{key}: measurement is outside supported draft range')
        values[key]=float(value);provenance[key]={'value_mm':float(value),'source':str(src)}
    chest,waist,hip=(values[k] for k in ('chest','waist','hip'))
    width=max(chest,waist,hip)/4+30+float(ease_extra_mm)
    shoulder=values['shoulder_width']/2
    neck_w=min(90,max(65,values['neck']/5)); neck_f=85.; neck_b=25.; drop=25.
    depth=values['armhole_depth']; length=values['back_length']*1.6
    sleeve_length=values['sleeve_length']; bicep=values['bicep']+70; cuff=values['wrist']+45
    if not (shoulder > neck_w+25 and width > shoulder+10 and depth > 125 and length > depth+100 and bicep > cuff+20):
        raise ValueError('measurements cannot produce the supported basic shirt block')
    arm=cubic('front_armhole',(width,depth),(width,depth-65),(shoulder+45,drop),(shoulder,drop))
    arm_length=edge_length(arm); yoke_depth=min(90., depth-35)
    lo,hi=0.,1.
    for _ in range(50):
        mid=(lo+hi)/2; lower,_=split(arm,mid)
        if lower['end'][1]>yoke_depth: lo=mid
        else: hi=mid
    lower,upper=split(arm,(lo+hi)/2); cutpoint=lower['end']
    front_neck=cubic('front_neckline',(neck_w,0),(neck_w*.5,0),(0,neck_f*.65),(0,neck_f))
    back_neck=cubic('back_neckline',(neck_w,0),(neck_w*.45,0),(0,neck_b*.8),(0,neck_b))
    front=piece('Front', [line('center_front',(0,neck_f),(0,length)),line('hem_width',(0,length),(width,length)),
          line('side_seam',(width,length),(width,depth)),arm,line('shoulder_width',(shoulder,drop),(neck_w,0)),front_neck],
          2,((width*.45,depth),(width*.45,length-20)),mirror=True,
          notches=[{'edge':'front_armhole','fraction':fraction_at_length(arm,arm_length/2)}, {'edge':'shoulder_width','fraction':.5}])
    back=piece('Back', [line('center_fold',(0,yoke_depth),(0,length)),line('hem_width',(0,length),(width,length)),
          line('side_seam',(width,length),(width,depth)),lower,line('yoke_join',cutpoint,(0,yoke_depth))],
          1,((width*.45,depth),(width*.45,length-20)),fold=True,
          notches=[{'edge':'back_armhole_lower','fraction':fraction_at_length(lower,edge_length(lower)/2)}])
    yoke=piece('Yoke',[line('center_fold',(0,neck_b),(0,yoke_depth)),line('yoke_join',(0,yoke_depth),cutpoint),
          upper,line('shoulder_width',(shoulder,drop),(neck_w,0)),back_neck],
          1,((neck_w*.5,neck_b+5),(neck_w*.5,yoke_depth-5)),fold=True,
          notches=[{'edge':'shoulder_width','fraction':.5}])
    # Symmetric cap: solve for the cap rise from exact numerical Bézier lengths.
    def cap(h):
        left=cubic('sleeve_cap_back',(0,h),(.10*bicep,h),(.25*bicep,0),(.5*bicep,0))
        right=cubic('sleeve_cap_front',(.5*bicep,0),(.75*bicep,0),(.90*bicep,h),(bicep,h))
        return left,right
    target=2*arm_length+15.;low,high=1.,min(350.,sleeve_length-100.)
    if not 2*edge_length(cap(low)[0]) <= target <= 2*edge_length(cap(high)[0]):
        raise ValueError('sleeve cap cannot match the armholes within supported dimensions')
    for _ in range(48):
        mid=(low+high)/2
        if 2*edge_length(cap(mid)[0]) < target: low=mid
        else: high=mid
    cap_height=(low+high)/2; cap_back,cap_front=cap(cap_height)
    x1=(bicep-cuff)/2;x2=x1+cuff
    lower_length=edge_length(lower)
    # Back notch travels halfway along the lower back armhole, then scales to sleeve cap ease.
    sleeve_back_fraction=fraction_at_length(cap_back,edge_length(cap_back)*lower_length/(2*arm_length))
    sleeve=piece('Sleeve',[cap_front,line('sleeve_side_right',(bicep,cap_height),(x2,sleeve_length)),
          line('cuff_width',(x2,sleeve_length),(x1,sleeve_length)),line('sleeve_side_left',(x1,sleeve_length),(0,cap_height)),cap_back],
          2,((bicep/2,35),(bicep/2,sleeve_length-20)),mirror=True,
          notches=[{'edge':'sleeve_cap_front','fraction':fraction_at_length(cap_front,edge_length(cap_front)/2)},
                   {'edge':'sleeve_cap_back','fraction':sleeve_back_fraction}])
    stand_len=2*(edge_length(front_neck)+edge_length(back_neck))+20
    stand=rectangle('Collar stand',stand_len,38,2)
    collar=piece('Collar',[line('neck_edge',(0,0),(stand_len,0)),line('tip_right',(stand_len,0),(stand_len+20,70)),
          line('outer_edge',(stand_len+20,70),(-20,70)),line('tip_left',(-20,70),(0,0))],2,((stand_len/2,10),(stand_len/2,60)))
    cuffs=rectangle('Cuff',cuff+30,70,2,mirror=True)
    placket=rectangle('Front placket',45,length-neck_f,2,mirror=True)
    pocket=piece('Chest pocket',[line('top',(0,0),(120,0)),line('right',(120,0),(120,110)),
         line('tip_right',(120,110),(60,145)),line('tip_left',(60,145),(0,110)),line('left',(0,110),(0,0))],1,((60,20),(60,120)))
    seams=[seam('shoulder',[('front','shoulder_width')],[('yoke','shoulder_width')]),
           seam('side',[('front','side_seam')],[('back','side_seam')]),
           seam('yoke_join',[('yoke','yoke_join')],[('back','yoke_join')]),
           seam('sleeve_front',[('sleeve','sleeve_cap_front')],[('front','front_armhole')],'ease',1,1.10),
           seam('sleeve_back',[('sleeve','sleeve_cap_back')],[('back','back_armhole_lower'),('yoke','back_armhole_upper')],'ease',1,1.10)]
    data={'schema':SCHEMA_ID,'status':DRAFT_STATUS,
          'metadata':{'garment_id':str(garment_name)[:120],'category':'shirt','archetype_block':'experimental_button_shirt',
             'base_size':'individual inputs / M baseline when missing','revision_id':'experimental-shirt-v1', 'unit':'mm',
             'fabric_map':{'main':'cotton','rib':None,'lining':None,'interfacing':None}},
          'pieces':[front,back,sleeve,collar,stand,cuffs,placket,yoke,pocket], 'seam_graph':seams,
          'poms':[{'id':'chest_body','base_mm':chest,'method':'Input body circumference; see provenance','tolerance_mm':10},
                  {'id':'shirt_length','base_mm':length,'method':'Illustrative 1.6 × body back length; not a measured finished target','tolerance_mm':10},
                  {'id':'sleeve_length','base_mm':sleeve_length,'method':'Input sleeve length; not yet physically verified','tolerance_mm':10}],
          'grade_rules':{}, 'provenance':{'measurements':provenance,'baseline_source':BASELINE,
             'assumptions':['Independent experimental shirt block; the fitted 3D garment is not made from this pattern.',
               'M defaults are illustrative, not verified sizing; substitute observed body measurements.',
               'Yoke, collar, collar stand, pocket, placket and cuff are preliminary geometric drafts; their assembly, placements, seam pairings and interfacing are not validated.',
               'No physical fit, production approval, grade rules, fabric shrinkage, placket integration or seam allowance method has been verified.']}}
    for _p in data['pieces']: _p['seam_allowance_mm']=float(seam_allowance_mm)
    data['provenance']['draft_parameters']={'ease_extra_mm':float(ease_extra_mm),'seam_allowance_mm':float(seam_allowance_mm)}
    report=validate(data)
    if report['status']!='PASS': raise ValueError('shirt draft failed geometric/seam validation: '+json.dumps(report,ensure_ascii=False))
    data['metadata']['revision_id']='shirt-'+hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()[:12]
    return data
