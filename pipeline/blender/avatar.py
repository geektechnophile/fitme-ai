"""Stage 4a: commercial-safe avatar driven by ``spec.json`` measurements.

No SMPL, no licensed body model. Two paths:

1. **MPFB2 / MakeHuman** (preferred): a parametric CC0 body created by the
   addon, then adjusted by the measurement fitter below.
2. **Primitive fallback**: a blocky humanoid built from bmesh primitives so the
   rest of the pipeline (rig, cloth, render) still runs on a machine without
   MPFB2. It is deliberately crude and says so in the report.

The measurement fitter is the part that actually consumes ``spec.json``. MPFB2's
macro sliders do not map cleanly to chest/waist/hip *circumferences*, so instead
of guessing slider values we measure the mesh and scale it radially per
anatomical band until the circumference matches the spec. Same code path for
both body sources, which means the fit is testable and deterministic.
"""

from __future__ import annotations

import math
from pathlib import Path

from pipeline.blender.common import Report, bpy, cm, enable_addon, try_ops

__all__ = ["build_avatar", "fit_measurements_body", "rig_avatar"]

#: Height fractions (of total body height) for the three fitted bands.
BAND_FRACTIONS = {"hip": 0.50, "waist": 0.62, "chest": 0.74}
BAND_SIGMA = 0.055  # z falloff of each band, as a fraction of body height


def build_avatar(spec: dict, workspace: str | Path, report: Report) -> dict:
    """Create (or reuse) the body mesh and save ``avatar.blend``."""
    module = bpy()
    from pipeline.blender.common import clear_scene, scene_units

    clear_scene()
    scene_units()

    body = _mpfb_body(report) or _primitive_body(report)
    body.name = "FITME_Avatar"

    fit = fit_measurements_body(body, spec, report)
    armature = rig_avatar(body, report)

    module.context.view_layer.objects.active = body
    target = Path(workspace) / "avatar.blend"
    if armature is not None:
        body.parent = armature
    module.ops.wm.save_as_mainfile(filepath=str(target))

    report.details["avatar"] = {
        "path": str(target),
        "source": body.get("fitme_source", "unknown"),
        "rig": armature.name if armature else None,
        "fit": fit,
    }
    return report.details["avatar"]


# ---------------------------------------------------------------------------
# Body sources
# ---------------------------------------------------------------------------
def _mpfb_body(report: Report):
    """Try MPFB2 / MakeHuman; return the created object or ``None``."""
    addon = enable_addon(
        ("mpfb2", "blender_mpfb2", "io_mpfb", "mesh_human", "makehuman"), report
    )
    if addon is None:
        return None
    result = try_ops(
        ("mpfb.create_human", {"feet_on_ground": True, "scale": 0.1}),
        ("object.human_add", {"feet_on_ground": True}),
        ("makehuman.create_human", {"feet_on_ground": True}),
        report=report,
    )
    if not result:
        return None
    body = bpy().context.object
    if body is None or body.type != "MESH":
        report.warn(f"addon {addon} created no mesh object")
        return None
    body["fitme_source"] = f"mpfb2:{addon}"
    report.info(f"body: MPFB2 ({addon})")
    return body


