"""Does the draft match the request?

SwiftTailor's PatternMaker classifies a garment from a vocabulary of 77 panel
classes and is not always listening to the prompt: asked for a nursing bra it
returned two skirt panels, 64 × 58 cm, which the studio then sewed, rendered and
graded 100/100. The model is what it is; noticing is the studio's job.

So the class vocabulary is mapped back to garment families here, and a draft is
accepted only when the families it produced have something in common with the
families the request implies. Names that are not in the vocabulary — the mock's
`front`/`back`, a model naming its own panels — are never judged: silence is
safer than a guess, and a false refusal costs a garment.

The second rule is size. A bra is a small thing: a panel taller than 70 cm is not
a bra no matter what it is called, and an accessory-sized request with 4 700 cm²
of cloth is a different garment wearing the wrong title.

The rule tables below are the knowledge; `data/garments.json` is that knowledge
expanded over every garment in the catalog, one entry per name, and it is read
once when the application loads. Lookups read the file and fall back to the rules
for a name it does not have, so a garment added to the catalog without
regenerating still gets a sane answer. Regenerate it with:

    python -m app.garments --write

`--check` compares the file with the catalog and exits non-zero when they differ,
which is what the test suite runs.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = BACKEND_ROOT / "data" / "garments.json"

# --------------------------------------------------------------- vocabulary
# ordered: a name is filed under the first family that matches, so the cuff of a
# skirt (`sl_left_cuff_skirt_f`) is a skirt part, not a sleeve part
FAMILY_RULES: list[tuple[str, str]] = [
    (r"skirt", "skirt"),
    (r"pant", "pant"),
    (r"torso", "torso"),
    (r"cuff|sleeve", "sleeve"),
    (r"^(wb_|waistband)", "waistband"),
    (r"collar", "collar"),
    (r"hood", "hood"),
]

FAMILY_WORD = {
    "skirt": "a skirt",
    "pant": "trousers",
    "torso": "a bodice",
    "sleeve": "a sleeve",
    "waistband": "a waistband",
    "collar": "a collar",
    "hood": "a hood",
}

# what a request can legitimately come back as.  Anything not listed here is not
# judged at all — the catalog has 2 293 names and none of them should be refused
# because this table had no row for it.
# (pattern, families it may be made of, the pieces it is sewn from)
#
# The third column is what goes into the prompt. A pattern model that is handed
# "a women nursing bra, innerwear garment" is being told who wears it; handed
# "made of two cups, an underband and two shoulder straps" it is being told what
# to draw. The garment is the subject here — there is no person in this pipeline.
GARMENT_RULES: list[tuple[str, frozenset[str], str]] = [
    # innerwear tops: cups, band, straps — a bodice or a sleeve, never a skirt
    (r"bra|bralette|bandeau|bustier|corset|corslet|binder|triangle|bralet|"
     r"torsolette|slip|chemise|teddy|babydoll|cami", frozenset({"torso", "sleeve"}),
     "two cups, an underband and two shoulder straps"),
    # bottoms
    (r"skirt|kilt|sarong|petticoat|tutu", frozenset({"skirt"}),
     "a front panel, a back panel and a waistband"),
    (r"brief|thong|panties|panty|knicker|hipster|boyshort",
     frozenset({"torso", "skirt", "pant"}),
     "a front panel, a back gusset and an elastic waistband"),
    (r"trouser|jeans|pant|short|legging|jogger|capri|culotte|chino|dungaree|"
     r"overall|jumpsuit|romper|playsuit", frozenset({"pant"}),
     "a front leg, a back leg and a waistband"),
    # whole-body garments can be any of the parcels
    (r"dress|gown|robe|kimono|hanbok|sari|saree|caftan|kaftan|abaya|djellaba|"
     r"thobe|tunic|dashiki", frozenset({"torso", "skirt", "sleeve"}),
     "a bodice and a skirt, joined at the waist"),
    # tops and outer layers
    (r"hoodie|sweatshirt|sweater|jumper|cardigan", frozenset({"torso", "sleeve", "collar", "hood"}),
     "a front, a back, two sleeves and a hood"),
    (r"shirt|t-?shirt|tee|polo|top|blouse", frozenset({"torso", "sleeve", "collar", "hood"}),
     "a front, a back, two sleeves and a collar"),
    (r"jacket|coat|blazer|vest|waistcoat|poncho", frozenset({"torso", "sleeve", "collar", "hood"}),
     "a front, a back, two sleeves and a collar"),
    (r"swim|bikini|maillot|bather|tankini|monokini", frozenset({"torso", "pant", "skirt"}),
     "a front, a back and straps"),
]

DEFAULT_PARTS = "a front panel and a back panel"

# small innerwear has a size as well as a shape
SMALL_RULES = (r"bra|bralette|bandeau|brief|pant|thong|bikini|underwear|"
               r"knicker|boxer|boyshort|hipster|string")
SMALL_MAX_SIDE_CM = 60.0
SMALL_MAX_AREA_CM2 = 3000.0


# PatternMaker's vocabulary comes from GarmentCodeData: a fixed list of 77 classes
# — torso, sleeve, collar, hood, skirt, waistband and trouser panels. There is no
# cup, no underband and no gusset, so a garment built from those cannot be drafted
# at all: the model rounds the request to the nearest class it does have. Four
# attempts at a bra produced skirt_front, skirt_back, wb_front and wb_back, with
# and without a hint. Saying so in one second is better than saying it in two
# minutes of GPU.
NO_CLASS_RULES: list[tuple[str, str]] = [
    (r"\bbra\b|brassi|bralette|bandeau|bustier|corset|bralet|torsolette|binder",
     "cups, an underband or straps"),
    (r"\bbriefs?\b|thong|panties|panty|knicker|hipster|boyshort|gusset|jockstrap",
     "a gusset or a leg opening"),
]

VOCABULARY = ("torso, sleeve, collar, hood, skirt, waistband and trouser panels")


# ------------------------------------------------------------- rule readings
def _rule_missing(garment: str) -> str | None:
    name = str(garment or "").lower()
    for pattern, missing in NO_CLASS_RULES:
        if re.search(pattern, name):
            return missing
    return None


def _rule_row(garment: str) -> tuple[frozenset[str], str] | None:
    name = str(garment or "").strip().lower()
    for pattern, families, parts_ in GARMENT_RULES:
        if re.search(pattern, name):
            return families, parts_
    return None


def _rule_small(garment: str) -> bool:
    return bool(re.search(SMALL_RULES, str(garment or "").lower()))


# ------------------------------------------------------------- the index ----
# {name: {name, audiences, categories, families, parts, draftable, missing,
#         size_limited}} — read once, at import.
INDEX: dict[str, dict[str, Any]] = {}
LOAD_ERROR: str | None = None


def _entry(name: str, audiences: list[str] | None = None,
           categories: list[str] | None = None) -> dict[str, Any]:
    """One garment, expanded from the rules."""
    row = _rule_row(name)
    families, parts_ = row if row else (None, DEFAULT_PARTS)
    missing = _rule_missing(name)
    return {
        "name": name,
        "audiences": audiences or [],
        "categories": categories or [],
        "families": sorted(families) if families else [],
        "parts": parts_,
        "draftable": missing is None,
        "missing": missing,
        "size_limited": _rule_small(name),
    }


def build_entries() -> list[dict[str, Any]]:
    """Every garment in the catalog, expanded. The file is this, written down."""
    from . import catalog          # local: catalog.menu() reads this module

    cat = catalog.catalog()
    seen: dict[str, dict[str, list[str]]] = {}
    for audience in cat["audiences"]:
        for group in audience["categories"]:
            for name in group["garments"]:
                slot = seen.setdefault(name, {"audiences": [], "categories": []})
                if audience["id"] not in slot["audiences"]:
                    slot["audiences"].append(audience["id"])
                if group["id"] not in slot["categories"]:
                    slot["categories"].append(group["id"])
    return [_entry(name, seen[name]["audiences"], seen[name]["categories"])
            for name in sorted(seen)]


def load(path: Path | None = None) -> dict[str, dict[str, Any]]:
    """Read `data/garments.json`. Missing or broken is survivable, not silent."""
    global INDEX, LOAD_ERROR
    target = Path(path) if path else DATA_PATH
    try:
        payload = json.loads(target.read_text())
        entries = payload.get("garments") or []
        INDEX = {str(row["name"]): row for row in entries if isinstance(row, dict)
                 and row.get("name")}
        LOAD_ERROR = None if INDEX else "no garments in the file"
    except FileNotFoundError:
        INDEX, LOAD_ERROR = {}, f"{target.name} is missing"
    except (ValueError, KeyError, TypeError) as exc:
        INDEX, LOAD_ERROR = {}, f"{target.name} is unreadable: {exc}"
    return INDEX


def write(path: Path | None = None) -> Path:
    """Expand the catalog over the rules and write the file the app loads."""
    target = Path(path) if path else DATA_PATH
    entries = build_entries()
    payload = {
        "version": 1,
        "note": ("every garment in data/catalog.json, expanded over the rules in "
                 "app/garments.py: the families a draft may be made of, the pieces "
                 "it is described by, and whether PatternMaker has a class for it. "
                 "Regenerate with `python -m app.garments --write`."),
        "count": len(entries),
        "garments": entries,
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(_dumps(payload))
    load(target)
    return target


def _dumps(payload: dict[str, Any]) -> str:
    """One garment per line.

    Pretty-printed, this file was 13 000 lines and 460 kB, and finding one
    garment in it meant scrolling. One line per garment is 1 648 lines, greps
    cleanly, and diffs a single entry when a rule changes.
    """
    head = {key: value for key, value in payload.items() if key != "garments"}
    lines = ["{"]
    for key, value in head.items():
        lines.append(f" {json.dumps(key)}: {json.dumps(value)},")
    lines.append(' "garments": [')
    rows = payload.get("garments") or []
    for index, row in enumerate(rows):
        comma = "," if index < len(rows) - 1 else ""
        lines.append("  " + json.dumps(row, ensure_ascii=False) + comma)
    lines.append(" ]")
    lines.append("}")
    return "\n".join(lines) + "\n"


def info() -> dict[str, Any]:
    """What the loaded index says about itself — surfaced in /api/capabilities."""
    return {
        "count": len(INDEX),
        "source": DATA_PATH.name,
        "error": LOAD_ERROR,
        "undraftable": sum(1 for row in INDEX.values() if row.get("draftable") is False),
    }


def undraftable() -> list[str]:
    """The garment names PatternMaker has no class for, sorted."""
    if INDEX:
        return sorted(name for name, row in INDEX.items() if row.get("draftable") is False)
    return sorted(name for name in _catalog_names() if _rule_missing(name))


def _catalog_names() -> list[str]:
    from . import catalog

    return [name for audience in catalog.catalog()["audiences"]
            for group in audience["categories"] for name in group["garments"]]


# ------------------------------------------------------------- public lookups
def no_class_for(garment: str) -> str | None:
    """What the vocabulary is missing for this garment, or None if it has it."""
    row = INDEX.get(str(garment or ""))
    if row is not None:
        return None if row.get("draftable", True) else row.get("missing") or ""
    return _rule_missing(garment)


def family_of(panel_name: str) -> str | None:
    """The garment family a panel class belongs to, or None if unrecognised."""
    name = str(panel_name).strip().lower()
    for pattern, family in FAMILY_RULES:
        if re.search(pattern, name):
            return family
    return None


def expected_families(garment: str) -> frozenset[str] | None:
    """The families a draft of `garment` may be made of. None = do not judge."""
    row = INDEX.get(str(garment or ""))
    if row is not None:
        families = row.get("families") or []
        return frozenset(families) if families else None
    rule = _rule_row(garment)
    return rule[0] if rule else None


def parts(garment: str) -> str:
    """The pieces a `garment` is sewn from — the subject of the prompt.

    PatternMaker reads a description of a garment and predicts panels; naming
    the panels it is supposed to draw is the closest thing to an instruction this
    model accepts. Unknown garments get the plain two-panel answer rather than a
    guess.
    """
    row = INDEX.get(str(garment or ""))
    if row is not None:
        return row.get("parts") or DEFAULT_PARTS
    rule = _rule_row(garment)
    return rule[1] if rule else DEFAULT_PARTS


def is_small(garment: str) -> bool:
    row = INDEX.get(str(garment or ""))
    if row is not None:
        return bool(row.get("size_limited"))
    return _rule_small(garment)


# read at import: the application loads the garment list once, not per request
load()


if __name__ == "__main__":                              # pragma: no cover - CLI
    if "--check" in sys.argv:
        fresh = {row["name"]: row for row in build_entries()}
        stale = sorted(set(fresh) - set(INDEX)) or sorted(set(INDEX) - set(fresh))
        drift = [name for name in fresh if name in INDEX and
                 {k: v for k, v in fresh[name].items() if k != "audiences" and k != "categories"} !=
                 {k: v for k, v in INDEX[name].items() if k != "audiences" and k != "categories"}]
        if stale or drift or LOAD_ERROR:
            print(f"garments.json is stale: {len(stale)} missing, {len(drift)} changed "
                  f"{LOAD_ERROR or ''}".strip())
            raise SystemExit(1)
        print(f"garments.json is current: {len(INDEX)} garments")
        raise SystemExit(0)
    written = write()
    print(f"wrote {written} · {len(INDEX)} garments · "
          f"{info()['undraftable']} not draftable")


# ------------------------------------------------------------------- spans
def spans(spec: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Every panel's bounding box in cm: {name: (width, height)}."""
    pattern = (spec or {}).get("pattern") if isinstance(spec, dict) else None
    pattern = pattern if isinstance(pattern, dict) else {}
    panels = pattern.get("panels") or {}
    out: dict[str, tuple[float, float]] = {}
    if not isinstance(panels, dict):
        return out
    for name, panel in panels.items():
        if not isinstance(panel, dict):
            continue
        xs: list[float] = []
        ys: list[float] = []
        for vertex in panel.get("vertices") or []:
            try:
                xs.append(float(vertex[0]))
                ys.append(float(vertex[1]))
            except (TypeError, ValueError, IndexError):
                continue
        if len(xs) < 3:
            continue
        out[str(name)] = (max(xs) - min(xs), max(ys) - min(ys))
    return out


