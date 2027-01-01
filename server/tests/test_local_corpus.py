"""Consolidation: embedded local corpus store (local-first RAG default)."""

import fitme.edna.rag_agent as rag_agent
from fitme.edna.local_corpus import LocalCorpusStore, chunk_text


def test_chunk_text_respects_paragraphs_and_cap():
    text = ("Para one. " + "x " * 10 + "\n\nPara two here.\n\n" + "y" * 2500)
    chunks = chunk_text(text, max_chars=900)
    assert all(len(c) <= 900 for c in chunks)
    assert any("Para one" in c for c in chunks)
    assert len(chunks) >= 4  # oversized paragraph hard-split


def test_ingest_and_hybrid_search(tmp_path):
    store = LocalCorpusStore(tmp_path / "corpus.db")
    n = store.ingest_document(
        "tee-basics",
        "A classic tee is cut from single jersey. The shoulder seam sits on "
        "the shoulder point, lowered 2 cm from the neckline.\n\n"
        "Sleeve hems are double-needled with a 5 mm topstitch.",
        title="Tee Basics")
    assert n == 1  # both paragraphs fit one chunk
    assert store.count() == 1 and store.documents() == 1
    rows = store.search("where does the shoulder seam sit", k=3)
    assert rows and rows[0][0] == "tee-basics" and rows[0][4] > 0
    assert store.search("quantum chromodynamics fretboard", k=3) == [] or \
        store.search("quantum chromodynamics fretboard", k=3)[0][4] < rows[0][4]


def test_replace_document_is_idempotent(tmp_path):
    store = LocalCorpusStore(tmp_path / "corpus.db")
    store.ingest_document("doc", "alpha bravo charlie", title="Doc")
    store.ingest_document("doc", "delta echo foxtrot golf", title="Doc")
    assert store.documents() == 1 and store.count() == 1
    assert store.search("delta echo", k=1)[0][0] == "doc"


def test_rag_agent_local_path_and_store_selection(tmp_path, monkeypatch):
    store = LocalCorpusStore(tmp_path / "corpus.db")
    store.ingest_document("kurta-notes",
                          "The kurta side slit opens 25 cm from the hem.",
                          title="Kurta Notes", lang="en")
    monkeypatch.setattr(rag_agent, "_local_store", store)
    monkeypatch.setenv("FITME_RAG_STORE", "local")
    assert rag_agent.rag_store() == "local"
    rows, lang = rag_agent.retrieve_rows("how long is the kurta side slit")
    assert lang == "en" and rows and rows[0][0] == "kurta-notes"
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.delenv("FITME_RAG_STORE", raising=False)
    assert rag_agent.rag_store() == "local"  # hermetic default, no Supabase needed
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://x")
    assert rag_agent.rag_store() == "supabase"  # scale-out adapter when configured
