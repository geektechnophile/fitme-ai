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
