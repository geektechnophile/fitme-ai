"""The in-process Edna service: Edna's six tool contracts as typed calls.

Ported from geektechnophile/Edna `mcp_server/edna_mcp_server.py` tool
functions (same names, same result shapes) so fitme calls Edna directly
in-process — there is no MCP server or client anywhere in this codebase.

Boundary (see docs/architecture/unified-architecture.md): `ingest_drive_pending` (the offline
ingestion CLI in the Edna repo) is NOT vendored; in-process it raises
EdnaBackendUnavailable with routing guidance. `analyze_image` IS vendored
(fitme.edna.visuals, merged with the avatar backend).
"""

from __future__ import annotations

import os
import re
import time

from fitme.edna import rag_agent
from fitme.edna.log import log_event
from fitme.edna.rag_agent import EdnaBackendUnavailable

TOOL_NAMES = ["ask_edna", "search_corpus", "analyze_image",
              "ingest_drive_pending", "ingestion_status", "edna_health"]

TOOL_DESCRIPTIONS = {
    "ask_edna": "Full RAG answer: persona reply + source URLs + retrieved chunks.",
    "search_corpus": "Retrieval only (no LLM call): chunk text + doc/heading/similarity.",
    "analyze_image": "Vision description + OCR + CLIP neighbours with a grounded answer.",
    "ingest_drive_pending": "Run one local-folder corpus ingestion pass (PENDING -> COMPLETED/FAILED).",
    "ingestion_status": "Registry counts + currently failed ingestion files.",
    "edna_health": "Capabilities/config presence (no secrets).",
}


def _stub() -> bool:
    return os.environ.get("EDNA_STUB") == "1"


def _rag_k() -> int:
    return int(os.environ.get("EDNA_RAG_K", "6"))


_URL_USERINFO_RE = re.compile(r"://[^@\s/]+@")


def _safe_error(e: BaseException) -> str:
    """Log-safe error text: type + message with URL userinfo (the
    credentials inside SUPABASE_DB_URL) redacted. Health surfaces
    expose only booleans; this keeps the tool-call log equally clean."""
    msg = _URL_USERINFO_RE.sub("://***@", str(e))
    return f"{type(e).__name__}: {msg[:200]}"


