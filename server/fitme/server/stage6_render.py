"""Bounded lazy preview generation; failures never mark a deliverable ready."""
from __future__ import annotations
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_guard = threading.Lock()
_slot = threading.BoundedSemaphore(1)
_jobs = {}
OUTPUTS = ('front.png','back.png','turntable.gif','drape.glb')
# Bump when the renderer's look changes (v2: garment-only black & white
# 2D stills) so previously generated previews are regenerated, not served stale.
RENDER_VERSION = 'garment-bw-v2'


def state(folder, start=True):
    folder=Path(folder).resolve(); source=folder/'output2.glb'; target=folder/'stage6'
    try:
        if source.is_symlink() or not source.is_file(): return {'status':'NOT AVAILABLE','detail':'Fitted GLB not recorded.'}
        stat=source.stat()
        if stat.st_size < 20 or stat.st_size > 128*1024*1024:
            return {'status':'NOT AVAILABLE','detail':'Fitted GLB is invalid or exceeds the preview limit.'}
        with source.open('rb') as stream:
            header=stream.read(12)
        if len(header)!=12 or struct.unpack('<4sII',header)!=(b'glTF',2,stat.st_size):
            return {'status':'NOT AVAILABLE','detail':'Fitted GLB is not a valid GLB 2 container.'}
        signature=[stat.st_size,stat.st_mtime_ns,RENDER_VERSION]
        if target.is_symlink(): return {'status':'NOT AVAILABLE','detail':'Invalid preview folder.'}
        try: manifest=json.loads((target/'manifest.json').read_text())
        except (OSError,ValueError): manifest={}
        if manifest.get('source') == signature and all((target/n).is_file() and not (target/n).is_symlink() and (target/n).stat().st_size for n in OUTPUTS):
            return {'status':'READY','detail':manifest.get('note') or 'Derived from fitted GLB.'}
        key=str(folder)
        with _guard:
            existing=_jobs.get(key)
            if existing and existing['source'] == signature:
                if existing['status'] == 'GENERATING':
                    return dict(existing)
                if existing['status'] == 'FAILED' and (not start or time.monotonic() < existing.get('retry_after', 0)):
                    return {k: v for k, v in existing.items() if k != 'retry_after'}
            # READY in memory alone is not evidence: outputs may have been deleted.
            # Rebuild them when the manifest or any member is missing.
            if existing and existing['status'] == 'READY':
                _jobs.pop(key, None)
            if not start: return {'status':'NOT AVAILABLE','detail':'Preview not generated.'}
            info={'source':signature,'status':'GENERATING','detail':'Preparing fitted views and static turntable.'}
            _jobs[key]=info
            thread=threading.Thread(target=_generate,args=(folder,signature),daemon=True)
            thread.start()
            return dict(info)
    except OSError:
        return {'status':'NOT AVAILABLE','detail':'Fitted source is unavailable.'}


# --- Pure-Python orthographic projection fallback ---------------------------------
# The API/server image carries no Blender (`bpy` lives only in the worker
# image), so the subprocess preview below can fail there with
# ModuleNotFoundError while the fitted GLB itself is perfectly present.
# These helpers rasterize the fitted GLB's own triangles into front/back
# stills and a static turntable (the same garment-mesh selection the
# Blender path uses) so the 2D views still load; the caller records the
# fallback honestly in the preview detail instead of pretending a Blender
# render happened.

def _glb_document(path):
    data = Path(path).read_bytes()
    if len(data) < 20 or struct.unpack_from('<4sII', data, 0)[:1] != (b'glTF',):
        raise ValueError('Not a GLB container')
    offset = 12
    doc, binary = None, b''
    while offset + 8 <= len(data):
        clen, ctype = struct.unpack_from('<I4s', data, offset)
        chunk = data[offset + 8:offset + 8 + clen]
        if ctype == b'JSON':
            doc = json.loads(chunk)
        elif ctype == b'BIN\x00':
            binary = chunk
        offset += 8 + clen
    if doc is None:
        raise ValueError('GLB has no JSON chunk')
    if 'KHR_draco_mesh_compression' in (doc.get('extensionsUsed') or []):
        raise RuntimeError('Draco-compressed GLB cannot be projected by the fallback renderer')
    return doc, binary


def _accessor(doc, binary, index):
    import numpy as np
    acc = doc['accessors'][index]
    view = doc['bufferViews'][acc['bufferView']]
    dtype = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16,
             5125: np.uint32, 5126: np.float32}[acc['componentType']]
    ncomp = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[acc['type']]
    item = np.dtype(dtype).itemsize
    stride = view.get('byteStride', item * ncomp)
    arr = np.ndarray(shape=(acc['count'], ncomp), dtype=dtype, buffer=binary,
                     offset=view.get('byteOffset', 0) + acc.get('byteOffset', 0),
                     strides=(stride, item))
    arr = np.array(arr, copy=True)
    if acc.get('normalized') and dtype != np.float32:
        arr = arr.astype(np.float64) / float(np.iinfo(dtype).max)
    return arr


