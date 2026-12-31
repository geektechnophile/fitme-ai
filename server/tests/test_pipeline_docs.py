"""Phase 1 extraction: pipeline-docs is its own package, old paths still work."""

from fitme.pipeline_docs import pipeline, pipeline_evidence, pipeline_guide
from fitme.server import pipeline as shim_pipeline
from fitme.server import pipeline_evidence as shim_evidence
from fitme.server import pipeline_guide as shim_guide


def test_shims_reexport_the_canonical_objects():
    assert shim_pipeline.build_pipeline is pipeline.build_pipeline
    assert shim_evidence.evidence is pipeline_evidence.evidence
    assert shim_evidence._read is pipeline_evidence._read
    assert shim_guide.stage_progress is pipeline_guide.stage_progress


def test_pipeline_docs_stays_stdlib_light():
    # The whole point of the extraction: this package must be deployable
    # without bpy/torch/mediapipe. Importing it must not pull any of them in.
    # Checked in a subprocess: in a full-suite process, earlier tests may
    # legitimately have imported the heavy modules already.
    import subprocess
    import sys
    from pathlib import Path

    code = ("import sys\n"
            "import fitme.pipeline_docs.stage2_products\n"
            "import fitme.pipeline_docs.stage6_products\n"
            "import fitme.pipeline_docs.draft_products\n"
            "heavy = [m for m in ('bpy', 'torch', 'mediapipe', 'ultralytics', 'cv2')"
            " if m in sys.modules]\n"
            "assert not heavy, heavy\n"
            "print('LIGHT-OK')\n")
    server_root = str(Path(__file__).resolve().parent.parent)
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "PYTHONPATH": server_root})
    assert proc.returncode == 0, proc.stderr
    assert "LIGHT-OK" in proc.stdout
