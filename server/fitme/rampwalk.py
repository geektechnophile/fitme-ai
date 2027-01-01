"""Ramp walk assets: the stage a walk is filmed on, and the walk types that are reused.

The owner's requirement (23 Dec): a ramp walk is reusable once created. Two things in a
walk job do not depend on the garment and must never be generated again per job:

  * the STAGE — the ramp itself, its lighting and its camera cuts. One default stage is
    built and cached out of the box; more can be created and selected, and every job that
    picks one reuses it instead of generating it.
  * the WALK TYPE — the sex- and age-appropriate walk itself (the biomechanics of
    `fitme.body.gait`). Each type is built once, cached as its resolved style, and reused
    by every job instead of being created again.

The cloth simulation stays per garment — the folds belong to the specific outfit — but
the stage, the cameras and the walk motion all come from the cache.
"""

from __future__ import annotations

import json
import shutil
import re
import time
from pathlib import Path

from fitme.body.gait import STYLES, Style

DEFAULT_STAGE_ID = "white_cyclorama"  # the owner's clean studio stage is the default
LEGACY_STAGE_ID = "default"                # the original grey ramp; still served, renamed
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")

# The four camera cuts every stage keeps, so the quality checks stay meaningful.
STANDARD_CUTS = [
    {"name": "front", "share": 0.25, "mode": "dolly", "offset": [5.5, 0.0, 1.25]},
    {"name": "three_quarter", "share": 0.25, "mode": "dolly", "offset": [4.2, -4.2, 1.35]},
    {"name": "side_profile", "share": 0.25, "mode": "dolly", "offset": [0.4, -5.2, 1.20]},
    {"name": "rear_walk_away", "share": 0.25, "mode": "static", "offset": [-5.0, 1.5, 1.35]},
]

# The original default stage: the long grey ramp with studio lighting and the four
# camera cuts. Kept for old data folders (its record may already be cached there).
DEFAULT_STAGE_PARAMS = {
    "floor_colour": [0.42, 0.43, 0.45],
    "floor_length": 120.0,
    "floor_width": 12.0,
    "background": [0.42, 0.43, 0.45],
    "background_strength": 0.6,
    "lens_mm": 50.0,
    "cuts": STANDARD_CUTS,
}

# The stage looks the renderer understands (fitme.blender.walk builds each for real).
BACKGROUND_STYLES = ("plain", "cyclorama", "industrial", "outdoor")
LIGHTING_STYLES = ("studio_soft", "spot_rim", "natural_sky")
CAMERA_STYLES = ("eye_level", "telephoto", "low_angle")

