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
    # Grainline runs lengthwise (parallel to the long edge) for stability.
    return piece(name,edges,qty,((width*.2,height*.5),(width*.8,height*.5)),fold,mirror)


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
    # Trued, asymmetric armholes: front scoops deeper at the underarm, back
    # stays fuller over the shoulder blade; both leave the side seam
    # near-horizontal and meet the shoulder tip near-perpendicular to the
    # shoulder seam (no sharp corner / puckering point).
    arm=cubic('front_armhole',(width,depth),(width-70,depth-15),(shoulder+14,drop+60),(shoulder,drop))
    back_arm_full=cubic('back_armhole',(width,depth),(width-8,depth-70),(shoulder+45,drop+25),(shoulder,drop))
    arm_length=edge_length(arm); back_arm_length=edge_length(back_arm_full); yoke_depth=min(90., depth-35)
    lo,hi=0.,1.
    for _ in range(50):
        mid=(lo+hi)/2; lower,_=split(back_arm_full,mid)
        if lower['end'][1]>yoke_depth: lo=mid
        else: hi=mid
    lower,upper=split(back_arm_full,(lo+hi)/2); cutpoint=lower['end']
    front_neck=cubic('front_neckline',(neck_w,0),(neck_w*.5,0),(0,neck_f*.65),(0,neck_f))
    back_neck=cubic('back_neckline',(neck_w,0),(neck_w*.45,0),(0,neck_b*.8),(0,neck_b))
    front=piece('Front', [line('center_front',(0,neck_f),(0,length)),line('hem_width',(0,length),(width,length)),
          line('side_seam',(width,length),(width,depth)),arm,line('shoulder_width',(shoulder,drop),(neck_w,0)),front_neck],
          2,((width*.45,depth),(width*.45,length-20)),mirror=True,
          notches=[{'edge':'front_armhole','fraction':fraction_at_length(arm,arm_length/2)}, {'edge':'shoulder_width','fraction':.5}, {'edge':'center_front','fraction':.03}])
    back=piece('Back', [line('center_fold',(0,yoke_depth),(0,length)),line('hem_width',(0,length),(width,length)),
          line('side_seam',(width,length),(width,depth)),lower,line('yoke_join',cutpoint,(0,yoke_depth))],
          1,((width*.45,depth),(width*.45,length-20)),fold=True,
          notches=[{'edge':'back_armhole_lower','fraction':fraction_at_length(lower,edge_length(lower)*.38)}, {'edge':'back_armhole_lower','fraction':fraction_at_length(lower,edge_length(lower)*.62)}, {'edge':'center_fold','fraction':0.0}, {'edge':'yoke_join','fraction':.5}])
    yoke=piece('Yoke',[line('center_fold',(0,neck_b),(0,yoke_depth)),line('yoke_join',(0,yoke_depth),cutpoint),
          upper,line('shoulder_width',(shoulder,drop),(neck_w,0)),back_neck],
          1,((30,(neck_b+yoke_depth)/2),(max(60.,shoulder-30),(neck_b+yoke_depth)/2)),fold=True,
          notches=[{'edge':'shoulder_width','fraction':.5}, {'edge':'center_fold','fraction':0.0}, {'edge':'yoke_join','fraction':.5}])
    # Symmetric cap: solve for the cap rise from exact numerical Bézier lengths.
    def cap(h):
        # Asymmetric cap: deeper front scoop, fuller back curve, matching
        # the differentiated front/back armholes. One height variable
        # solves the TOTAL cap length; per-half ratios stay in the ease.
        back=cubic('sleeve_cap_back',(0,h),(.10*bicep,h*.8),(.36*bicep,h*.2),(.5*bicep,0))
        front=cubic('sleeve_cap_front',(.5*bicep,0),(.70*bicep,h*.4),(.92*bicep,h*.88),(bicep,h))
        return back,front
    target=arm_length+back_arm_length+30.;low,high=1.,min(350.,sleeve_length-100.)
    if not edge_length(cap(low)[0])+edge_length(cap(low)[1]) <= target <= edge_length(cap(high)[0])+edge_length(cap(high)[1]):
        raise ValueError('sleeve cap cannot match the armholes within supported dimensions')
    for _ in range(48):
        mid=(low+high)/2
        if edge_length(cap(mid)[0])+edge_length(cap(mid)[1]) < target: low=mid
        else: high=mid
    cap_height=(low+high)/2; cap_back,cap_front=cap(cap_height)
    x1=(bicep-cuff)/2;x2=x1+cuff
    sleeve=piece('Sleeve',[cap_front,line('sleeve_side_right',(bicep,cap_height),(x2,sleeve_length)),
          line('cuff_width',(x2,sleeve_length),(x1,sleeve_length)),line('sleeve_side_left',(x1,sleeve_length),(0,cap_height)),cap_back],
          2,((bicep/2,35),(bicep/2,sleeve_length-20)),mirror=True,
          notches=[{'edge':'sleeve_cap_front','fraction':0.0},
                   {'edge':'sleeve_cap_front','fraction':fraction_at_length(cap_front,edge_length(cap_front)/2)},
                   {'edge':'sleeve_cap_back','fraction':fraction_at_length(cap_back,edge_length(cap_back)*.38)},
                   {'edge':'sleeve_cap_back','fraction':fraction_at_length(cap_back,edge_length(cap_back)*.62)}],
          internal=[line('cuff_placket_slash',(bicep/2,sleeve_length-95),(bicep/2,sleeve_length))])
    stand_len=2*(edge_length(front_neck)+edge_length(back_neck))+20
    stand=rectangle('Collar stand',stand_len,38,2)
    collar=piece('Collar',[line('neck_edge',(0,0),(stand_len,0)),line('tip_right',(stand_len,0),(stand_len+20,70)),
          line('outer_edge',(stand_len+20,70),(-20,70)),line('tip_left',(-20,70),(0,0))],2,((stand_len/2,10),(stand_len/2,60)))
    cuffs=rectangle('Cuff',cuff+30,70,2,mirror=True)
    placket=rectangle('Front placket',45,length-neck_f,2,mirror=True)
    # Mating/balance notches: collar stand CB + shoulder points, collar CB,
    # cuff and placket top centers; placket button ticks every 85 mm.
    stand['notches']=[{'edge':'top','fraction':.5},{'edge':'top','fraction':.25},{'edge':'top','fraction':.75}]
    collar['notches']=[{'edge':'neck_edge','fraction':.5}]
    cuffs['notches']=[{'edge':'top','fraction':.5}]
    placket['notches']=[{'edge':'top','fraction':.5}]
    _tick_y=70.0; _tick_n=0
    while _tick_y < (length-neck_f)-50:
        placket['internal_lines'].append(line(f'button_tick_{_tick_n}',(0,_tick_y),(45,_tick_y))); _tick_y+=85.0; _tick_n+=1
    pocket=piece('Chest pocket',[line('top',(0,0),(120,0)),line('right',(120,0),(120,110)),
         line('tip_right',(120,110),(60,145)),line('tip_left',(60,145),(0,110)),line('left',(0,110),(0,0))],1,((60,20),(60,120)))
    seams=[seam('shoulder',[('front','shoulder_width')],[('yoke','shoulder_width')]),
           seam('side',[('front','side_seam')],[('back','side_seam')]),
           seam('yoke_join',[('yoke','yoke_join')],[('back','yoke_join')]),
           seam('sleeve_front',[('sleeve','sleeve_cap_front')],[('front','front_armhole')],'ease',1,1.10),
           seam('sleeve_back',[('sleeve','sleeve_cap_back')],[('back','back_armhole_lower'),('yoke','back_armhole_upper')],'ease',1,1.10)]
    data={'schema':SCHEMA_ID,'status':DRAFT_STATUS,
          'metadata':{'garment_id':str(garment_name)[:120],'category':'shirt','archetype_block':'experimental_button_shirt',
             'base_size':'individual inputs / M baseline when missing','revision_id':'experimental-shirt-v2', 'unit':'mm',
             'fabric_map':{'main':'cotton','rib':None,'lining':None,'interfacing':None}},
          'pieces':[front,back,sleeve,collar,stand,cuffs,placket,yoke,pocket], 'seam_graph':seams,
          'poms':[{'id':'chest_body','base_mm':chest,'method':'Input body circumference; see provenance','tolerance_mm':10},
                  {'id':'shirt_length','base_mm':length,'method':'Illustrative 1.6 × body back length; not a measured finished target','tolerance_mm':10},
                  {'id':'sleeve_length','base_mm':sleeve_length,'method':'Input sleeve length; not yet physically verified','tolerance_mm':10}],
          'grade_rules':{}, 'provenance':{'measurements':provenance,'baseline_source':BASELINE,
             'assumptions':['Independent experimental shirt block; the fitted 3D garment is not made from this pattern.',
               'M defaults are illustrative, not verified sizing; substitute observed body measurements.',
               'Yoke, collar, collar stand, pocket, placket and cuff are preliminary geometric drafts; their assembly, placements, seam pairings and interfacing are not validated. Sleeve cap is asymmetric (deeper front scoop, fuller back) with single front / double back balance notches plus an apex notch; armhole-to-shoulder corners are trued roughly perpendicular to the shoulder seam and armholes leave the side seam near-horizontally; collar stand, cuff, placket and yoke carry lengthwise grainlines; placket button ticks are spaced 85 mm (verify against the chosen button size) and the sleeve cuff-placket slash is marked. The back is a plain back with a yoke - no pleat is drafted.',
               'No physical fit, production approval, grade rules, fabric shrinkage, placket integration or seam allowance method has been verified.']}}
    for _p in data['pieces']: _p['seam_allowance_mm']=float(seam_allowance_mm)
    data['provenance']['draft_parameters']={'ease_extra_mm':float(ease_extra_mm),'seam_allowance_mm':float(seam_allowance_mm)}
    report=validate(data)
    if report['status']!='PASS': raise ValueError('shirt draft failed geometric/seam validation: '+json.dumps(report,ensure_ascii=False))
    data['metadata']['revision_id']='shirt-'+hashlib.sha256(json.dumps(values,sort_keys=True).encode()).hexdigest()[:12]
    return data
