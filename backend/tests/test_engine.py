"""Adapter tests: the parts of the real engine that do not need a GPU.

What can silently break a GPU deployment is command construction — the wrong
interpreter, a missing hydra override, a relative output dir. Those are pure
functions, so they are tested here without torch.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.engines import EngineError, SwiftTailorEngine, build


def make(root: Path, **kwargs) -> SwiftTailorEngine:
    defaults = dict(device="cuda:0", precision="bf16", timeout=60)
    defaults.update(kwargs)
    return SwiftTailorEngine(root, **defaults)


def checkout(tmp_path: Path, *, weights: bool = True) -> Path:
    root = tmp_path / "garment-gen"
    (root / "src" / "swifttailor").mkdir(parents=True)
    (root / "scripts").mkdir()
    (root / "scripts" / "run_patternmaker_generate.py").write_text("")
    (root / "scripts" / "run_garmentsewer.py").write_text("")
    if weights:
        (root / "weights" / "patternmaker").mkdir(parents=True)
        (root / "weights" / "patternmaker" / "model.safetensors").write_text("x")
    return root


# --------------------------------------------------------------- interpreter
def test_default_interpreter_is_this_process(tmp_path):
    assert make(tmp_path).interpreter() == [sys.executable]


def test_python_may_be_a_path_or_a_command(tmp_path):
    assert make(tmp_path, python="/opt/conda/envs/swifttailor/bin/python").interpreter() == [
        "/opt/conda/envs/swifttailor/bin/python"]
    conda = make(tmp_path, python="conda run -n swifttailor python")
    assert conda.interpreter()[:2] == ["conda", "run"]


def test_env_name_uses_conda_run_without_output_capture(tmp_path):
    command = make(tmp_path, env_name="swifttailor").interpreter()
    assert command == ["conda", "run", "--no-capture-output", "-n", "swifttailor", "python"]
    assert "conda run --no-capture-output" in make(tmp_path, env_name="swifttailor").interpreter_label()


# ------------------------------------------------------------------ stage 1
def test_stage1_command_pins_every_path(tmp_path):
    engine = make(tmp_path)
    out = tmp_path / "job" / "patternmaker"
    command = engine.stage1_command(text="a women wrap dress", out_dir=out)
    script = command[-6]
    assert script == "scripts/run_patternmaker_generate.py"
    joined = " ".join(command)
    assert "input_text=a women wrap dress" in joined
    assert "precision=bf16" in joined
    assert f"output_dir={out}" in joined                 # absolute: hydra writes there
    assert f"hydra.run.dir={out}" in joined
    assert "hydra.job.chdir=False" in joined             # keep cwd at the repo root


# ------------------------------------------------------------------ stage 2
def test_stage2_command_passes_paths_and_optional_flags(tmp_path):
    spec = tmp_path / "pattern.json"
    out = tmp_path / "sewer"
    plain = make(tmp_path).stage2_command(spec_path=spec, out_dir=out)
    assert plain[-4:] == ["--spec", str(spec), "--output-dir", str(out)]
    assert "--gc-root" not in plain

    tuned = make(tmp_path, gc_root="/opt/GarmentCode", resolution="0.02",
                 gs_checkpoint="/w/dpt.pt").stage2_command(spec_path=spec, out_dir=out)
    assert "--gc-root" in tuned and "/opt/GarmentCode" in tuned
    assert "--resolution" in tuned and "0.02" in tuned
    assert "--gs-checkpoint" in tuned


def test_extra_args_come_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIFTTAILOR_EXTRA_ARGS", "--limit 1 --resolution 0.03")
    command = make(tmp_path).stage2_command(spec_path=tmp_path / "s.json", out_dir=tmp_path)
    assert command[-4:] == ["--limit", "1", "--resolution", "0.03"]


# -------------------------------------------------------------------- probe
def test_ready_is_honest_about_a_missing_checkout(tmp_path):
    ready, reason = make(tmp_path / "nowhere").ready()
    assert ready is False and "not found" in reason


def test_ready_catches_an_incomplete_checkout(tmp_path):
    ready, reason = make(tmp_path).ready()
    assert ready is False and "incomplete" in reason


def test_ready_is_honest_about_missing_weights(tmp_path):
    root = checkout(tmp_path, weights=False)
    ready, reason = make(root).ready()
    assert ready is False and "weights" in reason


def test_ready_reports_a_broken_interpreter(tmp_path):
    root = checkout(tmp_path)
    ready, reason = make(root, python="/no/such/python3").ready()
    assert ready is False and "interpreter" in reason


def test_env_puts_src_and_garmentcode_on_the_path(tmp_path):
    root = checkout(tmp_path)
    (root / "GarmentCode").mkdir()
    env = make(root)._env()
    parts = env["PYTHONPATH"].split(":")
    assert str(root / "src") in parts
    assert str(root / "GarmentCode") in parts
    assert env["HYDRA_FULL_ERROR"] == "1"


def test_forced_engine_refuses_to_pretend(tmp_path):
    fake = SimpleNamespace(
        engine="swifttailor", swifttailor_root=tmp_path / "nope", device="cuda:0",
        precision="bf16", stage_timeout=10, swifttailor_python="", swifttailor_env="",
        gc_root="", resolution="", gs_checkpoint="",
    )
    with pytest.raises(EngineError) as excinfo:
        build(fake)
    assert "not runnable" in str(excinfo.value)


def test_auto_falls_back_to_mock_with_a_reason(tmp_path):
    fake = SimpleNamespace(
        engine="auto", swifttailor_root=tmp_path / "nope", device="auto",
        precision="bf16", stage_timeout=10, swifttailor_python="", swifttailor_env="",
        gc_root="", resolution="", gs_checkpoint="",
    )
    engine, note = build(fake)
    assert engine.name == "mock"
    assert "SwiftTailor unavailable" in note


def test_prompt_is_flattened_before_hydra_sees_it(tmp_path):
    engine = make(tmp_path)
    command = engine.stage1_command(
        text="a women wrap dress (previous attempt rejected: 12 panels > budget)",
        out_dir=tmp_path)
    value = next(part for part in command if part.startswith("input_text="))
    # hydra reads ": " and brackets as structure — the prompt must be plain prose
    assert ":" not in value and "(" not in value and ")" not in value
    assert value.startswith("input_text=a women wrap dress")