# The owner's three runway stage types (24 Dec spec, verbatim in docs/specs/ramp_walk_spec.md).
# Each is created once and cached like the default ramp, and carries its full structured
# breakdown as its description for the Assets tab.
BUILTIN_STAGES: tuple[dict, ...] = (
    {
        "stage_id": "white_cyclorama",
        "name": "Minimalist White Cyclorama Stage",
        "description":
            "Stage Surface & Geometry: Seamless, matte-to-semi-gloss white infinity "
            "floor with a straight, flat runway plane and zero visible edges or risers; "
            "high-traction surface keeps footfalls grounded with crisp contact shadows.\n"
            "Background Area: Curved, uninterrupted white cyclorama wall fading gently "
            "into soft neutral grey at the far perimeter, eliminating visual clutter so "
            "garment silhouettes and folds remain the sole focal point.\n"
            "Lighting & Atmosphere: Large diffused overhead softboxes paired with subtle "
            "side fill lights; even, shadow-softened illumination highlights "
            "micro-creases, weave texture, and surface sheen without harsh contrast.\n"
            "Camera & Depth Physics: Steady eye-level or slightly low tracking shot "
            "with deep focus, minimal background bokeh, and clean, accurate light bounce "
            "off the white floor onto lower hems and limbs.",
        "params": {
            "floor_colour": [0.93, 0.93, 0.94],
            "floor_roughness": 0.55,
            "floor_length": 120.0,
            "floor_width": 12.0,
            "background": [0.88, 0.88, 0.90],
            "background_strength": 0.9,
            "background_style": "cyclorama",
            "lighting": "studio_soft",
            "camera_style": "eye_level",
            "lens_mm": 50.0,
            "dof": False,
            "haze": 0.0,
            "breeze": 0.0,
            "cuts": STANDARD_CUTS,
        },
    },
    {
        "stage_id": "dark_industrial",
        "name": "Dark Industrial Brutalist Stage",
        "description":
            "Stage Surface & Geometry: Elevated matte black or polished dark concrete "
            "catwalk flanked by narrow steel edging strips and shallow floor seams; "
            "slight specular reflections mirror the avatar's lower silhouette and hem "
            "movement.\n"
            "Background Area: Deep shadowy warehouse interior featuring raw concrete "
            "pillars, exposed overhead steel lighting trusses, subtle haze, and distant "
            "tiered seating blurred out of focus into near-black negative space.\n"
            "Lighting & Atmosphere: High-contrast top-down spotlights and directional "
            "rim lights carving sharp edges along the shoulders, arms, and rippling "
            "cloth folds; faint volumetric haze gives beams subtle atmospheric depth.\n"
            "Camera & Depth Physics: Medium-long telephoto lens compression with shallow "
            "depth of field, keeping the avatar and draped fabric razor-sharp while "
            "background trusses and lights fall into soft circular bokeh.",
        "params": {
            "floor_colour": [0.045, 0.045, 0.05],
            "floor_roughness": 0.28,
            "floor_length": 120.0,
            "floor_width": 12.0,
            "background": [0.012, 0.012, 0.016],
            "background_strength": 0.35,
            "background_style": "industrial",
            "lighting": "spot_rim",
            "camera_style": "telephoto",
            "lens_mm": 85.0,
            "dof": True,
            "f_stop": 2.2,
            "haze": 0.25,
            "breeze": 0.0,
            "cuts": STANDARD_CUTS,
        },
    },
    {
        "stage_id": "outdoor_water",
        "name": "Outdoor Reflective Water Stage",
        "description":
            "Stage Surface & Geometry: Slightly raised, narrow travertine or "
            "brushed-stone walkway surrounded closely by a thin, still sheet of dark "
            "reflective water; crisp geometric edges create real-time mirror reflections "
            "of every stride and fabric sway.\n"
            "Background Area: Open-air courtyard or waterfront horizon framed by "
            "minimalist stone colonnades, distant foliage, or clean architectural facades "
            "stretching under natural dusk or overcast sky light.\n"
            "Lighting & Atmosphere: Soft, directional natural skylight combined with "
            "subtle warm architectural uplights along the colonnades; gentle open-air "
            "breeze adds mild, continuous directional flutter to loose hems and edges.\n"
            "Camera & Depth Physics: Low-angle tracking shot capturing both the physical "
            "avatar and the elongated water reflection below, with gentle atmospheric "
            "haze softening the far architectural background.",
        "params": {
            "floor_colour": [0.55, 0.50, 0.42],
            "floor_roughness": 0.60,
            "floor_length": 120.0,
            "floor_width": 3.2,
            "background": [0.55, 0.62, 0.72],
            "background_strength": 1.0,
            "background_style": "outdoor",
            "lighting": "natural_sky",
            "camera_style": "low_angle",
            "lens_mm": 35.0,
            "dof": False,
            "haze": 0.15,
            "breeze": 0.5,
            "cuts": STANDARD_CUTS,
        },
    },
)
BUILTIN_BY_ID: dict[str, dict] = {s["stage_id"]: s for s in BUILTIN_STAGES}


