"""Orchestrator: stage graph, caching, artifact gates, manifest, license audit."""

from __future__ import annotations

import json

import pytest

from pipeline import orchestrator
from pipeline.envs import load_config
from pipeline.workspace import ARTIFACTS, STAGE_IO, MissingArtifact, Workspace
from tests.conftest import SHIRT_PROMPT

PROMPT = SHIRT_PROMPT


def _run(tmp_path, *extra):
    prompt = tmp_path / "prompt.txt"
    prompt.write_text(PROMPT, encoding="utf-8")
    return orchestrator.main(
        ["run", "--input", str(prompt), "--runs-dir", str(tmp_path / "runs"), *extra]
    )


class TestGraph:
    def test_stage_io_is_consistent(self):
        for stage, io in STAGE_IO.items():
            for name in (*io["requires"], *io["produces"]):
                assert name in ARTIFACTS, f"{stage} references unknown artifact {name}"

    def test_dependencies_are_expanded(self):
        ordered = orchestrator._ordered(["cad"])
        assert ordered == ["spec", "panels", "cad"]

    def test_unknown_stage_rejected(self):
        with pytest.raises(ValueError):
            orchestrator._resolve_steps("spec,nonsense")

    def test_all_stage_names_known(self):
        assert set(orchestrator.STAGE_MODULES) == set(STAGE_IO)


class TestDryRun:
    def test_dry_run_prints_commands_and_writes_nothing(self, tmp_path, capsys):
        code = _run(tmp_path, "--steps", "spec,panels,cad", "--dry-run", "--job-id", "dry")
        assert code == 0
        out = capsys.readouterr().out
        assert "pipeline.stage1_spec" in out
        assert "pipeline.stage2_panels" in out
        assert "pipeline.stage3_cad" in out
        ws = Workspace(tmp_path / "runs" / "dry")
        assert not ws.has("spec")

    def test_dry_run_shows_blender_command(self, tmp_path, capsys):
        code = _run(tmp_path, "--steps", "sim", "--dry-run", "--job-id", "dryblend")
        assert code == 0
        out = capsys.readouterr().out
        # blender is not installed here, so the orchestrator must say so clearly
        assert "blender" in out.lower()


class TestRealRun:
    def test_pipeline_writes_every_artifact(self, tmp_path):
        code = _run(tmp_path, "--steps", "spec,panels,cad", "--job-id", "full")
        assert code == 0
        ws = Workspace(tmp_path / "runs" / "full")
        for name in ("spec", "panels_svg", "stitch_pairs", "pattern_dxf", "pattern_pdf",
                     "garment_mesh", "fabric", "seam_qa", "cad_report", "manifest"):
            assert ws.has(name), f"{name} missing"

    def test_manifest_records_stages(self, tmp_path):
        _run(tmp_path, "--steps", "spec,panels,cad", "--job-id", "manifest")
        ws = Workspace(tmp_path / "runs" / "manifest")
        manifest = json.loads(ws.path("manifest").read_text())
        for stage in ("spec", "panels", "cad"):
            assert manifest["stages"][stage]["status"] == "ok"
            assert manifest["stages"][stage]["duration_s"] >= 0
        assert manifest["pipeline_version"]

    def test_second_run_uses_cache(self, tmp_path, capsys):
        _run(tmp_path, "--steps", "spec,panels,cad", "--job-id", "cache")
        capsys.readouterr()
        code = orchestrator.main(
            ["run", "--job", str(tmp_path / "runs" / "cache"), "--steps", "spec,panels,cad"]
        )
        assert code == 0
        out = capsys.readouterr().out
        assert "cached" in out

    def test_force_reruns_a_stage(self, tmp_path, capsys):
        _run(tmp_path, "--steps", "spec,panels,cad", "--job-id", "force")
        capsys.readouterr()
        orchestrator.main(
            ["run", "--job", str(tmp_path / "runs" / "force"), "--steps", "cad", "--force"]
        )
        out = capsys.readouterr().out
        assert "pipeline.stage3_cad" in out

    def test_steps_implies_dependencies(self, tmp_path):
        code = _run(tmp_path, "--steps", "cad", "--job-id", "implies")
        assert code == 0
        ws = Workspace(tmp_path / "runs" / "implies")
        assert ws.has("spec") and ws.has("panels_svg") and ws.has("pattern_dxf")

    def test_status_and_validate(self, tmp_path, capsys):
        _run(tmp_path, "--steps", "spec,panels,cad", "--job-id", "status")
        job = str(tmp_path / "runs" / "status")
        capsys.readouterr()
        assert orchestrator.main(["status", "--job", job]) == 0
        out = capsys.readouterr().out
        assert "cad" in out and "artifacts" in out
        assert orchestrator.main(["validate", "--job", job]) == 0

    def test_validate_flags_broken_spec(self, tmp_path, capsys):
        _run(tmp_path, "--steps", "spec,panels,cad", "--job-id", "broken")
        ws = Workspace(tmp_path / "runs" / "broken")
        ws.path("spec").write_text('{"category": "shirt"}', encoding="utf-8")
        assert orchestrator.main(["validate", "--job", str(ws.root)]) == 1

    def test_missing_input_is_reported(self, tmp_path):
        # a job resumed without its upstream artifacts must fail, not silently pass
        ws = Workspace.create(tmp_path / "runs", job_id="empty")
        code = orchestrator.main(["run", "--job", str(ws.root), "--steps", "cad"])
        assert code == 1

    def test_license_audit_file(self, tmp_path):
        _run(tmp_path, "--steps", "spec,panels", "--job-id", "license")
        ws = Workspace(tmp_path / "runs" / "license")
        audit = json.loads((ws.root / "meta" / "license_audit.json").read_text())
        assert audit["policy"].startswith("academic")
        assert {entry["stage"] for entry in audit["stages"]} == {"spec", "panels"}
        assert all(not entry["academic"] for entry in audit["stages"])


