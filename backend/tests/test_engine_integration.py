"""The real adapter, exercised end to end against a stub checkout.

No GPU here, so the fixture stands in for SwiftTailor: a directory shaped like
`garment-gen` (src, scripts, weights) whose two scripts behave like the real
ones — stage 1 writes `*_specification.json` into the `output_dir=` hydra
override, stage 2 writes an `.obj` into `--output-dir`. Everything between the
agents and those scripts is the production code path: the interpreter, the
command lines, PYTHONPATH, absolute paths, spec discovery, OBJ discovery.

It is the closest thing to a deployment smoke test that can run on a laptop.
"""

from __future__ import annotations

import dataclasses
import json
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agents.pipeline import Pipeline
from app.engines.swifttailor import SwiftTailorEngine
from app.schemas import JobReport, JobRequest
from app.settings import settings

STAGE1 = '''#!/usr/bin/env python3
import json, pathlib, sys

def unquote(value):
    """mirror hydra: a quoted override value arrives unquoted"""
    quotes = chr(39) + chr(34)
    if len(value) > 1 and value[0] == value[-1] and value[0] in quotes:
        return value[1:-1]
    return value

args = {key: unquote(value) for key, value in
        (part.split("=", 1) for part in sys.argv[1:] if "=" in part)}
out = pathlib.Path(args["output_dir"])
out.mkdir(parents=True, exist_ok=True)
(out / "argv.txt").write_text("\\n".join(sys.argv))

def panel(w, h):
    verts = [[0, 0], [w / 2, 0], [w, 0], [w, h / 2], [w, h], [w / 2, h], [0, h], [0, h / 2]]
    edges = [{"endpoints": [i, (i + 1) % len(verts)]}
             for i in range(len(verts))]
    return {"translation": [0, 0, 0], "rotation": [0, 0, 0], "vertices": verts, "edges": edges}

spec = {
    "pattern": {"panels": {"front": panel(60, 70), "back": panel(60, 70)},
                "stitches": [[{"panel": "front", "edge": 1}, {"panel": "back", "edge": 1}],
                             [{"panel": "front", "edge": 5}, {"panel": "back", "edge": 5}]]},
    "parameters": {"garment": "Wrap Dress", "size": "M"},
    "parameter_order": ["garment", "size"],
    "properties": {"curvature_coords": "relative", "normalize_panel_translation": False,
                   "normalized_edge_loops": True, "units_in_meter": 100},
}
(out / "stub_000001_specification.json").write_text(json.dumps(spec))
(out / "gt_specification.json").write_text(json.dumps(spec))   # must be ignored
print("[stub stage 1] wrote a spec to", out)
'''

STAGE2 = '''#!/usr/bin/env python3
import argparse, pathlib

ap = argparse.ArgumentParser()
ap.add_argument("--spec")
ap.add_argument("--output-dir")
args, _ = ap.parse_known_args()
out = pathlib.Path(args.output_dir)
out.mkdir(parents=True, exist_ok=True)
(out / "argv.txt").write_text("\\n".join(__import__("sys").argv))

# an elliptical tube: 4 rings x 24 segments, 70 cm tall
rings, segments = 4, 24
lines = ["# stub garmentsewer output"]
for ring in range(rings):
    y = ring * 70.0 / (rings - 1)
    radius = 18.0 + ring * 1.5
    for i in range(segments):
        import math
        angle = 2 * math.pi * i / segments
        lines.append(f"v {radius * math.cos(angle):.3f} {y:.3f} {radius * 0.66 * math.sin(angle):.3f}")
for ring in range(rings - 1):
    base = ring * segments
    nxt = (ring + 1) * segments
    for i in range(segments):
        j = (i + 1) % segments
        lines.append(f"f {base + i + 1} {base + j + 1} {nxt + j + 1} {nxt + i + 1}")
(out / "stub_000001.obj").write_text("\\n".join(lines) + "\\n")
print("[stub stage 2]", args.spec, "->", out)
'''


def fake_torch_module() -> str:
    """A torch stand-in the probe can import: version + no CUDA."""
    return (
        "__version__ = '2.6.0+stub'\n"
        "class cuda:\n"
        "    @staticmethod\n"
        "    def is_available(): return False\n"
        "    @staticmethod\n"
        "    def get_device_name(index=0): return 'stub card'\n"
    )


