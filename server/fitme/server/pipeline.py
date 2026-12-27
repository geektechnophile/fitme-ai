"""Evidence-based enterprise pipeline projection over existing job records."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

from .joblog import build_job_log

DRAFT_WARNING = 'Mesh-derived visualization; not validated for cutting'


def _json(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def build_pipeline(job, folder, events):
    folder = Path(folder)
    log = build_job_log(job, folder, events)
    payload = job.get('payload') or {}
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except ValueError:
            payload = {}
    if not isinstance(payload, dict):
        payload = {}
    jid = str(job['job_id'])
    status_map = {'QUEUED': 'QUEUED', 'RUNNING': 'RUNNING', 'DONE': 'COMPLETED'}
    overall = status_map.get(log['status'], 'FAILED')
    stages = []
    for stage in log['stage_guide']:
        # Coarse related operations are useful evidence but are not certification
        # that an entire garment-production stage has been completed.
        act = stage.get('activity') or {}
        state = 'RUNNING' if act.get('status') == 'running' and overall == 'RUNNING' else 'PENDING'
        if stage['n'] == 1 and act.get('status') in ('cached', 'done'):
            state = 'CACHED' if act['status'] == 'cached' else 'DONE'
        if act.get('status') in ('failed', 'interrupted'):
            state = 'FAILED' if overall == 'FAILED' else 'STANDBY'
        stages.append({'stage_number': stage['n'], 'name': stage['title'], 'status': state,
                       'activity_summary': ' — '.join(str(x) for x in (act.get('title'), act.get('detail')) if x),
                       'input': stage['input'], 'intended_output': stage['output'],
                       'actual_inputs': stage.get('actual_inputs', []), 'operations': stage.get('operations', []),
                       'warnings': [], 'user_deliverables': [], 'tailor_deliverables': [],
                       'user_options': [], 'tailor_options': [], 'metrics': {}})
    stages.append({'stage_number': 12, 'name': 'Avatar Wrap Walk on Stage', 'status': 'PENDING',
                   'activity_summary': '', 'input': 'Fitted garment and walk simulation',
                   'intended_output': 'Runway walk video and available drape checks', 'actual_inputs': [],
                   'operations': [], 'warnings': [], 'user_deliverables': [], 'tailor_deliverables': [],
                   'user_options': [], 'tailor_options': [], 'metrics': {}})

    def add(n, audience, name, label, typ, warning=None):
        file = folder / name
        if not file.is_file():
            return False
        item = {'id': name, 'label': label, 'type': typ,
                'url': f'/api/jobs/{quote(jid, safe="")}/artifacts/{quote(name, safe="/")}',
                'status': 'READY', 'meta': {'bytes': file.stat().st_size}}
        if warning:
            item['warning'] = warning
        stages[n - 1][audience + '_deliverables'].append(item)
        return True

    add(1, 'user', 'avatar.glb', '3D avatar', 'glb')
    add(1, 'tailor', 'measurements.json', 'Avatar measurements', 'json')
    if add(2, 'tailor', 'pattern.svg', 'Mesh-derived pattern visualization', 'svg', DRAFT_WARNING):
        add(2, 'user', 'pattern.svg', 'Mesh-derived pattern visualization', 'image', DRAFT_WARNING)
        stages[1]['is_draft'] = True
        stages[1]['warnings'].append(DRAFT_WARNING)
        stages[1]['warning'] = DRAFT_WARNING
    # Show the requested work-product slots without presenting absent files as
    # generated. Filenames are explicit and scoped to this job's own folder.
    def option(n, audience, name, label, typ, description, upload=None):
        if add(n, audience, name, label, typ):
            stages[n - 1][audience + '_deliverables'][-1]['description'] = description
            if upload:
                stages[n - 1][audience + '_deliverables'][-1]['status'] = 'UPLOADED'
                stages[n - 1][audience + '_deliverables'][-1]['warning'] = (
                    'Uploaded attachment only; not verified or used by the fitting pipeline.')
                stages[n - 1][audience + '_deliverables'][-1]['warning_title'] = 'NOT VALIDATED'
            return
        missing = {'id': name, 'label': label, 'type': typ, 'status': 'NOT AVAILABLE',
                   'description': description, 'meta': {}}
        if upload:
            missing['upload_url'] = f'/api/jobs/{quote(jid, safe="")}/pipeline/attachments/{upload}'
            missing['upload_accept'] = '.csv,.xlsx' if upload == 'material-bom' else '.pdf,application/pdf'
            missing['upload_label'] = 'Upload BOM (.csv or .xlsx)' if upload == 'material-bom' else 'Upload spec PDF'
            missing['upload_note'] = 'Stored with this job only; not verified or used by the fitting pipeline.'
        stages[n - 1][audience + '_options'].append(missing)

    if not (folder / 'pattern.svg').is_file():
        stages[1]['user_options'].append({'id': 'pattern.svg', 'label': '2D pattern vector preview',
                                          'type': 'svg', 'status': 'NOT AVAILABLE',
                                          'description': 'Mesh-derived visualization; not a validated cutting pattern.', 'meta': {}})
    for item in [
        (2, 'user', 'flat_sketch.png', 'Flat garment sketch', 'image', '2D garment illustration'),
        (2, 'user', 'knit_tension_spec.json', 'Knit tension specification', 'json', 'Recorded stitch profile data'),
        (2, 'user', 'assembly_guide.pdf', 'Assembly guide', 'pdf', 'Assembly instructions'),
        (2, 'tailor', 'tailor_drafting_spec.pdf', 'Pattern drafting specification', 'pdf', 'Drafting specification sheet'),
        (2, 'tailor', 'grading_rule_base.dxf', 'Grading rule base', 'dxf', 'Base DXF for grading'),
        (2, 'tailor', 'knit_tension_swatch_notes.txt', 'Knit tension and swatch notes', 'txt', 'Knit tension and gauge notes'),
        (2, 'tailor', 'component_breakdown_matrix.csv', 'Component breakdown matrix', 'csv', 'Piece breakdown and tolerances'),
        (3, 'user', 'arrangement_map.glb', 'Arrangement map preview', 'glb', 'Unsewn pattern pieces positioned in 3D'),
        (3, 'user', 'placement_grid.png', 'Placement grid visualization', 'image', 'Pattern placement layout'),
        (3, 'tailor', 'pattern_placement_marker.dxf', 'Pattern placement marker', 'dxf', 'Placement marker file'),
    ]:
        option(*item)
    option(3, 'tailor', 'construction_stitch_spec.pdf', 'Construction / stitch specification',
           'pdf', 'Construction and stitch specification sheet', upload='construction-spec')
    # Reference work products in the two audience views. Missing files are
    # explicitly unavailable; naming a slot does not create or validate it.
    for item in [
        (4, 'user', 'seam_assembly.mp4', 'Seam assembly preview', 'video', 'Virtual seam assembly preview'),
        (4, 'user', 'virtual_stitch_tension.glb', 'Virtual stitch tension preview', 'glb', '3D seam tension visualization'),
        (4, 'tailor', 'stitch_configuration_spec.pdf', 'Stitch configuration specification', 'pdf', 'Stitch configuration sheet'),
        (5, 'user', 'fabric_simulation.glb', '3D fabric simulation preview', 'glb', 'Material-assigned garment preview'),
        (5, 'user', 'fabric_preview.png', 'Fabric and material visualization', 'image', 'Material and texture preview'),
        (5, 'tailor', 'fabric_physics_spec.json', 'Fabric physics specification', 'json', 'Recorded fabric parameters'),
        (6, 'user', 'output2.glb', 'Fitted garment', 'glb', 'Fitted garment model'),
        (6, 'user', 'front_view_render.png', 'Front-view render', 'image', 'Rendered garment view'),
        (6, 'user', 'turntable_motion.mp4', 'Turntable motion preview', 'video', 'Garment motion preview'),
        (6, 'user', 'drape_simulation_mesh.obj', 'Drape simulation mesh', 'obj', 'Draped mesh file'),
        (6, 'tailor', 'pattern_master_panels.dxf', 'Pattern master panels', 'dxf', 'Pattern panel file'),
        (6, 'tailor', 'knit_gauge_spec.pdf', 'Knit gauge specification', 'pdf', 'Knit gauge specification sheet'),
        (6, 'tailor', 'yarn_allocation.json', 'Yarn allocation', 'json', 'Yarn and tension data'),
        (6, 'tailor', 'factory_marker_layout.pdf', 'Factory marker layout', 'pdf', 'Factory marker layout file'),
        (7, 'user', 'layering_facing.glb', 'Layering and facing visualization', 'glb', '3D internal-layer preview'),
        (7, 'tailor', 'interlining_topstitch_spec.pdf', 'Interlining / topstitch specification', 'pdf', 'Interlining and topstitch specification'),
        (8, 'user', 'trim_placement.png', 'Trim placement render', 'image', 'Trim and hardware visualization'),
        (8, 'tailor', 'trim_hardware_placement_spec.pdf', 'Trim and hardware placement sheet', 'pdf', 'Trim placement and hardware specification'),
        (9, 'user', 'fit_reconciliation_report.json', 'Fit reconciliation report', 'json', 'Recorded fit and clearance measurements'),
        (9, 'user', 'fit_strain_profile.png', 'Fit strain profile', 'image', 'Fit and stress visualization'),
        (9, 'tailor', 'fit_reconciliation_report.json', 'Fit reconciliation report', 'json', 'Recorded fit and clearance measurements'),
        (10, 'user', 'thumbnail.jpg', 'Fit thumbnail', 'image', 'Garment render'),
        (10, 'user', 'colorway_variants.json', 'Style and colorway variations', 'json', 'Colorway variation data'),
        (10, 'tailor', 'colorway_spec.json', 'Colorway specification', 'json', 'Color and material references'),
        (11, 'user', 'output2.glb', 'Fitted garment export', 'glb', 'Interactive fitted garment model'),
        (11, 'tailor', 'pattern.dxf', 'Final pattern', 'dxf', 'Factory pattern file'),
        (11, 'tailor', 'tech_pack.pdf', 'Production tech pack', 'pdf', 'Production specification document'),
        (11, 'tailor', 'bom.xlsx', 'Bill of materials package', 'xlsx', 'Bill of materials export'),
        (12, 'tailor', 'walk_bake_final.mtn', 'Walk motion', 'mtn', 'Walk motion data'),
        (12, 'tailor', 'runway_drape_qa.pdf', 'Runway drape QA', 'pdf', 'Runway drape QA report'),
    ]:
        option(*item)
    option(4, 'tailor', 'construction_stitch_spec.pdf', 'Construction / stitch specification',
           'pdf', 'Construction and stitch specification sheet', upload='construction-spec')
    bom_name = 'materials_bom.csv' if (folder / 'materials_bom.csv').is_file() else 'materials_bom.xlsx'
    option(5, 'tailor', bom_name, 'Bill of materials · GSM, fiber and yarn',
           'csv' if bom_name.endswith('.csv') else 'xlsx', 'Material and yarn specification', upload='material-bom')
    option(10, 'tailor', 'lab_dip.pdf', 'Pantone / lab-dip colorway card',
           'pdf', 'Colorway and lab-dip reference', upload='lab-dip')
    walk_found = False
    for name in ('turntable_runway_walk.mp4', 'output3.mp4'):
        if add(12, 'user', name, 'Runway walk', 'video'):
            walk_found = True
            stages[11]['status'] = 'READY'
    if not walk_found:
        option(12, 'user', 'output3.mp4', 'Runway walk preview', 'video', 'Generated runway walk video')
    for name, label in [('walk_bake/check.json', 'Runway motion and drape check'),
                        ('walk_render/check.json', 'Walk render check')]:
        add(12, 'tailor', name, label, 'json')
    if stages[5]['status'] == 'RUNNING':
        for ev in reversed(events or []):
            detail = str(ev.get('detail') or '')
            if 'stage walk_bake' not in detail:
                continue
            if ev.get('status') == 'RUNNING' and 'attempt' in detail:
                break  # don't use a previous retry's progress
            stages[5]['metrics']['stage'] = 'walk_bake'
            match = re.search(r'(\d+) files written', detail)
            if match and 'files_written' not in stages[5]['metrics']:
                stages[5]['metrics']['files_written'] = int(match.group(1))
            match = re.search(r'baking frame (\d+) of (\d+)', detail)
            if match and 'frame' not in stages[5]['metrics']:
                frame, total = map(int, match.groups())
                if 0 < total and 0 <= frame <= total:
                    stages[5]['metrics'].update(frame=frame, total_frames=total)
    check = _json(folder / 'walk_bake' / 'check.json')
    if check.get('faults') is not None:
        stages[11]['metrics']['walk_bake_faults'] = check['faults']
    baked = check.get('baked') or {}
    if isinstance(baked, dict) and baked.get('frames') is not None:
        stages[11]['metrics']['bake_frames'] = baked['frames']
    if check.get('torn_aborted_at') is not None:
        stages[11]['metrics']['torn_aborted_at_frame'] = check['torn_aborted_at']
    fit = _json(folder / 'fit_reconciliation_report.json')
    if 'faults' in fit:
        stages[8]['metrics']['faults'] = fit['faults']
    pieces = fit.get('pieces')
    if isinstance(pieces, list):
        for piece in pieces[:20]:
            if not isinstance(piece, dict):
                continue
            name = str(piece.get('piece') or 'piece')[:80]
            for field, metric in (('stretch', 'p95'), ('penetration', 'count'), ('penetration', 'mm')):
                value = piece.get(field)
                if isinstance(value, dict) and isinstance(value.get(metric), (int, float)):
                    stages[8]['metrics'][f'{name} {field} {metric}'] = value[metric]
    render_step = next((s for s in log['steps'] if s['key'] == 'walk_render'), {})
    # The walk renderer is the final runway operation, not a colorway approval.
    stages[9]['operations'] = [op for op in stages[9]['operations'] if op.get('key') != 'walk_render']
    if stages[9]['activity_summary'].startswith('Render the ramp-walk video'):
        stages[9]['activity_summary'] = ''
        if stages[9]['status'] == 'RUNNING':
            stages[9]['status'] = 'PENDING'
    if render_step:
        stages[11]['operations'].append(render_step)
    if render_step.get('status') == 'running' and overall == 'RUNNING':
        stages[11]['status'] = 'RUNNING'
        stages[11]['activity_summary'] = render_step.get('detail') or 'Rendering walk video'
    active = 12 if stages[11]['status'] == 'RUNNING' else next((s['stage_number'] for s in stages if s['status'] == 'RUNNING'), None)
    if active is None:
        active = next((s['stage_number'] for s in stages if s['status'] in ('READY', 'FAILED')), None)
    avatar = job.get('avatar_id') or (Path(payload['avatar']).name if isinstance(payload.get('avatar'), str) else None)
    return {'job_id': jid, 'workflow': log.get('workflow'), 'outfit_id': job.get('outfit_id') or payload.get('outfit'),
            'outfit_name': payload.get('name'), 'avatar_id': avatar, 'overall_status': overall,
            'source_status': log['status'], 'active_stage': active, 'stages': stages,
            'errors': log['errors'], 'recommendations': log['recommendations'], 'events': events or []}
