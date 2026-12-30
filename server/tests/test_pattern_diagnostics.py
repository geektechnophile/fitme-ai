"""Pattern geometry diagnostics work without a Blender installation."""
from types import SimpleNamespace
from xml.etree import ElementTree as ET
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fitme.garment.drawing import audit_shared_edges, draw  # noqa: E402


def two_panels(second_height=1.0):
    return SimpleNamespace(
        name="Dress",
        faces=np.array([[0, 1, 2, 3], [1, 4, 5, 2]]),
        panel=np.array([0, 1]), panels=["front", "back"],
        flat=np.array([[[0, 0], [1, 0], [1, 1], [0, 1]],
                       [[0, 0], [1, 0], [1, second_height], [0, second_height]]], dtype=float),
        dims={"length": 1.0})


def test_shared_panel_lengths_are_measured_not_assumed():
    good = audit_shared_edges(two_panels())
    assert len(good["seams"]) == 1
    assert good["seams"][0]["lengths_mm"] == [1000.0, 1000.0]
    assert not good["seams"][0]["exceeds_tolerance"]
    bad = audit_shared_edges(two_panels(1.01))
    assert bad["seams"][0]["absolute_edge_difference_mm"] == 10.0
    assert bad["seams"][0]["exceeds_tolerance"]
    assert "not verified" in bad["note"]
    with pytest.raises(ValueError):
        audit_shared_edges(two_panels(), tolerance_mm=-1)


def test_pattern_svg_preserves_physical_scale_and_calibration():
    piece = SimpleNamespace(name="Dress", fabric=SimpleNamespace(value="cotton"))
    svg = draw([two_panels(1.01)], [piece], "Dress & trial")
    root = ET.fromstring(svg)
    width, height = float(root.attrib["width"][:-2]), float(root.attrib["height"][:-2])
    view = [float(v) for v in root.attrib["viewBox"].split()]
    assert root.attrib["width"].endswith("mm") and root.attrib["height"].endswith("mm")
    assert view[2:] == [width, height]
    rect = root.find("{http://www.w3.org/2000/svg}rect")
    assert rect.attrib["width"] == "100" and rect.attrib["height"] == "100"
    assert "1 over 3.0 mm" in svg
    assert "not verified" in svg and "M0.00" in svg


def test_connected_boundaries_are_not_merged_or_mistaken_for_constructed_seams():
    from fitme.garment.drawing import _shared_paths
    # Two disconnected boundaries can have cancelling signed differences; grouping
    # by panel pair would hide both. A branch cannot be given an invented order.
    paths = _shared_paths([(0, 1, 100, 110), (1, 2, 50, 50),
                           (5, 6, 110, 100), (10, 11, 20, 20),
                           (11, 12, 20, 20), (11, 13, 20, 20)], ['a', 'b'], 1)
    assert len(paths) == 3
    assert [p['kind'] for p in paths] == ['open', 'open', 'branched']
    assert [p['difference_mm'] for p in paths] == [-10, 10, 0]
    assert [p['exceeds_tolerance'] for p in paths] == [True, True, False]
    loop = _shared_paths([(1, 2, 1, 1), (2, 3, 1, 1), (3, 1, 1, 1)], ['a', 'b'], 1)
    assert loop[0]['kind'] == 'closed'


def test_shared_audit_rejects_nonfinite_tolerance():
    for value in (float('nan'), float('inf'), -1):
        with pytest.raises(ValueError):
            audit_shared_edges(two_panels(), value)


def test_draw_includes_connected_path_details():
    piece = SimpleNamespace(name='Dress', fabric=SimpleNamespace(value='cotton'))
    svg = draw([two_panels(1.01)], [piece], 'Dress')
    assert 'Connected shared-boundary observations (not confirmed seams)' in svg
    assert 'front / back (open, 1 edges)' in svg
    assert 'net -10.0 mm' in svg