def build_checkout(root: Path) -> Path:
    (root / "src" / "swifttailor").mkdir(parents=True)
    (root / "src" / "swifttailor" / "__init__.py").write_text("")
    (root / "src" / "torch.py").write_text(fake_torch_module())
    scripts = root / "scripts"
    scripts.mkdir()
    for name, body in (("run_patternmaker_generate.py", STAGE1),
                       ("run_garmentsewer.py", STAGE2)):
        path = scripts / name
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    (root / "weights" / "patternmaker").mkdir(parents=True)
    (root / "weights" / "patternmaker" / "model.safetensors").write_text("stub")
    (root / "weights" / "garmentsewer").mkdir(parents=True)
    (root / "weights" / "garmentsewer" / "dpt.pt").write_text("stub")
    # GarmentCode's package root sits *inside* pygarment/ — that directory must be
    # on PYTHONPATH for `import pygarment.*` to resolve, which is the whole point
    (root / "GarmentCode" / "pygarment").mkdir(parents=True)
    (root / "GarmentCode" / "pygarment" / "__init__.py").write_text("")
    return root


@pytest.fixture(scope="module")
def checkout(tmp_path_factory) -> Path:
    return build_checkout(tmp_path_factory.mktemp("garment-gen"))


@pytest.fixture(scope="module")
def run(checkout, tmp_path_factory):
    var = tmp_path_factory.mktemp("var")
    engine = SwiftTailorEngine(checkout, device="cpu", precision="fp16", timeout=120,
                               python=sys.executable)
    ready, reason = engine.ready()
    assert ready, reason

    tuned = dataclasses.replace(settings, var_dir=var, engine="swifttailor",
                                stage_timeout=120, turntable_frames=6,
                                pattern_retries=0, sewer_retries=0)
    pipeline = Pipeline(engine=engine, settings=tuned)
    job = JobReport(id="stubtest", engine="swifttailor", request=JobRequest(
        audience="women", category="outerwear", garment="Wrap Dress", size="M"))
    report = pipeline.run(job)
    return SimpleNamespace(report=report, var=var, settings=tuned)


def test_the_adapter_reports_itself_ready(checkout):
    engine = SwiftTailorEngine(checkout, device="cpu", python=sys.executable)
    ready, reason = engine.ready()
    assert ready and "torch" in reason
    assert engine.device_in_use() == "cpu"


def test_a_run_goes_all_the_way_through_the_stub(run):
    report = run.report
    assert report.status == "done", report.error
    assert report.engine == "swifttailor"
    assert report.verdict in {"pass", "review"}
    names = {artifact.name for artifact in report.artifacts}
    # the model names its mesh after the sample; the studio publishes it as
    # garment.obj / garment.glb so the console can ask for a stable name
    assert {"pattern.svg", "pattern.dxf", "pattern.json", "garment.obj",
            "garment.glb", "run.log", "garment-studio.zip"} <= names, sorted(names)
    assert any(name.startswith("frame-") for name in names)


def test_stage1_was_called_the_way_upstream_documents(run):
    work = run.settings.job_dir("stubtest") / "work" / "pattern"
    args = (work / "argv.txt").read_text()
    assert "scripts/run_patternmaker_generate.py" in args
    # the prompt is natural text with commas; hydra would read those as a sweep
    # unless the value is quoted, which is exactly what stage 1 must emit
    text_override = next(line for line in args.splitlines() if line.startswith("input_text="))
    value = text_override.split("=", 1)[1]
    assert value.startswith("'") and value.endswith("'")
    assert ", " in value                       # still one value, commas and all
    # the prompt now describes the garment; it still has to survive hydra whole
    assert value.strip("'").startswith("wrap dress, outerwear garment for women")
    assert value.strip("'").endswith("Flat 2D pattern pieces for sewing.")
    assert "precision=fp16" in args
    assert "hydra.job.chdir=False" in args
    assert "output_dir=" in args and "hydra.run.dir=" in args


