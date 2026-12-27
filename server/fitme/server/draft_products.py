"""Incomplete, source-backed development documents; never a factory release."""
import csv
import html
import io
import json
from pathlib import Path

from .pipeline_evidence import _read


def make_drafts(folder):
    job = _read(folder, 'job.json')
    spec = job.get('spec') if job else None
    if not isinstance(spec, dict) or not isinstance(spec.get('pieces'), list):
        return None
    from fitme.garment.spec import GarmentSpec
    from fitme.garment.fabrics import PRESETS
    try:
        garment = GarmentSpec.model_validate(spec)
    except (ValueError, TypeError):
        return None
    profiles = json.loads((Path(__file__).resolve().parents[1] / 'data' / 'default_material_profiles.json').read_text(encoding='utf-8'))
    pieces = []
    for piece in garment.pieces:
        p = piece.model_dump(mode='json')
        preset = PRESETS[piece.fabric].to_dict()
        pieces.append({'piece': piece.name, 'role': 'modelled garment piece',
                       'fabric_model': piece.fabric.value, 'hex': piece.look.colour,
                       'simulation_preset': preset,
                       'illustrative_baseline': {'source': profiles['source'], 'warning': profiles['warning'],
                                                 **profiles['common'], **profiles['fabrics'].get(piece.fabric.value, {})},
                       'gsm': None, 'fiber_composition': None, 'pantone': None,
                       'lining': None, 'interlining': None, 'thread_color': None,
                       'trim_quantities': None})
    return {'status': 'DRAFT — NOT FOR PRODUCTION', 'source': 'job/job.json:spec',
            'name': garment.name, 'pieces': pieces,
            'design_spec': garment.model_dump(mode='json'),
            'missing': ['Measured fabric GSM and fibre composition', 'Lining and interlining specifications',
                        'Thread and trim quantities', 'Seam, stitch and topstitch specifications',
                        'POM targets, measuring methods, tolerances and grade rules',
                        'Technical flats, verified pattern and physical approvals'],
            'limitations': ['Fabric presets are simulation parameters, not measured textile test results.',
                            'Illustrative baseline values are assumptions, not garment or supplier specifications.',
                            'Missing fields are unknown, not zero or approved.',
                            'This draft is not a production tech pack or cutting pattern.']}


def bom_csv(draft):
    stream = io.StringIO(newline='')
    fields = ('piece', 'role', 'fabric_model', 'hex', 'gsm', 'fiber_composition',
              'pantone', 'lining', 'interlining', 'thread_color', 'trim_quantities')
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator='\r\n')
    writer.writeheader()
    for row in draft['pieces']:
        # CSV can be opened in a spreadsheet; neutralize formula injection.
        def safe(value):
            text = '' if value is None else str(value)
            return "'" + text if text.lstrip().startswith(('=', '+', '-', '@', '\t', '\r')) else text
        writer.writerow({key: safe(row.get(key)) for key in fields})
    return stream.getvalue()


def tech_html(draft):
    esc = lambda value: html.escape(str(value))
    rows = ''.join('<tr>' + ''.join('<td>' + esc(p.get(k) if p.get(k) is not None else 'Unknown') + '</td>'
                                    for k in ('piece', 'fabric_model', 'hex', 'gsm', 'fiber_composition')) + '</tr>'
                   for p in draft['pieces'])
    missing = ''.join('<li>' + esc(item) + '</li>' for item in draft['missing'])
    spec = esc(json.dumps(draft['design_spec'], indent=2, ensure_ascii=False))
    return ('<!doctype html><html><head><meta charset="utf-8"><title>Draft development summary</title>'
            '<style>body{font:14px system-ui;margin:2rem;color:#18283b}table{border-collapse:collapse}'
            'td,th{border:1px solid #aaa;padding:.4rem}pre{white-space:pre-wrap}h1{color:#a33}</style></head><body>'
            '<h1>DRAFT — NOT FOR PRODUCTION</h1><p>Source: job garment specification. '
            'Not a complete tech pack, cutting pattern, physical test or approval.</p><h2>' + esc(draft['name']) +
            '</h2><table><thead><tr><th>Piece</th><th>Fabric model</th><th>Hex</th><th>GSM</th><th>Fibre composition</th></tr></thead><tbody>' + rows +
            '</tbody></table><h2>Required information not recorded</h2><ul>' + missing +
            '</ul><h2>Recorded design specification</h2><pre>' + spec + '</pre></body></html>')
