"""Garment pipeline stage descriptions, separate from recorded job telemetry.

These are intended inputs and outputs, not claims that an individual job ran
these stages or that all example formats are supported by FitMe.
"""

GARMENT_PIPELINE = (
    ('avatar_sizing', 'Avatar & Sizing Setup',
     'Body measurements (chest, waist, hip, height) or a 3D body scan',
     'Rigged, scaled 3D avatar ready for fitting'),
    ('pattern_drafting', '2D Pattern Drafting',
     'Garment specifications, flat sketch, and avatar measurements',
     'Flat 2D pattern pieces with seam and internal lines (e.g. .dxf or native 2D)'),
    ('arrangement', 'Arrangement & Placement',
     'Flat 2D pattern pieces and a 3D avatar with arrangement points',
     'Unsewn pattern pieces positioned around the avatar in 3D'),
    ('sewing', 'Virtual Sewing',
     'Positioned 2D/3D pattern pieces',
     'Stitched digital garment topology with defined edge-to-edge seam relationships'),
    ('fabric_physics', 'Fabric & Physics Assignment',
     'Fabric specifications (GSM, stretch, bend, shear) and textures or shaders',
     'Material-assigned pieces with physical drape properties and UV-mapped visuals'),
    ('simulation', 'Simulation & Draping',
     'Sewn pieces, fabric physics, and avatar collision mesh',
     'Gravity-simulated 3D garment mesh draped on the avatar'),
    ('layering', 'Layering & Internal Structure',
     'Draped garment and interlining, bonding, or topstitch rules',
     'Structured garment with applicable stiffness, padding, pleats, and seam details'),
    ('trims', 'Trims & Hardware',
     '3D trim assets such as buttons, zippers, snaps, drawcords, and graphic decals',
     'Detailed 3D garment with applicable attached hardware and graphics'),
    ('fit_inspection', 'Fit & Stress Inspection',
     'Complete 3D garment and avatar poses or motion data',
     'Fit assessment with tension and clipping checks and adjustments where needed'),
    ('rendering', 'Colorways & Rendering',
     'Garment, alternate color palettes (Hex/RGB/Pantone), and lighting',
     'Colorway variants and studio images or turntables (e.g. .png, .mp4)'),
    ('packaging', 'Export & Packaging',
     'Final garment, colorways, and pattern data',
     'Available previews, patterns, BOM and tech pack; production release requires independent review'),
)


def garment_pipeline_guide():
    return [{'n': i, 'key': key, 'title': title, 'input': source, 'output': result}
            for i, (key, title, source, result) in enumerate(GARMENT_PIPELINE, 1)]


def stage_progress(steps, request, folder, job_status=None):
    """Attach observed job evidence without equating coarse work with stage completion."""
    from pathlib import Path

    stages = garment_pipeline_guide()
    by_key = {s['key']: s for s in steps}
    for stage in stages:
        stage.update(activity=None, actual_inputs=[], artifacts=[], operations=[])
    # Preserve all original operation details, grouped by their closest related
    # stage. An operation's status does not assert the stage is complete.
    for index, key in ((0, 'avatar'), (1, 'outfit'), (5, 'fit'),
                       (5, 'walk_bake'), (9, 'walk_render')):
        step = by_key.get(key)
        if step:
            stages[index]['operations'].append(step)
    # These are related coarse operations, not statuses of the full listed stages.
    for index, key in ((0, 'avatar'), (5, 'fit'), (9, 'walk_render')):
        step = by_key.get(key)
        if step and step['status'] != 'skipped':
            stages[index]['activity'] = {k: step.get(k) for k in ('title', 'status', 'detail')}
    bake = by_key.get('walk_bake')
    if bake and bake.get('status') == 'running':
        stages[5]['activity'] = {k: bake.get(k) for k in ('title', 'status', 'detail')}
    for key, label, indices in (('avatar', 'Avatar', (0, 5)),
                                ('outfit', 'Outfit', (5,)), ('name', 'Outfit', (5,))):
        value = request.get(key)
        if isinstance(value, str) and value:
            text = f'{label}: {Path(value).name}'
            for index in indices:
                if not any(x.startswith(label + ':') for x in stages[index]['actual_inputs']):
                    stages[index]['actual_inputs'].append(text)
    if by_key.get('avatar', {}).get('status') != 'skipped':
        for key in ('height', 'chest', 'waist', 'hip'):
            value = request.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                stages[0]['actual_inputs'].append(f'{key.capitalize()}: {value}')
    # Fine-grained operation records override broad related activity, but never
    # represent completion of the overall eleven-stage production process.
    from fitme.pipeline_events import OPERATIONS, read
    keyed = {stage['key']: stage for stage in stages}
    observations = read(Path(folder) / 'pipeline_events.jsonl')
    # A coarse "fit" step covers preparation as well as simulation. Once detailed
    # preparation telemetry exists, do not show the simulation as running until
    # the actual settling operation starts (walk-bake is a separate exception).
    preparation = ('procedural_pattern_build', 'garment_placement',
                   'sewing_topology_check', 'fabric_assignment')
    if ('garment_settle' not in observations
            and not (bake and bake.get('status') == 'running')
            and (any(op in observations for op in preparation)
                 or (by_key.get('fit') or {}).get('status') == 'running')):
        # During worker startup there is not yet evidence that simulation has
        # started. Do not light up stage 6 from the coarse fit event alone.
        stages[5]['activity'] = None
    for operation, event in observations.items():
        stage_key, title = OPERATIONS[operation]
        observed = {'operation': operation, **event}
        if observed['status'] == 'running' and job_status not in (None, 'RUNNING'):
            observed['status'] = 'interrupted'
        # A running walk bake is newer than the completed standing-fit operation.
        if stage_key != 'simulation' or not bake or bake.get('status') != 'running':
            keyed[stage_key]['activity'] = {'title': title, **observed}
    # Only expose files actually present in this job, never predicted outputs.
    for name, indices in (('avatar.glb', (0, 10)), ('measurements.json', (0, 10)),
                          ('pattern.svg', (1,)), ('fashion_check.json', (1,)),
                          ('fit_reconciliation_report.json', (8,)),
                          ('output2.glb', (5, 10)), ('thumbnail.jpg', (9,)),
                          ('output3.mp4', (9, 10))):
        if (Path(folder) / name).is_file():
            for index in indices:
                stages[index]['artifacts'].append(name)
    return stages
