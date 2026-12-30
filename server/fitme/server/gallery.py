"""Filling the gallery: catalogue metadata for everything that can be built, real assets
for everything that has been.

Seeding is idempotent and order matters: catalogue rows come first, then any finished
gallery folders are read back (`outfit.json` is the truth) and overwrite their row.
"""

from __future__ import annotations

import json
from pathlib import Path

from fitme.server.db import Database
from fitme.server.storage import DataRoot


def seed_catalogue(db: Database) -> int:
    """One row per build definition (every wave, tier M): browsable before it exists."""
    from fitme.library import builds

    n = 0
    for b in builds():
        db.upsert_outfit({
            "outfit_id": b.id, "name": b.title, "variant": b.variant,
            "category": b.entry.category, "sex": b.sex, "age_group": b.entry.group,
            "min_age": b.entry.min_age, "max_age": b.entry.max_age,
            "simulation_wave": b.entry.wave, "default_fabric": b.entry.fabric,
            "view_coverage": "front_back", "built": 0, "status": "pending", "faults": [],
            "folder": None, "thumbnail": None, "preview": None, "pattern": None,
            "spec": b.spec.model_dump(mode="json")})
        n += 1
    return n


def register_built(db: Database, folder: Path) -> str | None:
    """One finished outfit folder becomes (or updates) its gallery row. `outfit.json`
    is the truth. Returns the outfit id, or None when the folder holds no finished outfit."""
    outfit_json = folder / "outfit.json"
    if not outfit_json.is_file():
        return None
    try:
        o = json.loads(outfit_json.read_text())
    except Exception:
        return None
    looks = sorted(folder.glob("look*.jpg")) or sorted(folder.glob("*.jpg"))
    db.upsert_outfit({
        "outfit_id": o["outfit_id"], "name": o.get("name", o["outfit_id"]),
        "variant": o.get("variant", ""), "category": o.get("category", ""),
        "sex": o.get("sex", ""), "age_group": o.get("age_group", ""),
        "min_age": (o.get("ages") or [0, 0])[0], "max_age": (o.get("ages") or [0, 0])[1],
        "simulation_wave": o.get("simulation_wave", 1),
        "default_fabric": o.get("default_fabric", ""),
        "view_coverage": o.get("view_coverage", "front_only"),
        "built": 1, "status": o.get("status", "passed"), "faults": o.get("faults", []),
        "folder": str(folder),
        "thumbnail": looks[0].name if looks else None,
        "preview": "outfit.glb" if (folder / "outfit.glb").is_file() else None,
        "pattern": "pattern.svg" if (folder / "pattern.svg").is_file() else None,
        "spec": o.get("spec")})
    return str(o["outfit_id"])


def scan_built(db: Database, root: DataRoot) -> int:
    """Finished garments in the gallery folder become rows with their real assets."""
    n = 0
    gallery = root.root / "gallery"
    for folder in sorted(p for p in gallery.iterdir() if p.is_dir()):
        if register_built(db, folder) is not None:
            n += 1
    return n


def seed(db: Database, root: DataRoot) -> dict:
    catalogue = seed_catalogue(db)
    built = scan_built(db, root)
    return {"catalogue_rows": catalogue, "built_rows": built}


