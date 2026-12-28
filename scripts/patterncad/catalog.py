#!/usr/bin/env python3
"""Garment catalog — the audience / category / garment menu used by the
catalog generator and the viewer UI.

The data lives in ``catalog.json`` next to this file (single source of truth,
served to the browser at ``/api/catalog``).
"""
import json
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalog.json")

_AUDIENCE_LABEL = {
    "men": "Men",
    "women": "Women",
    "girl": "Girls",
    "boy": "Boys",
}

_CATEGORY_LABEL = {
    "outerwear": "Outerwear",
    "innerwear": "Innerwear",
}

_COLL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "collections.json")

with open(_PATH) as _fh:
    DATA = json.load(_fh)
try:
    with open(_COLL_PATH) as _fh:
        COLLECTIONS = json.load(_fh)
except OSError:                                  # optional sidecar
    COLLECTIONS = {}


def audiences():
    return list(DATA.keys())


def categories(audience):
    return list(DATA.get(audience, {}).keys())


def garments(audience, category):
    return list(DATA.get(audience, {}).get(category, []))


def has(audience, category, garment):
    return garment in garments(audience, category)


def find(garment):
    """Locate a garment by name -> list of (audience, category)."""
    hits = []
    for aud, cats in DATA.items():
        for cat, names in cats.items():
            if garment in names:
                hits.append((aud, cat))
    return hits


def collection_of(garment):
    """'Hanbok' -> 'Korean', 'Furisode' -> 'Japanese', else None."""
    return COLLECTIONS.get(garment)


def collection_names():
    return sorted(set(COLLECTIONS.values()))


def total():
    return sum(len(names) for cats in DATA.values() for names in cats.values())


def menu():
    """Compact payload for the UI."""
    return {
        "total": total(),
        "collections": COLLECTIONS,
        "collection_names": collection_names(),
        "audiences": [
            {"id": aud,
             "label": _AUDIENCE_LABEL.get(aud, aud.title()),
             "categories": [
                 {"id": cat,
                  "label": _CATEGORY_LABEL.get(cat, cat.title()),
                  "garments": names}
                 for cat, names in cats.items()
             ]}
            for aud, cats in DATA.items()
        ],
    }


def search(term, audience=None, category=None, limit=40):
    """Case-insensitive substring search across the catalog."""
    t = str(term or "").strip().lower()
    out = []
    for aud, cats in DATA.items():
        if audience and aud != audience:
            continue
        for cat, names in cats.items():
            if category and cat != category:
                continue
            for name in names:
                if not t or t in name.lower():
                    out.append({"garment": name, "audience": aud, "category": cat})
    out.sort(key=lambda r: (len(r["garment"]), r["garment"]))
    return out[:limit]
