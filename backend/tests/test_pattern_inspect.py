"""The spec checker is where a bad model output becomes a readable retry hint.

It was written against the mock's invented schema (`endpoints: [[a, a], [b, b]]`)
and the first real GarmentCode spec crashed it with
`TypeError: 'int' object is not iterable` — real endpoints are a flat `[a, b]`.
These tests pin both shapes, and pin that nothing raises.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.agents.pattern import inspect

DATA = Path(__file__).parent / "data"


def spec_of(panels, stitches=None):
    return {"pattern": {"panels": panels, "stitches": stitches or []}}


def box(name="front", w=20, h=30, closure=True):
    verts = [[0, 0], [w, 0], [w, h], [0, h]]
    edges = [{"endpoints": [0, 1]}, {"endpoints": [1, 2]}, {"endpoints": [2, 3]}]
    if closure:
        edges.append({"endpoints": [3, 0]})
    return name, {"vertices": verts, "edges": edges}


# ------------------------------------------------------------ the real schema
def test_an_upstream_specification_passes_untouched():
    spec = json.loads((DATA / "upstream_shirt_specification.json").read_text())
    problems, metrics = inspect(spec, max_panels=12)
    assert problems == []
    assert metrics["panels"] == 8
    assert metrics["stitches"] == 18
    assert metrics["area_cm2"] > 1000


def test_the_mock_spec_still_passes():
    from app.engines.mock import MockEngine

    engine = MockEngine()
    result = engine.pattern(prompt="a women wrap dress", negative="", measurements={},
                            max_panels=12, out_dir=Path("/tmp/unused"))
    problems, _ = inspect(result.spec, max_panels=12)
    assert problems == []


def test_the_legacy_nested_endpoints_still_pass():
    """Older job artifacts on disk were written with the mock's shape."""
    name, panel = box()
    panel["edges"] = [{"endpoints": [[i, i], [(i + 1) % 4, (i + 1) % 4]]} for i in range(4)]
    assert inspect(spec_of({name: panel}), max_panels=12)[0] == []


# ------------------------------------------------------- the failure that ran
def test_edges_that_are_not_a_list_are_a_problem_not_a_crash():
    """Exactly the reported crash: `edges` was an int and the comprehension blew up."""
    spec = spec_of({"front": {"vertices": [[0, 0], [10, 0], [10, 10]], "edges": 3}})
    problems, metrics = inspect(spec, max_panels=12)
    assert any("edges is int" in p for p in problems)
    assert metrics["panels"] == 1


def test_junk_specs_never_raise():
    junk = [
        {}, {"pattern": None}, {"pattern": {"panels": []}},
        spec_of({"p": "nonsense"}),
        spec_of({"p": {"vertices": "abc", "edges": []}}),
        spec_of({"p": {"vertices": [[0, 0], [1, 1], [2, 2]], "edges": [{"endpoints": "ab"}]}}),
        spec_of({"p": {"vertices": [[0, 0], [1, 1], [2, 2]], "edges": [{}]}}),
        spec_of({"p": {"vertices": [[0, 0]], "edges": []}}),
    ]
    for item in junk:
        problems, _ = inspect(item, max_panels=12)
        assert problems, item          # a problem, not an exception


# --------------------------------------------------------------- the rules
def test_an_unclosed_loop_is_rejected():
    problems, _ = inspect(spec_of(dict([box(closure=False)])), max_panels=12)
    assert any("not closed" in p for p in problems)


def test_out_of_range_endpoints_are_rejected():
    _, panel = box()
    panel["edges"][2] = {"endpoints": [2, 9]}
    problems, _ = inspect(spec_of({"front": panel}), max_panels=12)
    assert any("out-of-range" in p for p in problems)


def test_too_many_panels_is_rejected():
    panels = dict(box(f"p{i}") for i in range(9))
    problems, metrics = inspect(spec_of(panels), max_panels=6)
    assert any("past the 6-panel ceiling" in p for p in problems)
    assert metrics["panels"] == 9


def test_stitches_must_point_at_real_panels_and_real_edges():
    panels = dict([box("front"), box("back")])
    good = [[{"panel": "front", "edge": 0}, {"panel": "back", "edge": 1}]]
    assert inspect(spec_of(panels, good), max_panels=12)[0] == []

    ghost = [[{"panel": "front", "edge": 0}, {"panel": "sleeve", "edge": 1}]]
    problems, _ = inspect(spec_of(panels, ghost), max_panels=12)
    assert any("do not exist" in p for p in problems)

    dangling = [[{"panel": "front", "edge": 0}, {"panel": "back", "edge": 7}]]
    problems, _ = inspect(spec_of(panels, dangling), max_panels=12)
    assert any("edge indices" in p for p in problems)


def test_a_small_garment_is_not_rejected():
    """A g-string is a real garment and legitimately tiny — the old 400 cm² floor
    would have refused it, and the studio supports innerwear."""
    verts = [[0, 0], [8, 0], [6, 14], [2, 14]]
    edges = [{"endpoints": [i, (i + 1) % 4]} for i in range(4)]
    problems, metrics = inspect(spec_of({"front": {"vertices": verts, "edges": edges}}),
                                max_panels=12)
    assert problems == []
    assert 40 < metrics["area_cm2"] < 400


def test_empty_area_is_still_rejected():
    verts = [[0, 0], [1, 0], [1, 1]]
    edges = [{"endpoints": [i, (i + 1) % 3]} for i in range(3)]
    problems, _ = inspect(spec_of({"p": {"vertices": verts, "edges": edges}}), max_panels=12)
    assert any("too small" in p for p in problems)


def test_three_dimensional_vertices_are_read_as_2d():
    """GarmentCode keeps the 3D placement; only x/y carry the shape."""
    verts = [[0, 0, 0], [20, 0, 0], [20, 30, 0], [0, 30, 0]]
    edges = [{"endpoints": [i, (i + 1) % 4]} for i in range(4)]
    problems, metrics = inspect(spec_of({"p": {"vertices": verts, "edges": edges}}),
                                max_panels=12)
    assert problems == []
    assert metrics["area_cm2"] == pytest.approx(600.0)


def test_non_numeric_vertices_do_not_raise():
    verts = [[0, 0], ["x", "y"], [20, 30], [0, 30]]
    edges = [{"endpoints": [i, (i + 1) % 4]} for i in range(4)]
    problems, _ = inspect(spec_of({"p": {"vertices": verts, "edges": edges}}), max_panels=12)
    assert isinstance(problems, list)
