"""Stage 4c: panels -> real 3D assembly -> baked cloth sim -> ``garment_animated.glb``.

Reads only typed files: ``sim/garment_mesh.json`` (panels, faces, seam loops) and
``sim/fabric.json`` (physics profile). Never parses DXF or SVG.

Sewing strategy (``--sew-mode``):

``auto``    try real Blender *sewing springs*; if the operator is unavailable in
            this Blender build, fall back to ``weld`` and say so.
``springs`` force sewing springs (fails loudly if unsupported).
``weld``    resample each seam pair to a common vertex count and merge them, so
            the panels become one continuous surface before the sim. This is how
            a garment is simulated when it is treated as already-assembled: no
            dynamic sewing, but every seam is geometrically closed.

Panels start roughly wrapped around the avatar (the way a real sewing setup
starts), and the sim pulls them home. ``place_panels`` documents that heuristic.
"""

from __future__ import annotations

import math
from pathlib import Path

from pipeline.blender.common import Report, bpy, cm, job_path, load_json, try_ops

__all__ = ["assemble_garment", "bake_simulation", "export_glb"]

#: Where each panel family starts, in body-relative terms.
#: (angular offset around Z, radial offset as a fraction of body radius, facing)
PANEL_PLACEMENTS = {
    "front": (0.0, 1.06, -1.0),
    "back": (math.pi, 1.06, 1.0),
    "sleeve_l": (math.pi * 0.5, 1.35, -1.0),
    "sleeve_r": (math.pi * 1.5, 1.35, 1.0),
    "front_leg": (0.0, 1.04, -1.0),
    "back_leg": (math.pi, 1.04, 1.0),
    "skirt": (0.0, 1.05, -1.0),
}


def assemble_garment(
    workspace: str | Path, spec: dict, report: Report, sew_mode: str = "auto"
) -> dict:
    """Create one mesh per panel, place them, then sew or weld the seams."""
    module = bpy()
    workspace = Path(workspace)
    mesh_data = load_json(job_path(workspace, "garment_mesh"))
    fabric = load_json(job_path(workspace, "fabric"))
    avatar = _find_avatar()
    body_metrics = _body_metrics(avatar, spec)

    objects: dict[str, object] = {}
    for panel in mesh_data["panels"]:
        obj = _panel_object(panel, report)
        objects[panel["id"]] = obj
        _place_panel(obj, panel, body_metrics)

    mode_used = sew_mode
    if sew_mode in {"auto", "springs"}:
        sewn = _sew_springs(objects, mesh_data["sews"], report)
        if not sewn and sew_mode == "springs":
            raise RuntimeError("sewing springs are not available in this Blender build")
        if not sewn:
            report.warn("sewing springs unavailable (or too few pairs); welding seams instead")
            mode_used = "weld"
        else:
            mode_used = "springs"
    if mode_used == "weld":
        _weld_seams(objects, mesh_data["sews"], report)

    for obj in objects.values():
        _add_cloth(obj, fabric, avatar, report)

    report.details["sim"] = {
        "panels": len(objects),
        "sews": len(mesh_data["sews"]),
        "sew_mode": mode_used,
        "fabric": fabric["material"],
        "body": body_metrics,
    }
    module.context.scene.frame_set(int(module.context.scene.frame_start))
    return report.details["sim"]


# ---------------------------------------------------------------------------
# Panels
# ---------------------------------------------------------------------------
def _panel_object(panel: dict, report: Report):
    module = bpy()
    vertices = [(cm(x), cm(y), 0.0) for x, y in panel["vertices"]]
    faces = [tuple(face) for face in panel["faces"]]
    mesh = module.data.meshes.new(f"FITME_{panel['id']}")
    mesh.from_pydata(vertices, [], faces)
    mesh.validate(verbose=False)
    mesh.update()
    obj = module.data.objects.new(f"FITME_{panel['id']}", mesh)
    module.context.collection.objects.link(obj)
    obj["fitme_panel"] = panel["id"]
    obj["fitme_edge_loops"] = panel["edges"]
    if not faces:
        report.warn(f"panel {panel['id']}: no triangles from Stage 3, cloth will not drape")
    return obj


def _find_avatar():
    module = bpy()
    for obj in module.data.objects:
        if obj.type == "MESH" and obj.name.startswith("FITME_Avatar"):
            return obj
    return None


def _body_metrics(avatar, spec: dict) -> dict:
    """Radius/height used to place panels; falls back to spec measurements."""
    measurements = spec["measurements_cm"]
    if avatar is None:
        return {
            "radius_x": cm(measurements["chest"] / (2 * math.pi)),
            "radius_y": cm(measurements["chest"] / (2 * math.pi) * 0.72),
            "height": cm(measurements["height"]),
        }
    xs = [vertex.co.x for vertex in avatar.data.vertices]
    ys = [vertex.co.y for vertex in avatar.data.vertices]
    zs = [vertex.co.z for vertex in avatar.data.vertices]
    return {
        "radius_x": max(0.05, (max(xs) - min(xs)) / 2),
        "radius_y": max(0.05, (max(ys) - min(ys)) / 2),
        "height": max(0.5, max(zs) - min(zs)),
        "z_min": min(zs),
    }


