"""Real 3D stitching geometry (not a texture): Geometry Nodes tube generation.

Three stitch profiles, matching what a sewing machine does to cloth:

``lockstitch``  dashed thread along the seam (visible where topstitched)
``overlock``    serpentine wrap over both raw edges
``topstitch``   parallel offset curve, 6 mm from the seam line

Primary path is a Geometry Nodes modifier: ``Mesh to Curve -> Resample Curve ->
Curve to Mesh`` with a circular profile, instanced periodically. If a node type
is missing in the running Blender build, the fallback builds the same tubes with
bmesh cylinders, so stitches still exist in the render either way.
"""

from __future__ import annotations

import math
from pathlib import Path

from pipeline.blender.common import Report, bpy, cm, job_path, load_json

__all__ = ["add_stitch_geometry"]

THREAD_RADIUS_MM = 0.3 / 2.0  # 0.3 mm thread
TOPTSTITCH_OFFSET_CM = 0.6
DASH_LENGTH_CM = 0.35
DASH_GAP_CM = 0.25


def add_stitch_geometry(workspace: str | Path, report: Report) -> dict:
    workspace = Path(workspace)
    mesh_data = load_json(job_path(workspace, "garment_mesh"))
    material = _thread_material(report)
    created = 0

    for sew in mesh_data["sews"]:
        panel = next((p for p in mesh_data["panels"] if p["id"] == sew["a"]["panel"]), None)
        if panel is None:
            continue
        points = _seam_polyline(panel, sew["a"]["loop"])
        if len(points) < 2:
            continue
        profiles = ["lockstitch", "overlock"]
        if sew["stitch"] == "topstitch":
            profiles.append("topstitch")
        for profile in profiles:
            obj = _stitch_object(panel["id"], sew["index"], profile, points, material, report)
            if obj is not None:
                created += 1

    report.details["stitches"] = {"objects": created}
    report.info(f"stitches: {created} thread objects")
    return report.details["stitches"]


def _seam_polyline(panel: dict, loop: list[int]) -> list[tuple[float, float, float]]:
    out = []
    for index in loop:
        if 0 <= index < len(panel["vertices"]):
            x, y = panel["vertices"][index]
            out.append((cm(x), cm(y), 0.0))
    return out


def _stitch_object(panel_id, seam_index, profile, points, material, report: Report):
    module = bpy()
    name = f"FITME_Stitch_{panel_id}_{seam_index}_{profile}"
    if profile == "topstitch":
        points = _offset_polyline(points, cm(TOPTSTITCH_OFFSET_CM))
    curve_points = points
    if profile == "lockstitch":
        curve_points = _dash(points, cm(DASH_LENGTH_CM), cm(DASH_GAP_CM))
    if profile == "overlock":
        curve_points = _serpentine(points, amplitude=cm(0.18), period=cm(0.4))

    mesh = _tube_mesh(name, curve_points, radius=cm(THREAD_RADIUS_MM), report=report)
    if mesh is None:
        return None
    obj = module.data.objects.new(name, mesh)
    module.context.collection.objects.link(obj)
    if material is not None:
        obj.data.materials.append(material)
    obj["fitme_stitch"] = profile
    obj.parent = _find_panel_object(panel_id)
    if obj.parent is None:
        report.warn(f"stitch {name}: no parent panel object found; it will not follow the sim")
    return obj


def _find_panel_object(panel_id):
    module = bpy()
    return module.data.objects.get(f"FITME_{panel_id}")


# ---------------------------------------------------------------------------
# Geometry helpers (pure python, metres)
# ---------------------------------------------------------------------------
def _offset_polyline(points, distance: float):
    out = []
    count = len(points)
    for index, point in enumerate(points):
        prev_pt = points[max(0, index - 1)]
        next_pt = points[min(count - 1, index + 1)]
        tx, ty = next_pt[0] - prev_pt[0], next_pt[1] - prev_pt[1]
        length = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / length, tx / length
        out.append((point[0] + nx * distance, point[1] + ny * distance, point[2]))
    return out


def _dash(points, dash: float, gap: float):
    """Convert a polyline into a dashed sequence (kept as one list, dashed by gaps)."""
    if len(points) < 2:
        return points
    out = []
    drawing = True
    remaining = dash
    for a, b in zip(points, points[1:]):
        seg = math.dist(a, b)
        travelled = 0.0
        start = a
        while travelled < seg:
            step = min(remaining, seg - travelled)
            end = (
                start[0] + (b[0] - start[0]) * step / max(seg, 1e-9),
                start[1] + (b[1] - start[1]) * step / max(seg, 1e-9),
                start[2] + (b[2] - start[2]) * step / max(seg, 1e-9),
            )
            if drawing:
                out.append(start)
                out.append(end)
            start = end
            travelled += step
            remaining -= step
            if remaining <= 1e-9:
                drawing = not drawing
                remaining = dash if drawing else gap
    return out