class EdnaService:
    """Edna's knowledge backend in-process. Dependencies are injectable for
    tests: `connect` (DB-API connection factory), `embed` (text -> vector
    literal), `chat` (question, context -> answer text). Defaults come from
    `fitme.edna.rag_agent` (env-driven Supabase + BGE-M3 + Ollama)."""

    def __init__(self, *, connect=None, embed=None, chat=None):
        self._connect = connect
        self._embed = embed
        self._chat = chat

    # -- capability probes ---------------------------------------------------

    def configured(self) -> bool:
        """Corpus configured: Supabase URL present, or the embedded local
        store holds chunks (local-first default needs no external DB)."""
        if os.environ.get("SUPABASE_DB_URL"):
            return True
        try:
            from fitme.edna import rag_agent
            from fitme.edna.local_corpus import LocalCorpusStore

            return LocalCorpusStore().count() > 0
        except Exception:
            return False

    def ping(self) -> bool:
        """One bounded round-trip: SELECT 1 against the corpus DB."""
        conn = (self._connect or rag_agent.default_connect)()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            return True
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def health(self) -> dict:
        """Mirrors Edna's edna_health tool (booleans/URLs only, never secrets)
        plus the in-process extras."""
        return {
            "service": "edna",
            "version": 1,
            "mode": "inprocess",
            "stub": _stub(),
            "tools": list(TOOL_NAMES),
            "supabase_configured": bool(os.environ.get("SUPABASE_DB_URL")),
            "rag_store": rag_agent.rag_store(),
            "corpus_configured": self.configured(),
            "ollama_host": rag_agent.ollama_host(),
            "ollama_model": rag_agent.ollama_model(),
            "embeddings": rag_agent.embeddings_available(),
        }

    def tools(self) -> list[dict]:
        return [{"name": name, "description": TOOL_DESCRIPTIONS[name]}
                for name in TOOL_NAMES]

    # -- the tools ------------------------------------------------------------

    def ask(self, question: str, lang: str | None = None) -> dict:
        """Edna's ask_edna: full cited answer from the corpus."""
        question = (question or "").strip()
        if not question:
            raise ValueError("question is empty")
        try:  # unified trace: the question itself is hashed, never stored raw
            from fitme.contracts.trace import emit as _trace_emit
            _trace_emit("edna", "ask_edna", status="started",
                        inputs={"question": question}, metrics={"lang": lang})
        except Exception:
            pass
        if _stub():
            try:
                from fitme.contracts.trace import emit as _trace_emit
                _trace_emit("edna", "ask_edna", status="skipped", mode="stub")
            except Exception:
                pass
            return {"answer": "[stub] Edna stub answer.", "lang": lang or "en",
                    "sources": [], "retrieved": [], "stub": True}
        try:
            res = rag_agent.answer_question(
                question, lang=lang or None, k=_rag_k(),
                connect=self._connect, embed=self._embed, chat=self._chat)
        except Exception as exc:
            try:
                from fitme.contracts.trace import emit as _trace_emit
                _trace_emit("edna", "ask_edna", status="failed", level="ERROR",
                            errors=[f"{type(exc).__name__}: {exc}"])
            except Exception:
                pass
            raise
        try:
            from fitme.contracts.trace import emit as _trace_emit
            _trace_emit("edna", "ask_edna", status="passed",
                        citations=[str(s) for s in (res.get("sources") or [])][:10],
                        metrics={"retrieved": len(res.get("retrieved") or []),
                                 "answer_chars": len(str(res.get("answer") or ""))})
        except Exception:
            pass
        return {
            "answer": res["answer"],
            "lang": res["lang"],
            "sources": res["sources"],
            "retrieved": [
                {"slug": slug, "heading": heading, "similarity": round(float(sim), 4)}
                for slug, heading, sim in res["retrieved"]
            ],
            "evidence": res.get("evidence", []),
            "screening": res.get("screening", {}),
        }

    def search(self, query: str, top_k: int = 6, lang: str | None = None) -> dict:
        """Edna's search_corpus: retrieval only, no LLM generation."""
        query = (query or "").strip()
        if not query:
            raise ValueError("query is empty")
        k = max(1, min(int(top_k or 6), 20))
        if _stub():
            return {"lang": lang or "en", "results": [], "stub": True}
        rows, used_lang = rag_agent.retrieve_rows(
            query, lang=lang or None, k=k,
            connect=self._connect, embed=self._embed)
        import hashlib
        import time

        from fitme.contracts import ingress

        _now = time.time()
        findings: set[str] = set()
        pii_redacted = 0
        results = []
        for slug, row_lang, heading, content, sim in rows:
            screened = ingress.screen_text(content)
            findings.update(screened.findings)
            pii_redacted += screened.pii_redacted
            results.append({
                "slug": slug, "lang": row_lang, "heading": heading,
                "similarity": round(float(sim), 4), "content": screened.text,
                "evidence": {"source": slug, "heading": heading,
                             "version": hashlib.sha256(
                                 (content or "").encode()).hexdigest()[:12],
                             "similarity": round(float(sim), 4),
                             "retrieved_at": _now}})
        return {
            "lang": used_lang,
            "screening": {"findings": sorted(findings),
                          "pii_redacted": pii_redacted},
            "results": results,
        }

    def ingestion_status(self) -> dict:
        """Registry counts + failed files, from the vendored SQLite registry."""
        if _stub():
            return {"counts": {}, "failed": [], "stub": True}
        from fitme.edna.registry import Registry

        try:
            reg = Registry()
        except Exception as e:
            # e.g. registry path unwritable in a locked-down image: report
            # instead of failing the tool call (Edna's shape keeps counts/failed).
            return {"counts": {}, "failed": [],
                    "error": f"registry unavailable: {type(e).__name__}: {e}"}
        try:
            failed = []
            for row in reg.all_failed()[:20]:
                failed.append({
                    "filename": row.get("filename"),
                    "error": row.get("error") or row.get("error_text") or "",
                    "updated_at": row.get("updated_at"),
                })
            return {"counts": reg.stats(), "failed": failed, "db": str(reg.db_path)}
        finally:
            reg.close()

    def analyze_image(self, image_base64: str, mime: str = "image/jpeg",
                      question: str = "") -> dict:
        """Vision description + OCR + CLIP neighbours + corpus, grounded
        persona answer (fitme.edna.visuals — merged with the avatar
        backend; individual vision steps degrade honestly when
        their backends are absent, the corpus answer still runs)."""
        if _stub():
            return {"answer": "[stub] Edna stub image analysis.",
                    "lang": "en", "stub": True}
        import base64 as _b64

        from fitme.edna import visuals

        try:
            data = _b64.b64decode(image_base64 or "")
        except Exception:
            raise ValueError("image_base64 is not valid base64") from None
        if not data:
            raise ValueError("image_base64 is empty")
        text, lang = visuals.analyze_image_sync(
            data, question or "", connect=self._connect, embed=self._embed,
            chat=self._chat)
        return {"answer": text, "lang": lang}

    def ingest_drive_pending(self, dry_run: bool = False, limit: int = 0) -> dict:
        if _stub():
            return {"returncode": 0, "stub": True,
                    "stdout": "[stub] no ingestion in stub mode", "stderr": ""}
        raise EdnaBackendUnavailable(
            "corpus ingestion runs in the Edna repo (ingestion/ingest.py over the "
            "local CORPUS folders) and is not vendored into fitme. Use "
            "the remote adapter, or run the ingestion CLI in ~/ai-space/Edna.")

    # -- dispatch used by the connector --------------------

    def call_tool(self, tool: str, args: dict | None = None) -> dict:
        """Dispatch one tool contract, logging a component=edna line
        (tool, ms, ok, request_id from context — fitme.edna.log)."""
        started = time.perf_counter()
        try:
            out = self._dispatch_tool(tool, args)
        except Exception as e:
            log_event("edna", "tool.call", tool=tool, ok=False,
                      ms=round((time.perf_counter() - started) * 1000),
                      error=_safe_error(e))
            raise
        log_event("edna", "tool.call", tool=tool, ok=True,
                  ms=round((time.perf_counter() - started) * 1000))
        return out

    def _dispatch_tool(self, tool: str, args: dict | None = None) -> dict:
        args = args or {}
        if tool == "ask_edna":
            return self.ask(args.get("question", ""), lang=args.get("lang"))
        if tool == "search_corpus":
            return self.search(args.get("query", ""), top_k=args.get("top_k", 6),
                               lang=args.get("lang"))
        if tool == "analyze_image":
            return self.analyze_image(args.get("image_base64", ""),
                                      mime=args.get("mime", "image/jpeg"),
                                      question=args.get("question", ""))
        if tool == "ingest_drive_pending":
            return self.ingest_drive_pending(
                dry_run=bool(args.get("dry_run", False)),
                limit=int(args.get("limit", 0) or 0))
        if tool == "ingestion_status":
            return self.ingestion_status()
        if tool == "edna_health":
            return self.health()
        raise ValueError(f"unknown Edna tool {tool!r} (have: {', '.join(TOOL_NAMES)})")

    def close(self) -> None:
        pass  # per-call connections; nothing held open
