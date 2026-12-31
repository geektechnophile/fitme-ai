"""Standalone, source-backed HTML stage workbooks, generated at request time.

A workbook is a snapshot of recorded data, not a substitute for a missing
pattern, physical test, or an approval. Never execute or interpolate source HTML.
"""
from __future__ import annotations

import base64
import html
import json
from pathlib import Path

from .pipeline_evidence import _read, evidence

SOURCES = {
    1: [('Fit plan', 'fit_plan/fit_plan.json')],
    2: [('Design and fit plan', 'job.json'), ('Recorded initial meshes', 'initial_placement.json')],
    3: [('Initial procedural mesh placement', 'initial_placement.json')],
    4: [('Recorded initial meshes and sewing-edge counts', 'initial_placement.json')],
    5: [('Selected design and simulation inputs', 'job.json'), ('Physical evidence record (unverified)', 'evidence_record_physical-tests.json')],
    6: [('Fit checks', 'check.json'), ('Fit reconciliation', 'fit_reconciliation_report.json')],
    7: [('Recorded design specification', 'job.json')],
    8: [('Recorded design specification', 'job.json')],
    9: [('Fit reconciliation', 'fit_reconciliation_report.json'), ('Fit checks', 'check.json'),
        ('Physical POM observations (unverified)', 'observation_fit-pom.json'),
        ('Feedback (unverified)', 'observation_fit-feedback.json')],
    10: [('Recorded design specification', 'job.json'), ('Lab dip record (unverified)', 'evidence_record_lab-dip.json')],
    11: [('Recorded design specification', 'job.json'), ('Fit plan', 'fit_plan/fit_plan.json')],
    12: [('Walk bake checks', 'walk_bake/check.json'), ('Walk render checks', 'walk_render/check.json'),
         ('Feedback (unverified)', 'observation_runway-feedback.json')],
}


def stage_html(job_id, stage, folder, avatar_folder=None):
    """Self-contained snapshot, with missing sources and artifact status explicit."""
    folder = Path(folder)
    number = stage['stage_number']
    sections = []
    if number == 1:
        sections.append(('Body measurement evidence', 'job or cached avatar measurements.json',
                         evidence('body-measurements', folder, avatar_folder)))
    if number in (5, 7, 8, 10, 11):
        from .draft_products import make_drafts
        draft = make_drafts(folder)
        sections.append(('Source-backed material and design draft', 'job.json specification', draft))
    for label, name in SOURCES[number]:
        sections.append((label, 'job/' + name, _read(folder, name)))
    esc = lambda value: html.escape(str(value), quote=True)
    def block(label, source, value):
        text = json.dumps(value, indent=2, ensure_ascii=False, default=str) if value is not None else 'NOT RECORDED'
        return '<section><h2>' + esc(label) + '</h2><p class="source">Source: ' + esc(source) + '</p><pre>' + esc(text) + '</pre></section>'
    activity = {k: stage.get(k) for k in ('status', 'activity_summary', 'input', 'intended_output', 'operations', 'warnings', 'metrics')}
    sections.insert(0, ('Stage activity and limitations', 'job pipeline projection', activity))
    contents = ''.join(block(*entry) for entry in sections)
    # Embed the authored blueprint when available, otherwise explicitly legacy imagery.
    image = 'pattern.svg' if number == 2 else 'thumbnail.jpg' if number in (6, 9, 10, 11) else None
    if image:
        try:
            content = None
            caption = 'Recorded fitted thumbnail, not a separate view or test'
            if number == 2:
                from fitme.pattern_first.job import load_blueprint
                authored = load_blueprint(folder)
                if authored:
                    # Fashion-designer publish gate: an inaccurate pattern is
                    # not embedded on screen either — its faults are recorded.
                    from fitme.agent.fashion_designer import publish_gate
                    allowed, _fashion = publish_gate(authored[0], folder)
                    if allowed:
                        content = authored[1].encode('utf-8')
                        caption = 'Draft authored pattern blueprint — pending physical sample fit'
                    else:
                        caption = ('Authored pattern HELD by fashion-designer validation — '
                                   'not published; faults in fashion_check.json')
                else:
                    from .dimensioned_pattern import overview
                    legacy = overview(folder)
                    if legacy:
                        content = legacy.encode('utf-8')
                        caption = 'LEGACY MESH VISUALIZATION — NOT A PATTERN'
            else:
                file = folder / image
                if file.is_file() and not file.is_symlink() and file.stat().st_size <= 2 * 1024 * 1024:
                    content = file.read_bytes()
            if content and len(content) <= 4 * 1024 * 1024:
                mime = 'image/svg+xml' if image.endswith('.svg') else 'image/jpeg'
                encoded = base64.b64encode(content).decode('ascii')
                contents += ('<section><h2>Recorded preview</h2><p>' + esc(caption) +
                             '</p><img style="max-width:100%;height:auto" alt="' + esc(caption) +
                             '" src="data:' + mime + ';base64,' + encoded + '"></section>')
        except OSError:
            pass
    lists = ''
    for audience in ('user', 'tailor'):
        rows = []
        for group in ('deliverables', 'options'):
            for item in stage.get(audience + '_' + group, []):
                if item.get('id') == f'stage-{number}-workbook.html':
                    continue
                rows.append({k: item[k] for k in ('label', 'status', 'description', 'warning') if k in item})
        lists += block(audience.title() + ' work-product inventory', 'current pipeline projection', rows)
        links = []
        for group in ('deliverables', 'options'):
            for item in stage.get(audience + '_' + group, []):
                url = item.get('url', '')
                if not isinstance(url, str) or not url.startswith('/api/') or item.get('id') == f'stage-{number}-workbook.html':
                    continue
                preview = item.get('preview_url') or url
                if not isinstance(preview, str) or not preview.startswith('/api/'):
                    preview = url
                links.append('<li>' + esc(item.get('label', 'File')) + ' · ' + esc(item.get('status', '')) +
                             ' — <a href="' + esc(preview) + '">Open</a> · <a download href="' + esc(url) + '">Download</a></li>')
        if links:
            lists += '<section><h2>' + esc(audience.title()) + ' links</h2><p>Links require the FitMe server.</p><ul>' + ''.join(links) + '</ul></section>'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Stage ' + esc(number) + ' workbook</title><style>'
            'body{font:15px/1.5 system-ui,sans-serif;color:#1b2e42;background:#f4f7fb;margin:0}'
            'main{max-width:980px;margin:auto;padding:clamp(16px,4vw,40px)}'
            'header,section{background:white;border:1px solid #d9e2ec;border-radius:12px;padding:18px;margin-bottom:16px}'
            'h1{font-size:1.6rem;margin:.2em 0}h2{font-size:1.1rem}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f8fb;padding:12px;border-radius:6px}'
            '.warning{color:#822c27;font-weight:700}.source{color:#52677c;font-size:.85rem}'
            '</style></head><body><main><header><p>FITME · SOURCE-BACKED STAGE WORKBOOK</p>'
            '<h1>Stage ' + esc(number) + ' · ' + esc(stage['name']) + '</h1><p>Job: ' + esc(job_id) + '</p>'
            '<p class="warning">DRAFT — NOT FOR PRODUCTION OR APPROVAL</p>'
            '<p>Only recorded data is shown. Missing or unperformed work remains missing; '
            'simulation and user-entered observations are not physical test results or approvals. '
            'This downloaded document is a snapshot; reopen it for current records.</p></header>' +
            contents + lists + '</main></body></html>')
