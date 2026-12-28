"""The garment taxonomy, kept as data.

The retired pattern-CAD backend computed 2 293 garments in Python. The studio
does not draft anything itself any more — SwiftTailor turns a *prompt* into a
sewing pattern — so the catalog is now a plain JSON table used for two things:
populating the picker in the viewer, and building the text prompt that goes to
PatternMaker.
"""

from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from .settings import settings


@lru_cache(maxsize=1)
def catalog() -> dict[str, Any]:
    with open(settings.catalog_path) as fh:
        return json.load(fh)


def audiences() -> list[dict[str, Any]]:
    return catalog()["audiences"]


def audience(audience_id: str) -> dict[str, Any] | None:
    for aud in audiences():
        if aud["id"] == audience_id:
            return aud
    return None


def categories(audience_id: str) -> list[dict[str, Any]]:
    aud = audience(audience_id)
    return list(aud["categories"]) if aud else []


def garments(audience_id: str, category_id: str) -> list[str]:
    for cat in categories(audience_id):
        if cat["id"] == category_id:
            return list(cat["garments"])
    return []


def sizes(audience_id: str) -> list[str]:
    return list(catalog()["sizes"].get(audience_id) or [])


def fabrics() -> list[str]:
    return list(catalog()["fabrics"])


def default_size(audience_id: str) -> str:
    """Each audience has its own middle size; men's XL is not women's XL."""
    table = catalog()["sizes"].get(audience_id) or []
    defaults = catalog().get("default_size") or {}
    if isinstance(defaults, str):
        fallback = defaults
    else:
        fallback = defaults.get(audience_id, "M")
    if fallback in table:
        return fallback
    return table[len(table) // 2] if table else "M"


def menu() -> dict[str, Any]:
    """The shape `/api/catalog` hands to the viewer."""
    from . import garments

    cat = catalog()
    return {
        "audiences": [
            {"id": a["id"], "label": a["label"],
             "categories": [{"id": c["id"], "label": c["label"],
                             "garments": list(c["garments"])} for c in a["categories"]]}
            for a in cat["audiences"]
        ],
        "sizes": {k: list(v) for k, v in cat["sizes"].items()},
        "default_size": {a["id"]: default_size(a["id"]) for a in cat["audiences"]},
        "fabrics": list(cat["fabrics"]),
        "total": sum(len(c["garments"]) for a in cat["audiences"] for c in a["categories"]),
        # the console marks these before you choose them: the model has no panel
        # class for cups or a gusset, so a bra cannot be drafted from text at all
        "undraftable": sorted({name
                               for a in cat["audiences"] for c in a["categories"]
                               for name in c["garments"] if garments.no_class_for(name)}),
    }


def validate(audience_id: str, category_id: str, garment: str, size: str) -> list[str]:
    """Return a list of human-readable problems; empty means the request is sane."""
    problems: list[str] = []
    aud = audience(audience_id)
    if not aud:
        return [f"unknown audience {audience_id!r}"]
    if category_id not in {c["id"] for c in aud["categories"]}:
        problems.append(f"{category_id!r} is not a category for {audience_id!r}")
    elif garment not in garments(audience_id, category_id):
        problems.append(f"{garment!r} is not in {audience_id}/{category_id}")
    if sizes(audience_id) and size not in sizes(audience_id):
        problems.append(f"{size!r} is not a size for {audience_id!r}")
    return problems