def check_stage_params(params: dict) -> dict:
    """Validate stage look parameters; raises ValueError on anything a render cannot use."""
    p = dict(params or {})
    for key, allowed in (("background_style", BACKGROUND_STYLES),
                         ("lighting", LIGHTING_STYLES),
                         ("camera_style", CAMERA_STYLES)):
        if key in p and p[key] not in allowed:
            raise ValueError(f"{key} must be one of: " + ", ".join(allowed))
    for key in ("floor_roughness", "haze", "breeze"):
        if key in p:
            v = float(p[key])
            if not 0.0 <= v <= 1.0:
                raise ValueError(f"{key} must be between 0 and 1")
    if "lens_mm" in p and not 8.0 <= float(p["lens_mm"]) <= 300.0:
        raise ValueError("lens_mm must be between 8 and 300")
    if "floor_colour" in p and len(p["floor_colour"]) != 3:
        raise ValueError("floor_colour must be three numbers (red, green, blue)")
    return p

# --------------------------------------------------------------- the eight walk categories
# The owner's 24 Dec spec names eight ramp-walk categories and spells out the avatar
# motion and the cloth kinematics of each (the text below is stored verbatim and shown
# in the Assets tab). Each category resolves to one gait preset from fitme.body.gait
# and one cloth dynamics profile for the walk bake.
SEXES = ("female", "male")