def test_stage2_was_called_with_the_spec_and_output_dir(run):
    work = run.settings.job_dir("stubtest") / "work"
    argv = (work / "sewer" / "argv.txt").read_text()
    assert "scripts/run_garmentsewer.py" in argv
    assert "--spec" in argv and "pattern.json" in argv
    assert "--output-dir" in argv


def test_the_stub_spec_and_mesh_were_picked_up(run):
    report = run.report
    assert report.spec and len(report.spec["pattern"]["panels"]) == 2
    # GT specs must never be mistaken for the prediction
    work = run.settings.job_dir("stubtest") / "work" / "pattern"
    resolved = json.loads((work / "pattern_specification.json").read_text())
    assert set(resolved["pattern"]["panels"]) == {"front", "back"}


def test_no_geometry_image_is_attached_but_the_run_still_passes(run):
    report = run.report
    names = {artifact.name for artifact in report.artifacts}
    assert "garment.gim.png" not in names
    assert report.score is not None and report.score >= 85


# ------------------------------------------------- panels: reported, not refused
def test_a_twelve_panel_draft_is_not_refused_by_the_adapter(tmp_path):
    """The reported failure: a G-String draft with 12 panels was refused by an
    8-panel budget that lived in the adapter. A draft is the model's business;
    the agent decides what is usable, and 12 is a normal jeans-sized draft."""
    root = build_checkout(tmp_path / "garment-gen")
    panels = {}
    for i in range(12):
        panels[f"p{i}"] = {
            "vertices": [[0, 0], [20, 0], [20, 30], [0, 30]],
            "edges": [{"endpoints": [j, (j + 1) % 4]} for j in range(4)],
        }
    (root / "scripts" / "run_patternmaker_generate.py").write_text(
        "import json, pathlib, sys\n"
        f"spec = {json.dumps({'pattern': {'panels': panels, 'stitches': []}})!r}\n"
        "args = dict(p.split('=', 1) for p in sys.argv[1:] if '=' in p)\n"
        "out = pathlib.Path(args['output_dir'].strip(chr(39)))\n"
        "out.mkdir(parents=True, exist_ok=True)\n"
        "(out / 'many_specification.json').write_text(spec)\n"
    )
    engine = SwiftTailorEngine(root, device="cpu", python=sys.executable)
    result = engine.pattern(prompt="a women g-string", negative="", measurements={},
                            max_panels=8, out_dir=tmp_path / "out",
                            garment="G-String", size="S")
    assert len(result.spec["pattern"]["panels"]) == 12
    assert result.metrics["panels"] == 12
    # and the command that produced it is on the result, for the log
    assert result.command["argv"][1] == "scripts/run_patternmaker_generate.py"
    assert result.command["exit"] == 0
    assert result.command["spec"]["panels"] == 12


def test_a_failed_run_publishes_its_evidence(tmp_path):
    """A refusal has to leave the spec, the stage log and the diagnostics behind:
    "12 panels, over budget" is unanswerable without seeing the 12 panels."""
    from app.agents.pipeline import Pipeline
    from app.settings import Settings

    root = build_checkout(tmp_path / "garment-gen")
    (root / "scripts" / "run_patternmaker_generate.py").write_text(
        "import sys\n"
        "sys.stderr.write('RuntimeError: CUDA out of memory. Tried to allocate 2.00 GiB\\n')\n"
        "raise SystemExit(1)\n"
    )
    settings = Settings(var_dir=tmp_path / "var")
    engine = SwiftTailorEngine(root, device="cpu", python=sys.executable)
    request = JobRequest(audience="women", category="innerwear", garment="G-String", size="S")
    report = JobReport(id="evidence", request=request, engine=engine.name)

    Pipeline(settings=settings, engine=engine).run(report)

    assert report.status == "failed"
    names = {artifact.name for artifact in report.artifacts}
    assert {"run.log", "debug.txt", "debug.json"} <= names

    log = (tmp_path / "var" / "jobs" / "evidence" / "debug.txt").read_text()
    assert "run_patternmaker_generate.py" in log        # the command that ran
    assert "CUDA out of memory" in log                  # what it said
    assert "swifttailor" in log and "device cpu" in log
    assert report.debug["commands"], "the invocation must be recorded"
    assert report.debug["commands"][0]["exit"] == 1
