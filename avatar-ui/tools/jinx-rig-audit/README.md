# XP Jinx Rig — audit, readiness & reconstruction plan

Source kit (Drive `3d-models/Jinx Character Rig Blender/`):
`XP_Jinx_Rig.blend` (278.9 MB, 2024-12-05) + Rigify UI scripts for Blender
3.6x and 4.0x. The aim: judge honestly whether this rig can drive a
real-time conversational avatar (idle, emotion, lip-sync) in Edna's web
engine, and rebuild cleanly from it if it can.

**Status: audit complete (2026-12-30, Blender 4.0.2, real run —
`audit-report.json`, status `ok`, 0 section errors).** Headlines:

- **Two armatures:** `XP_Jinx_Rig` (1,115 bones, 281 deform) + a leftover
  Rigify `metarig` template (174 bones) that must be excluded from export.
- **Body rig: complete.** Clean DEF spine chain (7 segments), full limb
  chains with twist segments, fingers + palm bones, 8 IK constraints with
  pole targets, working `IK_FK`/`IK_Stretch`/`IK_parent`/`pole_*` switches,
  **0 broken drivers, 0 broken constraints**.
- **Face rig: complete but purely bone-driven.** Full Rigify facial set
  (brow B/T rows, lids, lips, jaw/jaw_master/chin, 3-segment tongue,
  nose/cheek/forehead/temple, eye + iris + eye_master). Shape keys are
  almost empty: only `Eye_Size` (eyes) and one unexplained `Key 1` (Head,
  currently at value 1.0) — **0 ARKit matches, 0 viseme matches**. So
  lip-sync/emotion go through the viseme-bake branch below.
- **Meshes: light.** 14 real character meshes (the rest of the 280 objects
  are Rigify widget shapes), **36,798 tris total** (Head 22,381; Hair
  7,332) — lighter than the current 101k-tri web rig, no decimation forced.
  5 of 6 materials are Principled-based; one eye material
  (`F_MED_UproarBraids_Head.002`, additive emissive) is glTF-risky and will
  lose its glow (acceptable, or author a Principled replacement later).
  Textures: 30 images whose paths point at the author's machine — whether
  they are packed in the blend is confirmed by `probe_rig_details.py`.
- **Actions:** no body/idle/gesture clips. Only 4 `xpShape_*` pose actions
  (lip up/lower, Punch, Two_Fingers — the last two use `Finger_Shapes`
  bones): hand-shape bonuses, not a pose library.