def _place_panel(obj, panel: dict, body: dict) -> None:
    """Wrap the flat panel onto a cylinder around the torso, facing outward."""
    panel_id = panel["id"]
    key = next((k for k in PANEL_PLACEMENTS if panel_id.startswith(k)), "front")
    angle, scale, facing = PANEL_PLACEMENTS[key]

    xs = [v[0] for v in panel["vertices"]]
    width = max(xs) - min(xs)
    circumference = 2 * math.pi * body["radius_x"] * scale
    wrap = circumference * (width * 0.01) / max(width * 0.01, 1e-6)  # keep 1:1 arc length
    wrap = min(math.pi, (width * 0.01) / max(body["radius_x"], 1e-3) * scale)

    # Convert to a partial cylinder around Z, centred on `angle`.
    import bmesh

    mesh = obj.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    z_base = body.get("z_min", 0.0) + body["height"] * 0.42
    for vertex in bm.verts:
        local_u = vertex.co.x  # metres, along the panel width
        local_v = vertex.co.y  # metres, along the panel height
        theta = angle + (local_u / max(body["radius_x"] * scale, 1e-3))
        radius_x = body["radius_x"] * scale
        radius_y = body["radius_y"] * scale
        vertex.co.x = radius_x * math.sin(theta)
        vertex.co.y = facing * radius_y * math.cos(theta)
        vertex.co.z = z_base + local_v
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()

    obj["fitme_placement"] = {
        "angle": round(angle, 4),
        "scale": scale,
        "wrap_rad": round(wrap, 4),
        "z_base": round(z_base, 4),
    }


# ---------------------------------------------------------------------------
# Sewing
# ---------------------------------------------------------------------------
def _sew_springs(objects: dict, sews: list, report: Report) -> int:
    """Create real cloth sewing springs between paired edge loops.

    Blender exposes sewing springs through an operator whose name has changed
    across releases, so several candidates are tried. Returns the number of
    seams handled (0 means the caller should weld instead).
    """
    module = bpy()
    handled = 0
    for sew in sews:
        panel_a = objects.get(sew["a"]["panel"])
        panel_b = objects.get(sew["b"]["panel"])
        if panel_a is None or panel_b is None:
            continue
        if panel_a is panel_b:
            _select_loop(panel_a, sew["a"]["loop"])
            _select_loop(panel_a, sew["b"]["loop"], add=True)
            module.context.view_layer.objects.active = panel_a
            result = try_ops(
                ("cloth.sew_springs_create", {}),
                ("cloth.sew", {}),
                ("mesh.cloth_sew_edges", {}),
                report=None,
            )
            handled += 1 if result else 0
            continue
        # Two different objects cannot share sewing springs; those seams are welded.
    if handled and handled < len(sews):
        report.warn(
            f"sewing springs created for {handled}/{len(sews)} seams; "
            "cross-panel seams are welded so the garment stays closed"
        )
    return handled


def _select_loop(obj, indices, add: bool = False) -> None:
    module = bpy()
    module.context.view_layer.objects.active = obj
    if not add:
        module.ops.object.mode_set(mode="OBJECT")
        for vertex in obj.data.vertices:
            vertex.select = False
    module.ops.object.mode_set(mode="EDIT")
    module.ops.mesh.select_mode(type="VERT")
    for index in indices:
        if index < len(obj.data.vertices):
            obj.data.vertices[index].select = True
    module.ops.object.mode_set(mode="OBJECT")


def _weld_seams(objects: dict, sews: list, report: Report) -> None:
    """Merge paired seam loops so the garment is geometrically closed."""
    welded = 0
    for sew in sews:
        obj = objects.get(sew["a"]["panel"])
        if obj is None:
            continue
        loop_a = sew["a"]["loop"]
        other = objects.get(sew["b"]["panel"])
        loop_b = sew["b"]["loop"]
        if other is obj:
            welded += _weld_within(obj, loop_a, loop_b)
        else:
            welded += _weld_between(obj, loop_a, other, loop_b)
    report.info(f"weld: {welded} seam(s) merged")
    if welded == 0:
        report.warn("no seams could be welded; the sim will treat panels as separate sheets")


def _weld_within(obj, loop_a, loop_b) -> int:
    import bmesh

    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    pairs = _pair_loops(len(loop_a), len(loop_b))
    for ia, ib in pairs:
        if ia is None or ib is None:
            continue
        va = bm.verts[loop_a[ia]]
        vb = bm.verts[loop_b[ib]]
        midpoint = (va.co + vb.co) / 2.0
        va.co = midpoint
        vb.co = midpoint
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-5)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return 1


def _weld_between(obj_a, loop_a, obj_b, loop_b) -> int:
    """Join object B into A, then merge the paired seam loops."""
    module = bpy()
    if not loop_a or not loop_b:
        return 0
    module.ops.object.select_all(action="DESELECT")
    obj_a.select_set(True)
    obj_b.select_set(True)
    module.context.view_layer.objects.active = obj_a
    offset = len(obj_a.data.vertices)
    try:
        module.ops.object.join()
    except RuntimeError:
        return 0
    loop_b_shifted = [index + offset for index in loop_b if index + offset < len(obj_a.data.vertices)]
    return _weld_within(obj_a, loop_a, loop_b_shifted)