WALK_CATEGORIES: tuple[dict, ...] = (
    {
        "type_id": "infant_unisex",
        "name": "Infant Unisex",
        "sex": None,
        "min_age": 0.0,
        "max_age": 1.24,
        "preset": "infant_walk",
        "mannequin_group": "infant_toddler",
        "mannequin_sex": "female",
        "description":
            "Avatar Motion: Very short, rapid, unsteady steps with wide stance; slight "
            "forward torso lean; arms held high and out slightly for balance; noticeable "
            "head bobbing; minimal hip counter-rotation.\n"
            "Cloth Kinematics: Short-amplitude, high-frequency jiggle synced to choppy "
            "footsteps; loose fabric bunches softly around the lower belly and thighs due "
            "to forward tilt; very light inertia with quick, damped settling on stops.",
        # very light inertia, quick damped settling, soft bunching
        "cloth_profile": {"mass": 0.62, "bend": 0.80, "damping": 1.70, "air": 1.60,
                          "tension": 0.90},
    },
    {
        "type_id": "toddler_unisex",
        "name": "Toddler Unisex",
        "sex": None,
        "min_age": 1.25,
        "max_age": 3.99,
        "preset": "toddler_unisex_walk",
        "mannequin_group": "infant_toddler",
        "mannequin_sex": "male",
        "description":
            "Avatar Motion: Energetic, bouncy flat-footed gait; wide leg swing; slight "
            "knee bounce on every landing; playful upper-body sway and expressive, "
            "uncoordinated arm swing.\n"
            "Cloth Kinematics: Bouncy vertical oscillation on loose hems; soft radial "
            "creases form rapidly at hips and knees from high leg lift; fabric trails "
            "slightly behind sudden hops or pivots before settling gently.",
        # bouncy hems, rapid creases (low bending), gentle settle
        "cloth_profile": {"mass": 0.80, "bend": 0.70, "damping": 0.80, "air": 1.00,
                          "tension": 0.95},
    },
    {
        "type_id": "kids_girl",
        "name": "Kids Girl",
        "sex": "female",
        "min_age": 4.0,
        "max_age": 12.99,
        "preset": "kids_girl_walk",
        "mannequin_group": "kids",
        "mannequin_sex": "female",
        "description":
            "Avatar Motion: Light, brisk runway stride; slight bounce on the balls of the "
            "feet; relaxed upright posture; natural, lively arm swing with occasional "
            "playful hip pivot or gentle end-pose turn.\n"
            "Cloth Kinematics: Crisp trailing motion during brisk strides; loose sections "
            "flare smoothly outward on pivots and twirls; clean, rapid rebound with "
            "minimal lag and soft air-drag ripple along lower edges.",
        # crisp trailing with air ripple, clean rapid rebound
        "cloth_profile": {"mass": 0.85, "bend": 1.00, "damping": 1.15, "air": 1.25,
                          "tension": 1.00},
    },
    {
        "type_id": "kids_boy",
        "name": "Kids Boy",
        "sex": "male",
        "min_age": 4.0,
        "max_age": 12.99,
        "preset": "kids_boy_walk",
        "mannequin_group": "kids",
        "mannequin_sex": "male",
        "description":
            "Avatar Motion: Straight-line, energetic stride with slightly longer steps; "
            "grounded heel-to-midfoot strikes; minimal hip sway; confident, slightly "
            "wider arm swing and firm shoulder stance.\n"
            "Cloth Kinematics: Directional forward-and-back pendular swing synced to leg "
            "drive; sharp momentary tension creases across the thighs and elbows during "
            "wider arm/leg swings; fast settling with clean collision at the knees.",
        # pendular swing (low air), tension creases, fast clean settling
        "cloth_profile": {"mass": 1.05, "bend": 1.10, "damping": 1.35, "air": 0.90,
                          "tension": 1.25},
    },
    {
        "type_id": "teens_female",
        "name": "Teens / Juniors (Female)",
        "sex": "female",
        "min_age": 13.0,
        "max_age": 19.99,
        "preset": "teens_female_walk",
        "mannequin_group": "teens",
        "mannequin_sex": "female",
        "description":
            "Avatar Motion: Smooth, confident heel-to-toe runway walk; developing linear "
            "foot placement; subtle rhythmic hip sway; upright shoulders with gentle "
            "torso counter-rotation and poised, slightly trailing wrist follow-through.\n"
            "Cloth Kinematics: Fluid secondary lag behind the stride; smooth wave "
            "propagation from hip anchor points down to lower hems; graceful outward "
            "centrifugal flare on end-of-ramp turns followed by soft, damped settling.",
        # smooth wave propagation, graceful flare, soft damped settling
        "cloth_profile": {"mass": 0.90, "bend": 0.85, "damping": 1.05, "air": 1.10,
                          "tension": 1.00},
    },
    {
        "type_id": "young_men_male",
        "name": "Young Men (Male)",
        "sex": "male",
        "min_age": 13.0,
        "max_age": 29.99,
        "preset": "young_men_walk",
        "mannequin_group": "young_adults",
        "mannequin_sex": "male",
        "description":
            "Avatar Motion: Assertive, athletic stride with longer reach; firm "
            "heel-to-toe strike; square, relaxed shoulders; minimal lateral hip sway; "
            "controlled, rhythmic arm swing with steady head gaze.\n"
            "Cloth Kinematics: Strong directional inertia trailing behind fast leg "
            "extension; crisp diagonal tension folds radiating from shoulder and waist "
            "anchor points; controlled hem sway with minimal excess bounce on sharp "
            "stops.",
        # strong directional inertia, tension folds, controlled stops
        "cloth_profile": {"mass": 1.18, "bend": 1.20, "damping": 1.40, "air": 1.15,
                          "tension": 1.30},
    },
    {
        "type_id": "adult_female",
        "name": "Adult Female",
        "sex": "female",
        "min_age": 20.0,
        "max_age": 120.0,
        "preset": "adult_female_walk",
        "mannequin_group": "young_adults",
        "mannequin_sex": "female",
        "description":
            "Avatar Motion: Classic linear runway walk (one foot placed closely in front "
            "of the other); pronounced yet fluid figure-eight hip sway; smooth spine "
            "counter-rotation; tall, poised posture; relaxed, symmetrical arm swing; "
            "sharp, balanced pivot turn at the end.\n"
            "Cloth Kinematics: High-contrast primary anchor stability at the "
            "waist/shoulders with elongated secondary sway across loose areas; smooth, "
            "rippling fabric lag synchronized to hip rotation; dramatic outward "
            "billowing on the end-ramp pivot with slow, graceful gravity damping.",
        # elongated sway, dramatic billow on the pivot, slow graceful damping
        "cloth_profile": {"mass": 1.00, "bend": 1.00, "damping": 0.80, "air": 0.85,
                          "tension": 1.05},
    },
    {
        "type_id": "adult_male",
        "name": "Adult Male",
        "sex": "male",
        "min_age": 30.0,
        "max_age": 120.0,
        "preset": "adult_male_walk",
        "mannequin_group": "middle_aged",
        "mannequin_sex": "male",
        "description":
            "Avatar Motion: Commanding, heavy-grounded stride with long, measured steps; "
            "strong heel-to-toe transfer; broad, stationary shoulder line; subtle vertical "
            "rise-and-fall; deliberate, slightly slower arm swing; crisp weight shift "
            "into a firm final pause.\n"
            "Cloth Kinematics: Weighted, deliberate inertia with deeper, slower-moving "
            "folds; pronounced tension creases at bending elbows and knees on stride "
            "peaks; disciplined hem pendulum movement that dampens smoothly and cleanly "
            "to a halt without lingering flutter.",
        # weighted inertia, deeper slower folds, dampens cleanly to a halt
        "cloth_profile": {"mass": 1.32, "bend": 1.25, "damping": 1.55, "air": 1.35,
                          "tension": 1.25},
    },
)
CATEGORY_BY_ID: dict[str, dict] = {c["type_id"]: c for c in WALK_CATEGORIES}


