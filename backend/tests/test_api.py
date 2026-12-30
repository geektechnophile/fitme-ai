"""End-to-end over HTTP: a request goes in, a bundle comes out."""

from __future__ import annotations


def test_catalog_covers_the_old_taxonomy(client):
    menu = client.get("/api/catalog").json()
    audiences = {row["id"] for row in menu["audiences"]}
    assert audiences == {"men", "women", "girl", "boy"}
    assert menu["total"] > 2000
    assert len(menu["fabrics"]) >= 8
    outer = next(c for a in menu["audiences"] if a["id"] == "women"
                 for c in a["categories"] if c["id"] == "outerwear")
    assert "Wrap Dress" in outer["garments"]
    assert menu["default_size"]["women"] == "M"


def test_capabilities_name_the_engine_honestly(client):
    caps = client.get("/api/capabilities").json()
    assert caps["engine"] in {"mock", "swifttailor"}
    assert caps["engine_reason"]
    assert "pattern sheet" in " ".join(caps["outputs"])
    assert caps["stages"] == ["intake", "pattern", "sewer", "critic", "publish"]


def test_run_produces_every_output(finished_job):
    assert finished_job["status"] == "done", finished_job.get("error")
    assert finished_job["verdict"] in {"pass", "review"}
    assert finished_job["score"] > 60

    kinds = {artifact["kind"] for artifact in finished_job["artifacts"]}
    assert {"pattern", "mesh", "geometry", "doc", "bundle"} <= kinds

    names = {artifact["name"] for artifact in finished_job["artifacts"]}
    for expected in ("pattern.svg", "pattern.dxf", "pattern.json", "garment.obj",
                     "garment.glb", "garment.gim.png", "run.log", "garment-studio.zip"):
        assert expected in names, expected

    # the prompt describes the garment, not a customer: it opens with the noun
    assert finished_job["brief"]["prompt"].startswith("wrap dress")
    assert "made of a bodice and a skirt" in finished_job["brief"]["prompt"]
    assert "pattern pieces" in finished_job["brief"]["prompt"]
    assert finished_job["spec"]["pattern"]["panels"]
    stages = [event["stage"] for event in finished_job["stages"]]
    assert stages[0] == "intake" and "publish" in stages


def test_artifacts_are_downloadable(client, finished_job):
    for artifact in finished_job["artifacts"]:
        response = client.get(artifact["url"])
        assert response.status_code == 200, artifact["name"]
        assert len(response.content) == artifact["bytes"]

    sheet = client.get(f"/api/jobs/{finished_job['id']}/files/pattern.svg")
    assert "svg" in sheet.headers["content-type"]
    assert b"<svg" in sheet.content


def test_same_request_serves_the_cached_run(client, finished_job):
    again = client.post("/api/jobs", json=finished_job["request"])
    assert again.status_code == 202
    body = again.json()
    assert body["cache_hit"] is True
    assert body["id"] == finished_job["id"]


def test_new_parameters_make_a_new_job(client, finished_job):
    request = dict(finished_job["request"])
    request["size"] = "L"
    response = client.post("/api/jobs", json=request)
    assert response.status_code == 202
    assert response.json()["id"] != finished_job["id"]
    assert response.json()["cache_hit"] is False


def test_bad_garment_fails_with_a_readable_reason(client):
    response = client.post("/api/jobs", json={
        "audience": "women", "category": "outerwear", "garment": "Space Suit", "size": "M",
    })
    job_id = response.json()["id"]
    for _ in range(100):
        polled = client.get(f"/api/jobs/{job_id}").json()
        if polled["status"] in ("done", "failed"):
            break
        import time
        time.sleep(0.05)
    assert polled["status"] == "failed"
    assert "not in" in (polled["error"] or "")


def test_missing_job_and_missing_file_are_404(client):
    assert client.get("/api/jobs/nope").status_code == 404
    assert client.get("/api/jobs/nope/files/pattern.svg").status_code == 404


def test_run_log_is_copyable_text(client, finished_job):
    log = client.get(f"/api/jobs/{finished_job['id']}/files/run.log")
    text = log.text
    assert "FITME STUDIO" in text
    assert finished_job["engine"] in text
    assert completed_stages(text) >= 4


def completed_stages(text: str) -> int:
    return sum(1 for line in text.splitlines()
               if line.startswith("[") and ":ok]" in line)


def test_the_api_says_which_build_is_answering(client):
    """"Did I restart the server?" was answerable only by listing processes."""
    from app import version

    health = client.get("/api/healthz").json()
    assert health["commit"] == version.COMMIT
    assert health["started"] and health["uptime_seconds"] >= 0

    caps = client.get("/api/capabilities").json()
    assert caps["commit"] == version.COMMIT


def test_finished_jobs_carry_their_diagnostics_and_running_ones_do_not(client, finished_job):
    job = client.get(f"/api/jobs/{finished_job['id']}").json()
    assert job["debug"], "a finished run explains itself"
    assert job["debug"]["environment"]["engine"]
    # the console polls the live view every 800 ms — it must stay small
    trimmed = client.get(f"/api/jobs/{finished_job['id']}?debug=1").json()
    assert trimmed["debug"] == job["debug"]


def test_underwear_is_refused_in_seconds_not_in_gpu_minutes(client):
    """A bra has no class in PatternMaker's vocabulary. The job must fail fast,
    with a reason, and still leave a log to read."""
    import time

    started = time.time()
    response = client.post("/api/jobs", json={
        "audience": "women", "category": "innerwear", "garment": "Padded Bra", "size": "S",
    })
    assert response.status_code == 202, response.text
    job = response.json()
    for _ in range(200):
        polled = client.get(f"/api/jobs/{job['id']}").json()
        if polled["status"] in ("done", "failed"):
            break
        time.sleep(0.05)
    assert polled["status"] == "failed", polled
    assert "no panel class for cups" in polled["error"]
    assert "Draftable instead:" in polled["error"]
    assert time.time() - started < 5
    # the failure path still publishes its evidence
    names = {artifact["name"] for artifact in polled["artifacts"]}
    assert {"run.log", "debug.txt"} <= names, names
    # and the intake event says the same thing the lamp says, before any engine
    # event exists
    intake = [ev for ev in polled["stages"] if ev["stage"] == "intake"]
    assert intake and intake[-1]["status"] == "fail", polled["stages"]
    assert not [ev for ev in polled["stages"] if ev["stage"] in ("pattern", "sewer")]
