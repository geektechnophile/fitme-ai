"""Source-backed development exports. These are not production approvals."""
from __future__ import annotations

import io
import json
import textwrap
import zipfile
from xml.sax.saxutils import escape


def _text(value):
    return json.dumps(value, indent=2, ensure_ascii=True, default=str)


def records(draft, kind):
    if kind == 'fabric-physics.json':
        return {'status': 'DRAFT', 'source': draft['source'],
                'note': 'Simulation presets only: not measured fabric properties.',
                'pieces': [{'piece': p['piece'], 'fabric_model': p['fabric_model'],
                            'simulation_preset': p['simulation_preset'], 'illustrative_baseline': p['illustrative_baseline']} for p in draft['pieces']]}
    if kind == 'colorway.json':
        return {'status': 'DRAFT', 'source': draft['source'],
                'note': 'Recorded digital colors only; screen rendering is not a physical color match.',
                'pieces': [{'piece': p['piece'], 'fabric_model': p['fabric_model'], 'hex': p['hex']}
                           for p in draft['pieces']], 'pantone': None, 'lab_dip': None}
    return None


def bom_xlsx(draft):
    """Build a minimal XLSX with string cells; unknown material data stays blank."""
    fields = ('piece', 'role', 'fabric_model', 'hex', 'gsm', 'fiber_composition',
              'pantone', 'draft_gsm', 'gsm_source', 'draft_fiber_composition', 'fiber_composition_source', 'pantone_source', 'lining', 'interlining', 'thread_color', 'trim_quantities')
    rows = [list(fields)] + [[p.get(k) for k in fields] for p in draft['pieces']]
    xmlrows = []
    for n, row in enumerate(rows, 1):
        cells = []
        for i, value in enumerate(row):
            col = chr(65+i)
            text = '' if value is None else str(value)
            # XML 1.0 excludes control characters even if valid Python strings.
            text = ''.join(c for c in text if ord(c) >= 32 or c in '\t\n\r')
            cells.append(f'<c r="{col}{n}" t="inlineStr"><is><t xml:space="preserve">{escape(text)}</t></is></c>')
        xmlrows.append(f'<row r="{n}">{"".join(cells)}</row>')
    sheet = '<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + ''.join(xmlrows) + '</sheetData></worksheet>'
    files = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml': '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Draft BOM" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        'xl/worksheets/sheet1.xml': sheet,
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return output.getvalue()


def report_pdf(title, sections):
    """Paginated PDF text export, with no external fonts or runtime dependencies."""
    lines = [title, 'DRAFT - NOT FOR PRODUCTION', 'Recorded data only. Not a physical test, sign-off or approval.', '']
    for heading, value in sections:
        lines += [heading]
        for line in _text(value).splitlines():
            lines.extend(textwrap.wrap(line, width=94, replace_whitespace=False, drop_whitespace=False) or [''])
        lines.append('')
    pages = [lines[i:i+48] for i in range(0, len(lines), 48)] or [[]]
    # Object IDs: catalog, pages, font, then a page and stream for each page.
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               ('<< /Type /Pages /Count %d /Kids [%s] >>' % (len(pages), ' '.join(f'{4+2*i} 0 R' for i in range(len(pages))))).encode(),
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>']
    for i, page in enumerate(pages):
        content = ['BT /F1 8 Tf 42 800 Td 11 TL']
        for line in page:
            safe = line.encode('ascii', 'replace').decode('ascii').replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            content.append('(' + safe + ') Tj T*')
        content.append('ET')
        stream = '\n'.join(content).encode('ascii')
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {5+2*i} 0 R >>'.encode())
        objects.append(b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream')
    out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = [0]
    for n, obj in enumerate(objects, 1):
        offsets.append(len(out)); out.extend(f'{n} 0 obj\n'.encode() + obj + b'\nendobj\n')
    xref = len(out)
    out.extend(f'xref\n0 {len(offsets)}\n0000000000 65535 f \n'.encode())
    out.extend(b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:]))
    out.extend(f'trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    return bytes(out)