def category_for(sex: str, age: float) -> str:
    """The walk category for a person, by the owner's eight-category spec."""
    male = str(sex).lower().startswith("m")
    age = float(age)
    if age < 1.25:
        return "infant_unisex"
    if age < 4:
        return "toddler_unisex"
    if age < 13:
        return "kids_boy" if male else "kids_girl"
    if not male:
        return "teens_female" if age < 20 else "adult_female"
    return "young_men_male" if age < 30 else "adult_male"


def style_for_body(sex: str, age: float):
    """(Style, preset label) for a person: their category's walk, seniorised past 68.

    The owner's spec names eight categories; an older body keeps the age adaptation
    asked for earlier — past 68 the adult category is taken shorter, gentler and more
    careful, the way the old senior walk was."""
    from dataclasses import replace

    from fitme.body.gait import STYLES

    age = float(age)
    entry = CATEGORY_BY_ID[category_for(sex, age)]
    style = STYLES[entry["preset"]]
    if age > 68:
        style = replace(style, step=style.step * 0.82, tempo=style.tempo * 0.90,
                        sway=style.sway * 0.65, arms=style.arms * 0.62,
                        lift=style.lift * 0.72, posture=style.posture - 1.2,
                        variance=style.variance * 0.6, shoulder=style.shoulder * 0.6,
                        turn_speed=min(style.turn_speed, 0.7))
        return style, "senior_walk"
    return style, entry["preset"]


def cloth_profile(type_id: str | None = None, sex: str | None = None,
                  age: float | None = None) -> dict:
    """The cloth dynamics profile (scales on the fabric's own numbers) for a walk
    category — by type id when one is selected, otherwise by the body's sex and age."""
    if type_id:
        entry = CATEGORY_BY_ID.get(str(type_id))
        if entry is None:
            from fitme.body.reference import REFERENCE_BY_ID
            ref = REFERENCE_BY_ID.get(str(type_id))
            if ref:
                # the reference's `base` is a gait preset name; find its category
                entry = next((c for c in WALK_CATEGORIES if c["preset"] == ref["base"]), None)
        return dict(entry["cloth_profile"]) if entry else {}
    if sex is not None and age is not None:
        return dict(CATEGORY_BY_ID[category_for(sex, age)]["cloth_profile"])
    return {}


def _check(name: str) -> str:
    if not SAFE.fullmatch(str(name)):
        raise ValueError("a name may hold letters, digits, - and _ only, up to 120 characters")
    return str(name)


