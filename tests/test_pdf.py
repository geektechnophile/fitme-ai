"""1:1 PDF: true scale, honest tiling, a calibration square you can measure."""

from __future__ import annotations

import pytest
from pypdf import PdfReader

from pattern.exporters import OVERLAP, PAGE_H, PAGE_W, PDF_MARGIN, layout, tiles, write_pdf

MM_TO_PT = 72.0 / 25.4


def test_tile_geometry_single_page_for_a_small_sheet():
    assert len(tiles(150.0, 200.0)) == 1


def test_tile_geometry_covers_the_sheet():
    w, h = 420.0, 900.0
    grid = tiles(w, h)
    assert len(grid) > 1
    covered_x = max(t.x for t in grid) + (PAGE_W - 2 * PDF_MARGIN)
    covered_y = max(t.y for t in grid) + (PAGE_H - 2 * PDF_MARGIN)
    assert covered_x >= w - OVERLAP
    assert covered_y >= h - OVERLAP


def test_tiles_overlap_to_allow_splicing():
    step = (PAGE_W - 2 * PDF_MARGIN) - OVERLAP
    assert step > 0
    grid = tiles(600.0, 400.0)
    xs = sorted({t.x for t in grid})
    assert xs[1] - xs[0] == pytest.approx(step)


@pytest.fixture
def pdf_path(tmp_path, catalog_draft):
    return write_pdf(catalog_draft, tmp_path / "pattern.pdf")


def test_page_count_matches_the_tiling(pdf_path, catalog_draft):
    reader = PdfReader(str(pdf_path))
    place = layout(catalog_draft)
    assert len(reader.pages) == len(tiles(place.width, place.height))


def test_page_size_is_a4(pdf_path):
    reader = PdfReader(str(pdf_path))
    box = reader.pages[0].mediabox
    assert float(box.width) == pytest.approx(210 * MM_TO_PT, abs=0.5)
    assert float(box.height) == pytest.approx(297 * MM_TO_PT, abs=0.5)


def test_calibration_square_is_exactly_100mm(pdf_path):
    reader = PdfReader(str(pdf_path))
    content = reader.pages[0].get_contents().get_data().decode("latin-1")
    expected = 100 * MM_TO_PT
    rects = []
    for line in content.splitlines():
        if " re" not in line:
            continue
        tokens = line.replace("n", " ").split()
        re_at = tokens.index("re")
        x, y, w, h = (float(v) for v in tokens[re_at - 4 : re_at])
        rects.append((x, y, w, h))
    assert rects, "no rectangles in the content stream"
    assert any(abs(w - expected) < 0.01 and abs(h - expected) < 0.01 for _, _, w, h in rects), rects[:5]


def test_content_stream_is_true_scale(pdf_path):
    """1 mm of pattern must be 72/25.4 pt in the PDF - the definition of 1:1."""
    reader = PdfReader(str(pdf_path))
    content = reader.pages[0].get_contents().get_data().decode("latin-1")
    assert f"{MM_TO_PT:.6f}" in content or "2.834646" in content


def test_calibration_note_is_printed(pdf_path):
    reader = PdfReader(str(pdf_path))
    text = reader.pages[0].extract_text()
    assert "100 mm" in text
    assert "print at 100%" in text.lower()