def register_job_outfits(db: Database, job_id: str, folder: Path) -> list[str]:
    """Every finished outfit a job built becomes its own gallery row — additively.

    Photo builds land in the job's folder one level down (`jobs/<job>/<outfit_id>/`).
    Each build gets its own unique gallery id (the build's id plus this job's suffix),
    so building the same photo again adds a new outfit instead of silently replacing
    the previous one (owner, 24 Dec: every output stays until the user deletes it).
    The row's `folder` points into the job's folder, where the artifacts stay served.
    Returns the new gallery ids."""
    made: list[str] = []
    folder = Path(folder)
    if not folder.is_dir():
        return made
    suffix = "".join(c for c in job_id if c.isalnum())[-6:] or "job"
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
        outfit_json = sub / "outfit.json"
        if not (outfit_json.is_file() and (sub / "outfit.glb").is_file()):
            continue
        try:
            o = json.loads(outfit_json.read_text())
        except Exception:
            continue
        base = str(o.get("outfit_id") or sub.name)
        gallery_id = f"{base}-{suffix}"
        # the folder's own truth file takes the unique id, so every record agrees
        if o.get("outfit_id") != gallery_id:
            o["outfit_id"] = gallery_id
            try:
                outfit_json.write_text(json.dumps(o, indent=1))
            except OSError:
                pass
        looks = sorted(sub.glob("look*.jpg")) or sorted(sub.glob("thumbnail.jpg")) \
            or sorted(sub.glob("*.jpg"))
        db.upsert_outfit({
            "outfit_id": gallery_id, "name": o.get("name", base),
            "variant": o.get("variant", ""), "category": o.get("category", ""),
            "sex": o.get("sex", ""), "age_group": o.get("age_group", ""),
            "min_age": (o.get("ages") or [0, 0])[0], "max_age": (o.get("ages") or [0, 0])[1],
            "simulation_wave": o.get("simulation_wave", 1),
            "default_fabric": o.get("default_fabric", ""),
            "view_coverage": o.get("view_coverage", "front_only"),
            "built": 1, "status": o.get("status", "passed"), "faults": o.get("faults", []),
            "folder": str(sub),
            "thumbnail": looks[0].name if looks else None,
            "preview": "outfit.glb",
            "pattern": "pattern.svg" if (sub / "pattern.svg").is_file() else None,
            "spec": o.get("spec")})
        made.append(gallery_id)
    return made


# what counts as a user output inside a job folder, and what each one is called
OUTPUT_KINDS = (("avatar.glb", "avatar", "Avatar body (Output 1)"),
                ("measurements.json", "measurements", "Measurements (Output 1)"),
                ("output2.glb", "fit", "Fitted outfit (Output 2)"),
                ("output3.mp4", "walk", "Ramp-walk video (Output 3)"))


def collect_outputs(db: Database, jobs_root: Path) -> list[dict]:
    """Every output ever produced, newest first — avatars, fitted outfits, ramp-walk
    videos and built outfits (including the ones inside job subfolders), across ALL
    jobs with no hundred-job cap. An output disappears only when its file is deleted."""
    jobs_root = Path(jobs_root)
    rows: list[dict] = []
    for job in db.jobs(limit=None):
        folder = Path(job["folder"]) if job.get("folder") else jobs_root / str(job["job_id"])
        if not folder.is_dir():
            continue
        base = {"job_id": job["job_id"], "job_status": job.get("status"),
                "created_at": job.get("created_at")}
        for name, kind, label in OUTPUT_KINDS:
            f = folder / name
            if f.is_file():
                rows.append(base | {"kind": kind, "label": label, "file": name,
                                    "size": f.stat().st_size})
        # built outfits one folder down (photo builds, Output 4)
        for sub in sorted(p for p in folder.iterdir() if p.is_dir()):
            glb = sub / "outfit.glb"
            if not (glb.is_file() and (sub / "outfit.json").is_file()):
                continue
            try:
                o = json.loads((sub / "outfit.json").read_text())
            except Exception:
                o = {}
            thumb = next((t.name for t in (sorted(sub.glob("look*.jpg"))
                                              + sorted(sub.glob("thumbnail.jpg")))), None)
            rows.append(base | {"kind": "outfit",
                                "label": f"Built outfit — {o.get('name', sub.name)} (Output 4)",
                                "file": f"{sub.name}/outfit.glb", "size": glb.stat().st_size,
                                "outfit_id": o.get("outfit_id"), "thumbnail":
                                    f"{sub.name}/{thumb}" if thumb else None})
    rows.sort(key=lambda r: (str(r.get("created_at") or "")), reverse=True)
    return rows
