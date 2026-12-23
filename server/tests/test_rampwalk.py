"""Sprint 11: ramp walk assets — cached stages and reusable walk types (23 Dec items 4+5)."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.body.gait import STYLES, Style  # noqa: E402
from fitme.rampwalk import (DEFAULT_STAGE_ID, WalkAssets, walk_catalogue,  # noqa: E402
                            walk_type_id)


@pytest.fixture(autouse=True)
def no_preview(monkeypatch):
    """Asset records are built in tests; their pictures are rendered elsewhere."""
    monkeypatch.setenv("FITME_NO_PREVIEW", "1")


@pytest.fixture()
def assets(tmp_path):
    return WalkAssets(tmp_path / "data")


# ------------------------------------------------------------------ stages

def test_the_default_stage_is_created_once_and_stays_cached(assets):
    first = assets.ensure_default()
    again = assets.ensure_default()
    assert first["stage_id"] == DEFAULT_STAGE_ID and first["default"]
    assert first["created_at"] == again["created_at"]      # cached, not re-created
    assert first["params"]["cuts"][0]["name"] == "front"
    assert assets.stage("default")["cached"] is True
    assert [s["stage_id"] for s in assets.stages()] == ["default"]


def test_a_new_stage_is_created_and_cached_with_the_standard_cuts(assets):
    record = assets.create_stage("white-studio", "White studio ramp", "Bright and clean.",
                                 params={"floor_colour": [0.9, 0.9, 0.9],
                                         "lens_mm": 85.0})
    assert record["params"]["floor_colour"] == [0.9, 0.9, 0.9]
    assert record["params"]["lens_mm"] == 85.0
    assert record["params"]["background"] == [0.42, 0.43, 0.45]   # untouched defaults
    assert [c["name"] for c in record["params"]["cuts"]] == \
        ["front", "three_quarter", "side_profile", "rear_walk_away"]
    assert (assets.stage_folder("white-studio") / "stage.json").exists()
    assert [s["stage_id"] for s in assets.stages()] == ["default", "white-studio"]


def test_stage_creation_refuses_what_would_break_jobs(assets):
    with pytest.raises(ValueError):
        assets.create_stage("default", "again")            # the default already exists
    assets.create_stage("s1", "One")
    with pytest.raises(ValueError):
        assets.create_stage("s1", "duplicate")             # no double creation
    with pytest.raises(ValueError):
        assets.create_stage("s2", "Bad cuts",
                            params={"cuts": [{"name": "left", "share": 1.0,
                                              "mode": "dolly", "offset": [1, 0, 1]}]})
    with pytest.raises(ValueError):
        assets.create_stage("../escape", "no")


def test_an_unknown_stage_falls_back_to_the_default_with_a_note(assets):
    record = assets.stage("deleted-long-ago")
    assert record["stage_id"] == "default" and "not found" in record.get("note", "")


# ------------------------------------------------------------------ walk types

def test_the_walk_catalogue_covers_sex_and_age_with_stable_names():
    cat = walk_catalogue()
    assert len(cat) == 10                                   # 5 age bands × 2 sexes
    ids = [w["type_id"] for w in cat]
    assert len(set(ids)) == 10
    assert "female_young_adults_ramp_walk" in ids           # matches gait.walk_type(body)
    assert "male_seniors_senior_walk" in ids
    assert "female_kids_child_walk" in ids
    assert walk_type_id("male", "teens") == "male_teens_ramp_walk"


def test_a_built_walk_type_is_cached_and_reusable(assets):
    assert all(not w["built"] for w in assets.walks())
    record = assets.build_walk("female_young_adults_ramp_walk")
    assert record["style"]["step"] == STYLES["ramp_walk"].step
    assert record["style"]["sway"] > STYLES["ramp_walk"].sway   # the sex adaptation
    assert record["built_at"] > 0
    assert (assets.walk_folder("female_young_adults_ramp_walk") / "walk.json").exists()
    built = {w["type_id"]: w["built"] for w in assets.walks()}
    assert built["female_young_adults_ramp_walk"] is True
    assert sum(built.values()) == 1


def test_a_cached_style_round_trips_into_a_real_gait_style(assets):
    assets.build_walk("male_seniors_senior_walk")
    style = assets.walk_style("male_seniors_senior_walk")
    assert isinstance(style, Style)
    assert style.step == STYLES["senior_walk"].step
    assert style.posture < 0                              # the senior stoop
    assert assets.walk_style("female_kids_child_walk") is None   # never built


def test_building_an_unknown_walk_type_is_refused(assets):
    with pytest.raises(ValueError):
        assets.build_walk("female_space_walk")


def test_reuse_is_described_for_the_job_card(assets):
    assets.build_walk("female_young_adults_ramp_walk")
    line = assets.describe_reuse("default", "female_young_adults_ramp_walk")
    assert "ramp stage" in line and "cached" in line and "walk" in line
    assert assets.describe_reuse(None, "male_kids_child_walk") == ""   # nothing cached


# ------------------------------------------------------------------ through the API

@pytest.fixture()
def app_and_db(tmp_path, monkeypatch):
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.queue import JobQueue
    from fitme.server.storage import DataRoot

    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    queue = JobQueue(db, root, runner=lambda payload, folder: (0, ""))
    seen, done = {}, threading.Event()

    def agent(request, job_id, folder):
        seen.update(request)
        done.set()

    app = App(db, root, queue, builder=lambda person, out, avatar_id: None, agent=agent)
    yield app, db, root, seen, done
    db.close()


def _post(app, path, payload=None):
    return app.dispatch("POST", path, {}, json.dumps(payload or {}).encode())


def test_api_lists_the_cached_default_stage_and_creates_more(app_and_db):
    app, db, root, seen, done = app_and_db
    resp = app.dispatch("GET", "/api/stages", {}, b"")
    stages = json.loads(resp.body)
    assert [s["stage_id"] for s in stages] == ["default"] and stages[0]["cached"]

    resp = _post(app, "/api/stages", {"name": "White studio", "description": "bright"})
    assert resp.status == 200
    created = json.loads(resp.body)
    assert created["stage_id"] == "white-studio"

    resp = app.dispatch("GET", "/api/stages", {}, b"")
    assert [s["stage_id"] for s in json.loads(resp.body)] == ["default", "white-studio"]
    resp = app.dispatch("GET", "/api/stages/white-studio", {}, b"")
    assert json.loads(resp.body)["name"] == "White studio"


def test_api_lists_and_builds_walk_types(app_and_db):
    app, db, root, seen, done = app_and_db
    resp = app.dispatch("GET", "/api/walks", {}, b"")
    walks = json.loads(resp.body)
    assert len(walks) == 10 and not any(w["built"] for w in walks)

    resp = _post(app, "/api/walks/female_young_adults_ramp_walk/build")
    assert resp.status == 200 and json.loads(resp.body)["built"] is True
    resp = app.dispatch("GET", "/api/walks", {}, b"")
    built = [w for w in json.loads(resp.body) if w["built"]]
    assert [w["type_id"] for w in built] == ["female_young_adults_ramp_walk"]

    resp = _post(app, "/api/walks/not-a-real-type/build")
    assert resp.status == 400
    resp = app.dispatch("GET", "/api/walks/not-a-real-type", {}, b"")
    assert resp.status == 404


def test_agent_run_resolves_stage_and_walk_type_so_the_job_reuses_them(app_and_db):
    app, db, root, seen, done = app_and_db
    assets = WalkAssets(root.root)
    assets.build_walk("female_young_adults_ramp_walk")

    resp = _post(app, "/api/agent/run", {
        "workflow": "C", "avatar": "a1", "outfit": "polo", "video": True,
        "stage_id": "default", "walk_type": "female_young_adults_ramp_walk"})
    assert resp.status == 202
    assert done.wait(5)
    # the resolved, cached records ride along with the request to the agent
    assert seen["stage"]["stage_id"] == "default"
    assert seen["stage"]["cached"] is True
    assert seen["walk_type"] == "female_young_adults_ramp_walk"
    assert seen["walk_style"]["sway"] > STYLES["ramp_walk"].sway
    row = db.job(json.loads(resp.body)["job_id"])
    payload = json.loads(row["payload"])
    assert payload["stage"]["stage_id"] == "default"       # stored on the job too

    # a request without stage or walk type is untouched (old clients keep working)
    done.clear()
    seen.clear()
    resp = _post(app, "/api/agent/run", {"workflow": "C", "avatar": "a1", "outfit": "polo"})
    assert resp.status == 202 and done.wait(5)
    assert "stage" not in seen and "walk_style" not in seen
