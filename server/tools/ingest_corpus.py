"""Populate the embedded local corpus store from a markdown/text tree.

    python tools/ingest_corpus.py CORPUS_DIR [--db PATH]

Walks CORPUS_DIR for .md/.txt files (the offline Edna repo's corpus export
or an in-repo docs tree), detects language per file, and writes chunked,
embeddings-ready rows into the local-first SQLite store
(`fitme.edna.local_corpus.LocalCorpusStore`; default path from
EDNA_LOCAL_CORPUS_DB / FITME_DATA_ROOT). Re-running replaces documents by
slug, so the ingest is idempotent. With the store populated, Edna answers
from the embedded corpus with no Supabase/Postgres dependency; unset
SUPABASE_DB_URL (or FITME_RAG_STORE=local) selects this path at runtime.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fitme.edna.local_corpus import LocalCorpusStore  # noqa: E402
from fitme.edna.rag_agent import detect_lang  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="ingest_corpus",
        description="Ingest a markdown/text corpus tree into the embedded local store.")
    p.add_argument("corpus_dir", help="directory tree of .md/.txt documents")
    p.add_argument("--db", default=None,
                   help="store path (default: EDNA_LOCAL_CORPUS_DB or <FITME_DATA_ROOT>/edna/corpus.db)")
    a = p.parse_args(argv)
    root = Path(a.corpus_dir)
    if not root.is_dir():
        p.error(f"corpus dir not found: {root}")
    store = LocalCorpusStore(a.db) if a.db else LocalCorpusStore()
    files = sorted([*root.rglob("*.md"), *root.rglob("*.txt")])
    total_chunks = 0
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if not text.strip():
            continue
        slug = path.relative_to(root).with_suffix("").as_posix()
        title = path.stem.replace("_", " ").replace("-", " ").strip().title()
        n = store.ingest_document(slug, text, title=title, lang=detect_lang(text),
                                  source=str(path))
        total_chunks += n
        print(f"{slug}: {n} chunks")
    print(f"done: {len(files)} files, {total_chunks} chunks -> {store.path} "
          f"({store.documents()} documents, {store.count()} chunks stored)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