# ------------------------------------------------------------------- audit
def mismatch(garment: str, panels: dict[str, tuple[float, float]]) -> str | None:
    """The garment the model drafted is not the garment that was asked for."""
    families: dict[str, list[str]] = {}
    for name in panels:
        family = family_of(name)
        if family:
            families.setdefault(family, []).append(str(name))
    expected = expected_families(garment)
    if not (expected and families) or (set(families) & expected):
        return None
    made = " and ".join(FAMILY_WORD[f] for f in sorted(families))
    names = describe(sorted(n for group in families.values() for n in group))
    return (f"the draft is {made} ({names}), not a {garment} — "
            f"draft the {garment} itself")


def size_problems(garment: str, panels: dict[str, tuple[float, float]]) -> list[str]:
    """A small garment that came back the size of a coat."""
    if not panels or not is_small(garment):
        return []
    widest = max((max(w, h) for w, h in panels.values()), default=0.0)
    area = sum(w * h for w, h in panels.values())
    if widest > SMALL_MAX_SIDE_CM:
        return [f"a {garment} is not {widest:.0f} cm across — "
                f"the biggest panel is larger than the garment"]
    if area > SMALL_MAX_AREA_CM2:
        return [f"a {garment} does not use {area:.0f} cm² of cloth"]
    return []


def audit(garment: str, panels: dict[str, tuple[float, float]]) -> list[str]:
    """Problems the request and the draft disagree about. Empty = no objection."""
    if not panels:
        return []
    found = []
    wrong = mismatch(garment, panels)
    if wrong:
        found.append(wrong)
    found.extend(size_problems(garment, panels))
    return found


def describe(panels: Iterable[str]) -> str:
    """`skirt_front, skirt_back (+3 more)` — for a log line, never for a prompt."""
    names = [str(n) for n in panels]
    if not names:
        return "none"
    if len(names) <= 3:
        return ", ".join(names)
    return ", ".join(names[:3]) + f" (+{len(names) - 3} more)"