- **Export gotcha solved in `export_jinx_glb.py`:** Rigify parents face/
  arm/leg DEF bones under ORG control chains, so a deform-only export would
  orphan those joints (rotating `head` wouldn't carry the face). The
  exporter now *flattens* DEF parenting onto DEF counterparts
  (ORG-spine.006 → DEF-spine.006…) with rest-position verification, selects
  only the 14 real meshes, excludes the metarig, and renames `Head`→`face`
  (the mesh name `AvatarRig.ts` requires morphs on).

## Run the audit (your machine, ~1 minute)

```bash
sudo apt install blender            # Ubuntu 24.04 -> Blender 4.0.x
cp XP_Jinx_Rig.blend XP_Jinx_Rig_COPY.blend   # NEVER touch the original

# Option A — from the repository root:
blender --background /path/to/XP_Jinx_Rig_COPY.blend \
    --python avatar-ui/tools/jinx-rig-audit/audit_blender_rig.py -- \
    --out audit-report.json --ui-script /path/to/XP_Jinx_rig_ui_blender_4.0x.py

# Option B — from the folder containing the .blend + UI script
# (e.g. avatar-ui/tools/JinxRigBlender):
blender --background XP_Jinx_Rig_COPY.blend \
    --python ../jinx-rig-audit/audit_blender_rig.py -- \
    --out audit-report.json --ui-script XP_Jinx_rig_ui_blender_4.0x.py
```

Note: `--python avatar-ui/tools/...` only works from the repo root. If your
prompt already ends in `.../Edna/avatar-ui`, that path doubles to
`avatar-ui/avatar-ui/...` and Blender reports "could not be opened" — use
Option B (or absolute paths) instead. A `Detected N dependency cycles`
line on load is Blender/depsgraph noise from the rig's own
constraints/drivers, printed before the audit runs; it is non-fatal as
long as `audit-report.json` is written. (Observed on Blender 4.0.2: all 78
cycles are in the secondary spline chains — `Shoes_Cloth_CTRL.*`,
`Hair_CTRL.*`, `FWD_Hair_*` — where each segment Damped-Tracks the next
while bone parenting runs back the other way. Core body/face chains were
not among them. Blender evaluates these with cycle-breaking; they do not
affect a rest-pose GLB export.) Also note the load message "scripts
disabled … skipping 'XP_Jinx_rig_ui_blender_3.6x.py'": the blend embeds the
3.6x UI script as a text block that won't auto-run with trusted scripts
off — for GUI panel use on Blender 4.x, run the provided 4.0x file manually
(the audit does not need the panel).

Alternative without a Blender binary (Python 3.11 venv for bpy 4.1,
3.12 for bpy ≥ 4.2): `pip install bpy && python audit_blender_rig.py XP_Jinx_Rig_COPY.blend --out audit-report.json --ui-script XP_Jinx_rig_ui_blender_4.0x.py`.
The script never saves the blend. It emits JSON: versions, bone
collections, every bone + constraints (IK/pole/broken targets), FK/IK
switch custom-properties, drivers (incl. broken), facial-bone candidates,
shape keys checked against ARKit-canonical and Oculus/Blair viseme name
sets, triangle counts, materials with glTF-risk shader nodes, modifiers,
actions/NLA, hair-curve objects, linked libraries, and a cross-check of
every collection/bone name the UI script references.

## Readiness scoreboard (real audit, 2026-12-30)

| Capability | Verdict | Evidence |
|---|---|---|
| Conversational idle (breathing, weight shift, nods, auto-blink) | **READY via mapping** | Complete FK DEF body + engine's procedural idle/blink/saccades. No idle clip in blend, none needed. |
| Pose library (wave, point, explain, crossed arms, think…) | **NEEDS AUTHORING** | Zero body actions in blend (only `xpShape_Punch`/`Two_Fingers` hand shapes). Poses are authored in Blender (Rigify snap/IK-FK bake) then exported as FK joint presets; engine gesture layer already consumes named joint presets. |
| Facial emotion presets (neutral/happy/smirk/curious/surprised/serious/angry/sad) | **NEEDS AUTHORING (scripted v1 ready)** | Full facial bone rig, zero emotion shapes. `bake_face_presets.py` authors 7 emotion presets on control bones and bakes to shape keys; offsets are first-pass and calibrated against its contact renders. |
| Accurate lip-sync | **NEEDS AUTHORING (scripted v1 ready)** | Bone-only face ⇒ viseme-bake branch: script bakes `jawOpen` + 14 Oculus-style visemes (+required `eyeBlinkL/R`, `mouthSmileL`, `mouthFunnel`, `mouthPucker`, `mouthRollLower`, `browInnerUp`) to shape keys on all moving head-region meshes (incl. teeth/tongue, so the jaw doesn't detach). Phoneme→viseme timing stays in `lipsync.ts`. |
| Real-time web export (.glb) | ✅ **DONE — CONTRACT OK** | `jinx-xp-full.glb` (26.4 MB, 36,797 tris, 13 meshes, 281 joints, 15 embedded images, no Draco). Mapping validated (62 sources, all deform); DEF-flatten drift 0.00 mm; textures packed by exporter. Remaining: preset calibration from contact renders (step 3 loop) + in-browser test (step 6). |
| Headless Blender render (.mp4) | **READY (fallback)** | Unchanged. |

Effort from here (focused days): probe + first export/inspect **0.5–1d**;
viseme/emotion bake calibration from contact renders **2–5d** (the main
unknown — blind offsets converging usually takes 2–3 render rounds);
pose library authoring **2–4d**; GLB integration behind a flag + parity
checks **1–2d**. Realistic total to conversational parity: **~1–2 weeks**.
The upside vs. the old rig: a considerably better face rig and a third of
the triangles.

## Architecture (when the audit lands)

Keep Edna's existing layered engine (`src/core/engine.ts`: posture → idle →
emotion → conversation → gesture → gaze → face → speech) — it already
implements the layering the brief asks for, with no layer overwriting
another. The XP rig feeds it as a new GLB tier set, not a new engine:

1. **Base/Posture layer** — XP root/pelvis/spine FK (baked from Rigify
   snap poses; IK is a Blender-side authoring aid, exported rig is FK).
2. **Idle layer** — procedural TS idle (breathing, drift, blink 2.5–5 s
   randomised, saccades, look-aways) unchanged, retargeted by bone map.
3. **Gesture layer** — named poses baked in Blender via Rigify snap/bake,
   exported as GLB animations *or* (simpler, matches current engine)
   re-authored as joint-space presets from the bake. Braid secondary
   motion stays TS Verlet physics (XP cloth/hair bones, if any, are
   checked by the audit; GLB hair bones export as normal bones).
4. **Gaze layer** — eye bones look at camera (existing), head follows;
   map XP eye_R/eye_L equivalents via `bone-mapping.json`.
5. **Emotion layer** — presets (neutral/happy/sad/excited/angry/confused/
   laughing today; smirk/curious/surprised/serious are additions) mapped
   to face bones and/or shape keys per audit outcome.
6. **Speech layer** — visemes → jaw + lip shapes with attack/release
   easing and bilabial closure hold (already in `lipsync.ts`); audio-energy
   head/brow emphasis peaks reuse the conversation layer.

### Lip-sync: two honest branches

**Audit outcome: the bone-to-viseme bake branch applies** (0 ARKit/viseme
shape keys; complete facial bone rig). Implemented as
`bake_face_presets.py` — see Build plan step 3.

- **Direct shape-key path** (audit finds ARKit/Oculus shapes): map phoneme
  timelines (Rhubarb/Whisper+MFA) onto shape-key weights 1:1, jaw coupled
  via `jawOpen`, export morphs with `export_jinx_glb.py`. Fastest.
- **Bone-to-viseme bake** (bone-only face): author canonical viseme poses
  (Rest, A/I, E, O, U, MBP, FV, L/TH, WQ, SH/CH) on XP facial bones in
  Blender, bake each to a shape key on the face mesh, then treat as (a).
- Either way the GLB must end with the morphs `AvatarRig.ts` requires
  (`jawOpen, eyeBlinkL/R, mouthSmileL, mouthFunnel, mouthPucker,
  mouthRollLower, browInnerUp`) — the exporter warns by name when missing.

### Deterministic command contract

One JSON object per utterance/gesture beat, translated by an adapter into
the existing protocol-v1/session events (no ad-hoc `bpy` calls at runtime):

```json
{
  "emotion": "happy",
  "gesture_pose": "explain",
  "gaze_target": "camera",
  "audio_path": "segment-3.wav",
  "lip_sync_visemes": [{ "t": 0.00, "name": "sil" }, { "t": 0.12, "name": "aa" }],
  "duration_sec": 2.4
}
```

`emotion` → engine emotion preset; `gesture_pose` → gesture preset name
(wave/point/explain…); `gaze_target` → `"camera"` or `{x,y,z}` world point;
`lip_sync_visemes` → speech segment viseme timeline (engine smooths and
couples jaw); `duration_sec` → beat length for hold/return blending.

## Build plan (gated — audit done, steps renumbered)

1. ✅ **Audit** — done 2026-12-30 (`audit-report.json`, `ok`). Branch decided:
   **bone-to-viseme bake** (0 ARKit/viseme shape keys; full facial bone rig).
2. **Probe** (2 min, optional but recommended before baking):
   `blender --background <COPY>.blend --python ../jinx-rig-audit/probe_rig_details.py -- --out probe-report.json`
   — confirms spine-segment heights, facing axis, texture packing, and what
   the `xpShape_*` actions animate. Push `probe-report.json` back if any
   value looks off (esp. `images_packed_count` and `def_spine_chain`).
3. **Bake the face** (creates `<COPY>_BAKED.blend` + `bake-report.json` +
   optional contact renders; input blend never overwritten):
   ```bash
   blender --background XP_Jinx_Rig_COPY.blend \
       --python ../jinx-rig-audit/bake_face_presets.py -- \
       --render-dir face-renders --bake-actions
   ```
   Inspect `face-renders/*.png`; adjust the `PRESETS` table in the script
   and re-run until mouth/brow shapes read correctly. (v1 is a first pass —
   lips/brows are blind-authored offsets by design; the renders are the
   calibration loop.) Note the bake zeroes the pre-existing `Key 1` keys —
   check the neutral render against the GUI rest pose.
4. ✅ **Export** — done 2026-12-30 from `XP_Jinx_Rig_COPY_BAKED.blend`:
   26.4 MB, 36,797 tris, 13 meshes, 281 joints, 15 images; `face` mesh (both
   node and mesh name) carries all 8 required morphs + bake extras (35);
   validator `CONTRACT: OK`. Notes: export must use the applied-modifier
   path (`--apply-modifiers`, default on) or Blender 4.0's glTF exporter
   drops the morph-bearing Head mesh; squatter control bones
   (`root/chest/neck/head`) are auto-renamed `__CTRL_*`. Re-export command:
   ```bash
   blender --background XP_Jinx_Rig_COPY_BAKED.blend \
       --python ../jinx-rig-audit/export_jinx_glb.py -- \
       --mapping ../jinx-rig-audit/bone-mapping.json --out jinx-xp-full.glb
   ```
   Sanity-open the GLB in a viewer (or Blender-import it): rest pose intact,
   face mesh named `face` with morphs, braids hanging, ~37k tris. Then run
   the pure-python contract check (no Blender needed) and push its output
   (or the GLB) back for verification:
   `python3 ../jinx-rig-audit/validate_glb.py jinx-xp-full.glb`
   (Expect: images ≥ 1 only if textures are packed — confirmed in the done run: 15 embedded.)
   Hundreds of `invalid driver … bbone_easein/out` warnings during export
   mean the Rigify add-on is disabled in your Blender preferences; enable it
   (Preferences → Add-ons → Rigify) to silence them and to use the rig UI
   panel. They do not affect the rest-pose GLB, but face-bake results should
   be sanity-checked against the contact renders.)
   (For a quick *body-only* inspection you can export the unbaked copy the
   same way — it will warn about missing morphs, which is expected pre-bake.)
