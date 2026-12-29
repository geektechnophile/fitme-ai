"""Coverage proof: all 100 catalog garments draft and pass the same QA."""

from __future__ import annotations

import time

import pytest

from pattern.catalog import build_catalog, catalog_index, find
from pattern.drafter.blocks import draft
from pattern.drafter.measure import body
from pattern.drafter.qa import run_qa

CATALOG = build_catalog()


def test_catalog_size_and_balance():
    assert len(CATALOG) == 100
    assert sum(1 for s in CATALOG if s.gender == "male") == 50
    assert sum(1 for s in CATALOG if s.gender == "female") == 50


def test_ids_and_names_are_unique():
    assert len({s.id for s in CATALOG}) == 100
    assert len({(s.gender, s.name) for s in CATALOG}) == 100


def test_catalog_covers_every_silhouette():
    kinds = {s.design.silhouette for s in CATALOG}
    assert kinds == {"top", "dress", "skirt", "trousers"}


def test_specs_are_coherent():
    for spec in CATALOG:
        if spec.design.silhouette in {"skirt", "trousers"}:
            assert spec.sleeve == "none"
        if spec.design.silhouette == "dress":
            assert spec.design.darts is False
        assert spec.gender == spec.avatar.split("-")[0]


def test_index_json_round_trips():
    data = catalog_index()
    assert data["count"] == 100
    assert data["by_gender"] == {"male": 50, "female": 50}
    assert len(data["items"]) == 100
    assert all("design" in item for item in data["items"])


def test_find_returns_the_requested_item():
    spec = find("f-045")
    assert spec.id == "f-045"
    with pytest.raises(KeyError):
        find("does-not-exist")


def test_every_garment_drafts_and_passes_qa():
    started = time.time()
    failures = []
    worst = 0.0
    for spec in CATALOG:
        d = draft(spec, body(spec.avatar))
        report = run_qa(d)
        worst = max(worst, max((abs(s.net_mm) for s in report.seams), default=0.0))
        if not report.passed:
            failures.append((spec.id, report.failures[:2]))
    assert not failures, failures[:5]
    assert worst < 1e-6
    assert time.time() - started < 120.0
