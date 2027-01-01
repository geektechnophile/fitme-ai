"""Geometric regularization + accuracy validation for 2D pattern panels
(option 2 + 3), and source-draft priority for the pattern sheet (option 1).

Flattened fit panels are mesh projections: wobbly edges, asymmetric L/R
pairs, occasional self-intersections. `pattern_geometry.regularize_panels`
simplifies/smooths them and symmetrizes broadly-similar pairs (recording
every adjustment); `validate_panels` deterministically flags degenerate,
self-intersecting, or asymmetric geometry. Authored pattern-first drafts
are never regularized — they are drawn as authored when the draft exists
and validates structurally.
"""

import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_fashion_designer import valid_doc

from fitme.pipeline_docs import dimensioned_pattern as dp
from fitme.pipeline_docs.pattern_geometry import (
    _signed_area, regularize_panels, validate_panels)


def _panel(name, loop, piece='00 shirt'):
    return {'piece': piece, 'panel_name': name, 'loops': [loop],
            'bounds': (min(p[0] for p in loop), min(p[1] for p in loop),
                       max(p[0] for p in loop), max(p[1] for p in loop))}


def _wobbly_rect(w=200.0, h=300.0, step=10.0, jitter=3.0):
    pts = []
    x = 0.0
    while x < w:
        pts.append((x, jitter * math.sin(x / 7.0)))
        x += step
    y = 0.0
    while y < h:
        pts.append((w + jitter * math.sin(y / 9.0), y))
        y += step
    x = w
    while x > 0:
        pts.append((x, h + jitter * math.sin(x / 8.0)))
        x -= step
    y = h
    while y > 0:
        pts.append((jitter * math.sin(y / 6.0), y))
        y -= step
    return pts


SLEEVE_L = [(0, 30), (170, 0), (200, 40), (160, 300), (30, 320), (0, 200)]


def _mirror_scale(loop, sx, sy=1.0):
    return [(-x * sx, y * sy) for x, y in reversed(loop)]


def test_regularize_simplifies_and_smooths_wobbly_outline():
    raw = _wobbly_rect()
    panels, adjustments = regularize_panels([_panel('front', raw)])
    loop = panels[0]['loops'][0]
    assert len(loop) < len(raw) // 2          # mesh noise removed
    rx0 = min(q[0] for q in raw); ry0 = min(q[1] for q in raw)
    rx1 = max(q[0] for q in raw); ry1 = max(q[1] for q in raw)
    x0, y0, x1, y1 = panels[0]['bounds']
    assert abs(x0 - rx0) < 4 and abs(y0 - ry0) < 4
    assert abs(x1 - rx1) < 4 and abs(y1 - ry1) < 4
    assert adjustments == []
    report = validate_panels(panels, adjustments)
    assert report['verdict'] == 'VALIDATED', report


def test_regularize_symmetrizes_left_right_pair():
    left = _panel('sleeve l', SLEEVE_L)
    right = _panel('sleeve r', _mirror_scale(SLEEVE_L, 1.12))  # ~12% wider
    panels, adjustments = regularize_panels([left, right])
    area_l = abs(_signed_area(panels[0]['loops'][0]))
    area_r = abs(_signed_area(panels[1]['loops'][0]))
    assert abs(area_l - area_r) / max(area_l, area_r) < 0.01
    assert len(adjustments) == 1
    assert adjustments[0]['action'].startswith('symmetrized')
    assert adjustments[0]['area_diff_before_pct'] > 5
    report = validate_panels(panels, adjustments)
    assert report['verdict'] == 'VALIDATED', report
    assert report['pair_adjustments'] == adjustments


def test_validate_rejects_self_intersecting_outline():
    bowtie = [(0, 0), (100, 100), (100, 0), (0, 100)]
    report = validate_panels([_panel('front', bowtie)])
    assert report['verdict'] == 'REJECTED'
    assert any(f['check'] == 'self_intersection' for f in report['faults'])


def test_validate_rejects_grossly_asymmetric_pair():
    left = _panel('sleeve l', SLEEVE_L)
    right = _panel('sleeve r', _mirror_scale(SLEEVE_L, 1.4))  # 40% wider
    panels, adjustments = regularize_panels([left, right])
    # too dissimilar to symmetrize safely: recorded, left as-is
    assert adjustments and 'left as recorded' in adjustments[0]['action']
    report = validate_panels(panels, adjustments)
    assert report['verdict'] == 'REJECTED'
    assert any(f['check'] == 'pair_asymmetry' for f in report['faults'])


def test_dimensioned_prefers_authored_draft(tmp_path):
    (tmp_path / 'pattern-first.json').write_text(json.dumps(valid_doc()))
    (tmp_path / 'pattern.svg').write_text(
        '<svg xmlns="http://www.w3.org/2000/svg">'
        '<text font-weight="bold">junk</text>'
        '<path d="M0 0 L50 0 L50 60 L0 60 Z"/><text>junkpiece</text></svg>')
    doc = dp.measurements(tmp_path)
    assert 'pattern-first' in doc['source']
    assert doc['regularized'] is False
    assert [r['panel'] for r in doc['panels']] == ['Front', 'Back', 'Sleeve']
    assert [r['cut_quantity'] for r in doc['panels']] == [2, 1, 2]
    assert doc['panels'][0]['seam_allowance_mm'] == 10.0
    assert doc['panels'][0]['grainline'] == 'vertical \u2014 warp (as drafted)'
    assert doc['geometry_validation']['verdict'] == 'VALIDATED'
    svg = dp.svg(tmp_path)
    assert '1. FRONT' in svg and 'pattern-first.json' in svg


def test_dimensioned_flattened_panels_regularized_and_validated(tmp_path):
    def piece(x, name, loop):
        d = 'M' + ' L'.join(f'{px + x} {py}' for px, py in loop) + ' Z'
        return (f'<text font-weight="bold">00 shirt</text><path d="{d}"/>'
                f'<text>{name}</text>')

    right_loop = _mirror_scale(SLEEVE_L, 1.12)
    body = (piece(0, 'sleeve l', SLEEVE_L)
            + piece(500, 'sleeve r', right_loop)
            + piece(0, 'front', _wobbly_rect()))
    (tmp_path / 'pattern.svg').write_text(
        '<svg xmlns="http://www.w3.org/2000/svg">' + body + '</svg>')
    doc = dp.measurements(tmp_path)
    assert 'flattened' in doc['source']
    assert doc['regularized'] is True
    validation = doc['geometry_validation']
    assert validation['checked_pieces'] == 3
    assert validation['pair_adjustments'], validation
    assert validation['verdict'] in ('VALIDATED', 'CONCERNS')
    svg = dp.svg(tmp_path)
    assert svg and 'LEGEND' in svg and 'pattern.svg' in svg
