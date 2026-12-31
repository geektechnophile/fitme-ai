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
from fitme.rampwalk import (DEFAULT_STAGE_ID, WalkAssets, category_for,  # noqa: E402
                            cloth_profile, style_for_body, walk_catalogue)


@pytest.fixture(autouse=True)
def no_preview(monkeypatch):
    """Asset records are built in tests; their pictures are rendered elsewhere."""
    monkeypatch.setenv("FITME_NO_PREVIEW", "1")


@pytest.fixture()
def assets(tmp_path):
    return WalkAssets(tmp_path / "data")


# ------------------------------------------------------------------ stages

def test_the_built_in_stages_are_created_once_and_stay_cached(assets):
    first = assets.ensure_default()
    again = assets.ensure_default()
    assert first["stage_id"] == DEFAULT_STAGE_ID == "white_cyclorama"
    assert first["default"]
    assert first["created_at"] == again["created_at"]      # cached, not re-created
    assert first["params"]["cuts"][0]["name"] == "front"
    assert assets.stage("white_cyclorama")["cached"] is True
    assert [s["stage_id"] for s in assets.stages()] ==         ["white_cyclorama", "dark_industrial", "outdoor_water"]
    assert [s["builtin"] for s in assets.stages()] == [True, True, True]
    assert [s["default"] for s in assets.stages()] == [True, False, False]


def test_the_three_stage_types_carry_the_owners_spec_verbatim(assets):
    """The owner's structured breakdown is each built-in stage's description."""
    assets.ensure_default()
    white = assets.stage("white_cyclorama")
    assert white["name"] == "Minimalist White Cyclorama Stage"
    assert white["description"].startswith("Stage Surface & Geometry: Seamless, "
                                          "matte-to-semi-gloss white infinity floor")
    assert "Curved, uninterrupted white cyclorama wall" in white["description"]
    dark = assets.stage("dark_industrial")
    assert dark["description"].startswith("Stage Surface & Geometry: Elevated matte "
                                         "black or polished dark concrete catwalk")
    assert "High-contrast top-down spotlights and directional rim lights" in         dark["description"]
    water = assets.stage("outdoor_water")
    assert "thin, still sheet of dark reflective water" in water["description"]
    assert "gentle open-air breeze adds mild, continuous directional flutter" in         water["description"]
    # and their looks are concrete render parameters
    assert white["params"]["background_style"] == "cyclorama"
    assert dark["params"]["lighting"] == "spot_rim" and dark["params"]["dof"] is True
    assert water["params"]["camera_style"] == "low_angle"
    assert water["params"]["breeze"] == 0.5
    assert dark["params"]["floor_roughness"] < white["params"]["floor_roughness"]


def test_the_original_grey_ramp_survives_as_the_classic_stage(assets):
    """Old data folders hold the original default stage; it keeps working, renamed,
    and the default badge moves to the white cyclorama."""
    folder = assets.stage_folder("default")
    folder.mkdir(parents=True)
    (folder / "stage.json").write_text(json.dumps({
        "schema_version": "1.0", "stage_id": "default", "name": "Default ramp stage",
        "description": "the old one", "default": True, "created_at": 1.0,
        "params": {"lens_mm": 50.0}}))
    stages = {s["stage_id"]: s for s in assets.stages()}
    assert stages["default"]["name"] == "Classic grey ramp"
    assert stages["default"]["default"] is False
    assert stages["white_cyclorama"]["default"] is True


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
    assert [s["stage_id"] for s in assets.stages()] ==         ["white_cyclorama", "dark_industrial", "outdoor_water", "white-studio"]


def test_stage_creation_refuses_what_would_break_jobs(assets):
    with pytest.raises(ValueError):
        assets.create_stage("white_cyclorama", "again")    # the built-in already exists
    with pytest.raises(ValueError):
        assets.create_stage("dark_industrial", "again")    # so do the other built-ins
    assets.create_stage("s1", "One")
    with pytest.raises(ValueError):
        assets.create_stage("s1", "duplicate")             # no double creation
    with pytest.raises(ValueError):
        assets.create_stage("s2", "Bad cuts",
                            params={"cuts": [{"name": "left", "share": 1.0,
                                              "mode": "dolly", "offset": [1, 0, 1]}]})
    with pytest.raises(ValueError):
        assets.create_stage("s3", "Bad lighting", params={"lighting": "disco"})
    with pytest.raises(ValueError):
        assets.create_stage("s4", "Bad look", params={"background_style": "space"})
    with pytest.raises(ValueError):
        assets.create_stage("s5", "Bad lens", params={"lens_mm": 2000})
    with pytest.raises(ValueError):
        assets.create_stage("s6", "Bad breeze", params={"breeze": 3.0})
    with pytest.raises(ValueError):
        assets.create_stage("../escape", "no")


def test_an_unknown_stage_falls_back_to_the_default_with_a_note(assets):
    record = assets.stage("deleted-long-ago")
    assert record["stage_id"] == "white_cyclorama" and "not found" in record.get("note", "")


# ------------------------------------------------------------------ walk types

def test_the_walk_catalogue_holds_the_owners_eight_categories():
    cat = walk_catalogue()
    ids = [w["type_id"] for w in cat]
    # the owner's eight, unchanged and in front ...
    assert ids[:8] == ["infant_unisex", "toddler_unisex", "kids_girl", "kids_boy",
                       "teens_female", "young_men_male", "adult_female", "adult_male"]
    names = [w["name"] for w in cat][:8]
    assert names == ["Infant Unisex", "Toddler Unisex", "Kids Girl", "Kids Boy",
                     "Teens / Juniors (Female)", "Young Men (Male)", "Adult Female",
                     "Adult Male"]
    # ... then the six reference ramp walks replicated from Dress.abc (24 Dec)
    refs = [w for w in cat if w.get("reference")]
    assert len(refs) == 6 and len(set(ids)) == 14
    assert [w["type_id"] for w in refs] == [
        "ref_kid_female", "ref_kid_male", "ref_teen_female", "ref_teen_male",
        "ref_adult_female", "ref_adult_male"]
    assert all("Dress.abc" in w["source"] for w in refs)


def test_every_category_carries_the_owners_spec_verbatim():
    """The structured breakdown the owner wrote is the asset's description, word for
    word — both the Avatar Motion and the Cloth Kinematics lines."""
    for w in walk_catalogue():
        if w.get("reference"):
            # the six reference ramp walks carry the Dress.abc replication story
            assert w["description"].startswith("Replicated") or "replication" in w["description"].lower()
            assert "Dress.abc" in w["description"]
            continue
        assert w["description"].startswith("Avatar Motion:")
        assert "Cloth Kinematics:" in w["description"]
    by_id = {w["type_id"]: w["description"] for w in walk_catalogue()}
    assert by_id["adult_female"].startswith(
        "Avatar Motion: Classic linear runway walk (one foot placed closely in front of "
        "the other); pronounced yet fluid figure-eight hip sway;")
    assert "dramatic outward billowing on the end-ramp pivot with slow, graceful " \
        "gravity damping." in by_id["adult_female"]
    assert "Very short, rapid, unsteady steps with wide stance" in by_id["infant_unisex"]
    assert "disciplined hem pendulum movement that dampens smoothly and cleanly to a " \
        "halt without lingering flutter." in by_id["adult_male"]


def test_a_built_walk_type_is_cached_and_reusable(assets):
    # the six reference walks ship built (Dress.abc); the owner's eight start unbuilt
    assert all(w["built"] for w in assets.walks() if w.get("reference"))
    assert all(not w["built"] for w in assets.walks() if not w.get("reference"))
    record = assets.build_walk("adult_female")
    assert record["style"]["step"] == STYLES["adult_female_walk"].step
    assert record["style"]["line"] == 1.0 and record["style"]["hip8"] == 1.0
    assert record["cloth_profile"]["damping"] == 0.80    # her cloth kinematics too
    assert record["built_at"] > 0
    assert record["description"].startswith("Avatar Motion:")
    assert (assets.walk_folder("adult_female") / "walk.json").exists()
    built = {w["type_id"]: w["built"] for w in assets.walks()}
    assert built["adult_female"] is True
    assert sum(1 for k, v in built.items() if v and not k.startswith("ref_")) == 1


def test_a_cached_style_round_trips_into_a_real_gait_style(assets):
    assets.build_walk("adult_male")
    style = assets.walk_style("adult_male")
    assert isinstance(style, Style)
    assert style.step == STYLES["adult_male_walk"].step
    assert style.ending == "final_pause"
    assert assets.walk_style("kids_girl") is None   # never built
    assert assets.walk_style("ref_teen_male") is not None  # references ship built
    assert assets.walk_cloth_profile("adult_male")["mass"] == 1.32
    assert assets.walk_cloth_profile("kids_girl")["mass"] == 0.85   # from the catalogue


def test_building_an_unknown_walk_type_is_refused(assets):
    with pytest.raises(ValueError):
        assets.build_walk("female_space_walk")


