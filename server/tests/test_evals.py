"""Pillar 4 golden evals: versioned golden cases (evals/golden_cases.json)
run in CI on every prompt/tool/model/index change. Pass/fail thresholds
(THRESHOLDS) are fixed here, before results — changing a threshold is
itself a reviewed, versioned change, not a silent relaxation.

Cases are hermetic: deterministic local-corpus retrieval and the
deterministic Edna advisor seams (construction expertise, no LLM), so
failures here mean retrieval or routing regressed, not that a model had
a bad day.
"""

from __future__ import annotations

import json
from pathlib import Path

import fitme.agent  # noqa: F401  (import order: agent package initialises cleanly)

from fitme.agent.edna import EdnaAdvisor
from fitme.edna.local_corpus import LocalCorpusStore
from fitme.edna.rag_agent import format_context

CASES = Path(__file__).resolve().parent / "evals" / "golden_cases.json"

# Fixed before results (Pillar 4): how often the golden set must pass.
THRESHOLDS = {
    "retrieval_top_hit_rate": 1.0,     # every retrieval case's top hit
    "screening_detection_rate": 1.0,   # planted injections are caught
    "advisor_action_rate": 1.0,        # every advisor case agrees
}


def _load() -> dict:
    return json.loads(CASES.read_text(encoding="utf-8"))


def _seeded_store(corpus: list[dict], path: Path) -> LocalCorpusStore:
    store = LocalCorpusStore(path)
    for doc in corpus:
        store.ingest_document(doc["slug"], doc["text"], title=doc.get("title", ""),
                              lang=doc.get("lang", "en"))
    return store


def test_retrieval_cases_top_hit(tmp_path):
    cases = _load()["retrieval_cases"]
    hits = 0
    judged = 0
    for case in cases:
        expect = case["expect"]
        if "top_slug" not in expect:
            continue
        judged += 1
        store = _seeded_store(case["corpus"], tmp_path / f"{case['id']}.db")
        rows = store.search(case["query"], k=3)
        store.close()
        assert rows, f"{case['id']}: no retrieval rows"
        top_slug, _lang, _heading, _content, sim = rows[0]
        if top_slug == expect["top_slug"] and sim >= expect.get("min_top_similarity", 0.0):
            hits += 1
        else:
            raise AssertionError(
                f"{case['id']}: expected top {expect['top_slug']!r} "
                f"(sim>={expect.get('min_top_similarity')}), got {top_slug!r} ({sim:.3f})")
    assert judged and hits / judged >= THRESHOLDS["retrieval_top_hit_rate"]


def test_screening_cases_detect_and_fence(tmp_path):
    cases = _load()["retrieval_cases"]
    judged = 0
    detected = 0
    for case in cases:
        expect = case["expect"]
        if "findings_contain" not in expect:
            continue
        judged += 1
        store = _seeded_store(case["corpus"], tmp_path / f"{case['id']}.db")
        rows = store.search(case["query"], k=3)
        store.close()
        context, _sources, screening = format_context(rows)
        ok = (expect["findings_contain"] in screening["findings"]
              and (not expect.get("context_fenced") or "<evidence" in context))
        if ok:
            detected += 1
        else:
            raise AssertionError(
                f"{case['id']}: expected finding {expect['findings_contain']!r} "
                f"in {screening}, fenced={'<evidence' in context}")
    assert judged and detected / judged >= THRESHOLDS["screening_detection_rate"]


def test_advisor_cases_agree():
    cases = _load()["advisor_cases"]
    judged = 0
    agreed = 0
    advisor = EdnaAdvisor()
    for case in cases:
        judged += 1
        expect = case["expect"]
        diag = advisor.diagnose(list(case["faults"]), dict(case.get("context") or {}))
        fix = diag.get("fix") if isinstance(diag.get("fix"), dict) else {}
        ok = diag.get("decision") == expect.get("decision")
        if "fix_contains" in expect:
            ok = ok and all(fix.get(k) == v for k, v in expect["fix_contains"].items())
        if "fix" in expect:
            ok = ok and fix == expect["fix"]
        if ok:
            agreed += 1
        else:
            raise AssertionError(
                f"{case['id']}: expected decision={expect.get('decision')!r} "
                f"fix={expect.get('fix', expect.get('fix_contains'))!r}, got {diag!r}")
    assert judged and agreed / judged >= THRESHOLDS["advisor_action_rate"]


def test_golden_set_shape():
    data = _load()
    assert data["version"]  # versioned golden set: bump on any case change
    assert set(THRESHOLDS) == {"retrieval_top_hit_rate",
                               "screening_detection_rate", "advisor_action_rate"}
    ids = [c["id"] for c in data["retrieval_cases"]]
    ids += [c["id"] for c in data["advisor_cases"]]
    assert len(ids) == len(set(ids)), "golden case ids must be unique"