def _node_matrix(node):
    import numpy as np
    if 'matrix' in node:
        return np.array(node['matrix'], dtype=np.float64).reshape(4, 4, order='F')
    x, y, z, w = node.get('rotation', [0, 0, 0, 1])
    rot = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]], dtype=np.float64)
    scale = np.diag(node.get('scale', [1, 1, 1]))
    out = np.eye(4)
    out[:3, :3] = rot @ scale
    out[:3, 3] = node.get('translation', [0, 0, 0])
    return out


def _glb_triangles(path):
    """(triangles (M,3,3) float64, garment_only bool) from a fitted GLB.

    Garment selection mirrors fitme.blender.stage6: nodes named piece<N>;
    when none are identifiable every mesh is projected and the caller
    says so."""
    import numpy as np
    doc, binary = _glb_document(path)
    collected = []

    def visit(node_index, parent):
        node = doc['nodes'][node_index]
        world = parent @ _node_matrix(node)
        if 'mesh' in node:
            for prim in doc['meshes'][node['mesh']].get('primitives') or []:
                if prim.get('mode', 4) != 4 or 'POSITION' not in (prim.get('attributes') or {}):
                    continue
                verts = _accessor(doc, binary, prim['attributes']['POSITION']).astype(np.float64)
                if verts.ndim != 2 or verts.shape[1] < 3 or len(verts) == 0:
                    continue
                verts = verts[:, :3] @ world[:3, :3].T + world[:3, 3]
                if 'indices' in prim:
                    faces = _accessor(doc, binary, prim['indices']).reshape(-1).astype(np.int64)
                else:
                    faces = np.arange(len(verts), dtype=np.int64)
                faces = faces[:len(faces) // 3 * 3].reshape(-1, 3)
                if len(faces):
                    collected.append((str(node.get('name') or ''), verts[faces]))
        for child in node.get('children') or []:
            visit(child, world)

    scenes = doc.get('scenes') or []
    roots = (scenes[doc.get('scene', 0)].get('nodes') if scenes and doc.get('nodes') else None) \
        or list(range(len(doc.get('nodes') or [])))
    for root in roots:
        visit(root, _np_eye())
    garment = [tris for name, tris in collected if re.fullmatch(r'piece\d+(\.\d+)?', name)]
    chosen = garment or [tris for _name, tris in collected]
    if not chosen:
        raise ValueError('Fitted GLB contains no triangle meshes to project')
    tris = np.concatenate(chosen, axis=0)
    if len(tris) > 250_000:  # previews only: stride-decimate very dense meshes
        step = int(math.ceil(len(tris) / 250_000))
        tris = tris[::step]
    return tris, bool(garment)


def _np_eye():
    import numpy as np
    return np.eye(4)


def _project_view(tris, angle=0.0, size=(400, 520)):
    """Orthographic projection around the vertical (Y) axis; angle 0 is the
    front (+Z camera), pi the back. Returns a PIL image, garment in greys
    on the same neutral ground as the Blender stills."""
    import numpy as np
    from PIL import Image, ImageDraw
    width, height = size
    t = tris.copy()
    flat = t.reshape(-1, 3)
    cx = (flat[:, 0].min() + flat[:, 0].max()) / 2
    cz = (flat[:, 2].min() + flat[:, 2].max()) / 2
    if angle:
        cos_a, sin_a = math.cos(angle), math.sin(angle)
        x, z = t[..., 0] - cx, t[..., 2] - cz
        t[..., 0], t[..., 2] = cx + cos_a * x + sin_a * z, cz - sin_a * x + cos_a * z
    sx_raw, sy_raw, depth = t[..., 0], t[..., 1], t[..., 2]
    lo_x, hi_x = sx_raw.min(), sx_raw.max()
    lo_y, hi_y = sy_raw.min(), sy_raw.max()
    span_x, span_y = max(hi_x - lo_x, 1e-9), max(hi_y - lo_y, 1e-9)
    scale = min((width - 40) / span_x, (height - 40) / span_y)
    px = (sx_raw - lo_x) * scale + (width - span_x * scale) / 2
    py = height - ((sy_raw - lo_y) * scale + (height - span_y * scale) / 2)
    dmin, dmax = float(depth.min()), float(depth.max())
    shade = 120 + 100 * ((depth.mean(axis=1) - dmin) / max(dmax - dmin, 1e-9))
    img = Image.new('RGB', size, (235, 235, 235))
    draw = ImageDraw.Draw(img)
    coords = np.stack([px, py], axis=-1).reshape(-1, 3, 2)
    for face, grey in zip(coords, np.round(shade).astype(int)):
        g = int(max(90, min(230, grey)))
        draw.polygon([tuple(face[0]), tuple(face[1]), tuple(face[2])],
                     fill=(g, g, g), outline=(70, 70, 70))
    return img


def _project_previews(source, out):
    """Write front.png/back.png/turntable.gif/drape.glb by projecting the
    fitted GLB. Returns the honest detail string for the preview state."""
    from PIL import Image
    tris, garment_only = _glb_triangles(source)
    _project_view(tris, 0.0).save(out / 'front.png')
    _project_view(tris, math.pi).save(out / 'back.png')
    frames = [_project_view(tris, k * math.pi / 4) for k in range(8)]
    frames[0].save(out / 'turntable.gif', save_all=True, append_images=frames[1:],
                   duration=400, loop=0)
    shutil.copyfile(source, out / 'drape.glb')
    if garment_only:
        return 'Orthographic projection of the fitted GLB garment meshes (Blender preview unavailable).'
    return 'Orthographic projection of the fitted GLB meshes (no garment-only pieces identified; Blender preview unavailable).'


def _generate(folder,signature):
    # The local _slot semaphore only serialises previews against each other. The shared
    # slot gate is what keeps this Blender subprocess off the GPU while a queued/agent
    # stage owns it (slot 6 = walk/studio render) — decomposition Phase 0 fix.
    # The gate has no wait timeout of its own, so a busy gate used to strand a
    # preview in GENERATING forever: poll `busy` briefly, then defer honestly
    # (state() auto-retries once retry_after passes and the gate frees).
    from fitme.agent.slots import lease_service
    temp=None; key=str(folder)
    try:
        lease=lease_service()
        deadline=time.monotonic()+60
        while lease.busy and time.monotonic()<deadline:
            time.sleep(2)
        if lease.busy:
            raise RuntimeError('GPU slot is busy with another stage; preview deferred and will retry')
        if not _slot.acquire(timeout=180):
            raise RuntimeError('Preview slot is busy; preview deferred and will retry')
        try:
            with lease.lease(6):
                if not folder.is_dir(): raise RuntimeError('Job folder no longer exists')
                temp=Path(tempfile.mkdtemp(prefix='.stage6-',dir=folder))
                root=Path(__file__).resolve().parents[2]
                env=os.environ | {'PYTHONPATH':os.pathsep.join([str(root),os.environ.get('PYTHONPATH','')]),
                                  'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'}
                run=subprocess.run([sys.executable,'-m','fitme.blender.stage6',str(folder/'output2.glb'),str(temp)],
                                   capture_output=True,text=True,timeout=600,env=env)
                produced=run.returncode==0 and all((temp/n).is_file() and (temp/n).stat().st_size for n in OUTPUTS)
                if produced:
                    note='Derived from fitted GLB.'
                else:
                    # No Blender in this image (or it failed): project the
                    # fitted GLB directly so front/back/turntable still load.
                    why=(run.stderr or run.stdout)[-300:].strip() if run.returncode else 'preview worker produced no outputs'
                    note=_project_previews(folder/'output2.glb', temp)+f' Blender said: {why}'[:400]
                    if not all((temp/n).is_file() and (temp/n).stat().st_size for n in OUTPUTS):
                        raise RuntimeError('Projection fallback did not produce all expected files')
                st=(folder/'output2.glb').stat()
                # signature is [size, mtime_ns, RENDER_VERSION]; comparing the
                # 2-element prefix against the whole list always mismatched,
                # which marked every preview FAILED ("GLB changed").
                if [st.st_size,st.st_mtime_ns]!=signature[:2]: raise RuntimeError('Fitted GLB changed during preview generation')
                target=folder/'stage6'; target.mkdir(exist_ok=True)
                if target.is_symlink(): raise RuntimeError('Invalid preview folder')
                for name in OUTPUTS: os.replace(temp/name,target/name)
                (temp/'manifest.json').write_text(json.dumps({'source':signature,'note':note}))
                os.replace(temp/'manifest.json',target/'manifest.json')
        finally:
            _slot.release()
        result={'source':signature,'status':'READY','detail':note}
    except Exception as exc:
        result={'source':signature,'status':'FAILED','detail':f'{type(exc).__name__}: {exc}'[:1500],
                'retry_after':time.monotonic()+60}
    finally:
        if temp: shutil.rmtree(temp,ignore_errors=True)
    with _guard:
        if _jobs.get(key,{}).get('source')==signature: _jobs[key]=result
