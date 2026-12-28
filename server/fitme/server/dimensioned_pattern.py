"""Dimensioned, 1:1 reference layout from recorded mesh-derived SVG outlines.

Dimensions describe the recorded outline, not a verified sewing/cutting pattern.
No seam allowance, notches, grain, cut quantities or missing pieces are inferred.
"""
from __future__ import annotations
import hashlib
import html
import json
import math
from pathlib import Path

from .stage6_products import _panels

WARNING = 'DRAFT — NOT VALIDATED FOR CUTTING'


def measurements(folder, panels=None):
    panels = panels if panels is not None else _panels(folder)
    if not panels:
        return None
    path = Path(folder) / 'pattern.svg'
    try:
        revision = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None
    rows = []
    for n, p in enumerate(panels, 1):
        x0, y0, x1, y1 = p['bounds']
        perimeter = sum(math.hypot(b[0]-a[0], b[1]-a[1])
                        for loop in p['loops'] for a,b in zip(loop, loop[1:]+loop[:1]))
        rows.append({'index': n, 'component': p['piece'], 'panel': p['panel_name'],
                     'width_mm': round(x1-x0, 2), 'height_mm': round(y1-y0, 2),
                     'total_outline_length_mm': round(perimeter, 2),
                     'outline_count': len(p['loops']), 'cut_quantity': None,
                     'grainline': None, 'notches': None, 'seam_allowance': None})
    return {'status':WARNING, 'source':'job/pattern.svg', 'source_sha256':revision,
            'units':'mm', 'panels':rows,
            'measurement_method':'Axis-aligned extents and sum of recorded polygon-loop lengths; extents are not POM or individual seam lengths.',
            'limitations':['Mesh-derived outlines can contain flattened or connected topology, omissions or distortion; they are not validated cutting lines.',
                           'Measurements reflect coordinates rounded to 0.01 mm in the recorded SVG; they do not certify physical accuracy.',
                           'Cut quantities, grain, notches, seam allowances and seam pairings are not recorded and are not inferred.',
                           'Check garment construction, size and a physical prototype before making an independently approved pattern.']}


def svg(folder):
    panels = _panels(folder)
    doc = measurements(folder, panels) if panels else None
    if not doc or not panels:
        return None
    esc = lambda v: html.escape(str(v), quote=True)
    # Pieces retain their exact relative shape and dimensions; translate only.
    page_width = max(1200.0, max(p['bounds'][2]-p['bounds'][0]+120 for p in panels))
    x, y, row_height = 20.0, 190.0, 0.0
    parts = []
    for p, info in zip(panels, doc['panels'], strict=True):
        lo_x, lo_y, hi_x, hi_y = p['bounds']
        w, h = hi_x-lo_x, hi_y-lo_y
        cell_w, cell_h = max(w+90, 240), h+100
        if x > 20 and x + cell_w > page_width-20:
            x, y, row_height = 20.0, y+row_height+15, 0.0
        ox, oy = x+45, y+48
        commands=[]
        for loop in p['loops']:
            commands.append('M' + ' L'.join(f'{ox+px-lo_x:.2f} {oy+py-lo_y:.2f}' for px,py in loop) + ' Z')
        label=f"{info['index']}. {info['component']} / {info['panel']}"
        parts.append(f'<g><title>{esc(label)}</title>'
          f'<text class="label" x="{x:.2f}" y="{y+8:.2f}">{esc(label[:60])}</text>'
          f'<text class="note" x="{x:.2f}" y="{y+18:.2f}">Cut quantity, grain, notches and allowance: not recorded</text>'
          f'<path class="outline" d="{" ".join(commands)}"/>'
          f'<path class="dim" d="M {ox:.2f} {oy-14:.2f} V {oy-2:.2f} M {ox+w:.2f} {oy-14:.2f} V {oy-2:.2f} M {ox:.2f} {oy-10:.2f} H {ox+w:.2f}"/>'
          f'<text class="dimension" text-anchor="middle" x="{ox+w/2:.2f}" y="{oy-13:.2f}">Width {w:.2f} mm</text>'
          f'<path class="dim" d="M {ox-14:.2f} {oy:.2f} H {ox-2:.2f} M {ox-14:.2f} {oy+h:.2f} H {ox-2:.2f} M {ox-10:.2f} {oy:.2f} V {oy+h:.2f}"/>'
          f'<text class="dimension" text-anchor="middle" transform="translate({ox-13:.2f} {oy+h/2:.2f}) rotate(-90)">Height {h:.2f} mm</text>'
          f'<text class="note" x="{ox:.2f}" y="{oy+h+12:.2f}">Outline length (all loops): {info["total_outline_length_mm"]:.2f} mm; not a seam length.</text></g>')
        x += cell_w
        row_height=max(row_height, cell_h)
    height=y+row_height+20
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_width:.2f}mm" height="{height:.2f}mm" viewBox="0 0 {page_width:.2f} {height:.2f}" role="img" aria-label="Dimensioned recorded mesh-derived panel outlines">'
      '<title>Dimensioned panel reference — not validated for cutting</title>'
      '<style>.outline{fill:#f7fafc;fill-rule:evenodd;stroke:#1b2c39;stroke-width:.45}.dim{fill:none;stroke:#2873a6;stroke-width:.35}.label{font:bold 6px sans-serif;fill:#172d40}.note{font:4px sans-serif;fill:#364c5c}.dimension{font:4.5px sans-serif;fill:#175d8b}</style>'
      f'<rect width="{page_width:.2f}" height="{height:.2f}" fill="white"/>'
      f'<text x="20" y="18" font-family="sans-serif" font-size="9" font-weight="bold" fill="#a32323">{WARNING}</text>'
      '<text x="20" y="30" font-family="sans-serif" font-size="5">Recorded mesh outlines only — not verified cutting lines, garment flats or sewing instructions.</text>'
      '<text x="20" y="39" font-family="sans-serif" font-size="5">Dimensions are bounding-box extents in millimetres, not seam lengths. Missing construction data is not invented.</text>'
      '<text x="20" y="48" font-family="sans-serif" font-size="5">Print actual size / tile at 100%; verify the 100 × 100 mm square. Browser scaling is not reliable.</text>'
      f'<text x="20" y="57" font-family="sans-serif" font-size="4">Source pattern SHA-256: {doc["source_sha256"]}</text>'
      '<rect x="20" y="65" width="100" height="100" fill="none" stroke="#222" stroke-width=".4"/>'
      '<text x="25" y="112" font-family="sans-serif" font-size="5">Outer square: 100 × 100 mm</text>'
      + ''.join(parts) + '</svg>')


def json_document(folder):
    result=measurements(folder)
    return json.dumps(result, ensure_ascii=False, indent=2)+'\n' if result else None