def _reference_catalogue() -> list[dict]:
    """The six reference ramp walks (owner, 24 Dec): the Dress.abc walk replicated for
    female and male, kid, teen and adult. Shaped like the owner's categories — preset,
    mannequin, ages, description, cloth profile — plus `reference: True` and the source."""
    from fitme.body.reference import REFERENCE_CATEGORIES

    out = []
    for e in REFERENCE_CATEGORIES:
        base = next((c for c in WALK_CATEGORIES if c["preset"] == e["base"]), {})
        out.append({
            "type_id": e["type_id"], "name": e["name"], "sex": e["sex"],
            "min_age": e["min_age"], "max_age": e["max_age"],
            "preset": e["base"],
            "mannequin_group": e["mannequin_group"],
            "mannequin_sex": e["mannequin_sex"],
            "description": e["description"],
            "cloth_profile": dict(base.get("cloth_profile") or {}),
            "reference": True,
            "source": "replicated from uploads/Dress.abc (24 Dec 2026)",
        })
    return out


def walk_catalogue() -> list[dict]:
    """Every walk type the ramp knows: the owner's eight categories, each with its
    gait preset, its age range, its verbatim spec and its cloth profile — then the six
    reference ramp walks replicated from the owner's Dress.abc."""
    return [{k: (dict(v) if isinstance(v, dict) else v) for k, v in entry.items()}
            for entry in WALK_CATEGORIES] + _reference_catalogue()


