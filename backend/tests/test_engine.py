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

from app.engines import EngineConfigError, EngineError, SwiftTailorEngine, build


def make(root: Path, **kwargs) -> SwiftTailorEngine:
    defaults = dict(device="cuda:0", precision="bf16", timeout=60)
    defaults.update(kwargs)
    return SwiftTailorEngine(root, **defaults)


def checkout(tmp_path: Path, *, weights: bool = True) -> Path:
    root = tmp_path / "garment-gen"
    (root / "src" / "swifttailor").mkdir(parents=True)
    (root / "src" / "torch.py").write_text(
        "__version__ = '2.6.0+stub'\n"
        "class cuda:\n"
        "    @staticmethod\n"
        "    def is_available(): return False\n"
        "    @staticmethod\n"
        "    def get_device_name(index=0): return 'stub card'\n")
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
    assert "input_text='a women wrap dress'" in joined        # quoted: commas stay text
    assert "precision=bf16" in joined
    assert f"output_dir='{out}'" in joined               # absolute: hydra writes there
    assert f"hydra.run.dir='{out}'" in joined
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


def test_stage1_takes_hydra_overrides_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIFTTAILOR_EXTRA_ARGS",
                       "data_wrapper.dataset.max_num_patches=8")
    command = make(tmp_path).stage1_command(text="a wrap dress", out_dir=tmp_path)
    assert command[-1] == "data_wrapper.dataset.max_num_patches=8"
    assert "input_text='a wrap dress'" in command


def test_stage2_takes_flags_from_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIFTTAILOR_SEWER_ARGS", "--limit 1 --resolution 0.03")
    command = make(tmp_path).stage2_command(spec_path=tmp_path / "s.json", out_dir=tmp_path)
    assert command[-4:] == ["--limit", "1", "--resolution", "0.03"]


def test_stage1_ignores_the_sewer_variable(tmp_path, monkeypatch):
    monkeypatch.setenv("SWIFTTAILOR_SEWER_ARGS", "--resolution 0.03")
    command = make(tmp_path).stage1_command(text="x", out_dir=tmp_path)
    assert "--resolution" not in command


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
    assert value.startswith("input_text='a women wrap dress")
    assert value.endswith("'")          # one quoted value, not a two-element sweep


def test_ready_refuses_when_garmentcode_is_absent(tmp_path):
    """`pip install -e GarmentCode` never provides a `pygarment` package.

    setup.cfg puts the package root inside pygarment/ (package_dir = =pygarment),
    so SwiftTailor's `import pygarment.*` only works when the *containing*
    directory is on PYTHONPATH. Missing it must fail the probe, not stage 2.
    """
    root = checkout(tmp_path)
    ready, reason = make(root, python=sys.executable, device="cpu").ready()
    assert ready is False
    assert "GarmentCode" in reason and "SWIFTTAILOR_GC_ROOT" in reason


def test_ready_accepts_garmentcode_beside_the_checkout(tmp_path):
    root = checkout(tmp_path)
    (root / "GarmentCode" / "pygarment").mkdir(parents=True)
    (root / "GarmentCode" / "pygarment" / "__init__.py").write_text("")
    ready, reason = make(root, python=sys.executable, device="cpu").ready()
    assert ready, reason
    assert "torch" in reason


def test_ready_accepts_garmentcode_elsewhere_via_gc_root(tmp_path):
    root = checkout(tmp_path)
    elsewhere = tmp_path / "src" / "GarmentCode"
    (elsewhere / "pygarment").mkdir(parents=True)
    (elsewhere / "pygarment" / "__init__.py").write_text("")
    engine = make(root, python=sys.executable, device="cpu", gc_root=str(elsewhere))
    ready, reason = engine.ready()
    assert ready, reason
    assert engine.garmentcode_root() == elsewhere


def test_garmentcode_hint_explains_the_layout(tmp_path):
    root = checkout(tmp_path)
    # nothing there yet: clone it, or point SWIFTTAILOR_GC_ROOT at it
    assert "clone" in make(root).garmentcode_hint()

    # present but importable only if its parent is on PYTHONPATH — the pip trap
    (root / "GarmentCode" / "pygarment").mkdir(parents=True)
    (root / "GarmentCode" / "pygarment" / "__init__.py").write_text("")
    assert "pip install -e" in make(root).garmentcode_hint()


# ---------------------------------------------------------------- .env file
def test_env_file_is_read_without_overriding_the_environment(tmp_path, monkeypatch):
    from app.settings import load_env_file

    path = tmp_path / ".env"
    path.write_text(
        "# deployment\n"
        "export SWIFTTAILOR_ROOT=/models/garment-gen\n"
        'SWIFTTAILOR_PRECISION="fp16"\n'
        "SWIFTTAILOR_ENV='swifttailor'\n"
        "not a setting\n"
        "\n"
    )
    monkeypatch.delenv("SWIFTTAILOR_ROOT", raising=False)
    monkeypatch.delenv("SWIFTTAILOR_PRECISION", raising=False)
    monkeypatch.setenv("SWIFTTAILOR_ENV", "already-exported")
    loaded = load_env_file(path)
    import os

    assert set(loaded) == {"SWIFTTAILOR_ROOT", "SWIFTTAILOR_PRECISION"}
    assert os.environ["SWIFTTAILOR_ROOT"] == "/models/garment-gen"
    assert os.environ["SWIFTTAILOR_PRECISION"] == "fp16"        # quotes stripped
    assert os.environ["SWIFTTAILOR_ENV"] == "already-exported"  # env wins


