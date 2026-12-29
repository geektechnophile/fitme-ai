"""The model gateway: a tiny FastAPI app that owns the VLM and nothing else.

Run it next to the studio (or on another machine with the GPU)::

    fitme-vlm                       # http://0.0.0.0:8090, backend from env
    FITME_VLM_BACKEND=ollama fitme-vlm --port 8090

Endpoints
    GET  /health        backend, model, whether the runtime answers
    GET  /schema        the JSON schema the model is constrained to
    POST /extract       {brief, image_b64?, avatar?} -> validated spec + provenance

Keeping this separate from ``pattern.server`` means the drafting engine stays
CPU-only and can be deployed on a laptop while the model sits on a box with a GPU -
or both can run in one process by pointing the studio at ``FITME_VLM_BACKEND``.
"""

from __future__ import annotations

import os
import time
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import prompt
from .backends import BackendError, get_backend
from .extract import extract_spec


class ExtractRequest(BaseModel):
    brief: str = Field(..., min_length=3, max_length=2000)
    image_b64: str | None = Field(None, description="JPEG/PNG bytes, base64, no data: prefix")
    avatar: str | None = None
    spec_id: str | None = None


def create_app() -> FastAPI:
    app = FastAPI(
        title="fitme local VLM gateway",
        version="1.0",
        description="Brief/photo -> validated garment spec. Runs entirely on localhost.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],  # localhost + preview proxies; no credentials are used
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, Any]:
        backend = get_backend()
        probe = backend.health()
        return {
            "backend": backend.info.backend,
            "model": backend.info.name,
            "licence": backend.info.licence,
            "url": backend.info.url,
            "vram_gb": backend.info.vram_gb,
            "reachable": bool(probe.get("ok")),
            "detail": probe,
            "offline_ready": True,  # the heuristic parser always answers
            "ts": time.time(),
        }

    @app.get("/schema")
    def schema() -> dict[str, Any]:
        return {"schema": prompt.json_schema(), "vocabulary": prompt.VOCABULARY}

    @app.post("/extract")
    def extract(req: ExtractRequest) -> dict[str, Any]:
        try:
            result = extract_spec(
                req.brief,
                image_b64=req.image_b64,
                avatar=req.avatar,
                spec_id=req.spec_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except BackendError as exc:  # pragma: no cover - backend dies mid-call
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        return result.as_dict()

    @app.post("/extract/batch")
    def extract_batch(briefs: list[str]) -> dict[str, Any]:
        out = []
        for brief in briefs[:50]:
            out.append(extract_spec(brief).as_dict())
        return {"count": len(out), "items": out}

    return app


app = create_app()


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - entry point
    import argparse

    import uvicorn

    parser = argparse.ArgumentParser(prog="fitme-vlm", description="local VLM gateway")
    parser.add_argument("--host", default=os.environ.get("FITME_VLM_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("FITME_VLM_PORT", "8090")))
    args = parser.parse_args(argv)
    backend = get_backend()
    print(f"fitme-vlm   : http://localhost:{args.port}")
    print(f"backend     : {backend.info.backend} / {backend.info.name} ({backend.info.url})")
    uvicorn.run("pattern.selector.worker:app", host=args.host, port=args.port, log_level="info")
    return 0


__all__ = ["app", "create_app", "main"]
