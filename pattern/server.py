"""FastAPI app + single-page UI for the drafting engine.

Everything is served from one process with no build step: the page talks to
relative ``/api`` endpoints, so it works behind any preview proxy.

Endpoints
    GET  /                     the studio page
    GET  /api/health           server + catalog stats
    GET  /api/catalog          the 100 garments
    GET  /api/avatars          the six body profiles with derived measures
    GET  /api/stages           the three components (selector -> drafter -> cad)
    GET  /api/vlm              the local model: backend, reachability, contract
    POST /api/extract          brief (+ optional photo) -> validated spec
    POST /api/draft            draft one garment -> job directory + timeline
    POST /api/draft/spec       draft an *arbitrary* validated spec (AI briefs)
    GET  /api/jobs             every job on disk, newest first
    GET  /api/jobs/{job_id}    one job, read back from its files
    POST /api/sweep            draft all 100 and report QA
    GET  /api/logs/{process}   structured log lines for one source ("api" or a job id)
    GET  /api/logs/bundle      every source as one NDJSON bundle, zipped
    GET  /thumbs/{item}.png    catalog thumbnail (the real drafted sheet)
    GET  /files/{job}/{name}   artifacts (SVG, DXF, PDF, CSV, JSON)
"""

from __future__ import annotations

import io
import json
import logging
import threading
import time
import zipfile
from collections import deque
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import catalog as catalog_mod
from .contracts.spec import GarmentSpec
from .drafter.blocks import draft as draft_blocks
from .drafter.measure import all_avatars
from .drafter.measure import body as load_body
from .drafter.qa import run_qa
from .ops import OpLog
from .pipeline import describe_stages, load_job, run
from .selector import extract_spec, get_backend

WEB_DIR = Path(__file__).parent / "web"
ROOT = Path(__file__).resolve().parents[1]
JOBS_DIR = ROOT / "workspace" / "jobs"  # one directory per job, plain files only
THUMBS_DIR = ROOT / "assets" / "thumbs"  # `fitme assets` writes one PNG per garment
ALLOWED_FILES = {
    "panels_raw.svg",
    "pattern_aama.dxf",
    "pattern_1to1.pdf",
    "preview.png",
    "spec.json",
    "stitch_pairs.json",
    "measurements_chart.json",
    "measurements_chart.csv",
    "qa_report.json",
    "ops.json",
    "manifest.json",
}
MEDIA_TYPES = {
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".pdf": "application/pdf",
    ".dxf": "application/dxf",
    ".json": "application/json",
    ".csv": "text/csv",
}

app = FastAPI(title="fitme studio", version="1.0")

# --- log aggregator -------------------------------------------------------
# One ring buffer per process, exactly like the multi-container design, except that
# here the "processes" are this API and each job's stage timeline. The UI reads
# them through /api/logs/{process} and downloads all of them at once as a bundle.
LOG_LIMIT = 4000
LOG_RING: deque[dict] = deque(maxlen=LOG_LIMIT)
_LOG_ON = False


class _RingHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - malformed record
            message = str(record.msg)
        LOG_RING.append(
            {
                "t": round(record.created, 3),
                "level": record.levelname,
                "process": record.name,
                "message": message,
            }
        )


def attach_logs() -> None:
    """Capture API + access logs once (safe to call repeatedly)."""
    global _LOG_ON
    if _LOG_ON:
        return
    handler = _RingHandler(logging.INFO)
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "fitme"):
        logger = logging.getLogger(name)
        logger.addHandler(handler)
        if logger.level == logging.NOTSET or logger.level > logging.INFO:
            logger.setLevel(logging.INFO)
    _LOG_ON = True


attach_logs()
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


class DraftRequest(BaseModel):
    item_id: str = Field(..., description="catalog id, e.g. f-021")
    avatar: str | None = Field(None, description="optional avatar override, e.g. male-l")
    pdf: bool = True


class ExtractRequest(BaseModel):
    brief: str = Field(..., min_length=3, max_length=2000)
    image_b64: str | None = Field(None, description="base64 photo bytes, no data: prefix")
    avatar: str | None = None
    spec_id: str | None = None