def test_missing_env_file_is_not_an_error(tmp_path):
    from app.settings import load_env_file

    assert load_env_file(tmp_path / "nope") == []


# ------------------------------------------------------------ what blocks it
def test_blocker_names_the_first_missing_piece(tmp_path):
    weights_engine = make(checkout(tmp_path, weights=False),
                          python=sys.executable, device="cpu")
    assert weights_engine.ready()[0] is False
    assert weights_engine.blocker == "weights"

    absent = make(tmp_path / "nope")
    absent.ready()
    assert absent.blocker == "checkout"


def test_blocker_is_garmentcode_when_only_that_is_missing(tmp_path):
    root = checkout(tmp_path)
    (root / "scripts" / "run_patternmaker_generate.py").write_text("")
    engine = make(root, python=sys.executable, device="cpu")
    assert engine.ready()[0] is False
    assert engine.blocker == "garmentcode"


def test_ready_clears_the_blocker(tmp_path):
    root = checkout(tmp_path)
    (root / "GarmentCode" / "pygarment").mkdir(parents=True)
    (root / "GarmentCode" / "pygarment" / "__init__.py").write_text("")
    engine = make(root, python=sys.executable, device="cpu")
    assert engine.ready()[0] is True
    assert engine.blocker is None


# ------------------------------------------------- hydra quoting (the real trap)
def test_a_prompt_with_commas_is_one_hydra_value(tmp_path):
    """hydra splits an unquoted override on commas: `input_text=a, b` is a sweep.

    Upstream fails with "Ambiguous value for argument 'input_text=…'" — reproduced
    against hydra-core 1.x, fixed by quoting the value.
    """
    engine = make(tmp_path)
    prompt = ("a men oxford shirt, outerwear garment, size S, Denim 12 oz fabric, "
              "flat pattern pieces, natural, standard oxford shirt drafting")
    command = engine.stage1_command(text=prompt, out_dir=tmp_path)
    override = next(part for part in command if part.startswith("input_text="))
    value = override.split("=", 1)[1]
    assert value == f"'{prompt}'"
    assert value.count("'") == 2          # one pair, no stray quotes to break parsing


def test_a_quote_in_the_prompt_is_escaped_not_dropped(tmp_path):
    text = engine_text = "men's shirt, denim"          # safe_text keeps the apostrophe
    value = SwiftTailorEngine.hydra_value(engine_text)
    assert value == r"'men\'s shirt, denim'"
    assert text in value.replace("\\", "")


# ---------------------------------------------- wrong-call errors are not retried
def test_an_override_error_is_classified_as_a_config_error(tmp_path):
    """Reproduces the reported failure: hydra refused the override, not the GPU."""
    root = checkout(tmp_path)
    (root / "scripts" / "run_patternmaker_generate.py").write_text(
        "import sys\n"
        "sys.stderr.write('hydra.errors.ConfigCompositionException: Ambiguous value for "
        "argument input_text=...')\n"
        "raise SystemExit(1)\n"
    )
    engine = make(root, python=sys.executable, device="cpu")
    with pytest.raises(EngineConfigError) as caught:
        engine.pattern(prompt="a men oxford shirt, size S", negative="", measurements={},
                       max_panels=12, out_dir=tmp_path / "out", garment="shirt", size="S")
    assert "Ambiguous value" in str(caught.value)
    assert "SWIFTTAILOR_EXTRA_ARGS" in str(caught.value)   # where a stray comma can still come from


def test_config_errors_are_not_retried(tmp_path):
    """Three identical failures triple the log and teach nothing."""
    from app.agents.base import AgentFailed
    from app.agents.pattern import PatternAgent
    from app.schemas import Brief, JobReport, JobRequest

    calls = []

    class Broken:
        name = "swifttailor"

        def pattern(self, **kwargs):
            calls.append(kwargs)
            raise EngineConfigError("Ambiguous value for argument 'input_text=…'")

    request = JobRequest(audience="men", category="outerwear", garment="shirt", size="S")
    report = JobReport(id="cfg", request=request)
    report.brief = Brief(
        prompt="a men oxford shirt, size S", negative="holes, logos", garment="shirt",
        category="outerwear", audience="men", size="S", fabric="Denim 12 oz",
    )
    agent = PatternAgent(report, engine=Broken(), out_dir=tmp_path, retries=2)
    with pytest.raises(AgentFailed):
        agent.run()
    assert len(calls) == 1
