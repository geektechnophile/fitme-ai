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
    import sys

    import fitme.pipeline_docs.stage2_products  # noqa: F401
    import fitme.pipeline_docs.stage6_products  # noqa: F401
    import fitme.pipeline_docs.draft_products  # noqa: F401

    for heavy in ("bpy", "torch", "mediapipe", "ultralytics", "cv2"):
        assert heavy not in sys.modules