def test_the_cloth_profile_follows_the_category():
    """The cloth kinematics scales of each category, and by body when no type is picked."""
    assert cloth_profile("infant_unisex")["damping"] > 1.5      # quick damped settling
    assert cloth_profile("adult_male")["mass"] > 1.2            # weighted inertia
    assert cloth_profile("adult_female")["air"] < 1.0           # dramatic billowing
    assert cloth_profile(None, "female", 25)["air"] == 0.85     # resolved by the body
    assert cloth_profile(None, "male", 45)["mass"] == 1.32
    assert cloth_profile("not-a-type") == {}


def test_the_style_for_a_body_is_its_category_and_seniorised_past_68():
    young, label = style_for_body("female", 25)
    assert label == "adult_female_walk" and young.ending == "pivot_turn"
    senior, label = style_for_body("female", 75)
    assert label == "senior_walk" and senior.step < young.step
    kid, label = style_for_body("male", 9)
    assert label == "kids_boy_walk" and kid.heel > 1.0


def test_reuse_is_described_for_the_job_card(assets):
    assets.build_walk("adult_female")
    line = assets.describe_reuse("default", "adult_female")
    assert "ramp stage" in line and "cached" in line and "walk" in line
    assert assets.describe_reuse(None, "kids_boy") == ""   # nothing cached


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


def test_api_lists_the_cached_stages_and_creates_more(app_and_db):
    app, db, root, seen, done = app_and_db
    resp = app.dispatch("GET", "/api/stages", {}, b"")
    stages = json.loads(resp.body)
    assert [s["stage_id"] for s in stages] ==         ["white_cyclorama", "dark_industrial", "outdoor_water"]
    assert stages[0]["cached"] and stages[0]["default"]

    resp = _post(app, "/api/stages", {"name": "White studio", "description": "bright"})
    assert resp.status == 200
    created = json.loads(resp.body)
    assert created["stage_id"] == "white-studio"

    resp = app.dispatch("GET", "/api/stages", {}, b"")
    assert [s["stage_id"] for s in json.loads(resp.body)] ==         ["white_cyclorama", "dark_industrial", "outdoor_water", "white-studio"]
    resp = app.dispatch("GET", "/api/stages/white-studio", {}, b"")
    assert json.loads(resp.body)["name"] == "White studio"


def test_api_lists_and_builds_walk_types(app_and_db):
    app, db, root, seen, done = app_and_db
    resp = app.dispatch("GET", "/api/walks", {}, b"")
    walks = json.loads(resp.body)
    # the owner's eight start unbuilt; the six reference walks ship built (Dress.abc)
    assert len(walks) == 14
    assert not any(w["built"] for w in walks[:8])
    assert all(w["built"] for w in walks[8:])

    resp = _post(app, "/api/walks/adult_female/build")
    assert resp.status == 200 and json.loads(resp.body)["built"] is True
    resp = app.dispatch("GET", "/api/walks", {}, b"")
    built = [w["type_id"] for w in json.loads(resp.body) if w["built"]]
    assert "adult_female" in built and "ref_adult_female" in built

    resp = _post(app, "/api/walks/not-a-real-type/build")
    assert resp.status == 400
    resp = app.dispatch("GET", "/api/walks/not-a-real-type", {}, b"")
    assert resp.status == 404


def test_agent_run_resolves_stage_and_walk_type_so_the_job_reuses_them(app_and_db):
    app, db, root, seen, done = app_and_db
    assets = WalkAssets(root.root)
    assets.build_walk("adult_female")
    avatar_folder = root.avatar("a1")
    avatar_folder.mkdir(parents=True, exist_ok=True)
    (avatar_folder / "body.npz").write_bytes(b"body")  # a real avatar folder has its body

    resp = _post(app, "/api/agent/run", {
        "workflow": "C", "avatar": "a1", "outfit": "polo", "video": True,
        "stage_id": "white_cyclorama", "walk_type": "adult_female"})
    assert resp.status == 202
    assert done.wait(5)
    # the resolved, cached records ride along with the request to the agent
    assert seen["stage"]["stage_id"] == "white_cyclorama"
    assert seen["stage"]["cached"] is True
    assert seen["walk_type"] == "adult_female"
    assert seen["walk_style"]["line"] == 1.0
    assert seen["cloth_profile"]["damping"] == 0.80    # her cloth kinematics ride along
    row = db.job(json.loads(resp.body)["job_id"])
    payload = json.loads(row["payload"])
    assert payload["stage"]["stage_id"] == "white_cyclorama"  # stored on the job too

    # a request without stage or walk type is untouched (old clients keep working)
    done.clear()
    seen.clear()
    resp = _post(app, "/api/agent/run", {"workflow": "C", "avatar": "a1", "outfit": "polo"})
    assert resp.status == 202 and done.wait(5)
    assert "stage" not in seen and "walk_style" not in seen
