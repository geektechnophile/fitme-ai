"""Output 4 end to end (tasks 6.1–6.5): the photo in, the gallery asset out.

The same shape as video intake: a report for every input, an early rejection with
guidance for bad photos, and one honest record of what was built. The heavy lifting is
the `photo_garment` Blender template (settle, check, project the photo, photograph,
export); this module prepares the job, files the result in the gallery and frees the
memory afterwards (Slot 4).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent.parent

SIM = {"cloth_substeps": 10, "collision_margin": 0.003, "max_retries": 2}
GROUP_AGES = {"infant_toddler": (0, 2), "kids": (3, 12), "teens": (13, 19),
              "young_adults": (20, 40), "middle_aged": (41, 60), "seniors": (61, 80)}


def _load(path: str | Path) -> "object":
    import numpy as np
    from PIL import Image

    try:
        return np.asarray(Image.open(path).convert("RGB"))
    except Exception as e:
        raise ValueError(f"UNREADABLE: {path}: {e}") from e


def photo_id(name: str, sex: str, spec_json: str, *images: Path) -> str:
    """Stable per photo+spec: the same upload builds the same asset again."""
    from fitme.garment.catalogue import slug

    h = hashlib.sha256()
    h.update(spec_json.encode())
    h.update(sex.encode())
    for p in images:
        if p and Path(p).is_file():
            h.update(Path(p).read_bytes())
    return f"photo-{sex}-{slug(name)[:40]}-{h.hexdigest()[:8]}"


def build_job(job: dict, timeout: int = 3600) -> dict:
    """Run the Blender template in its own process; return its check report."""
    import tempfile

    with tempfile.TemporaryDirectory(prefix="fitme-photo-") as work:
        job_file = Path(work) / "job.json"
        job_file.write_text(json.dumps(job))
        env = os.environ | {"PYTHONPATH": os.pathsep.join(
            [str(SERVER), *filter(None, [os.environ.get("PYTHONPATH")])])}
        run = subprocess.run([sys.executable, "-m", "fitme.blender.photo_garment", str(job_file)],
                             capture_output=True, text=True, timeout=timeout, env=env)
        report = Path(job["report"])
        if run.returncode or not report.is_file():
            raise RuntimeError(f"Blender stopped with code {run.returncode}: {run.stderr[-1500:]}")
        return json.loads(report.read_text())


def run(front_path: str | Path, out: str | Path, *, back_path: str | Path | None = None,
        sex: str = "female", group: str = "young_adults", tier: str = "M",
        kind: str | None = None, fabric: str | None = None, name: str | None = None,
        pixels: int = 900, samples: int = 12, report_name: str = "photo_report.json",
        cloth_substeps: int | None = None, collision_margin: float | None = None) -> dict:
    """Front photo (optional back) to a registered gallery asset, with a full report."""
    from fitme.body.sizes import default_chart, mannequin
    from fitme.garment.fabrics import PRESETS
    from fitme.library import Outfit
    from fitme.photo import classify, qc
    from fitme.video import memory

    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    report: dict = {"schema_version": "1.0", "started_at": time.time(),
                    "input": {"front": str(front_path), "back": str(back_path),
                              "sex": sex, "group": group, "tier": tier}}
    try:
        front = _load(front_path)
        back = _load(back_path) if back_path else None
    except ValueError as e:
        report.update(outcome="rejected", guidance=qc.recapture(["UNREADABLE"]),
                      error=str(e), seconds=round(time.time() - report["started_at"], 1))
        (out / report_name).write_text(json.dumps(report, indent=1) + "\n")
        return report

    before = memory.snapshot()
    front_mask = qc.garment_mask(front)
    front_qc = qc.check(front, front_mask)
    report["qc"] = {"front": front_qc}
    if back is not None:
        report["qc"]["back"] = qc.check(back)
    faults = list(front_qc["faults"]) + [f"back:{f}" for f in report["qc"].get("back", {}).get("faults", [])]
    if faults:
        report.update(outcome="rejected",
                      guidance=qc.recapture([f.split(":")[-1] for f in faults]),
                      memory=[memory.gate("slot4_photo_qc", before, memory.snapshot())],
                      seconds=round(time.time() - report["started_at"], 1))
        (out / report_name).write_text(json.dumps(report, indent=1) + "\n")
        return report

    spec, analysis = classify.read(front, front_mask,
                                   back=back, back_mask=qc.garment_mask(back) if back is not None else None,
                                   kind=kind, fabric=fabric, name=name)
    report["spec"] = spec.model_dump(mode="json")
    report["analysis"] = analysis

    # ---- the neutral mannequin (task 6.4): the size-chart body for this group and sex
    work = out / f".photo-{os.getpid()}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    body_path = work / "mannequin.npz"
    mannequin(group, sex, tier).save(body_path)
    sim = dict(SIM)
    if cloth_substeps is not None:
        sim["cloth_substeps"] = int(cloth_substeps)
    if collision_margin is not None:
        sim["collision_margin"] = float(collision_margin)
    report["sim"] = {k: sim[k] for k in ("cloth_substeps", "collision_margin")}
    job = {"spec": spec.model_dump(mode="json"), "body": str(body_path), "folder": str(work),
           "report": str(work / "check.json"), **sim, "pixels": pixels, "samples": samples,
           "photos": {"front": str(front_path), "back": str(back_path) if back_path else None}}

    try:
        check = build_job(job)
    except Exception as e:
        report.update(outcome="broke", error=f"{type(e).__name__}: {e}",
                      memory=[memory.gate("slot4_photo_build", before, memory.snapshot())],
                      seconds=round(time.time() - report["started_at"], 1))
        (out / report_name).write_text(json.dumps(report, indent=1) + "\n")
        shutil.rmtree(work, ignore_errors=True)
        return report

    # ---- file it (task 6.5): outfit.json is the gallery's truth
    used = check["attempts"][check["used"] if check["used"] is not None else -1]
    manifold = check.get("manifold") or {}
    faults = list(used["faults"])
    if not manifold.get("manifold", True):
        faults.append(f"non-manifold geometry: {manifold.get('non_manifold_edges', '?')} edges")
    row = next(r for r in default_chart(group, sex).rows if r.tier == tier)
    size = {"tier": tier, "label": row.label, "height_cm": round(row.stature * 100, 1)} | {
        f"{k}_cm": [round(x * 100, 1) for x in getattr(row, k)] for k in ("chest", "waist", "hip")}
    pieces = spec.ordered()
    piece = pieces[0]
    outfit_id = photo_id(spec.name, sex, json.dumps(spec.model_dump(mode="json"), sort_keys=True),
                         Path(front_path), Path(back_path) if back_path else None)
    o = Outfit(
        outfit_id=outfit_id, status="needs_review" if faults else "passed", faults=faults,
        created_at=datetime.now(UTC), name=spec.name, variant="",
        category="+".join(p.kind for p in pieces), sex=sex, age_group=group,
        ages=GROUP_AGES.get(group, (18, 80)), simulation_wave=0,
        default_fabric=piece.fabric.value, size=size,
        view_coverage=analysis["view_coverage"], spec=spec,
        fabrics={p.fabric.value: PRESETS[p.fabric].to_dict() for p in pieces},
        cloths=check["cloths"],
        check={"used": check["used"], "attempts": check["attempts"],
               "photo": analysis, "manifold": manifold},
        seconds=check["seconds"], fingerprint=outfit_id.rsplit("-", 1)[-1],
        template=check["template"], blender=check["blender"])
    (work / "outfit.json").write_text(o.model_dump_json(indent=2) + "\n")
    for f in ("job.json", "check.json", "mannequin.npz"):
        (work / f).unlink(missing_ok=True)
    shutil.rmtree(work / "materials", ignore_errors=True)
    work.chmod(0o755)
    shutil.rmtree(out / outfit_id, ignore_errors=True)
    work.rename(out / outfit_id)

    from fitme.library import index

    index(out)
    report.update(outcome="fitted" if not faults else "needs_review", outfit_id=outfit_id,
                  folder=str(out / outfit_id), thumbnailed=(out / outfit_id / "thumbnail.jpg").is_file(),
                  glb=(out / outfit_id / "outfit.glb").is_file(),
                  manifold=manifold, faults=faults,
                  memory=[memory.gate("slot4_photo_build", before, memory.snapshot())],
                  seconds=round(time.time() - report["started_at"], 1))
    (out / report_name).write_text(json.dumps(report, indent=1) + "\n")
    return report
