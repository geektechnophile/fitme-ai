"""`python -m app.cli init` — the guessing has to be testable, not vibes."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from app import cli
from app import settings as settings_module

TOUCHED = (
    "SWIFTTAILOR_ROOT", "SWIFTTAILOR_PYTHON", "SWIFTTAILOR_ENV",
    "SWIFTTAILOR_DEVICE", "SWIFTTAILOR_PRECISION", "FITME_ENV_FILE",
    "CONDA_PREFIX", "HOME",
)


@pytest.fixture
def env_guard():
    """init writes into os.environ; leave the process as we found it."""
    saved = {key: os.environ.get(key) for key in TOUCHED}
    yield
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    settings_module.reload()


def fake_checkout(root: Path) -> Path:
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "run_patternmaker_generate.py").write_text("")
    (root / "src" / "swifttailor").mkdir(parents=True)
    return root


def test_checkout_is_found_where_the_docs_say_to_clone_it(monkeypatch, tmp_path):
    checkout = fake_checkout(tmp_path / "ai-space" / "garment-gen")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SWIFTTAILOR_ROOT", raising=False)
    assert cli.find_checkout() == checkout.resolve()


def test_explicit_root_wins_over_the_guesses(monkeypatch, tmp_path):
    guessed = fake_checkout(tmp_path / "ai-space" / "garment-gen")
    explicit = fake_checkout(tmp_path / "elsewhere" / "gg")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SWIFTTAILOR_ROOT", str(explicit))
    found = cli.find_checkout()
    assert found == explicit.resolve() != guessed.resolve()


def test_a_directory_that_is_not_a_checkout_is_not_a_candidate(monkeypatch, tmp_path):
    (tmp_path / "ai-space" / "garment-gen").mkdir(parents=True)  # empty clone
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SWIFTTAILOR_ROOT", raising=False)
    assert cli.find_checkout() is None


def test_conda_python_is_read_from_env_list(monkeypatch, tmp_path):
    env_dir = tmp_path / "miniconda3" / "envs" / "swifttailor"
    (env_dir / "bin").mkdir(parents=True)
    python = env_dir / "bin" / "python"
    python.write_text("")

    class Result:
        stdout = json.dumps({"envs": [str(tmp_path / "miniconda3"), str(env_dir)]})

    monkeypatch.setattr(cli.shutil, "which", lambda name: "/usr/bin/conda")
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: Result())
    assert cli.find_conda_python("swifttailor") == str(python)


def test_no_conda_means_no_guess(monkeypatch):
    monkeypatch.setattr(cli.shutil, "which", lambda name: None)
    monkeypatch.delenv("SWIFTTAILOR_PYTHON", raising=False)
    monkeypatch.delenv("CONDA_PREFIX", raising=False)
    assert cli.find_interpreter() == (None, "not found")


def test_active_conda_env_is_used_before_shelling_out(monkeypatch, tmp_path):
    env_dir = tmp_path / "envs" / "swifttailor"
    (env_dir / "bin").mkdir(parents=True)
    python = env_dir / "bin" / "python"
    python.write_text("")
    monkeypatch.setenv("CONDA_PREFIX", str(env_dir))
    monkeypatch.delenv("SWIFTTAILOR_PYTHON", raising=False)
    assert cli.find_interpreter()[0] == str(python)


def test_device_follows_the_interpreter(monkeypatch):
    class Result:
        returncode = 0
        stdout = "NVIDIA GeForce RTX 4070 Laptop GPU\n"

    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: Result())
    assert cli.detect_device(sys.executable) == ("cuda:0", "NVIDIA GeForce RTX 4070 Laptop GPU")

    Result.stdout = "cpu\n"
    assert cli.detect_device(sys.executable) == ("cpu", "no CUDA in that interpreter")


def test_device_is_unverified_without_an_interpreter():
    assert cli.detect_device(None)[0] == "cuda:0"


def test_written_env_is_readable_and_complete(env_guard, monkeypatch, tmp_path):
    import app.settings as fresh

    checkout = fake_checkout(tmp_path / "ai-space" / "garment-gen")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SWIFTTAILOR_ROOT", raising=False)
    monkeypatch.setenv("SWIFTTAILOR_DEVICE", "cuda:0")

    path = tmp_path / "backend.env"
    cli._write_env(path)
    text = path.read_text()
    assert f"SWIFTTAILOR_ROOT={checkout.resolve()}" in text
    assert "# checkout: detected" in text
    assert "SWIFTTAILOR_DEVICE=" in text

    for key in TOUCHED:
        os.environ.pop(key, None)
    fresh.load_env_file(path)
    assert os.environ["SWIFTTAILOR_ROOT"] == str(checkout.resolve())
    assert os.environ["SWIFTTAILOR_DEVICE"] in ("cpu", "cuda:0")


def test_init_does_not_clobber_an_existing_file(env_guard, monkeypatch, tmp_path):
    path = tmp_path / ".env"
    path.write_text("# mine\n")
    monkeypatch.setenv("FITME_ENV_FILE", str(path))
    calls: list[Path] = []
    monkeypatch.setattr(cli, "_write_env", lambda p: calls.append(p))

    assert cli._init([]) is None
    assert calls == []
    assert path.read_text() == "# mine\n"

    cli._init(["--force"])
    assert calls == [path]


# ------------------------------------------------------- diagnosis, not vibes
def test_weights_blocker_prints_the_download_command():
    lines = cli._remedy({
        "root": "/models/garment-gen", "blocker": "weights",
        "garmentcode": None, "reason": "model weights are not downloaded",
    })
    text = "\n".join(lines)
    assert "bash scripts/download_weights.sh" in text
    assert "cd /models/garment-gen" in text
    assert "~17 GB" in text          # peak disk, while the parts are still there


def test_missing_checkout_points_at_the_clone():
    text = "\n".join(cli._remedy({
        "root": "/models/garment-gen", "blocker": "checkout",
        "garmentcode": None, "reason": "not found",
    }))
    assert "git clone https://github.com/Qualcomm-AI-research/garment-gen.git" in text


def test_fallback_still_reports_the_interpreter_it_tried(monkeypatch, tmp_path):
    """The mock must not hide *which* python was refused — that is the whole point."""
    checkout = fake_checkout(tmp_path / "ai-space" / "garment-gen")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("SWIFTTAILOR_ROOT", str(checkout))
    monkeypatch.setenv("SWIFTTAILOR_PYTHON", sys.executable)
    monkeypatch.setenv("SWIFTTAILOR_DEVICE", "cpu")
    monkeypatch.delenv("FITME_ENGINE", raising=False)

    engine, note = __import__("app.engines", fromlist=["build"]).build(settings_module.reload())
    assert engine.name == "mock"
    assert engine.fallback_from.name == "swifttailor"
    assert engine.fallback_from.interpreter_label()
    assert "SwiftTailor unavailable" in note
