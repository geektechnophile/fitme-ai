"""Source-labelled layer planning aids; no unrecorded internal layer is asserted."""
from __future__ import annotations
import html
import json
from .draft_products import make_drafts

BASE = 'industry_baseline_default'
UNRECORDED = 'not_recorded'
SPEC = 'job.json:spec'
WARNING = 'DRAFT — NOT FOR PRODUCTION'


def field(value, source, note=None):
    out={'value':value,'source':source}
    if note: out['note']=note
    return out


def build(folder):
    draft=make_drafts(folder)
    if not draft: return None
    pieces=[]
    for spec, material in zip(draft['design_spec']['pieces'], draft['pieces'], strict=True):
        zones=[]
        def add(zone, reason, source=SPEC): zones.append({'zone':zone,'evidence':reason,'source':source})
        kind=spec.get('kind')
        if kind=='top':
            add('neckline', 'Recorded neckline: '+str(spec.get('neckline','unknown')))
            if spec.get('opening') not in (None,'none'): add('front opening', 'Recorded opening: '+str(spec['opening']))
            if spec.get('collar') not in (None,'none'): add('collar', 'Recorded collar: '+str(spec['collar']))
            if spec.get('sleeve') not in (None,'none'): add('sleeve / cuff', 'Recorded sleeve: '+str(spec['sleeve'])+'; cuff: '+str(spec.get('cuff')))
            if spec.get('rib_hem'): add('hem rib', 'Recorded rib hem')
            if spec.get('cuff')=='rib': add('cuff rib', 'Recorded rib cuff')
            if spec.get('collar')=='rib': add('neck rib', 'Recorded rib collar')
            if spec.get('quilted'): add('quilting', 'Recorded quilted style; padding is not specified')
        elif kind=='skirt':
            if spec.get('pleats'): add('pleats', 'Recorded pleat count: '+str(spec['pleats']))
            add('waist', 'Recorded waist style: '+str(spec.get('waist')))
        elif kind=='trousers':
            add('waistband', 'Recorded waistband: '+str(spec.get('waistband')))
            if spec.get('cuff')=='rib': add('cuff rib', 'Recorded rib cuff')
        add('hem / edge','Potential edge treatment; not a recorded reinforcement',BASE)
        pieces.append({'component':spec['name'],'component_layer_order':field(spec.get('layer'), SPEC,
             'Garment component order, not a measured internal material stack.'),
          'kind':kind,'outer_shell':{'fabric_model':field(material['fabric_model'], SPEC),
             'digital_color':field(material['hex'], SPEC),
             'illustrative_gsm':field(material['draft_gsm'],material['gsm_source']),
             'illustrative_fiber':field(material['draft_fiber_composition'],material['fiber_composition_source'])},
          'style_zones':zones,
          'facing':field('Applicability and material not recorded',UNRECORDED),
          'interlining':field('Applicability and material not recorded',UNRECORDED),
          'lining':field('Applicability and material not recorded',UNRECORDED),
          'padding':field('Applicability and material not recorded',UNRECORDED),
          'reinforcement':field('Applicability and placement not recorded',UNRECORDED)})
    return {'status':WARNING,'garment':draft['name'],'source':SPEC,'pieces':pieces,
       'limitations':['This document does not add or simulate facing, lining, padding, adhesive or reinforcement.',
        'Boxes and construction options are illustrative, not evidence that a layer exists or is applicable.',
        'The recorded component layer number is not a detailed inside-to-outside construction stack.',
        'Supplier selection, physical compatibility, seam samples and approval are required before production.']}


def interlining(doc):
    output=[]
    for p in doc['pieces']:
        zones=[z for z in p['style_zones'] if z['zone'] in ('neckline','front opening','collar','sleeve / cuff','hem / edge','waistband')]
        output.append({'component':p['component'],'fabric_model':p['outer_shell']['fabric_model'],
          'candidate_zones':zones,'zone_warning':'Candidates for review only; facing, fusing, reinforcement and stitch placement are not recorded.',
          'interlining_options':field({'fusible':'illustrative lightweight 35–60 g/m²',
                                      'sew_in_non_fusible':'illustrative lightweight 40–80 g/m²'},BASE,
             'Examples only, not garment selections or universal ranges; select after fabric and supplier testing.'),
          'topstitch':field({'type':'illustrative lockstitch ISO 301','density_spi':10,
                              'thread':'illustrative polyester core-spun, tex 30',
                              'needle':'illustrative universal 80/12'},BASE,
             'Example only. Garment suitability, visibility, thread, needle and SPI must be trialled.')})
    return {'status':WARNING,'garment':doc['garment'],'components':output,'limitations':doc['limitations']+
       ['No fusible or stitch is selected by these examples. Knit, leather and specialty materials may need different methods.',
        'No temperature, pressure or dwell setting can safely be specified without supplier data and trials.']}


def construction(doc):
    components=[]
    for p in doc['pieces']:
        components.append({'component':p['component'], 'outer_shell':p['outer_shell'],
          'stack_order':field('Not recorded; confirm shell, facing, any stabilizer and lining for each zone',UNRECORDED),
          'conditional_example_stack':field(['outer shell','interlining / stabilizer if selected','facing if selected','lining if selected'],BASE,
                'Schematic example only; actual order differs by construction and placement, and is not established.'),
          'lining_bom':{k:field('Not recorded',UNRECORDED) for k in ('fabric','gsm','yield','color')},
          'bonding_and_fusing':{k:field('Not recorded; follow tested supplier instructions',UNRECORDED)
                                  for k in ('material','temperature','pressure','dwell_time','cooling','bond_test')},
          'bar_tack':field('Placement and stitch setting not recorded',UNRECORDED),
          'stay_tape':field('Placement and material not recorded',UNRECORDED),
          'placement_tolerance':field('Not recorded',UNRECORDED), 'candidate_style_zones':p['style_zones']})
    return {'status':WARNING,'garment':doc['garment'],'components':components,'limitations':doc['limitations']+
       ['No factory fusing, bonding or placement settings have been recorded or validated.','Do not use this draft as a manufacturing instruction.']}


def layer_svg(doc):
    esc=lambda x:html.escape(str(x),quote=True)
    h=110+len(doc['pieces'])*200
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {h}" role="img" aria-label="Illustrative layer planning diagram">',
         '<rect width="100%" height="100%" fill="#f5f8fb"/><g font-family="sans-serif">',
         '<text x="22" y="30" font-size="21" fill="#a22">DRAFT — NOT FOR PRODUCTION</text>',
         '<text x="22" y="55" font-size="13" fill="#34495e">Exploded schematic only; not garment geometry. Dashed layers are unrecorded, not confirmed present.</text>',
         '<text x="22" y="75" font-size="12" fill="#34495e">Example internal relationship; actual stack order and applicability require review.</text>']
    for i,p in enumerate(doc['pieces']):
        y=100+i*200
        out.append(f'<text x="22" y="{y+14}" font-size="15" font-weight="bold">{esc(p["component"])} · garment layer {esc(p["component_layer_order"]["value"])}</text>')
        colors=['#d1dfea','#edf3f8','#f4eee6','#eef2ee']; labels=[f'Shell: {p["outer_shell"]["fabric_model"]["value"]} (recorded)', 'Interlining / stabilizer (unknown)', 'Facing (unknown)', 'Lining (unknown)']
        for j,(color,label) in enumerate(zip(colors,labels,strict=True)):
            x=28+j*235; yy=y+35+j*12; dash='' if j==0 else ' stroke-dasharray="6 4"'
            out.append(f'<rect x="{x}" y="{yy}" width="220" height="75" rx="8" fill="{color}" stroke="#607589"{dash}/><text x="{x+8}" y="{yy+30}" font-size="11">{esc(label)}</text>')
        out.append(f'<text x="28" y="{y+165}" font-size="11" fill="#52677c">Padding and reinforcement: not recorded. Dashed boxes do not represent modeled or simulated materials.</text>')
    return ''.join(out)+'</g></svg>'


def guide_html(doc):
    data=html.escape(json.dumps(doc,ensure_ascii=False,indent=2))
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
      '<title>Draft layer and structure guide</title><style>body{font:15px system-ui;max-width:1000px;margin:auto;padding:24px;color:#263b4d}h1{color:#a22}svg{width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f2f6f9;padding:16px}</style></head><body>'
      '<h1>DRAFT — NOT FOR PRODUCTION</h1><p>Illustrative planning schematic; internal materials and layer order are unrecorded.</p>'
      +layer_svg(doc)+'<h2>Recorded design and unverified structure</h2><pre>'+data+'</pre></body></html>')


def generate(folder,name):
    doc=build(folder)
    if not doc: return None
    if name=='layering.svg': return layer_svg(doc),'image/svg+xml'
    if name=='structure.html': return guide_html(doc),'text/html; charset=utf-8'
    if name=='interlining.json': return json.dumps(interlining(doc),ensure_ascii=False,indent=2)+'\n','application/json'
    if name=='construction.json': return json.dumps(construction(doc),ensure_ascii=False,indent=2)+'\n','application/json'
    return None
