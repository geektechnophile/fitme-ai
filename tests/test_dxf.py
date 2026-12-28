"""AAMA DXF: R12, correct layers, and geometry that survives a round trip."""

from __future__ import annotations

import ezdxf
import pytest

from pattern.exporters import LAYERS, write_dxf


@pytest.fixture
def dxf_path(tmp_path, top_draft):
    return write_dxf(top_draft, tmp_path / "pattern.dxf")


def test_file_is_r12(dxf_path):
    doc = ezdxf.readfile(str(dxf_path))
    assert doc.dxfversion == "AC1009"


def test_expected_layers_exist(dxf_path):
    doc = ezdxf.readfile(str(dxf_path))
    names = {layer.dxf.name for layer in doc.layers}
    for key in ("stitch", "cut", "notch", "grain", "text"):
        assert LAYERS[key] in names


def test_one_block_per_panel(dxf_path, top_draft):
    doc = ezdxf.readfile(str(dxf_path))
    named = [b for b in doc.blocks if not b.name.startswith("*")]
    assert len(named) == len(top_draft.panels)


def test_geometry_round_trips_exactly(dxf_path, top_draft):
    doc = ezdxf.readfile(str(dxf_path))
    by_name = {p.name: p for p in top_draft.panels}
    for block in doc.blocks:
        if block.name.startswith("*"):
            continue
        stitches = [e for e in block if e.dxf.layer == LAYERS["stitch"]]
        cuts = [e for e in block if e.dxf.layer == LAYERS["cut"]]
        assert len(stitches) == 1 and len(cuts) == 1
        # match the block back to its panel through its label text
        labels = [e.dxf.text for e in block if e.dxf.layer == LAYERS["text"]]
        panel = next(p for p in by_name.values() if p.label.upper() in labels[0].upper())
        stitch_pts = list(stitches[0].points())
        cut_pts = list(cuts[0].points())
        if stitches[0].is_closed and stitch_pts[0] != stitch_pts[-1]:
            stitch_pts.append(stitch_pts[0])
        if cuts[0].is_closed and cut_pts[0] != cut_pts[-1]:
            cut_pts.append(cut_pts[0])
        assert len(stitch_pts) > 3
        stitch_len = sum(
            ((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2) ** 0.5
            for p1, p2 in zip(stitch_pts, stitch_pts[1:], strict=False)
        )
        assert stitch_len == pytest.approx(sum(e.length() for e in panel.edges), abs=0.05)
        cut_len = sum(
            ((p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2) ** 0.5
            for p1, p2 in zip(cut_pts, cut_pts[1:], strict=False)
        )
        assert cut_len > stitch_len


def test_labels_are_ascii(dxf_path):
    doc = ezdxf.readfile(str(dxf_path))
    for block in doc.blocks:
        if block.name.startswith("*"):
            continue
        for entity in block.query("TEXT"):
            entity.dxf.text.encode("ascii")  # raises if not ascii


def test_notches_and_grainlines_are_written(dxf_path):
    doc = ezdxf.readfile(str(dxf_path))
    notch = sum(
        len(list(b.query(f'LINE[layer=="{LAYERS["notch"]}"]')))
        for b in doc.blocks
        if not b.name.startswith("*")
    )
    grain = sum(
        len(list(b.query(f'LINE[layer=="{LAYERS["grain"]}"]')))
        for b in doc.blocks
        if not b.name.startswith("*")
    )
    assert notch > 0
    assert grain > 0


def test_units_are_millimetres(dxf_path):
    doc = ezdxf.readfile(str(dxf_path))
    first = next(b for b in doc.blocks if not b.name.startswith("*"))
    polylines = list(first.query("POLYLINE"))
    xs = [p[0] for p in polylines[0].points()]
    assert max(xs) > 100.0  # a garment panel is > 100 mm across, not 100 cm or 1 m
