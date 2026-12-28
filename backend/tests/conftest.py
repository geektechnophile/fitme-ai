"""Test boot: mock engine, throwaway var dir, real HTTP surface.

`settings` is built at import time, so the environment has to be set before any
`app.*` module is imported. Everything below runs in a temp directory: no test
touches `backend/var` or the user's real cache.
"""

from __future__ import annotations

import os
import tempfile

TMP = tempfile.mkdtemp(prefix="fitme-test-")
os.environ.setdefault("FITME_ENGINE", "mock")
os.environ["FITME_VAR"] = TMP
os.environ["FITME_FRAMES"] = "6"
os.environ["FITME_CACHE_JOBS"] = "8"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def finished_job(client):
    """One complete run, shared by the artifact tests."""
    response = client.post("/api/jobs", json={
        "audience": "women", "category": "outerwear", "garment": "Wrap Dress",
        "size": "M", "fabric": "linen", "notes": "midi length, tie waist",
    })
    assert response.status_code == 202, response.text
    job = response.json()
    for _ in range(200):
        polled = client.get(f"/api/jobs/{job['id']}").json()
        if polled["status"] in ("done", "failed"):
            return polled
        import time
        time.sleep(0.05)
    raise AssertionError("job never finished")