class WalkAssets:
    """`stages/` and `walks/` under the data root: create, cache, list, reuse."""

    def __init__(self, root: Path | str):
        self.root = Path(root)
        for name in ("stages", "walks"):
            (self.root / name).mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------ stages
    def stage_folder(self, stage_id: str) -> Path:
        return self.root / "stages" / _check(stage_id)

    def ensure_default(self) -> dict:
        """The built-in stages, created once and cached from then on: the owner's three
        stage types, with the white cyclorama as the default every job selects."""
        for spec in BUILTIN_STAGES:
            folder = self.stage_folder(spec["stage_id"])
            record = folder / "stage.json"
            if not record.exists():
                folder.mkdir(parents=True, exist_ok=True)
                record.write_text(json.dumps({
                    "schema_version": "1.0",
                    "stage_id": spec["stage_id"],
                    "name": spec["name"],
                    "description": spec["description"],
                    "default": spec["stage_id"] == DEFAULT_STAGE_ID,
                    "builtin": True,
                    "created_at": time.time(),
                    "params": spec["params"],
                }, indent=1))
        return self.stage(DEFAULT_STAGE_ID)

    def stage(self, stage_id: str) -> dict:
        """One stage record (the default stage answers for anything unknown, so an old
        job or a deleted stage never breaks a render)."""
        folder = self.stage_folder(stage_id)
        record = folder / "stage.json"
        if not record.exists():
            fallback = self.ensure_default()
            if stage_id == DEFAULT_STAGE_ID:
                return fallback
            return fallback | {"stage_id": DEFAULT_STAGE_ID,
                               "note": f"stage {stage_id!r} not found; "
                                       "the default stage is used instead"}
        data = json.loads(record.read_text())
        params = DEFAULT_STAGE_PARAMS | (data.get("params") or {})
        name = data.get("name")
        if stage_id == LEGACY_STAGE_ID and name == "Default ramp stage":
            name = "Classic grey ramp"  # the original default keeps its place, renamed
        return data | {"name": name, "params": params, "cached": True,
                       "default": stage_id == DEFAULT_STAGE_ID,
                       "preview": "preview.png" if (folder / "preview.png").exists() else None}

    def stages(self) -> list[dict]:
        self.ensure_default()
        out = []
        for folder in sorted((self.root / "stages").iterdir()):
            if (folder / "stage.json").exists():
                out.append(self.stage(folder.name))
        out.sort(key=lambda s: (not s.get("default"), not s.get("builtin"),
                                s.get("created_at", 0)))
        return out

    def create_stage(self, stage_id: str, name: str, description: str = "",
                     params: dict | None = None) -> dict:
        """A new cached stage. `params` overrides the default ramp where given; the four
        camera cuts keep their standard names so quality checks stay meaningful."""
        stage_id = _check(stage_id)
        if stage_id in BUILTIN_BY_ID:
            raise ValueError(f"{BUILTIN_BY_ID[stage_id]['name']} already exists and is cached")
        folder = self.stage_folder(stage_id)
        if (folder / "stage.json").exists():
            raise ValueError(f"stage {stage_id!r} already exists")
        folder.mkdir(parents=True, exist_ok=True)
        params = check_stage_params(params or {})
        cuts = params.get("cuts") or DEFAULT_STAGE_PARAMS["cuts"]
        names = [c.get("name") for c in cuts]
        standard = [c["name"] for c in DEFAULT_STAGE_PARAMS["cuts"]]
        if names != standard:
            raise ValueError("a stage keeps the four standard camera cut names: "
                             + ", ".join(standard))
        record = {
            "schema_version": "1.0",
            "stage_id": stage_id,
            "name": name.strip() or stage_id,
            "description": description.strip(),
            "default": False,
            "created_at": time.time(),
            "params": DEFAULT_STAGE_PARAMS | params,
        }
        (folder / "stage.json").write_text(json.dumps(record, indent=1))
        return self.stage(stage_id)

    # -------------------------------------------------------------- walk types
    def walk_folder(self, type_id: str) -> Path:
        return self.root / "walks" / _check(type_id)

    def ensure_reference(self) -> None:
        """The six reference ramp walks, cached out of the box exactly like the built-in
        stages: their walk.json, animated ramp_walk.glb, preview.png and measured
        reference.json ship inside the package (fitme/data/reference_walks/) and are
        copied into the data root once. Missing package files are skipped, never fatal."""
        from fitme.body.reference import REFERENCE_CATEGORIES, reference_style

        shipped = Path(__file__).resolve().parent / "data" / "reference_walks"
        for e in REFERENCE_CATEGORIES:
            folder = self.walk_folder(e["type_id"])
            record = folder / "walk.json"
            if record.exists():
                continue
            folder.mkdir(parents=True, exist_ok=True)
            src = shipped / e["type_id"]
            for name in ("ramp_walk.glb", "preview.png", "reference.json"):
                if (src / name).is_file():
                    shutil.copyfile(src / name, folder / name)
            ref = {}
            if (folder / "reference.json").is_file():
                try:
                    ref = json.loads((folder / "reference.json").read_text())
                except Exception:
                    ref = {}
            base = next((c for c in WALK_CATEGORIES if c["preset"] == e["base"]), {})
            style = reference_style(e["type_id"])
            record.write_text(json.dumps({
                "schema_version": "1.0",
                "type_id": e["type_id"], "name": e["name"], "sex": e["sex"],
                "min_age": e["min_age"], "max_age": e["max_age"],
                "preset": e["base"],
                "mannequin_group": e["mannequin_group"],
                "mannequin_sex": e["mannequin_sex"],
                "description": e["description"],
                "cloth_profile": dict(base.get("cloth_profile") or {}),
                "reference": True,
                "source": "replicated from uploads/Dress.abc (24 Dec 2026)",
                "built_at": time.time(),
                "style": {k: getattr(style, k) for k in Style.__dataclass_fields__},
                "reference_record": ref,
            }, indent=1))

    def walk_record(self, type_id: str) -> dict | None:
        from fitme.body.reference import is_reference

        record = self.walk_folder(type_id) / "walk.json"
        if not record.exists() and is_reference(type_id):
            self.ensure_reference()   # the reference walks are cached out of the box
        if not record.exists():
            return None
        return json.loads(record.read_text())

    def walks(self) -> list[dict]:
        """The full catalogue, each type flagged when it is already built and cached."""
        self.ensure_reference()
        out = []
        for entry in walk_catalogue():
            record = self.walk_record(entry["type_id"])
            out.append(entry | {
                "built": record is not None,
                "built_at": (record or {}).get("built_at"),
                "preview": "preview.png"
                if (self.walk_folder(entry["type_id"]) / "preview.png").exists() else None,
            })
        return out

    def build_walk(self, type_id: str) -> dict:
        """Create one walk type once and cache it: the resolved gait style AND the
        cloth dynamics profile that every later job reuses instead of creating the
        walk again."""
        from fitme.body.reference import is_reference

        if is_reference(str(type_id)):
            # a reference ramp walk ships built out of the box; building it again just
            # refreshes the cached record (the shipped GLB and preview stay as they are)
            self.ensure_reference()
            record = self.walk_record(str(type_id))
            if record is None:
                raise ValueError(f"no walk type {type_id!r} — build one of the listed types")
            return record
        entry = CATEGORY_BY_ID.get(str(type_id))
        if entry is None:
            raise ValueError(f"no walk type {type_id!r} — build one of the listed types")
        style = STYLES[entry["preset"]]  # category presets are written for their exact walk
        folder = self.walk_folder(type_id)
        folder.mkdir(parents=True, exist_ok=True)
        record = {k: (dict(v) if isinstance(v, dict) else v) for k, v in entry.items()} | {
            "schema_version": "1.0",
            "built_at": time.time(),
            "style": {k: getattr(style, k) for k in Style.__dataclass_fields__},
        }
        (folder / "walk.json").write_text(json.dumps(record, indent=1))
        return self.walk_record(type_id)

    def walk_cloth_profile(self, type_id: str) -> dict:
        """The cached cloth dynamics profile of a built walk type, or the catalogue's
        profile when it was never built — the category decides the cloth behaviour."""
        record = self.walk_record(type_id)
        if record and record.get("cloth_profile"):
            return dict(record["cloth_profile"])
        return cloth_profile(type_id)

    def walk_style(self, type_id: str) -> Style | None:
        """The cached style of a built walk type, or None when it was never built."""
        record = self.walk_record(type_id)
        if not record:
            return None
        return Style(**record["style"])

    def describe_reuse(self, stage_id: str | None, walk_type: str | None) -> str:
        """One line for the job card: what came from the cache."""
        bits = []
        if stage_id:
            s = self.stage(stage_id)
            bits.append(f"ramp stage '{s.get('name', s.get('stage_id'))}' (cached)")
        if walk_type and self.walk_record(walk_type):
            bits.append(f"walk '{walk_type}' (cached)")
        return "; ".join(bits)

    def render_preview_async(self, kind: str, asset_id: str) -> threading.Thread | None:
        """Fire-and-forget preview render in its own process — the assets appear in the
        gallery immediately and gain their thumbnail when Blender is done. A machine
        without Blender simply never gets the picture."""
        import os
        import subprocess
        import sys
        import threading

        if os.environ.get("FITME_NO_PREVIEW"):
            return  # tests build records without waiting on a render
        folder = self.stage_folder(asset_id) if kind == "stage" else self.walk_folder(asset_id)
        job = {"kind": kind, "folder": str(folder), "report": str(folder / "preview_job.json")}
        (folder / "preview_job.json").write_text(json.dumps(job, indent=1))
        server = Path(__file__).resolve().parents[1]
        env = os.environ | {"PYTHONPATH": os.pathsep.join(
            [str(server), *filter(None, [os.environ.get("PYTHONPATH")])])}

        def run():
            try:
                # Preview renders subprocess Blender directly; hold the shared gate
                # (slot 6) so they cannot collide with a queued/agent GPU stage.
                from fitme.agent.slots import lease_service

                with lease_service().lease(6):
                    subprocess.run([sys.executable, "-m", "fitme.blender.stage",
                                    str(folder / "preview_job.json")],
                                   capture_output=True, timeout=600, env=env)
            except Exception:
                pass  # no Blender here: the asset still works, it just has no picture

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread
