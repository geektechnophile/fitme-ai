"""Serve Edna's MCP tools over streamable-HTTP from inside fitme (optional).

Faithful port of geektechnophile/Edna `mcp_server/edna_mcp_server.py`'s
`create_mcp()` + bearer-auth HTTP serving, delegating to the in-process
`EdnaService`. Enabled with `FITME_EDNA_SERVE_MCP=1` (see
docs/architecture/unified-architecture.md); the `mcp` SDK is imported lazily so light
images neither need nor pay for it.
"""

from __future__ import annotations

import threading


def create_mcp(service=None, host: str = "127.0.0.1", port: int = 8766):
    """Build the FastMCP server with Edna's tools registered (same names and
    signatures as Edna's mcp_server)."""
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as e:
        raise ImportError(
            "the MCP SDK is not installed (fitme[edna] extra)") from e

    from fitme.edna.service import EdnaService

    svc = service or EdnaService()
    mcp = FastMCP(
        "edna",
        instructions=(
            "Edna is a bilingual (EN/TE) garment-development knowledge agent. "
            "Use ask_edna for a complete cited answer, search_corpus for raw "
            "retrieved chunks without LLM cost, analyze_image for garment "
            "photos/labels/diagrams, and the ingestion tools to add new "
            "local-folder documents to the corpus."
        ),
        host=host,
        port=port,
    )

    def ask_edna(question: str, lang: str | None = None) -> dict:
        return svc.ask(question, lang=lang)

    def search_corpus(query: str, top_k: int = 6, lang: str | None = None) -> dict:
        return svc.search(query, top_k=top_k, lang=lang)

    def analyze_image(image_base64: str, mime: str = "image/jpeg",
                      question: str = "") -> dict:
        return svc.analyze_image(image_base64, mime=mime, question=question)

    def ingest_drive_pending(dry_run: bool = False, limit: int = 0) -> dict:
        return svc.ingest_drive_pending(dry_run=dry_run, limit=limit)

    def ingestion_status() -> dict:
        return svc.ingestion_status()

    def edna_health() -> dict:
        return svc.health()

    mcp.tool(name="ask_edna")(ask_edna)
    mcp.tool(name="search_corpus")(search_corpus)
    mcp.tool(name="analyze_image")(analyze_image)
    mcp.tool(name="ingest_drive_pending")(ingest_drive_pending)
    mcp.tool(name="ingestion_status")(ingestion_status)
    mcp.tool(name="edna_health")(edna_health)
    return mcp


def serve_mcp_thread(host: str = "127.0.0.1", port: int = 8766, token: str = "",
                     service=None) -> threading.Thread:
    """Serve the MCP tools on a daemon thread (streamable-HTTP). With a token,
    the same Bearer middleware as Edna's server guards every request."""
    mcp = create_mcp(service=service, host=host, port=port)

    def _run():
        if token:
            import uvicorn
            from starlette.middleware.base import BaseHTTPMiddleware
            from starlette.responses import JSONResponse

            async def _bearer_auth(request, call_next):
                if request.headers.get("authorization") == f"Bearer {token}":
                    return await call_next(request)
                return JSONResponse({"error": "unauthorized"}, status_code=401)

            app = mcp.streamable_http_app()
            app.add_middleware(BaseHTTPMiddleware, dispatch=_bearer_auth)
            uvicorn.run(app, host=host, port=port, log_level="warning")
        else:
            mcp.run(transport="streamable-http")

    thread = threading.Thread(target=_run, name="fitme-edna-mcp", daemon=True)
    thread.start()
    return thread
