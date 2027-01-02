"""Evidence-based stage six drafts; nothing here is factory approval."""
from __future__ import annotations
import base64
import html
import io
import json
import math
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from .pipeline_evidence import _read, evidence


def _panels(folder):
    path = Path(folder) / 'pattern.svg'
    try:
        if path.is_symlink() or path.stat().st_size > 4_000_000:
            return None
        root = ElementTree.fromstring(path.read_bytes())
        panels, current = [], None
        children = list(root)
        for index, elem in enumerate(children):
            tag = elem.tag.rsplit('}', 1)[-1]
            if tag == 'text' and elem.get('font-weight') == 'bold':
                current = ''.join(elem.itertext()).strip()
            if tag != 'path':
                continue
            data = elem.get('d', '')
            if len(data) > 1_000_000 or re.sub(r'[MLZ0-9.,\s+\-]', '', data):
                return None
            loops = []
            for segment in data.split('Z'):
                if not segment: continue
                if not segment.startswith('M'): return None
                coords = segment[1:].split('L')
                pts = []
                for pair in coords:
                    x, y = (float(v) for v in pair.strip().split())
                    if not math.isfinite(x) or not math.isfinite(y) or max(abs(x), abs(y)) > 1_000_000:
                        return None
                    pts.append((x, y))
                if len(pts) < 3: return None
                loops.append(pts)
            if not loops: return None
            flat = [p for loop in loops for p in loop]
            lo_x, hi_x = min(x for x, _ in flat), max(x for x, _ in flat)
            lo_y, hi_y = min(y for _, y in flat), max(y for _, y in flat)
            if hi_x <= lo_x or hi_y <= lo_y: return None
            # Sum absolute contour areas; holes are not subtracted, so this is
            # an upper-bound proxy, never a certified cutting or fabric area.
            area = sum(abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(loop,loop[1:]+loop[:1])))/2 for loop in loops)
            next_elem = children[index + 1] if index + 1 < len(children) else None
            panel_name = (''.join(next_elem.itertext()).strip() if next_elem is not None
                          and next_elem.tag.rsplit('}', 1)[-1] == 'text' else 'Unlabelled')
            panels.append({'piece': current or 'Unlabelled', 'panel_name': panel_name[:120], 'loops': loops,
                           'area_upper_mm2': area, 'bounds': (lo_x, lo_y, hi_x, hi_y)})
            if len(panels) > 200: return None
        return panels or None
    except (OSError, ValueError, TypeError, ElementTree.ParseError, OverflowError):
        return None


def _ir_panels(folder):
    # Panels from the folder's verified pattern_ir.json, or None.
    try:
        from fitme.pattern_first.job import load_pattern_ir
        from .dimensioned_pattern import _panels_from_doc
        doc = load_pattern_ir(folder)
        return _panels_from_doc(doc) if doc else None
    except Exception:
        return None


def marker(folder):
    """Conservative bounding-box shelf layout; no inferred cut quantity or seam allowance."""
    panels = _ir_panels(folder) or _panels(folder)
    if not panels: return None
    width, gap = 1500.0, 20.0
    x, y, shelf, used_box, used_area = gap, gap, 0.0, 0.0, 0.0
    parts = []
    for index, p in enumerate(panels):
        a,b,c,d = p['bounds']; w,h = c-a,d-b
        if w + 2*gap > width: return None
        if x + w + gap > width:
            x, y, shelf = gap, y + shelf + gap, 0.0
        dx, dy = x-a, y-b
        commands = []
        for loop in p['loops']:
            commands.append('M' + 'L'.join(f'{px+dx:.2f} {py+dy:.2f}' for px,py in loop) + 'Z')
        parts.append(f'<path d="{"".join(commands)}"/><text x="{x+4:.2f}" y="{y+14:.2f}">{index+1}: {html.escape(p["piece"][:60])}</text>')
        used_box += w*h
        used_area += p['area_upper_mm2']
        x += w+gap; shelf = max(shelf,h)
    length = y+shelf+gap
    # Bounding boxes cannot overlap in this shelf layout. This is NOT fabric utilization.
    box_occupancy = used_box / (width * length) * 100
    area_ratio = used_area / (width * length) * 100
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.2f}mm" height="{length:.2f}mm" viewBox="0 0 {width:.2f} {length:.2f}">'
            '<title>Draft panel layout, not a factory marker</title><style>path{fill:#f5f2eb;fill-rule:evenodd;stroke:#333;stroke-width:1}text{font:12px sans-serif}</style>'
            f'<rect width="{width}" height="{length:.2f}" fill="white" stroke="#aaa"/>' + ''.join(parts) +
            f'<text x="10" y="{length-3:.2f}">2D PATTERN MARKER — flattened panel layout; {width/10:.0f} cm roll; outline area upper estimate {area_ratio:.1f}%; bounding-box occupancy {box_occupancy:.1f}%. Holes are not deducted; not actual fabric utilization. Quantities, allowances, grain, mirroring and defects not verified.</text></svg>')


