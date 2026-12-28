"""API + UI contract tests (FastAPI TestClient, no browser needed)."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from pattern import server


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "JOBS_DIR", tmp_path / "jobs")
    (tmp_path / "jobs").mkdir(parents=True, exist_ok=True)
    return TestClient(server.app)


def test_index_serves_the_studio(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "fitme" in res.text
    assert "/static/app.js" in res.text


def test_static_assets_are_served(client):
    for name in ("app.js", "styles.css"):
        res = client.get(f"/static/{name}")
        assert res.status_code == 200
        assert len(res.content) > 500


def test_health(client):
    data = client.get("/api/health").json()
    assert data["status"] == "ok"
    assert data["garments"] == 100
    assert data["avatars"] == 6
    assert data["jobs"] == 0


def test_catalog_filters(client):
    everything = client.get("/api/catalog").json()
    assert everything["count"] == 100
    female = client.get("/api/catalog", params={"gender": "female"}).json()
    assert female["count"] == 50
    assert all(i["gender"] == "female" for i in female["items"])
    dresses = client.get("/api/catalog", params={"q": "dress"}).json()
    assert 0 < dresses["count"] < 50
    assert all("dress" in (i["name"] + i["category"]).lower() for i in dresses["items"])


def test_avatars_include_derived_measures(client):
    rows = client.get("/api/avatars").json()["avatars"]
    assert len(rows) == 6
    first = rows[0]
    for key in ("bust_chest", "waist", "hip", "nape_waist", "rise", "sleeve_underarm"):
        assert key in first
    assert {r["size"] for r in rows} == {"S", "M", "L"}


def test_draft_writes_a_job_and_returns_the_timeline(client):
    res = client.post("/api/draft", json={"item_id": "f-021"})
    assert res.status_code == 200, res.text
    job = res.json()
    assert job["passed"] is True
    assert job["counts"]["seams_fail"] == 0
    assert job["ops"]["ops"], "the operation timeline must not be empty"
    names = [o["name"] for o in job["ops"]["ops"]]
    assert names[0] == "validate spec"
    assert "draft blocks" in names
    assert "seam + shape QA" in names
    assert any(n.startswith("export AAMA DXF") for n in names)
    assert all("duration_ms" in o for o in job["ops"]["ops"])
    for expected in (
        "spec.json",
        "panels_raw.svg",
        "pattern_aama.dxf",
        "pattern_1to1.pdf",
        "measurements_chart.json",
        "qa_report.json",
        "stitch_pairs.json",
        "ops.json",
    ):
        assert expected in job["files"]


def test_artifact_downloads(client):
    job = client.post("/api/draft", json={"item_id": "m-010"}).json()
    svg = client.get(f"/files/{job['job_id']}/panels_raw.svg")
    assert svg.status_code == 200
    assert svg.headers["content-type"].startswith("image/svg+xml")
    dxf = client.get(f"/files/{job['job_id']}/pattern_aama.dxf")
    assert dxf.status_code == 200
    assert len(dxf.content) > 2000
    pdf = client.get(f"/files/{job['job_id']}/pattern_1to1.pdf")
    assert pdf.status_code == 200
    assert pdf.content[:4] == b"%PDF"


def test_unknown_artifact_is_refused(client):
    job = client.post("/api/draft", json={"item_id": "f-021"}).json()
    assert client.get(f"/files/{job['job_id']}/secrets.env").status_code == 404
    assert client.get("/files/..%2F..%2Fetc/passwd").status_code in (400, 404)


def test_job_listing_and_reload(client):
    made = client.post("/api/draft", json={"item_id": "f-038"}).json()
    jobs = client.get("/api/jobs").json()
    assert len(jobs) == 1
    assert jobs[0]["job_id"] == made["job_id"]
    reloaded = client.get(f"/api/jobs/{made['job_id']}").json()
    assert reloaded["garment"] == made["garment"]
    assert reloaded["qa"]["passed"] is True
    assert len(reloaded["pairs"]["pairs"]) == len(made["pairs"]["pairs"])


def test_avatar_override_changes_the_draft(client):
    job = client.post("/api/draft", json={"item_id": "f-021", "avatar": "female-l"}).json()
    assert job["avatar"] == "female-l"


def test_avatar_gender_mismatch_is_rejected(client):
    res = client.post("/api/draft", json={"item_id": "f-021", "avatar": "male-m"})
    assert res.status_code == 400


def test_stream_emits_operations_then_the_job(client):
    res = client.post("/api/draft/stream", json={"item_id": "f-033"})
    assert res.status_code == 200
    events = [json.loads(line) for line in res.text.splitlines() if line.strip()]
    assert events[-1]["type"] == "done"
    ops = [e for e in events if e["type"] == "op"]
    assert len(ops) >= 6
    assert ops[0]["name"] == "validate spec"
    assert all("duration_ms" in e for e in ops)
    assert events[-1]["job"]["passed"] is True


def test_sweep_reports_every_garment(client):
    data = client.post("/api/sweep").json()
    assert data["total"] == 100
    assert data["failed"] == 0
    assert data["worst_net_mm"] < 1e-6


def test_logs_for_the_api_process(client):
    client.get("/api/health")
    data = client.get("/api/logs/api").json()
    assert data["process"] == "api"
    assert isinstance(data["lines"], list)


def test_logs_for_a_job_replay_its_operations(client):
    job = client.post("/api/draft", json={"item_id": "m-002"}).json()
    data = client.get(f"/api/logs/{job['job_id']}").json()
    assert data["count"] == len(job["ops"]["ops"])
    assert data["lines"][0]["process"] == f"job:{job['job_id']}"
    assert data["lines"][0]["message"].startswith("validate spec")
    assert client.get("/api/logs/does-not-exist").status_code == 404


def test_log_bundle_is_a_zip_with_every_source(client):
    import io
    import zipfile

    job = client.post("/api/draft", json={"item_id": "f-045"}).json()
    res = client.get("/api/logs/bundle")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(res.content)) as bundle:
        names = set(bundle.namelist())
        assert "api.ndjson" in names
        assert "index.json" in names
        assert f"jobs/{job['job_id']}.ndjson" in names