class TestEnvConfig:
    def test_default_config_loads(self):
        config = load_config("config/envs.toml")
        assert config.runner("cad").kind == "local"
        assert config.runner("sim").kind == "blender"

    def test_local_override(self):
        config = load_config("config/envs.toml")
        runner = orchestrator._runner_for("sim", config, local=True)
        assert runner.kind == "local"

    def test_conda_and_docker_commands(self):
        from pipeline.envs import Runner

        conda = Runner("cad", kind="conda", target="env_cad")
        assert conda.command("pipeline.stage3_cad", ["--x"])[:5] == [
            "conda", "run", "--no-capture-output", "-n", "env_cad"
        ]
        docker = Runner("cad", kind="docker", target="img:latest")
        assert docker.command("pipeline.stage3_cad", [])[:3] == ["docker", "run", "--rm"]

    def test_academic_license_is_detected(self):
        from pipeline.envs import Runner

        runner = Runner("panels", kind="conda", target="env_pygarment", license="academic-nc")
        assert runner.is_academic

    def test_blender_runner_command(self):
        from pipeline.envs import Runner

        runner = Runner("sim", kind="blender", target="blender")
        command = runner.command("pipeline.blender.blender_pipeline", ["--workspace", "w"])
        assert command[0] == "blender"
        assert command[1] == "--background"
        assert "--python" in command
        assert command[-2:] == ["--workspace", "w"]

    def test_missing_conda_target_raises(self):
        from pipeline.envs import Runner

        with pytest.raises(ValueError):
            Runner("cad", kind="conda").command("pipeline.stage3_cad")


class TestWorkspace:
    def test_artifact_contract_paths(self, blank_workspace):
        assert blank_workspace.path("spec") == blank_workspace.root / "spec.json"
        assert blank_workspace.path("seam_qa").name == "seam_qa.json"

    def test_require_raises_with_names(self, blank_workspace):
        with pytest.raises(MissingArtifact) as excinfo:
            blank_workspace.require("spec", "panels_svg", stage="cad")
        assert "spec" in str(excinfo.value)
        assert "panels_svg" in str(excinfo.value)

    def test_stage_input_from_directory(self, blank_workspace, tmp_path):
        source = tmp_path / "in"
        source.mkdir()
        (source / "a.txt").write_text("a shirt please", encoding="utf-8")
        written = blank_workspace.stage_input(source, mode="text")
        assert "prompt" in written
        assert blank_workspace.path("prompt").read_text() == "a shirt please"

    def test_stage_record_roundtrip(self, blank_workspace):
        from pipeline.workspace import StageRecord

        blank_workspace.record(StageRecord(stage="spec", status="ok", duration_s=1.5))
        assert blank_workspace.stage_record("spec")["status"] == "ok"

    def test_warn_is_deduplicated(self, blank_workspace):
        blank_workspace.warn("something")
        blank_workspace.warn("something")
        assert blank_workspace.manifest()["warnings"] == ["something"]

    def test_job_id_is_deterministic_for_same_input(self, tmp_path):
        prompt = tmp_path / "p.txt"
        prompt.write_text("x", encoding="utf-8")
        a = Workspace.default_job_id(prompt).split("-", 2)[-1]
        b = Workspace.default_job_id(prompt).split("-", 2)[-1]
        assert a == b
