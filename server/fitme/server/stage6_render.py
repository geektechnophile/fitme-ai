"""Bounded lazy preview generation; failures never mark a deliverable ready."""
from __future__ import annotations
import json
import os
import shutil
import subprocess
import struct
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
            return {'status':'READY','detail':'Derived from fitted GLB.'}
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


def _generate(folder,signature):
    # The local _slot semaphore only serialises previews against each other. The shared
    # slot gate is what keeps this Blender subprocess off the GPU while a queued/agent
    # stage owns it (slot 6 = walk/studio render) — decomposition Phase 0 fix.
    from fitme.agent.slots import lease_service
    temp=None; key=str(folder)
    try:
        with _slot, lease_service().lease(6):
            if not folder.is_dir(): raise RuntimeError('Job folder no longer exists')
            temp=Path(tempfile.mkdtemp(prefix='.stage6-',dir=folder))
            root=Path(__file__).resolve().parents[2]
            env=os.environ | {'PYTHONPATH':os.pathsep.join([str(root),os.environ.get('PYTHONPATH','')]),
                              'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1'}
            run=subprocess.run([sys.executable,'-m','fitme.blender.stage6',str(folder/'output2.glb'),str(temp)],
                               capture_output=True,text=True,timeout=600,env=env)
            if run.returncode: raise RuntimeError((run.stderr or run.stdout)[-1200:] or f'worker exited {run.returncode}')
            if not all((temp/n).is_file() and (temp/n).stat().st_size for n in OUTPUTS):
                raise RuntimeError('Preview worker did not produce all expected files')
            st=(folder/'output2.glb').stat()
            if [st.st_size,st.st_mtime_ns]!=signature: raise RuntimeError('Fitted GLB changed during preview generation')
            target=folder/'stage6'; target.mkdir(exist_ok=True)
            if target.is_symlink(): raise RuntimeError('Invalid preview folder')
            for name in OUTPUTS: os.replace(temp/name,target/name)
            (temp/'manifest.json').write_text(json.dumps({'source':signature,'note':'Static preview; not a new simulation.'}))
            os.replace(temp/'manifest.json',target/'manifest.json')
        result={'source':signature,'status':'READY','detail':'Derived from fitted GLB.'}
    except Exception as exc:
        result={'source':signature,'status':'FAILED','detail':f'{type(exc).__name__}: {exc}'[:1500],
                'retry_after':time.monotonic()+60}
    finally:
        if temp: shutil.rmtree(temp,ignore_errors=True)
    with _guard:
        if _jobs.get(key,{}).get('source')==signature: _jobs[key]=result