def _primitive_body(report: Report):
    """A blocky but correctly proportioned humanoid, built with bmesh."""
    import bmesh  # bundled with Blender

    module = bpy()
    mesh = module.data.meshes.new("FITME_AvatarMesh")
    obj = module.data.objects.new("FITME_Avatar", mesh)
    module.context.collection.objects.link(obj)

    bm = bmesh.new()
    height = 1.74
    # torso as a tapered stack of rings
    rings = [
        (0.02, 0.16, 0.10),  # hips (z, radius_x, radius_y)
        (0.18, 0.155, 0.095),
        (0.34, 0.145, 0.088),
        (0.46, 0.165, 0.098),
        (0.55, 0.19, 0.11),
        (0.62, 0.155, 0.095),
        (0.68, 0.19, 0.11),
    ]
    segments = 24
    ring_verts = []
    for z, rx, ry in rings:
        row = []
        for i in range(segments):
            angle = 2 * math.pi * i / segments
            row.append(bm.verts.new((rx * math.cos(angle), ry * math.sin(angle), z * height / 1.74)))
        ring_verts.append(row)
    for lower, upper in zip(ring_verts, ring_verts[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((lower[i], lower[j], upper[j], upper[i]))

    # head as a translated uv-sphere
    head_center = (0.0, 0.0, 0.80 * height)
    created = bmesh.ops.create_uvsphere(
        bm, u_segments=16, v_segments=12, radius=0.095 * height, matrix=None
    )
    bmesh.ops.translate(bm, verts=created["verts"], vec=head_center)

    # limbs as capsules (cylinders + spheres at the ends)
    for side in (-1, 1):
        for (x, z0, z1, r) in (
            (0.19 * side, 0.05, 0.44, 0.062),  # legs
            (0.24 * side, 0.52, 0.86, 0.045),  # arms
        ):
            _add_capsule(bm, (x, 0.0, z0 * height), (x, 0.0, z1 * height), r * height)

    bm.to_mesh(mesh)
    bm.free()
    for polygon in mesh.polygons:
        polygon.use_smooth = True
    obj["fitme_source"] = "primitive-fallback"
    report.warn(
        "MPFB2 not available: using the primitive fallback body. Proportions are "
        "approximate and the mesh has no anatomical detail - install MPFB2 for "
        "production-quality avatars."
    )
    report.info("body: primitive fallback")
    return obj


def _add_capsule(bm, start, end, radius: float, segments: int = 12) -> None:
    import bmesh
    from mathutils import Vector  # type: ignore

    a, b = Vector(start), Vector(end)
    axis = (b - a)
    length = axis.length
    if length < 1e-9:
        return
    direction = axis.normalized()
    up = Vector((0, 0, 1))
    if abs(direction.dot(up)) > 0.99:
        up = Vector((1, 0, 0))
    side = direction.cross(up).normalized()
    up = side.cross(direction).normalized()

    rings = []
    for t in (0.0, 0.5, 1.0):
        center = a + axis * t
        row = []
        for i in range(segments):
            angle = 2 * math.pi * i / segments
            offset = side * (radius * math.cos(angle)) + up * (radius * math.sin(angle))
            row.append(bm.verts.new(center + offset))
        rings.append(row)
    for lower, upper in zip(rings, rings[1:]):
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((lower[i], lower[j], upper[j], upper[i]))
    bmesh.ops.contextual_create(bm, geom=rings[0])
    bmesh.ops.contextual_create(bm, geom=rings[-1])


# ---------------------------------------------------------------------------
# Measurement fitter
# ---------------------------------------------------------------------------
def fit_measurements_body(obj, spec: dict, report: Report) -> dict:
    """Scale the body so height and three horizontal circumferences match spec.

    Circumference is estimated as ``2*pi*rms_radius`` of the vertex ring in the
    band around each anatomical height, then vertices inside the band are scaled
    radially with a Gaussian falloff so the surface stays smooth.
    """
    measurements = spec["measurements_cm"]
    target_height = float(measurements["height"])
    mesh = obj.data

    zs = [vertex.co.z for vertex in mesh.vertices]
    current_height_m = max(zs) - min(zs)
    if current_height_m <= 1e-6:
        report.warn("avatar mesh has zero height; skipping measurement fit")
        return {"applied": False, "reason": "degenerate mesh"}

    factor = cm(target_height) / current_height_m
    for vertex in mesh.vertices:
        vertex.co.x *= factor
        vertex.co.y *= factor
        vertex.co.z *= factor
    report.info(f"height: {target_height:.1f} cm (scale x{factor:.3f})")

    zs = [vertex.co.z for vertex in mesh.vertices]
    z_min, z_max = min(zs), max(zs)
    height = z_max - z_min
    applied: dict[str, dict] = {}

    for band, fraction in BAND_FRACTIONS.items():
        target_cm = float(measurements[band])
        centre = z_min + height * fraction
        sigma = height * BAND_SIGMA
        band_vertices = [
            vertex
            for vertex in mesh.vertices
            if abs(vertex.co.z - centre) <= sigma
            and (vertex.co.x ** 2 + vertex.co.y ** 2) > 1e-8
        ]
        if len(band_vertices) < 6:
            report.warn(f"band {band!r}: only {len(band_vertices)} vertices; skipped")
            continue
        radii = [math.hypot(v.co.x, v.co.y) for v in band_vertices]
        current_cm = 2 * math.pi * math.sqrt(sum(r * r for r in radii) / len(radii)) * 100
        if current_cm <= 1e-6:
            continue
        ratio = target_cm / current_cm
        ratio = max(0.72, min(1.38, ratio))  # never distort beyond plausibility
        for vertex in mesh.vertices:
            weight = math.exp(-((vertex.co.z - centre) ** 2) / (2 * sigma * sigma))
            if weight < 1e-3:
                continue
            scale = 1.0 + (ratio - 1.0) * weight
            vertex.co.x *= scale
            vertex.co.y *= scale
        applied[band] = {
            "target_cm": round(target_cm, 2),
            "measured_cm": round(current_cm, 2),
            "ratio": round(ratio, 4),
        }
    return {"applied": True, "height_cm": target_height, "bands": applied}


# ---------------------------------------------------------------------------
# Rigging
# ---------------------------------------------------------------------------
def rig_avatar(body, report: Report):
    """Rigify metarig + generated rig, or a simple 3-bone fallback."""
    module = bpy()
    metarig = try_ops(
        ("object.armature_human_metarig_add", {}),
        ("object.armature_basic_human_metarig_add", {}),
        report=report,
    )
    if metarig:
        armature = module.context.object
        try:
            armature.scale = (1.0, 1.0, 1.0)
            module.ops.object.select_all(action="DESELECT")
            armature.select_set(True)
            module.context.view_layer.objects.active = armature
            generated = try_ops(("pose.rigify_generate", {}), report=report)
            if generated:
                rig = module.context.object
                rig.name = "FITME_Rig"
                _bind(body, rig, report)
                return rig
        except RuntimeError as exc:  # pragma: no cover - Blender version drift
            report.warn(f"rigify generation failed: {exc}")

    report.warn("Rigify unavailable: falling back to a single armature with no bones deformation")
    armature_data = module.data.armatures.new("FITME_RigData")
    rig = module.data.objects.new("FITME_Rig", armature_data)
    module.context.collection.objects.link(rig)
    module.context.view_layer.objects.active = rig
    module.ops.object.mode_set(mode="EDIT")
    for name, head, tail in (
        ("hips", (0, 0, 0.95), (0, 0, 1.05)),
        ("spine", (0, 0, 1.05), (0, 0, 1.35)),
        ("head", (0, 0, 1.45), (0, 0, 1.70)),
    ):
        bone = armature_data.edit_bones.new(name)
        bone.head = head
        bone.tail = tail
    module.ops.object.mode_set(mode="OBJECT")
    _bind(body, rig, report)
    return rig


def _bind(body, rig, report: Report) -> None:
    module = bpy()
    module.ops.object.select_all(action="DESELECT")
    body.select_set(True)
    rig.select_set(True)
    module.context.view_layer.objects.active = rig
    try:
        module.ops.object.parent_set(type="ARMATURE_AUTO")
    except RuntimeError as exc:
        report.warn(f"automatic weights failed ({exc}); parenting without deformation")
        module.ops.object.parent_set(type="OBJECT")