class SpecDraftRequest(BaseModel):
    spec: dict
    pdf: bool = True
    #: stage-1 provenance, so an AI job keeps the model that wrote it in the record
    provenance: dict | None = None


def _spec_for(req: DraftRequest) -> GarmentSpec:
    spec = catalog_mod.find(req.item_id)
    if req.avatar and req.avatar != spec.avatar:
        if req.avatar.split("-")[0] != spec.gender:
            raise HTTPException(status_code=400, detail="avatar gender does not match garment gender")
        spec = GarmentSpec.model_validate({**spec.model_dump(), "avatar": req.avatar})
    return spec


def _safe_job_dir(job_id: str) -> Path:
    if "/" in job_id or ".." in job_id or not job_id:
        raise HTTPException(status_code=400, detail="invalid job id")
    path = JOBS_DIR / job_id
    if not path.is_dir():
        raise HTTPException(status_code=404, detail=f"no job {job_id}")
    return path


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((WEB_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/api/health")
def health() -> dict:
    jobs = list_jobs()
    return {
        "status": "ok",
        "garments": len(catalog_mod.build_catalog()),
        "jobs": len(jobs),
        "avatars": len(all_avatars()),
        "last_job": jobs[0]["job_id"] if jobs else None,
        "jobs_dir": str(JOBS_DIR.resolve()),
    }


@app.get("/api/catalog")
def get_catalog(gender: str | None = None, q: str | None = None) -> dict:
    items = []
    for spec in catalog_mod.build_catalog():
        if gender and spec.gender != gender:
            continue
        if q:
            hay = f"{spec.name} {spec.category} {spec.id}".lower()
            if q.lower() not in hay:
                continue
        items.append(
            {
                "id": spec.id,
                "name": spec.name,
                "gender": spec.gender,
                "category": spec.category,
                "silhouette": spec.design.silhouette,
                "neckline": spec.neckline,
                "sleeve": spec.sleeve,
                "length": spec.length,
                "ease_cm": spec.ease_cm,
                "fabric_gsm": spec.fabric_gsm,
                "stretch_pct": spec.stretch_pct,
                "avatar": spec.avatar,
            }
        )
    return {"count": len(items), "items": items}


@app.get("/api/avatars")
def get_avatars() -> dict:
    out = []
    for b in all_avatars():
        row = b.as_dict()
        row["label"] = b.label
        row["sleeve_underarm"] = round(b.sleeve_underarm, 1)
        out.append(row)
    return {"avatars": out}


@app.post("/api/draft")
def post_draft(req: DraftRequest) -> dict:
    spec = catalog_mod.find(req.item_id)
    if req.avatar and req.avatar != spec.avatar:
        if req.avatar.split("-")[0] != spec.gender:
            raise HTTPException(status_code=400, detail="avatar gender does not match garment gender")
        spec = GarmentSpec.model_validate({**spec.model_dump(), "avatar": req.avatar})
    started = time.perf_counter()
    job_id = time.strftime("%Y%m%d-%H%M%S") + f"-{spec.id}"
    result = run(spec, JOBS_DIR / job_id, job_id=job_id, pdf=req.pdf)
    payload = load_job(result.out_dir)
    payload["wall_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
    return payload


@app.post("/api/draft/stream")
def post_draft_stream(req: DraftRequest) -> StreamingResponse:
    """Draft a garment and stream the operation timeline as it happens (NDJSON)."""
    return _stream_spec(_spec_for(req), pdf=req.pdf)


@app.post("/api/draft/spec")
def post_draft_spec(req: SpecDraftRequest) -> StreamingResponse:
    """Draft a spec that did not come from the catalog - i.e. one an AI just wrote."""
    try:
        spec = GarmentSpec.model_validate(req.spec)
    except Exception as exc:  # noqa: BLE001 - pydantic message is the useful part
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return _stream_spec(spec, pdf=req.pdf, provenance=req.provenance)


def _stream_spec(spec: GarmentSpec, *, pdf: bool = True, provenance: dict | None = None) -> StreamingResponse:
    job_id = time.strftime("%Y%m%d-%H%M%S") + f"-{spec.id}"
    ops = OpLog(job_id)
    holder: dict[str, object] = {}

    def work() -> None:
        try:
            holder["result"] = run(
                spec, JOBS_DIR / job_id, job_id=job_id, pdf=pdf, ops=ops, provenance=provenance
            )
        except Exception as exc:  # noqa: BLE001 - reported to the client
            holder["error"] = f"{type(exc).__name__}: {exc}"

    def gen():
        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        sent = 0
        started = time.perf_counter()
        while True:
            while sent < len(ops.ops):
                payload = ops.ops[sent].as_dict()
                sent += 1
                yield json.dumps({"type": "op", **payload}) + "\n"
            if not thread.is_alive() and sent >= len(ops.ops):
                break
            time.sleep(0.02)
        if "error" in holder:
            yield json.dumps({"type": "error", "detail": holder["error"]}) + "\n"
            return
        result = holder.get("result")
        payload = load_job(Path(str(result.out_dir))) if result else {}
        payload["wall_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
        yield json.dumps({"type": "done", "job": payload}) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson")


@app.get("/api/stages")
def get_stages() -> dict:
    """The three components, their artifacts, and what breaks without each one."""
    return describe_stages()


@app.get("/api/vlm")
def get_vlm() -> dict:
    """What model is answering, and is it awake. Never raises: offline is a state."""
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
    }


@app.post("/api/extract")
def post_extract(req: ExtractRequest) -> dict:
    """Brief and/or photo -> selector fields -> validated spec. Does not draft."""
    try:
        result = extract_spec(
            req.brief,
            image_b64=req.image_b64,
            avatar=req.avatar,
            spec_id=req.spec_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    payload = result.as_dict()
    payload["warnings"] = result.spec.compatibility_warnings()
    payload["panels_preview"] = _offline_preview(result.spec)
    return payload


def _offline_preview(spec: GarmentSpec) -> dict:
    """Draft in memory (no files) so the UI can show the silhouette before committing."""
    try:
        drafted = draft_blocks(spec, load_body(spec.avatar))
        report = run_qa(drafted)
    except Exception as exc:  # noqa: BLE001 - the extraction already succeeded
        return {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}
    return {
        "ok": True,
        "panels": [p.label for p in drafted.panels],
        "seams_pass": report.counts()["seams_pass"],
        "seams_total": report.counts()["seams_total"],
        "passed": report.passed,
    }


@app.get("/api/jobs")
def list_jobs() -> list[dict]:
    if not JOBS_DIR.is_dir():
        return []
    jobs = []
    for path in JOBS_DIR.iterdir():
        manifest = path / "manifest.json"
        if not manifest.is_file():
            continue
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
        except json.JSONDecodeError:  # pragma: no cover - half-written job
            continue
        jobs.append(
            {
                "job_id": data.get("job_id", path.name),
                "spec_id": data.get("spec_id"),
                "garment": data.get("garment"),
                "avatar": data.get("avatar"),
                "created_at": data.get("created_at", 0),
                "passed": data.get("passed"),
                "counts": data.get("counts", {}),
                "total_ms": data.get("total_ms", 0),
                "has_pdf": (path / "pattern_1to1.pdf").is_file(),
            }
        )
    return sorted(jobs, key=lambda j: j["created_at"], reverse=True)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    return load_job(_safe_job_dir(job_id))


@app.post("/api/sweep")
def post_sweep() -> dict:
    """Draft every catalog garment in-memory and report QA - the coverage proof."""
    started = time.perf_counter()
    failures: list[dict] = []
    worst = 0.0
    warn = 0
    for spec in catalog_mod.build_catalog():
        try:
            d = draft_blocks(spec, load_body(spec.avatar))
            report = run_qa(d)
        except Exception as exc:  # noqa: BLE001
            failures.append({"id": spec.id, "error": f"{type(exc).__name__}: {exc}"})
            continue
        worst = max(worst, max((abs(s.net_mm) for s in report.seams), default=0.0))
        warn += report.counts()["seams_warn"]
        if not report.passed:
            failures.append({"id": spec.id, "error": "; ".join(report.failures[:2])})
    total = len(catalog_mod.build_catalog())
    return {
        "total": total,
        "passed": total - len(failures),
        "failed": len(failures),
        "failures": failures[:10],
        "worst_net_mm": round(worst, 6),
        "warn_seams": warn,
        "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
    }


def _ndjson(lines: list[dict]) -> str:
    return "".join(json.dumps(line, default=str) + "\n" for line in lines)


def _job_ops_lines(job_dir: Path) -> list[dict]:
    path = job_dir / "ops.json"
    if not path.is_file():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = []
    for op in data.get("ops", []):
        lines.append(
            {
                "t": round(op.get("started_at") or 0.0, 3),
                "level": op.get("level", "INFO"),
                "process": f"job:{job_dir.name}",
                "message": f"{op.get('name')} · {op.get('status', 'OK')} · "
                f"{op.get('duration_ms', 0):.2f} ms · {op.get('detail', '')}".strip(" ·"),
                "op": op,
            }
        )
    return lines


def _log_sources() -> list[str]:
    names = ["api"]
    if JOBS_DIR.is_dir():
        names += sorted(p.name for p in JOBS_DIR.iterdir() if (p / "ops.json").is_file())
    return names


@app.get("/thumbs/{item_id}.png")
def get_thumb(item_id: str) -> FileResponse:
    """Catalog thumbnail: the real drafted sheet, rendered by `fitme assets`."""
    path = THUMBS_DIR / f"{Path(item_id).name}.png"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="no thumbnail; run `fitme assets`")
    return FileResponse(path, media_type="image/png")


@app.get("/api/logs/bundle")
def get_log_bundle() -> Response:
    """Every source in one download: api.ndjson + jobs/<id>.ndjson."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("api.ndjson", _ndjson(list(LOG_RING)))
        for name in _log_sources():
            if name == "api":
                continue
            bundle.writestr(f"jobs/{name}.ndjson", _ndjson(_job_ops_lines(JOBS_DIR / name)))
        bundle.writestr(
            "index.json",
            json.dumps({"sources": _log_sources(), "generated": time.time()}, indent=2),
        )
    headers = {"Content-Disposition": 'attachment; filename="fitme-logs.zip"'}
    return Response(buffer.getvalue(), media_type="application/zip", headers=headers)


@app.get("/api/logs/{process}")
def get_logs(process: str, limit: int = 400) -> dict:
    """One source: ``api`` for the server ring buffer, a job id for that job's stages."""
    if process == "api":
        lines = list(LOG_RING)
    elif process == "jobs":
        lines = [ln for name in _log_sources() if name != "api" for ln in _job_ops_lines(JOBS_DIR / name)]
    else:
        job_dir = _safe_job_dir(process)
        lines = _job_ops_lines(job_dir)
    limit = max(1, min(limit, LOG_LIMIT))
    return {"process": process, "count": len(lines), "lines": lines[-limit:]}


@app.get("/files/{job_id}/{name}")
def get_file(job_id: str, name: str) -> FileResponse:
    job_dir = _safe_job_dir(job_id)
    if name not in ALLOWED_FILES:
        raise HTTPException(status_code=404, detail=f"{name} is not an artifact of this job")
    path = job_dir / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="artifact missing")
    media = MEDIA_TYPES.get(path.suffix, "application/octet-stream")
    headers = {}
    if path.suffix != ".pdf":
        headers["Content-Disposition"] = f'inline; filename="{name}"'
    return FileResponse(path, media_type=media, headers=headers)


@app.exception_handler(500)
def unhandled(request, exc):  # pragma: no cover - surfaced in the UI log drawer
    return JSONResponse(status_code=500, content={"detail": str(exc)})


def main() -> None:  # pragma: no cover - entry point
    import uvicorn

    uvicorn.run("pattern.server:app", host="0.0.0.0", port=8000, reload=False)
