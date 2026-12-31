#!/usr/bin/env python3
"""Export the XP Jinx rig (a COPY of the .blend) to a web-ready GLB.

Run in Blender 4.x on the machine that has the file:
  cp XP_Jinx_Rig.blend XP_Jinx_Rig_COPY.blend
  # 1) run audit_blender_rig.py, then fill bone-mapping.json from its bone list
  blender --background XP_Jinx_Rig_COPY.blend --python export_jinx_glb.py -- \
      --mapping bone-mapping.json --out jinx-xp-full.glb

Or with pip bpy:  python export_jinx_glb.py XP_Jinx_Rig_COPY.blend --mapping ... --out ...

The original .blend is NEVER saved/modified by this script. Work happens in
memory: bones/shape keys are renamed to the canonical names the web engine
requires (`bone-mapping.json`: canonical -> XP source name), then the
selection is exported as binary glTF with morph targets. Afterwards validate
triangle/material counts printed by --audit in audit-report.json; decimate
tiers (high/medium/low) as a manual Blender step per README, or accept the
single full-res export for a first integration test behind a config flag
(keeping the current GLB as fallback is strongly recommended).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Mirror of avatar-ui/src/render/AvatarRig.ts REQUIRED_BONES / REQUIRED_MORPHS.
REQUIRED_BONES = ["root", "pelvis", "spine", "chest", "neck", "head",
                  "upperarm_R", "upperarm_L", "forearm_R", "forearm_L", "wrist_R", "wrist_L",
                  "thigh_R", "thigh_L", "shin_R", "shin_L", "ankle_R", "ankle_L",
                  "eye_R", "eye_L", "braid_R_01", "braid_L_01"]
REQUIRED_MORPHS = ["jawOpen", "eyeBlinkL", "eyeBlinkR", "mouthSmileL",
                   "mouthFunnel", "mouthPucker", "mouthRollLower", "browInnerUp"]


def flatten_def_hierarchy(bpy, arm) -> None:
    """Reparent DEF bones that have no DEF ancestor onto their DEF counterpart.

    Why: Rigify parents face/arm/leg DEF bones under ORG/MCH/FK control chains
    (e.g. DEF-forehead.L <- ORG-face <- ORG-spine.006 <- spine_fk…), NOT under
    the DEF spine chain. A deform-only glTF export would leave those joints
    orphaned at the top level, so rotating the exported `head`/`chest` bones
    would not carry the face/arms. The standard fix (what Rigify itself does
    conceptually) is to parent each orphan DEF bone to the DEF version of its
    nearest ORG ancestor (ORG-spine.006 -> DEF-spine.006, ORG-shoulder.L ->
    DEF-shoulder.L, ORG-spine -> DEF-spine…). Rest positions are preserved via
    EditBone.matrix and verified afterwards; any drift > 1 mm aborts loudly.
    Runs in-memory on the loaded COPY only — nothing is saved back.
    """
    def is_descendant(child_name: str, ancestor_name: str, parent_of: dict) -> bool:
        cur = parent_of.get(child_name)
        seen = set()
        while cur and cur not in seen:
            if cur == ancestor_name:
                return True
            seen.add(cur)
            cur = parent_of.get(cur)
        return False

    for o in bpy.data.objects:
        try:
            o.select_set(False)
        except Exception:
            pass
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        ebones = arm.data.edit_bones
        deform = {b.name for b in arm.data.bones if b.use_deform}
        parent_of = {b.name: (b.parent.name if b.parent else None) for b in ebones}
        rest_heads = {b.name: b.head.copy() for b in ebones}
        moved = []
        for eb in list(ebones):
            if eb.name not in deform:
                continue
            # Already has a DEF ancestor (by bone parenting)? Nothing to do.
            anc, seen, has_def_ancestor = eb.parent, set(), False
            while anc and anc.name not in seen:
                seen.add(anc.name)
                if anc.name in deform:
                    has_def_ancestor = True
                    break
                anc = anc.parent
            if has_def_ancestor:
                continue
            # Find nearest ORG ancestor with a DEF counterpart.
            anc, seen, target = eb.parent, set(), None
            while anc and anc.name not in seen:
                seen.add(anc.name)
                cand = "DEF-" + (anc.name[4:] if anc.name.startswith("ORG-") else anc.name)
                if (cand in deform and cand != eb.name
                        and not is_descendant(cand, eb.name, parent_of)):
                    target = cand
                    break
                anc = anc.parent
            if not target:
                print(f"[export] flatten: WARNING no DEF counterpart found for {eb.name} — left as-is")
                continue
            mw = eb.matrix.copy()
            eb.parent = ebones[target]
            eb.matrix = mw  # restores armature-space placement under the new parent
            parent_of[eb.name] = target
            moved.append((eb.name, target))
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    # Verify rest pose survived the reparenting (heads must not move).
    worst, worst_name = 0.0, None
    for name, old_head in rest_heads.items():
        new_head = arm.data.bones[name].head_local
        d = (new_head - old_head).length
        if d > worst:
            worst, worst_name = d, name
    print(f"[export] flatten: reparented {len(moved)} DEF bones onto DEF counterparts; "
          f"max rest-head drift {worst * 1000:.2f} mm ({worst_name})")
    if worst > 0.001:
        print("[export] ERROR: flatten moved rest positions — export would be corrupt. "
              "Re-run with --no-flatten-def to inspect the unflattened hierarchy instead.")
        raise SystemExit(3)
    for src, dst in moved[:12]:
        print(f"[export]   {src} -> parent {dst}")
    if len(moved) > 12:
        print(f"[export]   …and {len(moved) - 12} more")


def rename_two_phase(rename: dict[str, str], apply_name, exists, label: str) -> list[str]:
    """Rename via temp names so swaps (L<->R mistakes) can't collide."""
    missing = []
    found = 0
    for canon, src in rename.items():
        if not src or not exists(src):
            missing.append(canon)
    for canon, src in rename.items():
        if src and exists(src):
            apply_name(src, f"__xp_tmp_{canon}")
            found += 1
    for canon, src in rename.items():
        if src and exists(f"__xp_tmp_{canon}"):
            apply_name(f"__xp_tmp_{canon}", canon)
    print(f"[export] {label}: renamed {found}/{len(rename)}"
          f"{' NOT FOUND: ' + ', '.join(missing) if missing else ''}")
    return missing


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("blend", nargs="?", default=None, help="path to a COPY of the .blend (pip-bpy mode)")
    ap.add_argument("--mapping", required=True, help="bone-mapping.json (canonical -> XP source name)")
    ap.add_argument("--out", default="jinx-xp-full.glb")
    ap.add_argument("--flatten-def", action=argparse.BooleanOptionalAction, default=True,
                    help="reparent orphan DEF bones onto DEF counterparts before export (default on)")
    ap.add_argument("--apply-modifiers", action=argparse.BooleanOptionalAction, default=True,
                    help="export with modifiers applied (default on: works around the 4.0 glTF "
                         "'Array length mismatch' morph bug that drops the Head mesh)")
    ap.add_argument("--triangulate", action=argparse.BooleanOptionalAction, default=False,
                    help="add a Triangulate modifier to export meshes before applying (fallback)")
    # Blender binary mode: only parse args after `--` (see audit_blender_rig.py).
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = ap.parse_args(argv)

    try:
        import bpy  # noqa: PLC0415
    except ImportError:
        print("error: bpy not available. Run inside Blender 4.x "
              "(`blender --background <copy>.blend --python export_jinx_glb.py -- ...`) "
              "or `pip install bpy` in a py3.11/3.12 venv.", file=sys.stderr)
        return 2

    if args.blend:
        bpy.ops.wm.open_mainfile(filepath=str(Path(args.blend).expanduser().resolve()))

    mapping = json.loads(Path(args.mapping).read_text())
    armatures = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not armatures:
        print("error: no armature in blend — nothing to export", file=sys.stderr)
        return 1
    # The blend ships TWO armatures: the generated XP_Jinx_Rig and the leftover
    # Rigify `metarig` template (174 deform bones). Always export XP_Jinx_Rig
    # by name; fall back to the first armature only if it is absent.
    arm = next((o for o in armatures if o.name == "XP_Jinx_Rig"), armatures[0])
    print(f"[export] armature: {arm.name} ({len(arm.data.bones)} bones)")
    if len(armatures) > 1:
        print(f"[export] NOTE {len(armatures)} armatures present "
              f"({[o.name for o in armatures]}); exporting {arm.name} only — "
              "the rest (e.g. the Rigify metarig) are excluded from selection.")

    if args.flatten_def:
        flatten_def_hierarchy(bpy, arm)

    # Canonical-name squatters: the generated rig still contains CONTROL bones
    # literally named root/chest/neck/head. Renaming DEF-spine* onto those
    # names collides — Blender silently suffixes the new bone (.001) and the
    # canonical joint disappears from the deform-only GLB (observed in
    # validation: root/chest/neck/head missing, pelvis/spine fine). Move any
    # squatter that is not itself a mapping source out of the way first.
    bone_map = mapping.get("bones", {})
    sources = set(bone_map.values())
    for canon in bone_map:
        squatter = arm.data.bones.get(canon)
        if squatter is not None and canon not in sources:
            print(f"[export] squatter control bone '{canon}' -> '__CTRL_{canon}' (canonical name reserved)")
            squatter.name = f"__CTRL_{canon}"

    rename_two_phase(
        bone_map,
        lambda old, new: setattr(arm.data.bones[old], "name", new),
        lambda name: name in arm.data.bones,
        "bones",
    )

    # Shape keys: rename on every mesh that has them (usually head/face).
    morph_map = mapping.get("shape_keys", {})
    for obj in bpy.data.objects:
        if obj.type != "MESH" or not obj.data.shape_keys:
            continue
        kb = obj.data.shape_keys.key_blocks
        rename_two_phase(
            morph_map,
            lambda old, new, kb=kb: setattr(kb[old], "name", new),
            lambda name, kb=kb: name in kb,
            f"shape_keys[{obj.name}]",
        )

    # Check against DEFORM bones only: a same-named control bone must not be
    # able to mask a missing canonical joint (the head.001 collision above).
    deform_names = {b.name for b in arm.data.bones if b.use_deform}
    missing_bones = [b for b in REQUIRED_BONES if b not in deform_names]
    # AvatarRig.ts reads required morphs from the mesh object named 'face'
    # (the Head object, renamed above during selection setup — which happens
    # after this check, hence the jawOpen fallback for the warning text).
    face = (next((o for o in bpy.data.objects if o.name == "face" and o.data.shape_keys), None)
            or next((o for o in bpy.data.objects if o.type == "MESH" and o.data.shape_keys
                     and "jawOpen" in o.data.shape_keys.key_blocks), None))
    morph_names = set(face.data.shape_keys.key_blocks.keys()) if face else set()
    missing_morphs = [m for m in REQUIRED_MORPHS if m not in morph_names]
    if missing_bones:
        print(f"[export] WARNING missing canonical bones after mapping: {missing_bones}")
    if missing_morphs:
        print(f"[export] WARNING missing canonical morphs on face mesh: {missing_morphs} "
              "(if the XP rig is bone-driven only, author the Viseme Bake (README Step 3) "
              "and map those pose shapes here instead)")
    if missing_bones or missing_morphs:
        print("[export] AvatarRig.ts will REJECT this GLB until the mapping/authoring is complete. "
              "Exporting anyway for inspection in a viewer.")

    # --- decide the export set -------------------------------------------
    # The blend holds ~280 mesh objects: 14 real character meshes plus ~260
    # Rigify widget shapes (WGT-*), helper circles/cubes and prop shapes.
    # Export only meshes skinned to / parented under the XP armature with
    # real geometry; everything else is excluded and logged.
    export_meshes, skipped_meshes = [], []
    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        reason = None
        if obj.name.startswith(("WGT-", "Circle", "Cube")):
            reason = "Rigify widget/helper geometry"
        elif obj.name.startswith("Gun"):
            # Prop gun binds at the world origin in rest pose (weighted to the
            # non-DEF Gun_Parent_Bone): it renders lying on the floor in every
            # pose. Pose/bind it onto the back/hip in Blender to re-enable.
            reason = "prop gun (rest-bind at origin; pose onto back in Blender to enable)"
        elif obj.parent != arm and not any(
                md.type == "ARMATURE" and getattr(md, "object", None) == arm
                for md in obj.modifiers):
            reason = "not parented to / skinned by the XP armature"
        else:
            try:
                obj.data.calc_loop_triangles()
                if not obj.data.loop_triangles:
                    reason = "zero triangles"
            except Exception:
                reason = "could not count triangles"
        (skipped_meshes if reason else export_meshes).append((obj, reason))
    print(f"[export] meshes: exporting {len(export_meshes)}, "
          f"excluding {len(skipped_meshes)} (widgets/helpers/other armatures)")
    for obj, reason in skipped_meshes[:8]:
        print(f"[export]   excluded {obj.name} ({reason})")
    if len(skipped_meshes) > 8:
        print(f"[export]   …and {len(skipped_meshes) - 8} more excluded meshes")

    # AvatarRig.ts looks up required morphs on the mesh named 'face'. The glTF
    # NODE name comes from the Blender object, but the glTF MESH name (meshes[].name)
    # comes from the mesh DATA block — and three.js names each primitive child Mesh
    # from meshes[].name. jinx-full.glb has BOTH == 'face'; renaming only the object
    # left meshes[].name = 'Female_Medium_..._Head_LOD0.md.003' and the validator /
    # runtime 'face' lookup failed even though the Head mesh exported fine.
    face_obj = bpy.data.objects.get("Head")
    if face_obj is not None and face_obj in [o for o, _ in export_meshes]:
        face_obj.name = "face"
        # Reserve the 'face' data-block name (a squatter elsewhere would suffix ours).
        for other in bpy.data.meshes:
            if other is not face_obj.data and other.name == "face":
                print(f"[export] squatter mesh data 'face' (users={other.users}) -> 'face__squatter'")
                other.name = "face__squatter"
        if face_obj.data.name != "face":
            print(f"[export] renamed mesh data {face_obj.data.name} -> face (AvatarRig contract)")
            face_obj.data.name = "face"
        print(f"[export] renamed Head -> face (object={face_obj.name!r}, data={face_obj.data.name!r})")

    # Mesh-validity diagnostics + optional triangulate (the Head mesh fails
    # glTF primitive extraction with morphs on the non-applied path in 4.0.2:
    # "Mesh ... is not valid ... Array length mismatch (got 67140, expected
    # more)" -> 0 primitives -> mesh omitted. Exporting applied (below) routes
    # through the evaluated mesh and avoids it; assert that in validation.)
    for obj, _ in export_meshes:
        try:
            is_valid = obj.data.validate()
            print(f"[export]   mesh {obj.name}: validate()={is_valid} "
                  f"verts={len(obj.data.vertices)} tris={len(obj.data.loop_triangles)} "
                  f"shape_keys={len(obj.data.shape_keys.key_blocks) if obj.data.shape_keys else 0}")
        except Exception as exc:
            print(f"[export]   mesh {obj.name}: validate() raised {exc!r}")
        if args.triangulate:
            try:
                md = obj.modifiers.new("xp_triangulate", "TRIANGULATE")
                md.keep_custom_normals = True
            except Exception as exc:
                print(f"[export]   triangulate modifier on {obj.name} failed: {exc!r}")

    # Bake-time shape keys must not leak authoring values into the GLB:
    # every key starts at 0 in the exported file; the runtime drives weights.
    for obj, _ in export_meshes:
        sk = obj.data.shape_keys
        if sk:
            for kb in sk.key_blocks[1:]:
                kb.value = 0.0

    # Guarantee view-layer visibility first: if the meshes live in a
    # collection excluded from the view layer, select_set(True) becomes a
    # silent no-op and the glTF exporter skips them entirely (observed:
    # skeleton-only GLB with 281 joints and 0 meshes). Linking into the
    # master scene collection (which can never be excluded) + unhide fixes it.
    for obj in [arm] + [o for o, _ in export_meshes]:
        try:
            bpy.context.scene.collection.objects.link(obj)
        except Exception:
            pass  # already a member of the master collection
        try:
            obj.hide_set(False)
        except Exception:
            pass
        print(f"[export]   ensure-visible {obj.name}: collections="
              f"{[c.name for c in obj.users_collection]}")

    # Select armature + export meshes. NOTE: no bpy.ops.object.select_all —
    # its poll can fail in --background mode; per-object select_set is safe.
    for obj in bpy.data.objects:
        try:
            obj.select_set(False)
        except Exception:
            pass
    selected = 0
    for obj in [arm] + [o for o, _ in export_meshes]:
        try:
            obj.select_set(True)
            selected += 1
        except Exception as exc:  # hidden/excluded objects can't be selected
            print(f"[export] skipping unselectable {obj.name}: {exc}")
    try:
        bpy.context.view_layer.objects.active = arm
    except Exception as exc:
        print(f"[export] could not set active object (continuing): {exc}")
    verified = [o.name for o in [arm] + [o for o, _ in export_meshes] if o.select_get()]
    print(f"[export] verified selected in view layer: {len(verified)}/{selected} "
          f"(select_set successes={selected})")
    if len(verified) < selected:
        print("[export] WARNING some objects did not actually select (excluded "
              "collection?) — the GLB may be missing meshes. Check the "
              "ensure-visible collection lines above.")

    out_path = Path(args.out).expanduser().resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wanted = {
        "filepath": str(out_path), "export_format": "GLB", "use_selection": True,
        "export_rest_position_armature": True, "export_yup": True,
        # export_apply=True: evaluated-mesh path avoids the 4.0.2 glTF morph
        # primitive bug that omits the Head mesh. Safe here because the export
        # set carries ONLY Armature modifiers, which the exporter never applies
        # (skinning is preserved); --no-apply-modifiers restores the old path.
        "export_apply": args.apply_modifiers, "export_morph": True,
        "export_animations": False, "export_skins": True,
        "export_draco_mesh_compression": False,  # explicit: Ubuntu Blender may lack libdraco
        "export_def_bones": True,  # deform bones only: skip Rigify CTRL/cloth helper bones
    }
    try:
        op_props = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
        kwargs = {k: v for k, v in wanted.items() if k in op_props}
    except Exception as exc:  # introspection unavailable: use long-stable kwargs only
        print(f"[export] operator introspection failed ({exc!r}); using minimal kwargs")
        kwargs = {k: wanted[k] for k in ("filepath", "export_format", "use_selection",
                                         "export_yup", "export_apply", "export_morph",
                                         "export_animations", "export_skins")}
    bpy.ops.export_scene.gltf(**kwargs)
    print(f"[export] selected {selected} objects -> {out_path} ({out_path.stat().st_size/1e6:.1f} MB)")
    print("[export] .blend was NOT saved/modified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
