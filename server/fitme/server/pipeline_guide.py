"""Garment pipeline stage descriptions, separate from recorded job telemetry.

These are intended inputs and outputs, not claims that an individual job ran
these stages or that all example formats are supported by FitMe.
"""

GARMENT_PIPELINE = (
    ('avatar_sizing', 'Avatar & Sizing Setup',
     'Body measurements (chest, waist, hip, height) or a 3D body scan',
     'Rigged, scaled 3D avatar ready for fitting (e.g. .avt, .obj, .fbx)'),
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
     'Fabric specifications (GSM, stretch, bend, shear) and textures or shaders (e.g. .zfab, PBR maps)',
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
     'Complete 3D garment and avatar poses or motion files (e.g. .mtn, .pos)',
     'Fit assessment with tension and clipping checks and adjustments where needed'),
    ('rendering', 'Colorways & Rendering',
     'Garment, alternate color palettes (Hex/RGB/Pantone), and lighting',
     'Colorway variants and studio images or turntables (e.g. .png, .mp4)'),
    ('packaging', 'Export & Packaging',
     'Final garment, colorways, and pattern data',
     'Deliverables such as .zprj, .glb, .fbx, .obj, .dxf, BOM, or tech pack'),
)


def garment_pipeline_guide():
    return [{'n': i, 'key': key, 'title': title, 'input': source, 'output': result}
            for i, (key, title, source, result) in enumerate(GARMENT_PIPELINE, 1)]
