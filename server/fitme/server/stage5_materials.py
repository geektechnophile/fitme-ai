"""Stage 5 source-backed drafts. No value here is a physical test or approval."""
from __future__ import annotations
import html
import json
import math
import os
import tempfile
from pathlib import Path

from .pipeline_evidence import _read

SOURCE = 'industry_baseline_default'
EDIT_SOURCE = 'user_entered_unverified'
TEXT_FIELDS = ('fiber_composition', 'pantone', 'care_wash', 'care_dry', 'care_iron')
FIELDS = ('gsm',) + TEXT_FIELDS


def overrides(folder):
    return _read(folder, 'material_defaults.json') or {}


def parse_defaults(data, draft):
    if not isinstance(data, dict) or set(data) != {'pieces'} or not isinstance(data['pieces'], list):
        raise ValueError('Expected a pieces list')
    if len(data['pieces']) != len(draft['pieces']):
        raise ValueError('Piece count does not match recorded design')
    result = []
    for entry in data['pieces']:
        if not isinstance(entry, dict) or set(entry) - set(FIELDS):
            raise ValueError('Unknown material field')
        clean = {}
        for field in FIELDS:
            value = entry.get(field)
            if value is None or value == '':
                continue
            if field == 'gsm':
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 1 <= value <= 3000:
                    raise ValueError('GSM must be between 1 and 3000')
            elif not isinstance(value, str) or len(value) > 300:
                raise ValueError(f'{field} must be text of at most 300 characters')
            clean[field] = value.strip() if isinstance(value, str) else value
        result.append(clean)
    return {'schema_version': '1.0', 'status': 'PENDING_VERIFICATION',
            'source': EDIT_SOURCE, 'piece_keys': [[p['piece'], p['fabric_model']] for p in draft['pieces']], 'pieces': result,
            'warning': 'User-entered draft values, not supplier validation or test evidence. Does not change the existing simulation.'}


def save_defaults(folder, record):
    folder = Path(folder).resolve()
    target = folder / 'material_defaults.json'
    if target.is_symlink():
        raise ValueError('Invalid destination')
    fd, temp = tempfile.mkstemp(prefix='.materials-', dir=folder)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as out:
            json.dump(record, out, indent=2, ensure_ascii=True, allow_nan=False)
            out.write('\n')
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def care_document(draft):
    pieces = []
    for p in draft['pieces']:
        pieces.append({'piece': p['piece'], 'fabric_identifier': p['fabric_model'],
                       'color': {'hex': p['hex'], 'pantone': p['pantone'], 'pantone_source': p['pantone_source']},
                       'fiber_composition': p['draft_fiber_composition'], 'fiber_composition_source': p['fiber_composition_source'],
                       'gsm': p['draft_gsm'], 'gsm_source': p['gsm_source'], 'care': p['care'],
                       'simulation_preset': p['simulation_preset']})
    return {'status': 'DRAFT', 'source': draft['source'], 'name': draft['name'], 'pieces': pieces,
            'limitations': ['Defaults are illustrative, not universal standards, supplier claims or care instructions for production.',
                            'Verify fiber, color and care using actual supplier information and physical tests.',
                            'Virtual drape does not replace a physical swatch; solver values are current software presets, not measured properties or proof of historical settings.',
                            'Editing this document does not change or rerun the fitted mesh or simulation.']}


def care_html(doc):
    esc = lambda x: html.escape(str(x), quote=True)
    sections = []
    for p in doc['pieces']:
        c = p['color']; care = p['care']; sim = p['simulation_preset']
        rows = [('Fabric identifier', p['fabric_identifier']), ('Digital color', c['hex']),
                ('Pantone', c['pantone'] or 'Not recorded'),
                ('Fiber composition', f"{p['fiber_composition'] or 'Not recorded'} ({p['fiber_composition_source']})"),
                ('GSM', f"{p['gsm'] if p['gsm'] is not None else 'Not recorded'} ({p['gsm_source']})"),
                ('Wash', f"{care['wash']['value']} ({care['wash']['source']})"),
                ('Dry', f"{care['dry']['value']} ({care['dry']['source']})"),
                ('Iron', f"{care['iron']['value']} ({care['iron']['source']})"),
                ('Solver (current software defaults; units are solver-specific)',
                 f"mass {sim['mass']}, tension {sim['tension']}, bending {sim['bending']}, shear {sim['shear']}")]
        table = ''.join('<tr><th>' + esc(k) + '</th><td>' + esc(v) + '</td></tr>' for k,v in rows)
        sections.append('<section><h2>' + esc(p['piece']) + '</h2><table>' + table + '</table></section>')
    limits = ''.join('<li>' + esc(v) + '</li>' for v in doc['limitations'])
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Draft fabric composition and care</title><style>body{font:15px/1.5 system-ui;max-width:900px;margin:auto;padding:24px;color:#243143}h1{color:#8b3830}table{border-collapse:collapse;width:100%}th,td{border:1px solid #d7dfe7;padding:8px;text-align:left;vertical-align:top}th{width:38%}section{margin:20px 0}</style></head><body>'
            '<h1>DRAFT — NOT FOR PRODUCTION</h1><h2>' + esc(doc['name']) + '</h2>' + ''.join(sections) +
            '<h2>Limitations</h2><ul>' + limits + '</ul></body></html>')


