"""Stitch stage views regression cover for three reported bugs:

1. Stages 1-12 not loading for a clicked job without a hard reset: the
   per-job pattern drafting behind /pipeline is memoized (App.
   _job_generated_layers) so the 2 s poll does not re-run RAG drafting
   on every request.
2. 2D pattern popup: the screen overview is enlarged with bigger fonts
   and bold markings (seam allowance, notches, grainline) while the
   download sheet (dimensioned.svg) stays original-size 1:1.
3. "Stitched garment" popup showed neither 2D stills nor the 3D model:
   the API image has no Blender, so stage6 previews must fall back to
   projecting the fitted GLB, and stage6/drape.glb must serve the fitted
   GLB itself when no rendered preview exists.
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.pipeline_docs import dimensioned_pattern as dp  # noqa: E402
from fitme.server import stage6_render  # noqa: E402
from fitme.server.api import App  # noqa: E402
from fitme.server.db import Database  # noqa: E402
from fitme.server.storage import DataRoot  # noqa: E402


@pytest.fixture()
def root(tmp_path):
    return DataRoot(tmp_path / "data")


@pytest.fixture()
def db(root):
    d = Database(root.root / "app.db")
    yield d
    d.close()


def _pattern_svg(folder, layers):
    parts = ['<svg xmlns="http://www.w3.org/2000/svg">']
    for comp, panels in layers:
        for pn in panels:
            parts.append(f'<text font-weight="bold">{comp}</text>')
            parts.append(f'<path d="M0 0 L200 3 L203 400 L2 397 Z"/><text>{pn}</text>')
    parts.append('</svg>')
    (folder / 'pattern.svg').write_text(''.join(parts))


def _minimal_glb(node_name='piece0'):
    """One-triangle GLB (valid container) with a single named mesh node."""
    positions = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype='<f4').tobytes()
    indices = np.array([0, 1, 2], dtype='<u2').tobytes()
    binary = positions + b'\0' * ((4 - len(positions) % 4) % 4) + indices
    doc = {
        'asset': {'version': '2.0'},
        'scene': 0, 'scenes': [{'nodes': [0]}],
        'nodes': [{'name': node_name, 'mesh': 0}],
        'meshes': [{'primitives': [{'attributes': {'POSITION': 0}, 'indices': 1}]}],
        'accessors': [
            {'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3',
             'min': [0, 0, 0], 'max': [1, 1, 0]},
            {'bufferView': 1, 'componentType': 5123, 'count': 3, 'type': 'SCALAR'}],
        'bufferViews': [
            {'buffer': 0, 'byteOffset': 0, 'byteLength': len(positions)},
            {'buffer': 0, 'byteOffset': len(positions) + ((4 - len(positions) % 4) % 4),
             'byteLength': len(indices)}],
        'buffers': [{'byteLength': len(binary)}],
    }
    js = json.dumps(doc).encode()
    js += b' ' * ((4 - len(js) % 4) % 4)
    bin_chunk = binary + b'\0' * ((4 - len(binary) % 4) % 4)
    total = 12 + 8 + len(js) + 8 + len(bin_chunk)
    return (struct.pack('<4sII', b'glTF', 2, total)
            + struct.pack('<I4s', len(js), b'JSON') + js
            + struct.pack('<I4s', len(bin_chunk), b'BIN\x00') + bin_chunk)


# --- Issue 2: view (overview) vs download (dimensioned 1:1) ---------------------

def test_overview_view_has_large_fonts_and_markings(tmp_path):
    _pattern_svg(tmp_path, [('TROUSERS (WOOL)', ['FRONT', 'BACK'])])
    view = dp.overview(tmp_path)
    assert view is not None
    # bigger screen fonts than the cramped 1:1 sheet text
    assert 'font-size="21"' in view          # piece/card title
    assert 'font-size="16"' in view          # dimension labels
    # markings drawn on every piece, scaled with it
    assert 'stroke="#c2187a"' in view        # seam-allowance guide
    assert 'stroke-dasharray="7 4"' in view
    assert 'marker-end="url(#arrow)"' in view  # grainline double arrow
    assert 'fill="#161616"' in view          # notch triangles


def test_download_sheet_stays_original_size_1to1(tmp_path):
    _pattern_svg(tmp_path, [('TROUSERS (WOOL)', ['FRONT'])])
    sheet = dp.svg(tmp_path)
    assert sheet is not None
    assert 'width="' in sheet and 'mm"' in sheet.split('viewBox')[0]  # true-size mm width
    assert '1:1 TRUE SIZE (MM)' in sheet
    assert 'PRINT AT 100%' in sheet


# --- Issue 3: stage-6 previews without Blender ----------------------------------

def test_projection_fallback_renders_stills_from_glb(tmp_path):
    source = tmp_path / 'output2.glb'
    source.write_bytes(_minimal_glb('piece0'))
    tris, garment_only = stage6_render._glb_triangles(source)
    assert garment_only is True and len(tris) == 1
    note = stage6_render._project_previews(source, tmp_path)
    assert 'Orthographic projection' in note and 'garment meshes' in note
    for name in stage6_render.OUTPUTS:
        made = tmp_path / name
        assert made.is_file() and made.stat().st_size > 0, name
    from PIL import Image
    assert Image.open(tmp_path / 'front.png').size == (400, 520)
    assert (tmp_path / 'drape.glb').read_bytes() == source.read_bytes()


def test_projection_fallback_without_named_garment_says_so(tmp_path):
    source = tmp_path / 'output2.glb'
    source.write_bytes(_minimal_glb('body'))
    _tris, garment_only = stage6_render._glb_triangles(source)
    assert garment_only is False


def test_drape_glb_artifact_serves_fitted_glb_without_render(db, root, tmp_path):
    folder = tmp_path / 'job'
    folder.mkdir()
    glb = _minimal_glb('piece0')
    (folder / 'output2.glb').write_bytes(glb)
    db.submit_job('job-1', 'fit', {}, str(folder))
    app = App(db, root, queue=None, builder=lambda *a, **k: None, agent=lambda *a: None)
    served = app.dispatch('GET', '/api/jobs/job-1/artifacts/stage6/drape.glb', {}, b'')
    assert served.status == 200
    assert served.ctype == 'model/gltf-binary'
    assert bytes(served.body) == glb
    # The 2D stills honestly report not-ready (with the render state) instead
    # of a bare 404 while the preview has not been generated.
    front = app.dispatch('GET', '/api/jobs/job-1/artifacts/stage6/front.png', {}, b'')
    assert front.status == 404
    body = front.body if isinstance(front.body, str) else bytes(front.body).decode()
    assert 'fitted preview not ready' in body


# --- Issue 1: pipeline drafting must not re-run on every poll -------------------

def test_generated_layers_memoized_until_inputs_change(db, root, tmp_path, monkeypatch):
    import fitme.pattern_first.job as job_module
    folder = tmp_path / 'job'
    folder.mkdir()
    _pattern_svg(folder, [('SHIRT (COTTON)', ['FRONT'])])
    calls = []

    def fake_job_draft(row, avatar_folder=None, db=None, rag=None):
        calls.append(1)
        return {'layers': [('Shirt', {'pieces': []})], 'complete': False, 'spec_driven': False}

    monkeypatch.setattr(job_module, 'job_draft', fake_job_draft)
    app = App(db, root, queue=None, builder=lambda *a, **k: None, agent=lambda *a: None)
    row = {'folder': str(folder), 'payload': {'outfit': 'shirt-1'}}
    first = app._job_generated_layers(row, 'job-1', pipeline={})
    assert first == [('Shirt', {'pieces': []})]
    # Mutating the returned value must not poison the memoized copy.
    first[0][1]['pieces'].append({'name': 'mutated'})
    again = app._job_generated_layers(row, 'job-1', pipeline={})
    assert again == [('Shirt', {'pieces': []})]
    assert len(calls) == 1
    # An input change (pattern.svg rewritten) invalidates the memo.
    _pattern_svg(folder, [('SHIRT (COTTON)', ['FRONT', 'BACK'])])
    app._job_generated_layers(row, 'job-1', pipeline={})
    assert len(calls) == 2
