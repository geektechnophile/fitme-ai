"""Cloth simulation: fitting a garment on a body, and baking it through the walk."""

from __future__ import annotations

import json
import time

import bpy  # isort: skip  (must load first: it provides bmesh and mathutils)
import numpy as np
from scipy.spatial import ConvexHull

from fitme.blender.common import Rig, nearest_weights, new_mesh, positions, reset
from fitme.body.gait import Gait, smooth
from fitme.body.model import Body
from fitme.body.pose import posed, skin, transforms
from fitme.garment.check import Checker, Guard, failed, worst
from fitme.garment.fabrics import PRESETS, effective
from fitme.garment.mesh import Cloth
from fitme.garment.spec import Fabric
from fitme.garment.walk_setup import anchor_weights


GOAL_STIFFNESS = 10.0  # turns pin weights into useful spring strength at garment scale
SKIN_MARGIN = 0.0025  # collision distance of the skin of an adult, metres


def collision_shell(body: Body) -> tuple[np.ndarray, list]:
    """The skin with hands, feet and head replaced by simple hulls.

    Two thirds of the vertices sit in fingers, toes and the face, where cloth never needs them.
    """
    names = np.array(body.bones)[body.weight_idx[np.arange(len(body.vertices)),
                                                 body.weight_val.argmax(1)]]
    parts = {"hand.L": ("wrist.L", "finger.L", "metacarpal.L"), "hand.R": ("wrist.R", "finger.R",
             "metacarpal.R"), "foot.L": ("foot.L", "toe.L"), "foot.R": ("foot.R", "toe.R"),
             "head": ("head", "eye", "neck03")}
    where = np.full(len(names), -1)
    for k, (_, keys) in enumerate(parts.items()):
        for key in keys:
            stem, _, side = key.partition(".")
            hit = np.array([n.startswith(stem) and n.endswith(side) for n in names])
            where[hit] = k
    f = body.faces
    simple = (where[f] >= 0).all(1)
    tris = np.concatenate([f[~simple][:, [0, 1, 2]], f[~simple][:, [0, 2, 3]]])
    for k in range(len(parts)):
        ids = np.flatnonzero(where == k)
        hull = ConvexHull(body.vertices[ids])
        t = ids[hull.simplices]
        a, b, c = (body.vertices[t[:, i]] for i in range(3))
        flip = np.einsum("ij,ij->i", np.cross(b - a, c - a), hull.equations[:, :3]) < 0
        t[flip] = t[flip][:, ::-1]
        tris = np.concatenate([tris, t])
    used, inverse = np.unique(tris, return_inverse=True)
    return used, inverse.reshape(-1, 3)


def gap(body: Body, metres: float) -> float:
    """A collision distance chosen on an adult, made smaller for children.

    The same few millimetres that vanish on an adult would stretch a baby's sleeve by a quarter.
    """
    return metres * float(np.clip(body.stature / 1.6, 0.4, 1.0))


def add_body(body: Body, rig: Rig, sim: dict) -> bpy.types.Object:
    used, tris = collision_shell(body)
    o = new_mesh("body", body.vertices[used], tris)
    rig.attach(o, body.weight_idx[used], body.weight_val[used])
    o.modifiers.new("Collision", "COLLISION")
    c = o.collision
    c.thickness_outer = gap(body, SKIN_MARGIN)
    c.thickness_inner = 0.02
    c.cloth_friction = sim.get("skin_friction", 3.0)
    c.damping = 0.6
    return o


