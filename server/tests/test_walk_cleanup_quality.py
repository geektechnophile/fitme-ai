"""Walk quality checks must account for the mesh that is actually exported."""
import sys
from pathlib import Path
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fitme.garment.check import merge_walk_frame_checks, torn_pieces, unmeasured  # noqa: E402


def test_cleanup_cannot_hide_a_torn_or_exploded_frame():
    good = unmeasured(4) | {"measured": True, "stretch_p95": 1.05}
    torn = good | {"stretch_p95": 1.8, "penetration_count": 5}
    for before, after in ((good, torn), (torn, good)):
        merged = merge_walk_frame_checks([before], [after])[0]
        assert merged["stretch_p95"] == 1.8 and merged["penetration_count"] == 5
        assert torn_pieces([merged | {"piece": "dress"}]) == ["dress"]
    exploded = good | {"exploded": True}
    assert merge_walk_frame_checks([good], [exploded])[0]["exploded"]


def test_cleanup_rejects_unmatched_layer_counts():
    with pytest.raises(ValueError):
        merge_walk_frame_checks([unmeasured(4)], [])
