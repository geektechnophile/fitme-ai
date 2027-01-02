"""Wardrobe matches for one avatar (Edna-asked, catalogue-grounded).

Given an avatar's age and sex/gender, rank the catalogue garments that
avatar may validly wear — the same Entry rules the gallery and the fit
pipeline enforce (gender male|female|unisex, min_age..max_age) — and say
why each matches. Ranking is deterministic: gender-exact entries first,
then narrower age windows, then name.

"Asking Edna" is the RAG half: the endpoint also retrieves from Edna's
corpus (local store by default, Supabase when configured) with an
age/gender wardrobe query and returns the source chunks alongside the
matches. When her corpus is empty or unreachable the catalogue matches
still return, with ``edna_sources`` empty — never a fabricated answer.
"""

from __future__ import annotations


def _edna_sources(age, sex) -> list[dict]:
    try:
        from fitme.edna.rag_agent import retrieve_rows

        who = f"{age}-year-old {sex}" if age is not None else (sex or "all-age")
        rows, _lang = retrieve_rows(
            f"wardrobe recommendations for a {who} avatar: garments, fabrics, fit and occasions",
            k=3)
    except Exception:
        return []
    out = []
    for slug, _lang, heading, _content, sim in rows or []:
        out.append({"slug": slug, "heading": heading, "similarity": round(float(sim), 4)})
    return out


def wardrobe_matches(age=None, sex: str | None = None, limit: int = 12) -> dict:
    """Catalogue garments valid for an avatar of this age/sex, ranked.

    ``age``/``sex`` may be omitted (unfiltered catalogue, still ranked).
    """
    from fitme.library import builds

    wanted_sex = str(sex or "").strip().lower() or None
    if wanted_sex not in (None, "male", "female", "unisex"):
        raise ValueError("sex must be male, female, or unisex")
    wanted_age = None
    if age is not None and str(age).strip() != "":
        wanted_age = int(float(age))
        if not 0 <= wanted_age <= 120:
            raise ValueError("age must be between 0 and 120")

    ranked = []
    for b in builds():
        entry = b.entry
        if wanted_sex and wanted_sex != "unisex" and b.sex != wanted_sex:
            continue
        if wanted_age is not None and not entry.min_age <= wanted_age <= entry.max_age:
            continue
        exact_gender = 0 if entry.gender != "unisex" else 1
        window = entry.max_age - entry.min_age
        style = f" ({b.variant})" if b.variant else ""
        bits = [b.sex, f"ages {entry.min_age}–{entry.max_age}"]
        if wanted_age is not None:
            bits.append(f"avatar {wanted_age}y")
        if entry.gender == "unisex":
            bits.append("unisex")
        ranked.append((exact_gender, window, entry.name.lower(), b.id, {
            "outfit_id": b.id,
            "name": f"{entry.name}{style}",
            "category": entry.category,
            "sex": b.sex,
            "min_age": entry.min_age,
            "max_age": entry.max_age,
            "default_fabric": entry.fabric,
            "reason": " · ".join(bits),
        }))
    ranked.sort(key=lambda t: t[:4])
    matches = [row for *_key, row in ranked[:limit]]
    return {
        "age": wanted_age,
        "sex": wanted_sex,
        "matches": matches,
        "edna_sources": _edna_sources(wanted_age, wanted_sex or "all"),
        "source": "edna-rag+catalogue",
    }