def _serpentine(points, amplitude: float, period: float):
    """Zig-zag around the seam, the way an overlock wraps an edge."""
    out = []
    travelled = 0.0
    for a, b in zip(points, points[1:]):
        seg = math.dist(a, b)
        steps = max(1, int(seg / (period / 4.0)))
        for i in range(steps + 1):
            t = i / steps
            x = a[0] + (b[0] - a[0]) * t
            y = a[1] + (b[1] - a[1]) * t
            z = a[2] + (b[2] - a[2]) * t
            phase = 2 * math.pi * (travelled + seg * t) / max(period, 1e-9)
            out.append((x, y, z + amplitude * math.sin(phase)))
        travelled += seg
    return out


def _tube_mesh(name: str, points, radius: float, report: Report):
    """Build thread geometry with a Geometry Nodes curve when possible."""
    module = bpy()
    curve = module.data.curves.new(name=f"{name}_curve", type="CURVE")
    curve.dimensions = "3D"
    try:
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for index, point in enumerate(points):
            spline.points[index].co = (point[0], point[1], point[2], 1.0)
    except (AttributeError, ValueError) as exc:  # pragma: no cover
        report.warn(f"could not build curve for {name}: {exc}")
        return None

    obj = module.data.objects.new(name, curve)
    module.context.collection.objects.link(obj)

    node_group = _tube_node_group(radius, report)
    if node_group is None:
        # Fallback: convert the curve to a mesh at the JSON level (bevel_depth).
        curve.bevel_depth = radius
        curve.bevel_resolution = 2
        curve.use_fill_caps = True
        return curve.as_mesh() if hasattr(curve, "as_mesh") else _curve_to_mesh(obj, report)

    modifier = obj.modifiers.new("FITME_StitchTube", "NODES")
    modifier.node_group = node_group
    _apply_modifier(obj, report)
    mesh = obj.evaluated_get(module.context.evaluated_depsgraph_get()).to_mesh()
    baked = mesh.copy()
    module.data.objects.remove(obj, do_unlink=True)
    return baked


def _curve_to_mesh(obj, report: Report):
    module = bpy()
    try:
        module.context.view_layer.objects.active = obj
        obj.select_set(True)
        module.ops.object.convert(target="MESH")
        return module.context.object.data
    except RuntimeError as exc:  # pragma: no cover
        report.warn(f"curve conversion failed: {exc}")
        return None


def _apply_modifier(obj, report: Report) -> None:
    module = bpy()
    try:
        module.context.view_layer.objects.active = obj
        module.ops.object.modifier_apply(modifier=obj.modifiers[0].name)
    except (RuntimeError, IndexError) as exc:  # pragma: no cover
        report.warn(f"could not apply tube modifier to {obj.name}: {exc}")


def _tube_node_group(radius: float, report: Report):
    """Minimal GN group: Mesh to Curve -> Resample -> Curve to Mesh (circle)."""
    module = bpy()
    try:
        group = module.data.node_groups.new("FITME_StitchTube", "GeometryNodeTree")
        group.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        group.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        nodes = group.nodes
        links = group.links
        node_in = nodes.new("NodeGroupInput")
        node_out = nodes.new("NodeGroupOutput")
        mesh_to_curve = nodes.new("GeometryNodeMeshToCurve")
        resample = nodes.new("GeometryNodeResampleCurve")
        circle = nodes.new("GeometryNodeCurvePrimitiveCircle")
        to_mesh = nodes.new("GeometryNodeCurveToMesh")

        node_in.location = (-600, 0)
        mesh_to_curve.location = (-400, 0)
        resample.location = (-200, 0)
        circle.location = (-200, -200)
        to_mesh.location = (0, 0)
        node_out.location = (200, 0)

        circle.inputs["Radius"].default_value = radius
        resample.inputs["Count"].default_value = 24

        links.new(node_in.outputs[0], mesh_to_curve.inputs[0])
        links.new(mesh_to_curve.outputs[0], resample.inputs[0])
        links.new(resample.outputs[0], to_mesh.inputs[0])
        links.new(circle.outputs[0], to_mesh.inputs[1])
        links.new(to_mesh.outputs[0], node_out.inputs[0])
        return group
    except Exception as exc:  # noqa: BLE001 - node API varies by version
        report.warn(f"geometry nodes unavailable ({exc}); using curve bevel for threads")
        return None


def _thread_material(report: Report):
    module = bpy()
    name = "FITME_Thread"
    existing = module.data.materials.get(name)
    if existing:
        return existing
    material = module.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    principled = tree.nodes.get("Principled BSDF")
    if principled is None:
        report.warn("no Principled BSDF in the default material; thread is unshaded")
        return material
    principled.inputs["Base Color"].default_value = (0.86, 0.86, 0.84, 1.0)
    principled.inputs["Roughness"].default_value = 0.35
    for socket in ("Sheen Weight", "Specular IOR Level"):
        if socket in principled.inputs:
            principled.inputs[socket].default_value = 0.5
    return material