def add_cloth(c: Cloth, fabric: str, body: Body, rig: Rig, colliders: list, sim: dict,
              base: np.ndarray | None = None) -> bpy.types.Object:
    base = c.start if base is None else base
    o = new_mesh(c.name, base, c.faces)
    o.shape_key_add(name="Basis")
    rest = o.shape_key_add(name="Cut")
    rest.data.foreach_set("co", np.asarray(c.rest, np.float32).ravel())
    rest.value = 0.0
    level = np.round(anchor_weights(c) if sim.get("anchor_only") else c.pin, 3)
    idx, val = nearest_weights(body, base)
    if sim.get("anchor_only"):
        val[level == 0] = 0  # free cloth must not inherit full-body skinning
    rig.attach(o, idx, val)
    pin = o.vertex_groups.new(name="pin")
    for w in np.unique(level[level > 0]):
        pin.add(np.flatnonzero(level == w).tolist(), float(w), "REPLACE")
    f = PRESETS[Fabric(fabric)]
    # the walk category's cloth kinematics (owner's 24 Dec spec): scales on the fabric's
    # own dynamics — weighted inertia for the adult male, quick damped settling for the
    # infant — so the garment keeps its character but moves the way the walk moves
    dyn = effective(f, sim.get("profile"))
    m = o.modifiers.new("Cloth", "CLOTH")
    s = m.settings
    s.quality = sim["cloth_substeps"]
    s.mass = dyn["mass"]
    s.tension_stiffness, s.compression_stiffness = dyn["tension"], dyn["compression"]
    s.shear_stiffness, s.bending_stiffness = dyn["shear"], dyn["bending"]
    s.tension_damping = s.compression_damping = s.shear_damping = dyn["damping"]
    s.bending_damping = 0.5 * dyn["air"]
    s.air_damping = sim.get("air", 2.0) * dyn["air"]
    s.vertex_group_mass = "pin"
    s.pin_stiffness = GOAL_STIFFNESS * sim.get("hold", 3.0)
    s.rest_shape_key = rest
    k = m.collision_settings
    k.use_collision = True
    k.collision_quality = sim.get("collision_quality", 2)
    k.distance_min = gap(body, sim["collision_margin"])
    k.impulse_clamp = 0.0
    k.use_self_collision = bool(sim.get("self_collision", False))
    if k.use_self_collision:
        k.self_distance_min = 0.0015
    group = bpy.data.collections.new(f"{c.name} touches")
    for x in colliders:
        group.objects.link(x)
    k.collection = group
    o.modifiers.new("Collision", "COLLISION")
    o.collision.thickness_outer = gap(body, sim["collision_margin"])
    o.collision.thickness_inner = 0.004
    o.collision.cloth_friction = f.friction * sim.get("friction", 0.3)
    m.point_cache.frame_start = 1
    m.point_cache.frame_end = sim["frames"]
    return o


def floor(margin: float) -> bpy.types.Object:
    v = np.array([[-6, -6, 0], [6, -6, 0], [6, 6, 0], [-6, 6, 0]], float)
    o = new_mesh("floor", v, np.array([[0, 1, 2, 3]]), smooth=False)
    o.modifiers.new("Collision", "COLLISION")
    o.collision.thickness_outer = margin
    o.collision.cloth_friction = 4
    return o


def add_breeze(strength: float) -> bpy.types.Object:
    """A mild, continuous directional breeze for open-air stages (the owner's 24 Dec
    spec): loose hems and edges flutter gently the whole walk long. The breeze is a
    distant force pushing across the ramp — measured: Blender's WIND field type never
    reaches the cloth solver in this build, while FORCE does."""
    bpy.ops.object.effector_add(type="FORCE", location=(0.0, 8.0, 1.4))
    breeze = bpy.context.object
    breeze.name = "breeze"
    breeze.field.strength = 30.0 * float(strength)
    breeze.field.noise = 0.5   # never a perfectly steady blow
    return breeze


