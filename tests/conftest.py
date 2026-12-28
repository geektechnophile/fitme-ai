"""Shared fixtures: a real job built by running the stages, not by mocking them."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline.schema import GarmentSpec, Measurements  # noqa: E402
from pipeline.workspace import Workspace  # noqa: E402

SHIRT_PROMPT = (
    "oversized cotton poplin shirt, long sleeve, shirt collar, size M, chest 96, "
    "length 74cm, 130 gsm, lockstitch\n"
)


def make_spec(**overrides) -> GarmentSpec:
    payload = {
        "category": "shirt",
        "silhouette": "regular",
        "neckline": "crew",
        "sleeve": "long",
        "length": "74cm",
        "ease_cm": {"chest": 6, "waist": 4, "hip": 5},
        "size": "M",
        "measurements_cm": Measurements.from_size("M").model_dump(),
        "fabric_gsm": 160,
        "stretch_pct": 0.0,
        "material_type": "cotton",
        "seam_allowance_cm": 1.0,
        "stitch_type": "lockstitch",
    }
    payload.update(overrides)
    return GarmentSpec.model_validate(payload)


@pytest.fixture
def spec() -> GarmentSpec:
    return make_spec()


@pytest.fixture(scope="session")
def built_job(tmp_path_factory) -> Workspace:
    """A job with spec.json, panels_raw.svg, stitch_pairs.json and CAD outputs."""
    from pipeline import orchestrator

    root = tmp_path_factory.mktemp("runs")
    prompt = root / "prompt.txt"
    prompt.write_text(SHIRT_PROMPT, encoding="utf-8")
    code = orchestrator.main(
        [
            "run",
            "--input",
            str(prompt),
            "--runs-dir",
            str(root),
            "--steps",
            "spec,panels,cad",
            "--job-id",
            "test-job",
        ]
    )
    assert code == 0
    return Workspace(root / "test-job")


@pytest.fixture
def blank_workspace(tmp_path) -> Workspace:
    return Workspace.create(tmp_path / "runs", job_id="unit")