def knit_sheet(draft):
    rows=[]
    for p in draft['pieces']:
        knit = p['simulation_preset']['weave'] in ('knit','fleece')
        rows.append({'piece':p['piece'],'fabric':p['fabric_model'], 'applicability':'knit approximation' if knit else 'not established / non-knit model',
                     'stitches_per_10cm': 20 if knit else None, 'rows_per_10cm': 28 if knit else None,
                     'needle_machine_gauge': 'example 12 gauge; verify' if knit else None,
                     'yarn_weight': 'not recorded', 'source':'industry_baseline_default' if knit else 'not_recorded'})
    return {'status':'DRAFT', 'pieces':rows,
            'limitations':['Illustrative generic knit baseline only, not measured gauge or a production instruction.',
                           'Swatch and machine testing are required; knit assumptions do not apply to woven models.']}


def yarn_sheet(draft, folder):
    panels = _panels(folder)
    if not panels: return None
    rows=[]
    for i,panel in enumerate(panels):
        matches=[p for p in draft['pieces'] if panel['piece'] == f"{p['piece']} ({p['fabric_model']})"]
        match=matches[0] if len(matches)==1 else None
        gsm=match['draft_gsm'] if match else None
        area=panel['area_upper_mm2']/1_000_000
        rows.append({'panel_index':i+1,'recorded_label':panel['piece'], 'panel_name':panel['panel_name'], 'area_upper_estimate_m2':round(area,5),
                     'yarn_type':'not recorded','estimated_fabric_grams_one_outline':round(area*gsm,2) if gsm is not None else None,
                     'estimated_yarn_metres':None,'gsm_source':match['gsm_source'] if match else 'not_recorded'})
    weights=[r['estimated_fabric_grams_one_outline'] for r in rows]
    return {'status':'DRAFT','panels':rows,
            'total_garment_weight_grams':None,
            'one_each_fabric_weight_upper_proxy_grams':round(sum(weights),2) if all(x is not None for x in weights) else None,
            'pieces':[{'piece':p['piece'],'fabric':p['fabric_model'],'illustrative_fiber':p['draft_fiber_composition'],
                       'fiber_source':p['fiber_composition_source'],'gsm_baseline':p['draft_gsm'],'gsm_source':p['gsm_source'],
                       'tension_preset':p['simulation_preset']['tension'],'shear_preset':p['simulation_preset']['shear'],
                       'elongation':'not recorded'} for p in draft['pieces']],
            'limitations':['Estimates use one of each recorded outline multiplied by assumed GSM; holes are not deducted. Not a finished garment or yarn weight.',
                           'Cut quantities, seam allowances, yarn linear density, knit yield and actual composition are not recorded; yarn metres and total garment weight are unknown.',
                           'Solver tension is not measured yarn tension or elongation.']}


def doc_html(title, data):
    esc=lambda x:html.escape(str(x),quote=True)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>'+esc(title)+'</title><style>body{font:15px system-ui;max-width:980px;margin:auto;padding:24px;color:#253348}pre{white-space:pre-wrap;overflow-wrap:anywhere}h1{color:#8c3b31}</style></head><body>'
            '<h1>DRAFT — REVIEW BEFORE USE</h1><h2>'+esc(title)+'</h2><pre>'+esc(json.dumps(data,ensure_ascii=False,indent=2))+'</pre></body></html>')