def fit(body: Body, cloths: list[Cloth], fabrics: list[str], sim: dict, stand: bool = True) -> dict:
    """Let every layer settle on the body, lowering the arms on the way.

    Returns settled positions, the body as it stands, and a quality report per layer.
    """
    t0 = time.time()
    settle, lower, hold = sim.get("settle_frames", 22), 22, 18
    if not stand:
        lower = 0
    frames = settle + lower + hold
    sim = sim | {"frames": frames}
    scene = reset(24)
    rig = Rig(body)
    skin_o = add_body(body, rig, sim)
    ground = floor(0.002)
    objs = []
    for c, fab in zip(cloths, fabrics, strict=True):
        objs.append(add_cloth(c, fab, body, rig, [skin_o, ground, *objs], sim))
    gait = Gait(body, "stand")
    if stand:
        for i in range(0, lower + 1, 2):
            pose, _ = gait.standing(float(smooth(i / lower)))
            rig.key(settle + i, pose)
        rig.key(1, gait.standing(0.0)[0])
        rig.interpolation()
    scene.frame_start, scene.frame_end = 1, frames
    for f in range(1, frames + 1):
        scene.frame_set(f)
    settled = [positions(o) for o in objs]
    pose = gait.standing(1.0)[0] if stand else {}
    standing = posed(body, pose, ground=False)
    check = Checker(cloths, body.faces, body.stature)
    report = [r | {"piece": c.name} for r, c in
              zip(check.measure(settled, standing.vertices), cloths, strict=True)]
    if not any(r["exploded"] for r in report):
        settled = check.tidy(settled, standing.vertices)
    return {"settled": settled, "standing": standing, "report": report,
            "seconds": round(time.time() - t0, 1)}


def swing_check(body: Body, cloths: list[Cloth], fabrics: list[str], sim: dict,
                settled: list[np.ndarray], amount: float = 0.6) -> dict:
    """The walk-swing test (owner, 24 Dec): a fit that is clean standing can still tear
    the moment the walk swings the arms. Pose the body into the walk's swing and settle
    the cloth briefly — seconds here instead of a six-minute doomed bake.

    Returns {"rows": [...], "torn": [piece names], "seconds": ...}."""
    t0 = time.time()
    ramp, hold = 16, 10
    frames = ramp + hold
    sim = sim | {"frames": frames}
    scene = reset(24)
    rig = Rig(body)
    skin_o = add_body(body, rig, sim)
    ground = floor(0.002)
    objs = []
    for c, fab, base in zip(cloths, fabrics, settled, strict=True):
        objs.append(add_cloth(c, fab, body, rig, [skin_o, ground, *objs], sim, base))
    gait = Gait(body, "auto", 24)   # the walk this body will actually do
    for i in range(0, ramp + 1, 2):
        pose, _ = gait.pose(0.0, amount * float(smooth(i / ramp)))
        rig.key(1 + i, pose)
    pose_end, root_end = gait.pose(0.0, amount)
    rig.key(frames, pose_end, root_end)
    rig.interpolation()
    scene.frame_start, scene.frame_end = 1, frames
    for f in range(1, frames + 1):
        scene.frame_set(f)
    now = [positions(o) for o in objs]
    q, p = transforms(body, pose_end, root_end)
    swing_body = skin(body, q, p)
    checker = Checker(cloths, body.faces, body.stature)
    rows = [r | {"piece": c.name} for r, c in
            zip(checker.measure(now, swing_body), cloths, strict=True)]
    from fitme.garment.check import torn_pieces

    return {"rows": rows, "torn": torn_pieces(rows), "seconds": round(time.time() - t0, 1)}


def _measured(r: list[dict], c: Cloth, broke: bool) -> dict:
    """The worst of the measured frames — or, when the sim stopped before a single
    recorded frame was measured (an explosion during the ramp, or the clock running
    out first), an honest unmeasured verdict instead of a crash in worst()."""
    if r:
        return worst(r)
    return dict(failed(len(c.rest))) | {"exploded": bool(broke), "measured": False}


