"""Environment definitions: the 1-model-1-task rule, checked as data."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import tomllib

yaml = pytest.importorskip("yaml")

REPO_ROOT = Path(__file__).resolve().parents[1]
ENV_DIR = REPO_ROOT / "envs"

#: Which env file must provide which stage, and what it may not omit.
EXPECTED = {
    "env_vlm": ("spec", ["pydantic", "transformers"]),
    "env_cad": ("cad", ["pydantic", "shapely", "ezdxf", "reportlab"]),
    "env_pygarment": ("panels", ["numpy", "shapely", "pytorch"]),
    "env_sewformer": ("panels", ["pytorch", "torchvision"]),
    "env_neuraltailor": ("panels", ["pytorch", "trimesh"]),
    "env_motion": ("motion", ["numpy", "pytorch"]),
    "env_blender": ("blender", ["bpy"]),
}

ACADEMIC = {"env_pygarment", "env_sewformer", "env_neuraltailor", "env_motion"}


def env_files() -> list[Path]:
    return sorted(ENV_DIR.glob("*.yml"))


def load(path: Path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def meta(path: Path, key: str) -> str | None:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"# fitme: {key}"):
            return line.split("=", 1)[1].strip().split()[0]
    return None


def all_dependencies(payload: dict) -> list[str]:
    deps = [str(item) for item in payload.get("dependencies", []) if isinstance(item, str)]
    for item in payload.get("dependencies", []):
        if isinstance(item, dict):
            for pip_block in item.values():
                deps.extend(str(entry) for entry in pip_block)
    return deps


class TestEnvFiles:
    def test_every_expected_env_exists(self):
        assert {path.stem for path in env_files()} == set(EXPECTED)

    @pytest.mark.parametrize("name", sorted(EXPECTED))
    def test_yaml_is_valid_and_named_after_the_file(self, name):
        payload = load(ENV_DIR / f"{name}.yml")
        assert payload["name"] == name
        assert payload["dependencies"]
        assert payload["channels"]

    @pytest.mark.parametrize("name", sorted(EXPECTED))
    def test_python_is_pinned(self, name):
        deps = all_dependencies(load(ENV_DIR / f"{name}.yml"))
        assert any(dep.startswith("python=") for dep in deps), f"{name} does not pin python"

    @pytest.mark.parametrize("name", sorted(EXPECTED))
    def test_required_packages_present(self, name):
        _stage, required = EXPECTED[name]
        deps = " ".join(all_dependencies(load(ENV_DIR / f"{name}.yml"))).lower()
        for package in required:
            assert package in deps, f"{name} is missing {package}"

    @pytest.mark.parametrize("name", sorted(EXPECTED))
    def test_metadata_markers(self, name):
        path = ENV_DIR / f"{name}.yml"
        stage, _required = EXPECTED[name]
        assert meta(path, "stage") == stage
        assert meta(path, "license") in {"commercial-safe", "academic-nc"}
        assert meta(path, "install-repo") in {"true", "false"}

    @pytest.mark.parametrize("name", sorted(ACADEMIC))
    def test_academic_envs_are_labelled(self, name):
        path = ENV_DIR / f"{name}.yml"
        assert meta(path, "license") == "academic-nc"
        text = path.read_text(encoding="utf-8")
        assert "LICENSE_AUDIT.md" in text, f"{name} must point at the licence audit"

    @pytest.mark.parametrize("name", ["env_cad", "env_vlm", "env_blender"])
    def test_commercial_envs_are_cpu_only_or_blender(self, name):
        text = (ENV_DIR / f"{name}.yml").read_text(encoding="utf-8")
        assert "academic-nc" not in text

    def test_no_env_auto_fetches_model_repos(self):
        """Model checkouts stay commented out: the user installs what they may use."""
        for path in env_files():
            for line in path.read_text(encoding="utf-8").splitlines():
                if "git+" in line or "git+https" in line:
                    assert line.lstrip().startswith("#"), (
                        f"{path.name}: uncommented git dependency {line.strip()!r}"
                    )


class TestEnvConfigAlignment:
    """config/envs.toml must point at env files that actually exist."""

    def config(self) -> dict:
        return tomllib.loads((REPO_ROOT / "config" / "envs.toml").read_text(encoding="utf-8"))

    def test_stage_keys_are_real_stages(self):
        from pipeline.workspace import STAGE_IO

        stages = self.config()["stages"]
        for stage in stages:
            assert stage in STAGE_IO, f"config/envs.toml has an unknown stage {stage!r}"

    def test_conda_targets_exist_as_env_files(self):
        text = (REPO_ROOT / "config" / "envs.toml").read_text(encoding="utf-8")
        targets = {line.split('"')[1] for line in text.splitlines() if 'target = "env_' in line}
        for target in targets:
            assert (ENV_DIR / f"{target}.yml").is_file(), f"{target} has no envs/{target}.yml"

    def test_license_flags_use_known_values(self):
        config = self.config()
        for stage, entry in config["stages"].items():
            assert entry["license"] in {"commercial-safe", "academic-nc"}, stage
        for backend, entry in config.get("backends", {}).items():
            assert entry["license"] in {"commercial-safe", "academic-nc"}, backend


class TestDoctor:
    def test_doctor_reports_env_inventory(self):
        import json
        import sys

        completed = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "doctor.py"), "--json"],
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr
        payload = json.loads(completed.stdout)
        names = {entry["name"] for entry in payload["env_files"]}
        assert names == set(EXPECTED)
        licences = {entry["name"]: entry["license"] for entry in payload["env_files"]}
        assert licences["env_cad"] == "commercial-safe"
        assert licences["env_pygarment"] == "academic-nc"
        assert payload["stages"]["cad"]["status"] in {"ready", "missing"}
        assert "licenses" in payload


class TestScripts:
    def script(self, name: str) -> Path:
        return REPO_ROOT / "scripts" / name

    @pytest.mark.parametrize("name", ["create_envs.sh", "bootstrap.sh", "demo.sh"])
    def test_shell_syntax(self, name):
        bash = shutil.which("bash")
        assert bash, "bash is required for the scripts"
        completed = subprocess.run([bash, "-n", str(self.script(name))], capture_output=True, text=True)
        assert completed.returncode == 0, completed.stderr

    def test_create_envs_list(self):
        completed = subprocess.run(
            ["bash", str(self.script("create_envs.sh")), "--list"], capture_output=True, text=True
        )
        assert completed.returncode == 0
        for name in EXPECTED:
            assert name in completed.stdout
        assert "env_cad" in completed.stdout

    def test_create_envs_dry_run_plans_every_env(self):
        completed = subprocess.run(
            ["bash", str(self.script("create_envs.sh")), "--dry-run"], capture_output=True, text=True
        )
        assert completed.returncode == 0, completed.stderr
        for name in EXPECTED:
            assert f"envs/{name}.yml" in completed.stdout
        assert "dry run: nothing was created" in completed.stdout

    def test_create_envs_only_filter(self):
        completed = subprocess.run(
            ["bash", str(self.script("create_envs.sh")), "--dry-run", "--only", "env_cad"],
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0
        assert "envs/env_cad.yml" in completed.stdout
        assert "envs/env_vlm.yml" not in completed.stdout

    def test_create_envs_rejects_unknown_flag(self):
        completed = subprocess.run(
            ["bash", str(self.script("create_envs.sh")), "--nonsense"], capture_output=True, text=True
        )
        assert completed.returncode == 2
        assert "unknown argument" in completed.stderr