5. **Tiers (optional now):** 36,798 tris already fits a single web tier;
   texture memory (2048² sets) will dominate GLB size. Decimate/resize only
   if the load test on low-end hardware demands it.
6. **Integrate behind a flag** — code done: `?xp` URL param (or
   `VITE_XP_MODEL=1`) swaps all tiers to `models/jinx-xp-full.glb` in
   `AvatarRig.ts`; `Stage3D` falls back to the legacy tier if the file is
   missing. Remaining: copy the GLB to `avatar-ui/public/models/`, commit
   it, then load-test in-browser with `?xp` (check blink/jaw morphs, braid
   physics, proportions vs legacy). Current `jinx-*.glb` stays the default.
7. **Lip-sync parity check**: play a known viseme timeline, compare mouth
   shapes against the Blender contact renders; tune presets/jaw coupling.
8. **Pose library**: author wave/point/explain/think/… as FK poses in
   Blender (Rigify snap + IK/FK bake), export joint presets for the engine's
   gesture layer. The blend's Punch/Two_Fingers hand shapes (baked as
   `act_*` keys via `--bake-actions`) are a starting point for hand poses.

Safety rules: work only on copies of the blend; scripts never save it;
commit only the audit/export code + resulting GLBs (never the 279 MB
source), and keep the current rigged GLB until step 6 passes.
