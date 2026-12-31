"""Edna in-process backend (consolidated from geektechnophile/Edna, 2026-12-31).

The garment-knowledge brain — corpus retrieval over Supabase pgvector plus
the persona LLM turn — vendored into fitme so the agent calls Edna
in-process instead of over the network. See docs/edna-consolidation.md for
the audit, the mode switch (`FITME_EDNA_MODE`) and the boundary (the avatar
voice/WebSocket pipeline and the offline ingestion CLI stay in the Edna
deployment).

Public surface: `EdnaService` (the six MCP tool contracts as typed calls).
Importing this package is light: psycopg2 / sentence-transformers / mcp are
all imported lazily by the modules that need them.
"""

from fitme.edna.service import TOOL_NAMES, EdnaService

__all__ = ["EdnaService", "TOOL_NAMES"]
