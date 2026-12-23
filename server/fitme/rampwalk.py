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
import re
import time
from pathlib import Path

from fitme.body.gait import STYLES, Style, adapted, preset_for

DEFAULT_STAGE_ID = "default"
SAFE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")

# The default stage: the long grey ramp with sun lighting and the four camera cuts the
# walk renderer has always used. Cached as a real record on first use, so it appears in
# the Assets tab like any other stage and is selected by every job by default.
DEFAULT_STAGE_PARAMS = {
    "floor_colour": [0.42, 0.43, 0.45],
    "floor_length": 120.0,
    "floor_width": 12.0,
    "background": [0.42, 0.43, 0.45],
    "background_strength": 0.6,
    "lens_mm": 50.0,
    "cuts": [
        {"name": "front", "share": 0.25, "mode": "dolly", "offset": [5.5, 0.0, 1.25]},
        {"name": "three_quarter", "share": 0.25, "mode": "dolly", "offset": [4.2, -4.2, 1.35]},
        {"name": "side_profile", "share": 0.25, "mode": "dolly", "offset": [0.4, -5.2, 1.20]},
        {"name": "rear_walk_away", "share": 0.25, "mode": "static", "offset": [-5.0, 1.5, 1.35]},
    ],
}

# The walk types of the ramp, by sex and age band — the same bands the size charts use.
# Each resolves to one gait preset from `fitme.body.gait`, adapted to the sex.
AGE_BANDS = ("kids", "teens", "young_adults", "middle_aged", "seniors")
SEXES = ("female", "male")


def _check(name: str) -> str:
    if not SAFE.fullmatch(str(name)):
        raise ValueError("a name may hold letters, digits, - and _ only, up to 120 characters")
    return str(name)


def _band_ages(group: str) -> tuple[float, float]:
    """The age range of a size-chart band, from the bands `fitme.body.sizes` defines."""
    from fitme.body.sizes import group_of

    # the bands are (min, max) pairs in sizes; recover them by probing group_of
    ages = [a for a in range(0, 121) if group_of(float(a)) == group]
    return (float(min(ages)), float(max(ages))) if ages else (25.0, 30.0)


def walk_type_id(sex: str, group: str) -> str:
    """The stable, reusable name of one walk type, e.g. 'female_young_adults_ramp_walk'."""
    low, high = _band_ages(group)
    preset = preset_for((low + high) / 2)
    return f"{sex}_{group}_{preset}"


def walk_catalogue() -> list[dict]:
    """Every walk type the ramp knows: sex × age band, each with its gait preset."""
    out = []
    for sex in SEXES:
        for group in AGE_BANDS:
            low, high = _band_ages(group)
            preset = preset_for((low + high) / 2)
            out.append({
                "type_id": walk_type_id(sex, group),
                "sex": sex,
                "age_group": group,
                "min_age": low,
                "max_age": high,
                "preset": preset,
            })
    return out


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
        """The default ramp stage, created once and cached from then on."""
        folder = self.stage_folder(DEFAULT_STAGE_ID)
        record = folder / "stage.json"
        if not record.exists():
            folder.mkdir(parents=True, exist_ok=True)
            record.write_text(json.dumps({
                "schema_version": "1.0",
                "stage_id": DEFAULT_STAGE_ID,
                "name": "Default ramp stage",
                "description": "The long grey ramp, studio lighting and the four camera "
                               "angles — built once, reused by every walk job.",
                "default": True,
                "created_at": time.time(),
                "params": DEFAULT_STAGE_PARAMS,
            }, indent=1))
        return self.stage(DEFAULT_STAGE_ID)

    def stage(self, stage_id: str) -> dict:
        """One stage record (the default stage answers for anything unknown, so an old
        job or a deleted stage never breaks a render)."""
        folder = self.stage_folder(stage_id)
        record = folder / "stage.json"
        if not record.exists():
            return self.ensure_default() if stage_id == DEFAULT_STAGE_ID \
                else self.ensure_default() | {"stage_id": DEFAULT_STAGE_ID,
                                              "note": f"stage {stage_id!r} not found; "
                                                      "the default stage is used instead"}
        data = json.loads(record.read_text())
        params = DEFAULT_STAGE_PARAMS | (data.get("params") or {})
        return data | {"params": params, "cached": True,
                       "preview": "preview.png" if (folder / "preview.png").exists() else None}

    def stages(self) -> list[dict]:
        self.ensure_default()
        out = []
        for folder in sorted((self.root / "stages").iterdir()):
            if (folder / "stage.json").exists():
                out.append(self.stage(folder.name))
        out.sort(key=lambda s: (not s.get("default"), s.get("created_at", 0)))
        return out

    def create_stage(self, stage_id: str, name: str, description: str = "",
                     params: dict | None = None) -> dict:
        """A new cached stage. `params` overrides the default ramp where given; the four
        camera cuts keep their standard names so quality checks stay meaningful."""
        stage_id = _check(stage_id)
        if stage_id == DEFAULT_STAGE_ID:
            raise ValueError("the default stage already exists and is cached")
        folder = self.stage_folder(stage_id)
        if (folder / "stage.json").exists():
            raise ValueError(f"stage {stage_id!r} already exists")
        folder.mkdir(parents=True, exist_ok=True)
        cuts = (params or {}).get("cuts") or DEFAULT_STAGE_PARAMS["cuts"]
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
            "params": DEFAULT_STAGE_PARAMS | (params or {}),
        }
        (folder / "stage.json").write_text(json.dumps(record, indent=1))
        return self.stage(stage_id)

    # -------------------------------------------------------------- walk types
    def walk_folder(self, type_id: str) -> Path:
        return self.root / "walks" / _check(type_id)

    def walk_record(self, type_id: str) -> dict | None:
        record = self.walk_folder(type_id) / "walk.json"
        if not record.exists():
            return None
        return json.loads(record.read_text())

    def walks(self) -> list[dict]:
        """The full catalogue, each type flagged when it is already built and cached."""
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
        """Create one walk type once and cache it: the resolved, sex-adapted style that
        every later job reuses instead of creating the walk again."""
        entry = next((w for w in walk_catalogue() if w["type_id"] == type_id), None)
        if entry is None:
            raise ValueError(f"no walk type {type_id!r} — build one of the listed types")
        style = adapted(STYLES[entry["preset"]], entry["sex"])
        folder = self.walk_folder(type_id)
        folder.mkdir(parents=True, exist_ok=True)
        record = entry | {
            "schema_version": "1.0",
            "built_at": time.time(),
            "style": {k: getattr(style, k) for k in Style.__dataclass_fields__},
        }
        (folder / "walk.json").write_text(json.dumps(record, indent=1))
        return self.walk_record(type_id)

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

    def render_preview_async(self, kind: str, asset_id: str) -> None:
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
                subprocess.run([sys.executable, "-m", "fitme.blender.stage",
                                str(folder / "preview_job.json")],
                               capture_output=True, timeout=600, env=env)
            except Exception:
                pass  # no Blender here: the asset still works, it just has no picture

        threading.Thread(target=run, daemon=True).start()
