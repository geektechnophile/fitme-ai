"""Stage 2 source-backed drafting aids. These are not cutting patterns."""
from __future__ import annotations
import csv
import hashlib
import html
import io
import json
import re
from pathlib import Path
from xml.etree import ElementTree

from .pipeline_evidence import _read
from .stage6_products import _panels
from .draft_products import make_drafts

WARNING = 'DRAFT — NOT VALIDATED FOR CUTTING'
BASELINE = 'industry_baseline_default'


def source(folder):
    draft = make_drafts(folder)
    if not draft:
        return None
    spec = draft['design_spec']
    revision = 'spec-sha256-' + hashlib.sha256(json.dumps(spec, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:12]
    return draft, revision


def panels(folder):
    result = _panels(folder)
    if not result:
        return None
    try:
        root = ElementTree.fromstring((Path(folder) / 'pattern.svg').read_bytes())
        elements = list(root)
        labels = []
        for i, elem in enumerate(elements):
            if elem.tag.rsplit('}', 1)[-1] == 'path':
                nxt = elements[i+1] if i+1 < len(elements) else None
                labels.append(''.join(nxt.itertext()).strip() if nxt is not None and nxt.tag.rsplit('}',1)[-1] == 'text' else 'Unlabelled')
        if len(labels) != len(result): return None
        for p, name in zip(result, labels): p['panel_name'] = name[:120]
        return result
    except (OSError, ValueError, ElementTree.ParseError):
        return None


def material(p):
    return p['piece'].rsplit(' (',1)[-1].removesuffix(')') if ' (' in p['piece'] else 'not recorded'


def model(folder):
    record = source(folder)
    if not record: return None
    draft, revision = record
    ps = panels(folder)
    pieces = []
    for i, panel in enumerate(ps or []):
        pieces.append({'index':i+1, 'component':panel['piece'], 'panel':panel['panel_name'],
                       'cut_quantity':None, 'fabric':material(panel), 'lining':'not recorded',
                       'interlining':'not recorded', 'seam_allowance_cm':1.0,
                       'seam_allowance_source':BASELINE, 'dimensional_tolerance_cm':None,
                       'revision':revision})
    return {'draft':draft, 'revision':revision, 'panels':ps, 'pieces':pieces}


def gauge(m):
    rows=[]
    for p in m['draft']['pieces']:
        preset=p['simulation_preset']; knit=preset['weave'] in ('knit','fleece')
        rows.append({'piece':p['piece'],'fabric':p['fabric_model'], 'is_knit_approximation':knit,
          'stitch_type':{'value':'plain knit (illustrative)' if knit else None,'source':BASELINE if knit else 'not_recorded'},
          'solver_tension_preset':{'value':preset['tension'],'source':'current_simulation_preset_not_measured_yarn_tension'},
          'stitches_per_10cm':{'value':20 if knit else None,'source':BASELINE if knit else 'not_recorded'},
          'rows_per_10cm':{'value':28 if knit else None,'source':BASELINE if knit else 'not_recorded'},
          'gauge_tolerance':{'value':None,'source':'not_recorded'}, 'stretch_recovery':{'value':None,'source':'not_recorded'},
          'swatch_notes':'Relax and block to supplier procedure, then measure over 10 cm; record method, humidity and repeated recovery results.'})
    return {'status':WARNING,'revision':m['revision'],'rows':rows,'limitations':['Illustrative generic knit assumptions, not supplier data or approved factory targets. Woven applicability not assumed.', 'Solver tension is not a measured yarn tension. No gauge tolerance or recovery results are recorded.']}


def assembly(m):
    rows=[]
    for p in m['draft']['design_spec']['pieces']:
        kind=p.get('kind'); steps=['Identify and check recorded panel outlines and fabric; verify quantities, seam allowances and stitch plan.']
        if kind == 'top':
            steps += ['If present, prepare openings and pockets; verify placement.', 'Join shoulder seams if present; stabilize where required.', 'Join sleeves at armholes if present; verify sleeve orientation and notches.', 'Close side and sleeve seams where applicable.', 'Attach neckline/collar, cuffs or rib/bands only where specified.']
        elif kind == 'trousers': steps += ['Join leg seams and crotch in the verified construction order.', 'Attach waistband and cuffs where specified.']
        elif kind == 'skirt': steps += ['Prepare closures and pleats as specified.', 'Join skirt seams and attach waistband where present.']
        else: steps += ['Confirm drape construction and edge treatment; no sewn seams are inferred.']
        steps += ['Finish raw edges and hems as appropriate; press and inspect a physical sample.']
        rows.append({'component':p.get('name'),'style':kind,'steps':steps})
    return {'status':WARNING,'revision':m['revision'],'steps_by_component':rows,'limitations':['Conditional generic guidance, not recorded seam topology or approved sewing instructions. Verify all joins on a sample.']}


def draft_spec(m,folder):
    job=_read(folder,'job.json') or {}
    from fitme.garment.spec import EASE, Fit
    ease = []
    for p in m['draft']['design_spec']['pieces']:
        try:
            values = EASE[Fit(p.get('fit'))]
        except (ValueError, KeyError, TypeError):
            continue
        ease.append({'piece':p.get('name'), 'reference_ease_cm':{k:round(v*100, 2) for k,v in values.items()},
                     'source':'fitme_reference_ease', 'note':'Reference for adult 95 cm chest; actual sizing scales by body and fit settings.'})
    return {'status':WARNING,'revision':m['revision'],'reference_ease':ease,'base_size':'not recorded; fitted geometry is not automatically size M',
      'recorded_fit_settings':{k:job[k] for k in ('fit_ease_m','fit_mode','ease_boost_cm','size') if k in job},
      'components':[{'name':p.get('name'),'fit':p.get('fit'),'kind':p.get('kind')} for p in m['draft']['design_spec']['pieces']],
      'seam_allowance_cm':{'value':1.0,'source':BASELINE,'note':'Assumption only; not applied to outlines.'},
      'construction_assumptions':['Mesh-derived outlines; seam relationships, grain, notches and cut quantities are not recorded.', 'Verify ease, measurements, allowances and all construction details before use.']}


def markings(m):
    return {'status':WARNING,'revision':m['revision'], 'panels':[dict(row,
       cut_line='not recorded; outline is mesh-derived reference', seam_line='not recorded', grainline='not recorded',
       notch_pairs='not recorded', internal_reference_lines='not recorded') for row in m['pieces']],
       'limitations':['No seam, cutting, grainline or notch geometry may be inferred from these outlines.']}


def matrix(m):
    output=io.StringIO(newline=''); fields=['index','component','panel','cut_quantity','fabric','lining','interlining','seam_allowance_cm','seam_allowance_source','dimensional_tolerance_cm','revision']
    writer=csv.DictWriter(output,fieldnames=fields,lineterminator='\r\n'); writer.writeheader()
    for p in m['pieces']:
        writer.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r')) else v) for k,v in p.items()})
    return output.getvalue()


def grading(m):
    rows=[]
    for pom,method,step in [('chest','Measure full garment circumference at underarm',4),('waist','Measure full garment circumference at waist',4),('hip','Measure full garment circumference at hip',4),('shoulder','Measure shoulder width across back',1.5),('length','Measure from high shoulder point to hem',1.5)]:
        rows.append({'point_of_measure':pom,'method':method,'base_M_cm':None,'tolerance_cm':None,
                     'illustrative_step_cm':step,'source':BASELINE,'XS_cm':None,'S_cm':None,'M_cm':None,'L_cm':None,'XL_cm':None,'XXL_cm':None})
    return {'status':WARNING,'revision':m['revision'],'revision_history':'not recorded; revision is a content fingerprint, not an approved version',
            'grade_rules':'Illustrative adjacent-size steps: subtract for smaller, add for larger; validate by style and size chart.',
            'rows':rows,'limitations':['No approved M measurements, tolerances or grading rules recorded. No derived size targets are asserted.', 'Rules are examples only, not production grades.']}


def grading_csv(m):
    chart=grading(m); output=io.StringIO(newline='')
    fields=['point_of_measure','method','base_M_cm','tolerance_cm','illustrative_step_cm','source','XS_cm','S_cm','M_cm','L_cm','XL_cm','XXL_cm','revision','status']
    writer=csv.DictWriter(output, fieldnames=fields, lineterminator='\r\n'); writer.writeheader()
    for row in chart['rows']:
        writer.writerow(dict(row,revision=m['revision'],status=WARNING))
    return output.getvalue()


def dxf(m):
    # Source outlines are references only: no fabricated offset, grain or notch entities.
    lines=[]
    def pair(code,value): lines.extend((str(code),str(value)))
    pair(0,'SECTION'); pair(2,'HEADER'); pair(9,'$INSUNITS'); pair(70,4); pair(0,'ENDSEC')
    pair(0,'SECTION'); pair(2,'ENTITIES')
    pair(0,'TEXT'); pair(8,'WARNINGS'); pair(10,0); pair(20,-20); pair(30,0); pair(40,8); pair(1,'LEGACY MESH VISUALIZATION - NOT A PATTERN - NOT FOR CUTTING')
    for i,p in enumerate(m['panels']):
        for loop in p['loops']:
            for a,b in zip(loop,loop[1:]+loop[:1]):
                pair(0,'LINE'); pair(8,'REFERENCE_OUTLINE'); pair(10,round(a[0],3)); pair(20,round(-a[1],3)); pair(30,0); pair(11,round(b[0],3)); pair(21,round(-b[1],3)); pair(31,0)
        x,y,_,_=p['bounds']; pair(0,'TEXT'); pair(8,'LABELS'); pair(10,round(x,2)); pair(20,round(-y,2)); pair(30,0); pair(40,5); pair(1,f'PANEL {i+1} - CUT QTY UNKNOWN')
    pair(0,'ENDSEC'); pair(0,'EOF'); return '\n'.join(lines)+'\n'


def preview(m):
    # Depict recorded unassembled outlines, not an invented garment silhouette.
    width=960; height=110+len(m['panels'])*135
    esc=html.escape
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif"><text x="20" y="28" font-size="20" fill="#a32">{WARNING}</text>',
         f'<text x="20" y="50" font-size="13">Unassembled recorded panel outlines; not front/back garment flats. Revision {esc(m["revision"])}</text>']
    for i,p in enumerate(m['panels']):
        x0,y0,x1,y1=p['bounds']; scale=min(230/(x1-x0),110/(y1-y0)); y=85+i*135
        commands=' '.join('M'+' L'.join(f'{25+(x-x0)*scale:.2f} {y+(z-y0)*scale:.2f}' for x,z in loop)+' Z' for loop in p['loops'])
        row=m['pieces'][i]; out.append(f'<path d="{commands}" fill="#edf3f7" fill-rule="evenodd" stroke="#263a4a"/><text x="285" y="{y+22}" font-size="14">{i+1}. {esc(row["component"])} / {esc(row["panel"])}</text><text x="285" y="{y+45}" font-size="12">Material: {esc(row["fabric"])} · Cut quantity: not recorded</text>')
    return ''.join(out)+'</g></svg>'


def generate(folder,name):
    m=model(folder)
    if not m: return None
    if name in ('panel-preview.svg','reference-base.dxf','component-matrix.csv','markings.json') and not m['panels']: return None
    if name=='panel-preview.svg':
        from .dimensioned_pattern import svg
        content = svg(folder)
        return (content, 'image/svg+xml') if content else None
    if name=='reference-base.dxf': return dxf(m), 'application/dxf'
    if name=='component-matrix.csv': return matrix(m), 'text/csv; charset=utf-8'
    if name=='grading.csv': return grading_csv(m), 'text/csv; charset=utf-8'
    docs={'knit-spec.json':lambda:gauge(m), 'swatch.json':lambda:gauge(m), 'assembly.json':lambda:assembly(m),
          'drafting.json':lambda:draft_spec(m,folder), 'markings.json':lambda:markings(m), 'grading.json':lambda:grading(m)}
    if name not in docs: return None
    return json.dumps(docs[name](),ensure_ascii=False,indent=2)+'\n','application/json'