def review_html(folder):
    folder=Path(folder); check=_read(folder,'check.json'); fit=_read(folder,'fit_reconciliation_report.json')
    if not check or not fit: return None
    images=[]
    for name in ('front.png','back.png'):
        try:
            path=folder/'stage6'/name
            if path.is_symlink() or path.stat().st_size>3_000_000: return None
            images.append(base64.b64encode(path.read_bytes()).decode('ascii'))
        except OSError: return None
    attempts=check.get('attempts') if isinstance(check.get('attempts'), list) else []
    used=check.get('used')
    doc={'settling_status': {'selected_attempt_index': used, 'attempt_count': len(attempts),
                             'faults': check.get('faults', []),
                             'interpretation': 'A recorded fit result, not a physical test or approval.'},
         'drape_observations': [{'piece':p.get('piece'), 'stretch':p.get('stretch'),
                                 'clearance_mm':p.get('clearance_mm'), 'penetration':p.get('penetration')}
                                for p in fit.get('pieces', []) if isinstance(p,dict)],
         'settling_check':check,'fit_reconciliation':fit,
         'limitations':['Views are rendered from the fitted GLB; a turntable rotates a static pose, not a cloth motion simulation.',
                        'Recorded checks do not establish physical fit, test results, or production approval.']}
    base=doc_html('Drape and view review',doc)
    image_html=''.join('<figure><figcaption>'+label+'</figcaption><img style="max-width:100%;height:auto" alt="'+label+'" src="data:image/png;base64,'+image+'"></figure>' for label,image in zip(('Front view','Back view'),images,strict=True))
    return base.replace('</body></html>',image_html+'</body></html>')


def cache_files(folder):
    """Include core evidence even if optional walk frames exceed the package limit."""
    folder=Path(folder); names=[]
    try:
        for name in ('output2.glb','check.json','fit_reconciliation_report.json','initial_placement.json','fit_plan/fit_plan.json','walk_bake/check.json'):
            p=folder/name
            if p.is_file() and not p.is_symlink() and folder.resolve() in p.resolve().parents: names.append(name)
        if not {'output2.glb','check.json'} <= set(names) or evidence('simulation-diagnostics', folder) is None: return None
        size=sum((folder/n).stat().st_size for n in names)
        if size > 128*1024*1024: return None
        cache=folder/'walk_bake'/'cache'
        if cache.is_dir() and not cache.is_symlink() and folder.resolve() in cache.resolve().parents:
            candidates=[p for p in sorted(cache.iterdir()) if p.is_file() and not p.is_symlink()
                        and re.fullmatch(r'[A-Za-z0-9_.-]+\.(?:json|npz|npy|png)',p.name)]
            # Never silently package a partial walk cache: include it all or omit it.
            if size + sum(p.stat().st_size for p in candidates) <= 128*1024*1024:
                names.extend('walk_bake/cache/'+p.name for p in candidates)
        return names
    except OSError:
        return None


def cache_zip(folder,draft):
    names=cache_files(folder)
    if not names: return None
    folder=Path(folder); output=io.BytesIO()
    with zipfile.ZipFile(output,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as archive:
        manifest={'status':'DRAFT — REVIEW BEFORE REUSE','files':names,
                  'note':'Static settled solver state is not recorded separately; output2 is a finished mesh. Walk cache is included only if present and within the package limit; inspect the file list and walk metadata before reuse.',
                  'mesh_reference': {'path':'output2.glb','bytes':(folder/'output2.glb').stat().st_size,
                                     'description':'Fitted avatar and garment GLB, not a reusable static solver state.'},
                  'solver_presets': [{'piece':p['piece'],'fabric':p['fabric_model'],'current_preset':p['simulation_preset']} for p in (draft or {}).get('pieces',[])]}
        manifest['derived_files'] = ['simulation-diagnostics.json']
        archive.writestr('manifest.json',json.dumps(manifest,indent=2))
        archive.writestr('simulation-diagnostics.json', json.dumps(evidence('simulation-diagnostics', folder), indent=2))
        for name in names: archive.write(folder/name, name)
    return output.getvalue()
