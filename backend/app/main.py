"""HTTP surface for the garment studio.

Small on purpose: a catalog, the engine's capabilities, jobs, and files. The
viewer polls a job while the agents work; every stage event is already in the
report, so progress and the copyable log come from the same payload.

    uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import catalog, version
from .agents.pipeline import OUTPUTS, STAGES, Pipeline
from .engines import build
from .jobs import JobStore
from .schemas import Capabilities, JobReport, JobRequest
from .settings import settings

state: dict[str, object] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    engine, note = build(settings)
    pipeline = Pipeline(engine=engine, settings=settings)
    state["engine"] = engine
    state["note"] = note
    state["pipeline"] = pipeline
    state["store"] = JobStore(settings=settings, pipeline=pipeline)
    state["note"] = note
    yield
    state.clear()


app = FastAPI(title="fitme studio", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"], allow_credentials=False)


def store() -> JobStore:
    current = state.get("store")
    if current is None:                                    # pragma: no cover
        raise HTTPException(503, "studio is still starting")
    return current  # type: ignore[return-value]


def pipeline() -> Pipeline:
    return state["pipeline"]  # type: ignore[return-value]


# --------------------------------------------------------------------------
@app.get("/api/healthz")
def healthz() -> dict[str, object]:
    engine = state.get("engine")
    ready, reason = engine.ready() if engine else (False, "not started")
    from . import garments

    return {"ok": True, "engine": getattr(engine, "name", "none"),
            "engine_ready": ready, "reason": reason,
            "python": getattr(engine, "interpreter_label", lambda: "")() or None,
            "device": getattr(engine, "device_in_use", lambda: settings.device)(),
            "garments": garments.info(),
            **version.info()}


@app.get("/api/catalog")
def get_catalog() -> JSONResponse:
    menu = catalog.menu()
    return JSONResponse({
        **menu,
        "stages": STAGES,
        "outputs": OUTPUTS,
        "max_panels": settings.max_panels,
        "frames": settings.turntable_frames,
    })


@app.get("/api/capabilities", response_model=Capabilities)
def capabilities() -> Capabilities:
    return pipeline().capabilities()


@app.post("/api/jobs", response_model=JobReport, status_code=202)
def create_job(request: JobRequest) -> JobReport:
    report, cached = store().submit(request)
    if cached:
        return report
    return store().get(report.id) or report


@app.get("/api/jobs", response_model=list[JobReport])
def list_jobs(limit: int = 12) -> list[JobReport]:
    return store().recent(limit=max(1, min(limit, 50)))


@app.get("/api/jobs/{job_id}", response_model=JobReport)
def get_job(job_id: str, debug: bool = False) -> JobReport:
    report = store().get(job_id)
    if report is None:
        raise HTTPException(404, f"no job {job_id}")
    if report.status in ("queued", "running") and not debug:
        # the console polls this every 800 ms for the live readout; the verbose
        # bundle is only worth carrying once the run has something to explain
        trimmed = report.model_copy(deep=False)
        trimmed.debug = {}
        return trimmed
    return report


@app.get("/api/jobs/{job_id}/files/{name}")
def get_file(job_id: str, name: str) -> FileResponse:
    path = store().artifact_path(job_id, name)
    if path is None:
        raise HTTPException(404, f"no artifact {name} for job {job_id}")
    media = {
        ".svg": "image/svg+xml", ".png": "image/png", ".json": "application/json",
        ".glb": "model/gltf-binary", ".obj": "text/plain", ".txt": "text/plain",
        ".zip": "application/zip",
    }.get(path.suffix, "application/octet-stream")
    return FileResponse(path, media_type=media, filename=path.name)


# the console, unchanged, served from the same origin
app.mount("/", StaticFiles(directory=str(settings.ui_dir), html=True), name="ui")
