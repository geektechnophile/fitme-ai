"""Review-only visualizations and tables derived from existing recorded job data."""
from __future__ import annotations

import csv
import html
import io
import math

from .pipeline_evidence import _read


def component_csv(folder):
    job = _read(folder, 'job.json') or {}
    spec = job.get('spec') or {}
    pieces = spec.get('pieces') if isinstance(spec, dict) else None
    if not isinstance(pieces, list) or not pieces:
        return None
    stream = io.StringIO(newline='')
    writer = csv.writer(stream, lineterminator='\r\n')
    writer.writerow(['piece', 'category', 'fabric_model', 'source', 'status'])
    def safe(value):
        value = str(value or '')
        return "'" + value if value.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else value
    for piece in pieces:
        if isinstance(piece, dict):
            writer.writerow([safe(piece.get('name')), safe(piece.get('kind')), safe(piece.get('fabric')),
                             'job.json spec', 'DRAFT - not a pattern or bill of materials'])
    return stream.getvalue()


def strain_svg(folder):
    report = _read(folder, 'fit_reconciliation_report.json') or {}
    rows = []
    for piece in report.get('pieces') or []:
        if not isinstance(piece, dict):
            continue
        for zone in piece.get('zones') or []:
            if not isinstance(zone, dict):
                continue
            value = zone.get('stretch_peak')
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                rows.append((str(piece.get('piece') or 'piece')[:100], str(zone.get('zone') or 'zone')[:100], value))
    rows = rows[:100]
    if not rows:
        return None
    height = 110 + len(rows) * 36
    scale = max(1.0, max(row[2] for row in rows))
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 {height}" role="img" aria-label="Recorded zone stretch peaks">',
             f'<rect width="800" height="{height}" fill="#f8fafc"/>',
             '<text x="20" y="27" font-family="sans-serif" font-size="16" fill="#172b44">Recorded simulated stretch peaks by zone</text>',
             '<text x="20" y="49" font-family="sans-serif" font-size="11" fill="#9a433b">DRAFT - Simulation values only; not physical measurement or production approval.</text>',
             '<text x="20" y="67" font-family="sans-serif" font-size="11" fill="#52677c">Source: fit_reconciliation_report.json / pieces / zones / stretch_peak</text>']
    for index, (piece, zone, value) in enumerate(rows):
        y = 90 + index * 36
        label = html.escape((piece + ' / ' + zone)[:65], quote=True)
        lines.extend([f'<text x="20" y="{y + 12}" font-family="sans-serif" font-size="11" fill="#213d5c">{label}</text>',
                      f'<rect x="340" y="{y}" width="{value / scale * 360:.2f}" height="15" rx="4" fill="#4c88bf"/>',
                      f'<text x="710" y="{y + 12}" font-family="sans-serif" font-size="11" fill="#213d5c">{value:.3f}</text>'])
    lines.append('</svg>')
    return ''.join(lines)