def swatches_svg(draft):
    esc = lambda x: html.escape(str(x), quote=True)
    rows = draft['pieces']; height = 100 + len(rows) * 190
    items = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 {height}" role="img" aria-label="Draft fabric swatches">',
             '<defs><pattern id="plain" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M0 0H8 M0 0V8" stroke="#fff" opacity=".2" stroke-width="1"/></pattern>',
             '<pattern id="twill" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M-2 8L8 -2 M2 10L10 2" stroke="#fff" opacity=".24" stroke-width="1"/></pattern>',
             '<pattern id="knit" width="10" height="10" patternUnits="userSpaceOnUse"><path d="M0 2Q5 10 10 2 M0 7Q5 15 10 7" fill="none" stroke="#fff" opacity=".25"/></pattern></defs>',
             f'<rect width="900" height="{height}" fill="#fff"/><text x="20" y="30" font-family="sans-serif" font-size="18">Recorded fabric models — draft swatches</text>',
             '<text x="20" y="54" font-family="sans-serif" font-size="11">Illustrative digital previews and current solver defaults; not physical samples or measured properties.</text>']
    for i,p in enumerate(rows):
        y = 75 + i * 190; sim = p['simulation_preset']; weave = sim['weave']
        pattern = 'knit' if weave in ('knit', 'fleece') else 'twill' if weave == 'twill' else 'plain'
        colour = p['hex']
        items.extend([f'<rect x="20" y="{y}" width="230" height="150" rx="6" fill="{esc(colour)}"/>',
                      f'<rect x="20" y="{y}" width="230" height="150" rx="6" fill="url(#{pattern})"/>',
                      f'<text x="275" y="{y+24}" font-family="sans-serif" font-size="16">{esc(p["piece"][:65])} · {esc(p["fabric_model"])}</text>',
                      f'<text x="275" y="{y+52}" font-family="sans-serif" font-size="13">Albedo {esc(colour)} · weave {esc(weave)} · sheen {esc(sim["sheen"])}</text>',
                      f'<text x="275" y="{y+78}" font-family="sans-serif" font-size="13">Mass {esc(sim["mass"])} · tension {esc(sim["tension"])} · bend {esc(sim["bending"])} · shear {esc(sim["shear"])}</text>',
                      f'<text x="275" y="{y+104}" font-family="sans-serif" font-size="13">GSM {esc(p["draft_gsm"] if p["draft_gsm"] is not None else "not recorded")} ({esc(p["gsm_source"])})</text>'])
    items.append('</svg>')
    return ''.join(items)


def material_glb(folder, draft, *, metadata_only=False):
    """Attach source-labelled material metadata to existing GLB nodes, retaining its mesh/materials.

    Placement telemetry is required for a reliable mapping, including multi-mesh drapes.
    This does not alter geometry, the GLB's appearance, or rerun physics.
    """
    import re
    import struct
    from fitme.garment.spec import GarmentSpec
    path = Path(folder) / 'output2.glb'
    placement = _read(folder, 'initial_placement.json')
    if not placement or not isinstance(placement.get('meshes'), list):
        return None
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 128 * 1024 * 1024:
            return None
        spec = GarmentSpec.model_validate(draft['design_spec'])
        ordered = spec.ordered()
        order = [next(i for i, piece in enumerate(spec.pieces) if piece is ordered_piece) for ordered_piece in ordered]
        with path.open('rb') as stream:
            header = stream.read(20)
            if len(header) != 20:
                return None
            magic, version, total, length, kind = struct.unpack('<4sIIII', header)
            if magic != b'glTF' or version != 2 or total != path.stat().st_size or kind != 0x4e4f534a or length > 8 * 1024 * 1024 or length + 20 > total:
                return None
            raw = stream.read(length)
            if len(raw) != length:
                return None
            gltf = json.loads(raw.decode('utf-8').rstrip(' \0'))
            nodes = gltf.get('nodes') or []
            mapping = {}
            for node in nodes:
                name = node.get('name', '') if isinstance(node, dict) else ''
                match = re.fullmatch(r'piece(\d+)', name)
                if match and isinstance(node.get('mesh'), int):
                    key = int(match.group(1))
                    if key in mapping:
                        return None
                    mapping[key] = node
            meshes = placement['meshes']
            if not meshes or set(mapping) != set(range(len(meshes))):
                return None
            for index, entry in enumerate(meshes):
                piece_index = entry.get('ordered_piece_index') if isinstance(entry, dict) else None
                if not isinstance(piece_index, int) or isinstance(piece_index, bool) or not 0 <= piece_index < len(order):
                    return None
                p = draft['pieces'][order[piece_index]]
                node = mapping[index]
                extras = node.get('extras')
                if extras is None:
                    extras = {}
                if not isinstance(extras, dict):
                    return None
                node['extras'] = {**extras, 'fitme_material': {
                    'piece': p['piece'], 'fabric_identifier': p['fabric_model'], 'hex': p['hex'],
                    'simulation_preset': p['simulation_preset'], 'draft_gsm': p['draft_gsm'],
                    'gsm_source': p['gsm_source'],
                    'note': 'Current software preset associated with recorded fabric; historical solver values may differ. Draft GSM is not applied to simulation.'}}
            if metadata_only:
                return True
            remaining = stream.read()
        encoded = json.dumps(gltf, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
        encoded += b' ' * (-len(encoded) % 4)
        return struct.pack('<4sIIII', b'glTF', 2, 20 + len(encoded) + len(remaining), len(encoded), 0x4e4f534a) + encoded + remaining
    except (OSError, ValueError, TypeError, KeyError, StopIteration, UnicodeError, struct.error):
        return None
