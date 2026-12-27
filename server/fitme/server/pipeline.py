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
                   'operations': [], 'warnings': [], 'user_deliverables': [], 'tailor_deliverables': [], 'metrics': {}})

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
    def option(n, audience, name, label, typ, description, upload=False):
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
            missing['upload_url'] = f'/api/jobs/{quote(jid, safe="")}/pipeline/attachments/construction-spec'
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
           'pdf', 'Construction and stitch specification sheet', upload=True)
    add(6, 'user', 'output2.glb', 'Fitted garment', 'glb')
    add(9, 'user', 'fit_reconciliation_report.json', 'Fit reconciliation report', 'json')
    add(9, 'tailor', 'fit_reconciliation_report.json', 'Fit reconciliation report', 'json')
    add(10, 'user', 'thumbnail.jpg', 'Fit thumbnail', 'image')
    add(11, 'user', 'output2.glb', 'Fitted garment export', 'glb')
    # Only publish actual files; never promise CAD, motion, approvals or QA not produced.
    for name, label, typ in [('pattern.dxf', 'Pattern', 'dxf'), ('tech_pack.pdf', 'Tech pack', 'pdf'), ('bom.xlsx', 'Bill of materials', 'xlsx')]:
        add(11, 'tailor', name, label, typ)
    for name in ('turntable_runway_walk.mp4', 'output3.mp4'):
        if add(12, 'user', name, 'Runway walk', 'video'):
            stages[11]['status'] = 'READY'
    for name, label, typ in [('walk_bake_final.mtn', 'Walk motion', 'mtn'), ('runway_drape_qa.pdf', 'Runway drape QA', 'pdf'), ('walk_bake/check.json', 'Runway motion and drape check', 'json'), ('walk_render/check.json', 'Walk render check', 'json')]:
        add(12, 'tailor', name, label, typ)
    for ev in reversed(events or []):
        detail = str(ev.get('detail') or '')
        if 'walk_bake' in detail:
            match = re.search(r'(\d+) files written', detail)
            stages[5]['metrics']['stage'] = 'walk_bake'
            if match:
                stages[5]['metrics']['files_written'] = int(match.group(1))
                break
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
