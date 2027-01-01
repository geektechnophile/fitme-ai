"""Evidence-based enterprise pipeline projection over existing job records."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import quote

from fitme.server.joblog import build_job_log

DRAFT_WARNING = '2D pattern generated from the flattened garment panels; validate allowances, grain and quantities before cutting.'


def _json(path):
    try:
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def _stage_log_lines(stage: dict) -> list[str]:
    """Detailed per-stage log lines (the Pipeline tab + terminal popup).

    Built from the stage's grouped job-log operations (step status, detail,
    created/cached items, attempt history, errors), its warnings and the
    Edna verdict — the fast "what happened at this stage" story. The
    five-step summary alone hid real faults (agent-3a5427c195 called the
    BROKE fit 'skipped'); these lines are the evidence behind stages 1-12.
    """
    lines: list[str] = []
    for op in stage.get('operations') or []:
        if not isinstance(op, dict):
            continue
        title = str(op.get('title') or 'operation')
        status = str(op.get('status') or '')
        head = f"[{op['n']}] {title} — {status}" if op.get('n') is not None else f"{title} — {status}"
        secs = op.get('seconds')
        if isinstance(secs, (int, float)) and not isinstance(secs, bool):
            head += f" ({secs:.1f}s)"
        lines.append(head)
        if op.get('detail'):
            lines.append(f"    {op['detail']}")
        for item in op.get('items') or []:
            if isinstance(item, dict):
                src = f" [{item['source']}]" if item.get('source') else ""
                lines.append(f"    + {item.get('label', '')}{src}")
        for a in op.get('attempt_history') or []:
            if isinstance(a, dict):
                faults = '; '.join(str(f) for f in (a.get('faults') or []))
                lines.append(f"    attempt {a.get('attempt', '?')}: {a.get('outcome', '?')}"
                             + (f" — {faults}" if faults else ""))
        for e in op.get('errors') or []:
            lines.append(f"    ! {e}")
    for w in stage.get('warnings') or []:
        lines.append(f"    warning: {w}")
    ev = stage.get('edna_validation') or {}
    if isinstance(ev, dict) and ev.get('status') and ev.get('status') != 'NOT RECORDED':
        lines.append(f"    edna: {ev['status']}" + (f" — {ev['detail']}" if ev.get('detail') else ""))
    if not lines and stage.get('activity_summary'):
        lines.append(str(stage['activity_summary']))
    return lines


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
    status_map = {'QUEUED': 'QUEUED', 'RUNNING': 'RUNNING', 'DONE': 'COMPLETED', 'NEEDS_REVIEW': 'NEEDS REVIEW', 'CANCELLED': 'CANCELLED'}
    overall = status_map.get(log['status'], 'FAILED')
    stages = []
    for stage in log['stage_guide']:
        # Coarse related operations are useful evidence but are not certification
        # that an entire garment-production stage has been completed.
        act = stage.get('activity') or {}
        state = 'RUNNING' if act.get('status') == 'running' and overall == 'RUNNING' else 'PENDING'
        if stage['n'] == 1 and act.get('status') in ('cached', 'done'):
            state = 'CACHED' if act['status'] == 'cached' else 'DONE'
        elif stage['n'] in (2, 3, 4, 5, 6, 9, 10, 11) and act.get('status') == 'done':
            # Observed work is not a completed enterprise production stage.
            state = ('NOT PERFORMED' if act.get('operation') == 'sewing_topology_check'
                     and str(act.get('detail', '')).startswith('No loose sewing constraints')
                     else 'OBSERVED')
        if act.get('status') in ('failed', 'interrupted'):
            state = 'FAILED' if overall == 'FAILED' else 'STANDBY'
        stages.append({'stage_number': stage['n'], 'name': stage['title'], 'status': state,
                       'activity_summary': ' — '.join(str(x) for x in (act.get('title'), act.get('detail')) if x),
                       'input': stage['input'], 'intended_output': stage['output'],
                       'actual_inputs': stage.get('actual_inputs', []), 'operations': stage.get('operations', []),
                       'warnings': [], 'user_deliverables': [], 'tailor_deliverables': [],
                       'user_options': [], 'tailor_options': [], 'metrics': {}})
    # Older jobs did not record preparation operations; do not leave them looking
    # queued forever, and do not infer that they were completed or skipped.
    if stages[5]['status'] == 'RUNNING' or (folder / 'fit_reconciliation_report.json').is_file():
        for stage in stages[1:5]:
            if stage['status'] == 'PENDING' and not stage['activity_summary']:
                stage['status'] = 'NOT RECORDED'
                stage['activity_summary'] = 'This job did not record a distinct operation for this stage.'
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

    for audience in ('user', 'tailor'):
        if add(3, audience, 'initial_placement.json', 'Initial procedural mesh placement', 'json',
               'Pre-simulation mesh bounds only; not unsewn panel placement, cutting layout or production approval.'):
            stages[2][audience + '_deliverables'][-1]['status'] = 'DRAFT'
        add(6, audience, 'thumbnail.jpg', 'Fitted garment thumbnail', 'image',
            'Recorded fitted render; not a separate front-view or turntable deliverable.')
    add(1, 'user', 'avatar.glb', '3D avatar', 'glb')
    add(1, 'tailor', 'measurements.json', 'Avatar measurements', 'json')
    if add(2, 'tailor', 'pattern.svg', '2D pattern — flattened garment panels', 'svg', DRAFT_WARNING):
        add(2, 'user', 'pattern.svg', '2D pattern — flattened garment panels', 'image', DRAFT_WARNING)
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
        (3, 'tailor', 'pattern_placement_marker.dxf', 'Cutting marker layout', 'dxf', 'Cutting marker, separate from 3D arrangement; verify compatibility and approval'),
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
        (12, 'tailor', 'runway_drape_qa.pdf', 'Runway drape QA', 'pdf', 'Runway drape QA report'),
    ]:
        option(*item)
    # Proposed enterprise work products are options, not claims of generation,
    # approval, compatibility, or compliance. A job-local file is evidence of
    # availability only; its contents still require independent review.
    for item in [
        (1, 'user', 'avatar.glb', '3D avatar', 'glb', 'Interactive avatar preview'),
        (1, 'user', 'body_measurement_summary.pdf', 'Body measurements and sizing summary', 'pdf', 'Measurement source, confidence, size recommendation, fit preference and data-use information'),
        (1, 'tailor', 'measurements.json', 'Avatar measurements', 'json', 'Body measurement record; confirm landmarks, units, source and date'),
        (1, 'tailor', 'body_sizing_method.pdf', 'Body sizing and measurement method', 'pdf', 'Measurement landmarks, method, body-size designation and base-size reference'),
        (2, 'user', 'pattern_piece_preview.pdf', 'Labelled pattern-piece preview', 'pdf', 'Front and back sketches, piece labels and design revision; draft unless validated'),
        (2, 'tailor', 'pattern_piece_master.pdf', 'Pattern piece and markings specification', 'pdf', 'Piece list, cut and seam lines, grainlines, notches and internal markings'),
        (2, 'tailor', 'pom_grading_chart.xlsx', 'POM and grading chart', 'xlsx', 'Base-size targets, measurement methods, tolerances, grade rules and revision history'),
        (3, 'user', 'arrangement_review.pdf', 'Placement views and review comments', 'pdf', 'Unsewn placement views and recorded review comments'),
        (3, 'tailor', 'arrangement_placement.json', '3D placement and alignment data', 'json', 'Piece-to-avatar positioning, orientation and review notes; not a cutting marker'),
        (4, 'user', 'sewn_assembly.glb', 'Sewn 3D assembly', 'glb', 'Assembled garment with visible seams and construction details'),
        (4, 'tailor', 'seam_pair_map.json', 'Seam-pair map and diagnostics', 'json', 'Seam pairings, direction and length mismatch; independently review'),
        (4, 'tailor', 'sewing_construction_plan.pdf', 'Sewing construction plan', 'pdf', 'Sequence, stitches, seam allowances and reinforcement details'),
        (5, 'user', 'material_care_summary.pdf', 'Fabric composition and care', 'pdf', 'Material and color summary, care guidance and simulation limitations'),
        (5, 'tailor', 'material_test_references.pdf', 'Material properties and test references', 'pdf', 'Measured or estimated properties, swatches and test report references'),
        (6, 'user', 'drape_review.pdf', 'Drape and view review', 'pdf', 'Front and back views with simulation and motion limitations'),
        (6, 'tailor', 'simulation_diagnostics.json', 'Simulation settings and diagnostics', 'json', 'Inputs, version, solver and collision diagnostics, warnings and retry history'),
        (6, 'tailor', 'simulation_cache.zip', 'Simulation cache', 'zip', 'Available simulation mesh and cache; review before reuse'),
        (7, 'user', 'layer_structure_preview.pdf', 'Layer and structure preview', 'pdf', 'Applicable lining, interlining, padding and pleat views'),
        (7, 'tailor', 'layer_construction_spec.pdf', 'Layer construction specification', 'pdf', 'Layer order, lining BOM, bonding, fusing, reinforcement and placement'),
        (8, 'user', 'trim_closeups.pdf', 'Trim and graphics close-ups', 'pdf', 'Buttons, closures, labels and graphics with placement views'),
        (8, 'tailor', 'trim_bom.xlsx', 'Trim and hardware BOM', 'xlsx', 'Supplier, materials, dimensions, colors, placement and attachment method'),
        (8, 'tailor', 'trim_safety_tests.pdf', 'Trim safety and test records', 'pdf', 'Applicable test requirements and evidence for the product and destination'),
        (9, 'user', 'fit_review.pdf', 'Fit summary and review comments', 'pdf', 'Area-specific fit, size comparisons and recorded comments; simulation is not physical proof'),
        (9, 'tailor', 'fit_sample_review.pdf', 'Fit sample review and corrections', 'pdf', 'Measured POM results and tolerances, sample comments and corrective-action history'),
        (10, 'user', 'color_reference.pdf', 'Color reference and limitations', 'pdf', 'Colorway information; screen colors may differ from physical material'),
        (10, 'tailor', 'colorway_bom.xlsx', 'Colorway BOM and matching', 'xlsx', 'Color standards, component matching and lab-dip references'),
        (10, 'tailor', 'colorfastness_report.pdf', 'Colorfastness test report', 'pdf', 'Actual sample, method, results and agreed acceptance criteria'),
        (11, 'user', 'product_summary.pdf', 'Product summary and care', 'pdf', 'Size, composition, care and product information where available'),
        (11, 'tailor', 'production_release_record.pdf', 'Production release and change record', 'pdf', 'Authorized decisions, version history, sample and supporting evidence; a file alone is not approval'),
        (11, 'tailor', 'label_packaging_spec.pdf', 'Label and packaging specification', 'pdf', 'Artwork, labels, folding, packing and destination requirements'),
        (11, 'tailor', 'traceability_record.json', 'Product traceability record', 'json', 'Product identity, material provenance and care or repair references; not a compliance certification'),
        (12, 'user', 'runway_review.pdf', 'Runway review feedback', 'pdf', 'Recorded preview review and comments'),
        (12, 'tailor', 'runway_diagnostics.json', 'Runway simulation diagnostics', 'json', 'Available motion, bake, clipping and strain observations; review limitations'),
    ]:
        # Avoid duplicate cards when the same actual artifact was added above.
        n, audience, name = item[:3]
        if not any(d['id'] == name for d in stages[n - 1][audience + '_deliverables'] + stages[n - 1][audience + '_options']):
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
    for row in check.get('cloth') or []:
        if not isinstance(row, dict) or row.get('measured') is False:
            continue
        name = str(row.get('piece') or 'piece')[:80]
        for key in ('stretch_median', 'stretch_p95', 'stretch_max'):
            if isinstance(row.get(key), (int, float)):
                stages[11]['metrics'][f'{name} walk {key}'] = row[key]
    if check.get('faults'):
        stages[11]['warnings'].append('Walk simulation exceeded its safety checks. Standing fit results do not establish that the garment passed in motion; the cause requires inspection.')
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
    # A "clean" coarse job does not erase specific fit signals needing human review.
    if isinstance(pieces, list):
        for piece in pieces:
            if not isinstance(piece, dict):
                continue
            name = str(piece.get('piece') or 'piece')[:120]
            size = piece.get('size') or {}
            if isinstance(size, dict) and size.get('inside') is False:
                stages[8]['warnings'].append(f'{name}: recorded size was outside the size chart range; review sizing.')
            clearance = piece.get('clearance_mm') or {}
            minimum = clearance.get('min') if isinstance(clearance, dict) else None
            if isinstance(minimum, (int, float)) and not isinstance(minimum, bool) and minimum < 0:
                stages[8]['warnings'].append(f'{name}: recorded minimum signed clearance is {minimum:g} mm; inspect the fit (this is not the same metric as penetration count).')
    fit_check = _json(folder / 'check.json')
    attempts, used = fit_check.get('attempts'), fit_check.get('used')
    if isinstance(attempts, list) and isinstance(used, int) and not isinstance(used, bool) and 0 <= used < len(attempts):
        attempt = attempts[used]
        if isinstance(attempt, dict):
            for result in attempt.get('simulated') or []:
                if isinstance(result, dict) and isinstance(result.get('pinched_count'), int) and result['pinched_count'] > 0:
                    stages[8]['warnings'].append(f"{str(result.get('piece') or 'piece')[:120]}: {result['pinched_count']} pinched vertices recorded in simulation; inspect the fit.")
    render_step = next((s for s in log['steps'] if s['key'] == 'walk_render'), {})
    # The walk renderer is the final runway operation, not a colorway approval.
    stages[9]['operations'] = [op for op in stages[9]['operations'] if op.get('key') != 'walk_render']
    if stages[9]['activity_summary'].startswith('Render the ramp-walk video'):
        stages[9]['activity_summary'] = ''
        if stages[9]['status'] == 'RUNNING':
            stages[9]['status'] = 'PENDING'
    if render_step:
        stages[11]['operations'].append(render_step)
    if render_step.get('status') == 'review' and stages[11]['status'] != 'READY':
        stages[11]['status'] = 'NEEDS REVIEW'
        stages[11]['activity_summary'] = 'Runway video not rendered; inspect the walk simulation checks.'
    elif render_step.get('status') == 'failed' and stages[11]['status'] != 'READY':
        stages[11]['status'] = 'FAILED'
        stages[11]['activity_summary'] = render_step.get('detail') or 'Runway render failed'
    if render_step.get('status') == 'running' and overall == 'RUNNING':
        stages[11]['status'] = 'RUNNING'
        stages[11]['activity_summary'] = render_step.get('detail') or 'Rendering walk video'
    active = 12 if stages[11]['status'] == 'RUNNING' else next((s['stage_number'] for s in stages if s['status'] == 'RUNNING'), None)
    if active is None:
        active = next((s['stage_number'] for s in stages if s['status'] in ('READY', 'FAILED')), None)
    # Edna fashion-designer validation log (stages 1-12): the latest record per
    # stage from edna_validation_log.jsonl; stages whose autonomous outcome was
    # never produced honestly report NOT RECORDED.
    try:
        from fitme.agent.stage_validation import NOT_RECORDED, stage_summaries

        summaries = stage_summaries(folder)
    except Exception:
        summaries = {}
    for stage in stages:
        stage['edna_validation'] = summaries.get(stage['stage_number']) or dict(NOT_RECORDED)
    # Stage 2 pattern gate: authored-pattern jobs may produce no autonomous
    # stage outcome (hence no edna_validation record) yet still carry the
    # fashion gate's Edna approval in fashion_check.json — surface that
    # approval (and any held faults) instead of a misleading NOT RECORDED.
    try:
        from fitme.server.joblog import pattern_gate_report

        gate = pattern_gate_report(folder) or {}
    except Exception:
        gate = {}
    if gate:
        approval = gate.get('edna_approval') or {}
        if (stages[1]['edna_validation'].get('machine_stage') is None
                and approval.get('verdict') in ('validated', 'concerns', 'rejected')):
            stages[1]['edna_validation'] = {
                'status': str(approval['verdict']).upper(),
                'detail': approval.get('summary') or '',
                'machine_stage': 'fashion_gate', 'attempt': None, 'at': None,
                'edna_called': bool(approval.get('called'))}
        if not gate.get('published'):
            for f in (gate.get('faults') or [])[:5]:
                if isinstance(f, dict):
                    stages[1]['warnings'].append(
                        f"pattern gate [{f.get('role')}/{f.get('check')}]: {f.get('message')}")
    avatar = job.get('avatar_id') or (Path(payload['avatar']).name if isinstance(payload.get('avatar'), str) else None)
    for stage in stages:
        stage['log'] = _stage_log_lines(stage)
    return {'job_id': jid, 'workflow': log.get('workflow'), 'outfit_id': job.get('outfit_id') or payload.get('outfit'),
            'outfit_name': payload.get('name'), 'avatar_id': avatar, 'overall_status': overall,
            'source_status': log['status'], 'timing': log['timing'], 'active_stage': active, 'stages': stages,
            'errors': log['errors'], 'recommendations': log['recommendations'], 'events': events or []}