def bake(body: Body, cloths: list[Cloth], fabrics: list[str], settled: list[np.ndarray], gait: Gait,
         sim: dict, seconds: float, out_dir, progress=None,
         deadline: float | None = None) -> dict:
    """Simulate the whole walk once and stream every frame to disk.

    `body` must be the standing body the garments were settled on. The first frames bring the walk
    up to speed and are not recorded.
    """
    t0 = time.time()
    fps = gait.fps
    preroll = 36  # held starting pose; the standing body is not an imported Mixamo A-pose
    ramp = int(round((gait.frames + gait.frames // 2) * float(sim.get("ramp_scale", 1.0))))
    # A procedural walk repeats, so one clean cycle runs before recording starts. A measured
    # reference walk does not repeat: recording starts at its first step, with only the warm-up.
    one_cycle = 0 if getattr(gait, "measured", False) else gait.frames
    motion_lead = ramp + one_cycle
    lead = preroll + motion_lead
    keep = int(round(seconds * fps))
    frames = lead + keep
    # the recorded window in gait time: an ending (the pivot turn, the final pause)
    # plays inside its last seconds, so the cloth reacts to it for real
    gait.clip = (motion_lead / fps, (motion_lead + keep - 1) / fps)
    sim = sim | {"frames": frames, "anchor_only": True, "self_collision": True}
    scene = reset(fps)
    rig = Rig(body)
    skin_o = add_body(body, rig, sim | {"skin_friction": 2.0 if fabrics and all(f == "silk" for f in fabrics) else 10.0})
    ground = floor(0.002)
    if float(sim.get("breeze", 0.0) or 0.0) > 0:
        add_breeze(float(sim["breeze"]))  # the stage's open-air wind on the cloth
    objs = []
    for c, fab, base in zip(cloths, fabrics, settled, strict=True):
        objs.append(add_cloth(c, fab, body, rig, [skin_o, ground, *objs], sim, base))
    rig.key(1, *gait.pose(0.0, 0.0))
    rig.key(preroll + 1, *gait.pose(0.0, 0.0))
    for f in range(preroll + 2, frames + 1):
        amount = float(smooth((f - preroll - 1) / ramp))
        rig.key(f, *gait.pose((f - preroll - 1) / fps, amount))
    rig.interpolation()
    out_dir.mkdir(parents=True, exist_ok=True)
    files = [np.lib.format.open_memmap(out_dir / f"cloth_{i:02d}.npy", "w+", np.float32,
                                       (keep, len(c.rest), 3)) for i, c in enumerate(cloths)]
    checker = Checker(cloths, body.faces, body.stature)
    guards = [Guard(c, v, body) for c, v in zip(cloths, settled, strict=True)]
    seen: list[list[dict]] = [[] for _ in cloths]
    broken = False
    timed_out = False
    torn_early = False
    stopped_at = 0
    torn_history: list[list[str]] = []
    clipping = []
    scene.frame_start, scene.frame_end = 1, frames
    check = max(gait.frames // 4, 1)
    for f in range(1, frames + 1):
        if deadline is not None and time.time() > deadline:
            # the job must end predictably: stop mid-walk and say where
            timed_out, stopped_at = True, max(f - lead - 1, 0)
            break
        scene.frame_set(f)
        n = f - lead - 1
        if n < 0:
            # A doomed sim (tight garments blowing up during the ramp) must die in
            # seconds, not after the whole lead-in: sample the cloth every 12 frames.
            if f % 12 == 0:
                early = [positions(o) for o in objs]
                t = max(f - preroll - 1, 0) / fps
                amount = float(smooth(max(f - preroll - 1, 0) / ramp))
                qe, pe = transforms(body, *gait.pose(t, amount))
                if any(r["exploded"] for r in checker.measure(early, skin(body, qe, pe))):
                    broken, stopped_at = True, 0
                    break
            continue
        if n % 24 == 0 or n == keep - 1:
            print("EVENT " + json.dumps({
                "status": "PROGRESS", "stage": "walk_bake",
                "detail": f"baking frame {n + 1} of {keep} — the cloth simulation"}),
                flush=True)
        now = [positions(o) for o in objs]
        q, p = transforms(body, *gait.pose((f - preroll - 1) / fps))
        bv = skin(body, q, p)
        sample_clip = n in {0, gait.frames // 4, gait.frames // 2}
        raw = checker.measure(now, bv) if n % check == 0 or sample_clip else None
        if sample_clip:
            clipping.append({"frame": n + 1, "pieces": [
                {"piece": c.name, "penetration_count": int(r["penetration_count"]),
                 "pinched_count": int(r["pinched_count"])}
                for c, r in zip(cloths, raw, strict=True)]})
        if raw and any(r["exploded"] for r in raw):
            for i, r in enumerate(raw):
                seen[i].append(r | {"escaped": 0})
            broken, stopped_at = True, n
            break
        cleaned = checker.tidy(now, bv)
        if raw is not None:
            # The cached/rendered frame is the tidied mesh, not the raw solver
            # mesh. Check both so cleanup cannot hide or introduce a tear.
            from fitme.garment.check import merge_walk_frame_checks, should_abort_tearing, torn_pieces

            measured = merge_walk_frame_checks(raw, checker.measure(cleaned, bv))
            for i, r in enumerate(measured):
                seen[i].append(r | {"escaped": 0 if r["exploded"] else guards[i].escaped(cleaned[i], p)})
                broken |= r["exploded"]
            if broken:
                stopped_at = n
                break
            # Two consecutive measurements over the limit stop the bake early.
            torn_now = torn_pieces([r | {"piece": c.name}
                                    for r, c in zip(measured, cloths, strict=True)])
            torn_history.append(torn_now)
            if should_abort_tearing(torn_history):
                torn_early, stopped_at = True, n
                print("EVENT " + json.dumps({
                    "status": "PROGRESS", "stage": "walk_bake",
                    "detail": f"the cloth is torn ({', '.join(torn_now)}) — stopping the "
                              f"bake early at frame {n + 1} of {keep}"}), flush=True)
                break
        for i, v in enumerate(cleaned):
            files[i][n] = v
        if progress and n % 24 == 0:
            progress(n / keep)
    for m in files:
        m.flush()
    report = [_measured(r, c, broken) | {"piece": c.name}
              for r, c in zip(seen, cloths, strict=True)]
    diagnostics = {"preroll_frames": preroll, "preroll_pose": "held starting pose (not Mixamo A-pose)",
                   "cache": "fresh scene; sequential evaluation from frame 1",
                   "anchor_only": True, "self_collision": True,
                   "corrected": ["full-garment armature weights and soft pins restricted to anchor seams",
                                 "self collision enabled", "fresh point caches",
                                 "settling hold before walk"],
                   "pieces": [{"piece": c.name, "vertices": len(c.pin),
                               "anchor_vertices": int(np.count_nonzero(anchor_weights(c)))}
                              for c in cloths],
                   "body_friction": float(skin_o.collision.cloth_friction),
                   "body_outer_m": float(skin_o.collision.thickness_outer),
                   "collision_quality": int(sim.get("collision_quality", 2)),
                   "cloth_quality": int(sim["cloth_substeps"]),
                   "clipping": clipping,
                   "clipping_method": "estimated raw vertices more than 2 mm inside body; excludes squeezed vertices"}
    print("EVENT " + json.dumps({"status": "PROGRESS", "stage": "walk_bake",
                                 "detail": "cloth setup diagnostics: " + json.dumps(diagnostics)}), flush=True)
    return {"frames": keep, "first_time": motion_lead / fps, "report": report,
            "setup_diagnostics": diagnostics,
            "complete": not broken and not timed_out and not torn_early,
            "stopped_at": stopped_at, "timed_out": timed_out,
            "torn_early": torn_early,
            "seconds": round(time.time() - t0, 1)}
