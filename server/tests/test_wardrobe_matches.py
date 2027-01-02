"""Wardrobe matches (Edna-asked): catalogue garments valid for an
avatar's age + sex/gender, ranked gender-exact first; Edna RAG sources
ride along only when her corpus answers (never fabricated)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.garment.wardrobe import wardrobe_matches  # noqa: E402


@pytest.fixture()
def edna_tmp(tmp_path, monkeypatch):
    # Point Edna's local corpus at a throwaway (empty) store so the test
    # never touches a real corpus.db in the repo.
    monkeypatch.setenv("EDNA_LOCAL_CORPUS_DB", str(tmp_path / "corpus.db"))
    return tmp_path


def test_matches_obey_age_and_gender(edna_tmp):
    out = wardrobe_matches(age=25, sex="female", limit=50)
    assert out["age"] == 25 and out["sex"] == "female"
    assert out["source"] == "edna-rag+catalogue"
    assert out["matches"], "expected catalogue matches for a 25y female avatar"
    for m in out["matches"]:
        assert m["sex"] == "female"
        assert m["min_age"] <= 25 <= m["max_age"]
        assert m["outfit_id"] and m["name"] and m["reason"]
        assert "female" in m["reason"] and "25y" in m["reason"]


def test_gender_exact_ranks_before_unisex(edna_tmp):
    out = wardrobe_matches(age=30, sex="male", limit=100)
    exact = [i for i, m in enumerate(out["matches"]) if "unisex" not in m["reason"]]
    unisex = [i for i, m in enumerate(out["matches"]) if "unisex" in m["reason"]]
    assert exact and unisex
    assert max(exact) < min(unisex)
    # Outfit ids are unique and stable-shaped gallery ids.
    ids = [m["outfit_id"] for m in out["matches"]]
    assert len(ids) == len(set(ids))
    assert all(i.endswith("-m") for i in ids)


def test_unfiltered_still_ranked_and_limited(edna_tmp):
    out = wardrobe_matches(limit=5)
    assert out["age"] is None and out["sex"] is None
    assert len(out["matches"]) == 5


def test_invalid_inputs_refused(edna_tmp):
    with pytest.raises(ValueError):
        wardrobe_matches(age=25, sex="robot")
    with pytest.raises(ValueError):
        wardrobe_matches(age=999, sex="female")


def test_edna_sources_never_fabricated(edna_tmp):
    # Empty corpus -> no sources, but matches still return.
    out = wardrobe_matches(age=25, sex="female", limit=3)
    assert out["matches"]
    assert out["edna_sources"] == []