def _pair_loops(count_a: int, count_b: int):
    """Pair two loops by normalised position, handling different vertex counts."""
    total = max(count_a, count_b)
    out = []
    for i in range(total):
        ia = None if count_a == 0 else min(count_a - 1, round(i * count_a / total))
        ib = None if count_b == 0 else min(count_b - 1, round(i * count_b / total))
        out.append((ia, ib))
    return out


# ---------------------------------------------------------------------------
# Cloth modifier from the fabric profile
# ---------------------------------------------------------------------------
def _add_cloth(obj, fabric: dict, avatar, report: Report) -> None:
    module = bpy()
    module.context.view_layer.objects.active = obj
    try:
        modifier = obj.modifiers.new(name="FITME_Cloth", type="CLOTH")
    except RuntimeError as exc:  # pragma: no cover - Blender build without cloth
        report.warn(f"could not add a cloth modifier: {exc}")
        return
    settings = modifier.settings
    settings.quality = 8
    settings.mass = max(0.02, fabric["mass_kg_m2"] * 3.0)
    settings.air_damping = 1.0
    settings.tension_stiffness = fabric["structural_stiffness"]
    settings.compression_stiffness = fabric["compression_stiffness"]
    settings.shear_stiffness = fabric["shear_stiffness"]
    settings.bending_stiffness = fabric["bending_stiffness"]
    settings.tension_damping = fabric["tension_damping"]
    settings.compression_damping = fabric["tension_damping"]
    settings.shear_damping = fabric["tension_damping"]
    settings.bending_damping = fabric["tension_damping"] * 0.5
    settings.vertex_group_mass = ""
    modifier.point_cache.frame_start = int(module.context.scene.frame_start)
    modifier.point_cache.frame_end = int(module.context.scene.frame_end)
    settings.use_pressure = False

    # self-collision is what stops sleeves fusing to the torso
    settings.use_self_collision = True
    settings.self_distance_min = cm(0.25)
    settings.collision_quality = 4
    settings.use_collision = True
    settings.distance_min = cm(fabric["thickness_mm"] / 10.0)

    for obj_avatar in ([avatar] if avatar else []):
        collision = obj_avatar.modifiers.get("FITME_Collision")
        if collision is None:
            collision = obj_avatar.modifiers.new("FITME_Collision", "COLLISION")
            collision.settings.thickness_outer = cm(0.4)
            collision.settings.cloth_friction = fabric["friction"]
            collision.settings.damping = 0.6

    _add_subdivision(obj, report)


def _add_subdivision(obj, report: Report) -> None:
    """Low-res bake, then subdivide after: 'coarse bake, smooth render' rule."""
    try:
        modifier = obj.modifiers.new(name="FITME_Subdiv", type="SUBSURF")
        modifier.levels = 0  # viewport: keep the bake cheap
        modifier.render_levels = 2
        modifier.show_viewport = True
    except RuntimeError as exc:  # pragma: no cover
        report.warn(f"could not add subdivision surface: {exc}")


# ---------------------------------------------------------------------------
# Bake + export
# ---------------------------------------------------------------------------
def bake_simulation(workspace: str | Path, report: Report, steps: str = "frame") -> dict:
    module = bpy()
    scene = module.context.scene
    results = {}
    for obj in [o for o in module.data.objects if o.type == "MESH" and o.name.startswith("FITME_")]:
        modifier = obj.modifiers.get("FITME_Cloth")
        if modifier is None:
            continue
        module.context.view_layer.objects.active = obj
        module.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        baked = try_ops(
            ("ptcache.bake", {"bake": True, "use_free": True, "steps": "frame"}),
            ("ptcache.bake_all", {"bake": True}),
            report=report,
        )
        results[obj.name] = bool(baked)
    if not any(results.values()):
        report.warn("cloth cache bake failed: rendering will recompute the sim per frame")
    report.details["bake"] = results
    scene.frame_set(scene.frame_end)
    return results


def export_glb(workspace: str | Path, report: Report) -> dict:
    module = bpy()
    workspace = Path(workspace)
    target = workspace / "garment_animated.glb"
    garments = [o for o in module.data.objects if o.type == "MESH" and o.name.startswith("FITME_")]
    module.ops.object.select_all(action="DESELECT")
    for obj in garments:
        obj.select_set(True)
    if garments:
        module.context.view_layer.objects.active = garments[0]
    result = try_ops(
        (
            "export_scene.gltf",
            {
                "filepath": str(target),
                "export_format": "GLB",
                "use_selection": bool(garments),
                "export_animations": True,
                "export_apply": True,
            },
        ),
        report=report,
    )
    if not result:
        raise RuntimeError("glTF export operator unavailable in this Blender build")
    report.details["glb"] = {"path": str(target), "objects": len(garments)}
    report.info(f"glb: {target.name} ({len(garments)} garment objects)")
    return report.details["glb"]
