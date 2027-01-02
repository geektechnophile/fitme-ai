"""The garment component as one callable seam (decomposition Phase 5).

The garment maths already lives in this package (`fitme.garment.*`); this
module is the component surface other services should talk to instead of
reaching into it:

- `load_spec` — validate a GarmentSpec JSON dict (closed vocabulary, pydantic).
- `apply_look` — the owner's colour/fabric choice on every piece.
- `build_outfit` — cut + place every piece on a body (custom: cut for and worn
  by the same body), returning the dressed cloths. CPU (numpy/scipy), no bpy,
  no torch: the body arrives already built (see fitme.body.service).
- `build_outfit_from_npz` — the same from a saved body.npz, optionally saving
  each cloth + a placement summary + artifact manifest to a folder.

The job CLI (`python -m fitme.garment.service job.json`) is the deployable
form: {spec, body, folder, look?, ease?} in, cloths + summary.json +
manifest.json out. Exit codes mirror fitme.worker: 0 done, 1 broke, 2 refused.
`--check` validates spec+look without building; `--probe` reports catalogue
size without loading the geometry stack.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from fitme.garment.spec import GarmentSpec

if TYPE_CHECKING:  # pragma: no cover - typing only
    from fitme.body.model import Body
    from fitme.garment.outfit import Dressed


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GarmentJobRequest(Strict):
    spec: dict
    body: str  # path to body.npz produced by fitme.body.service
    folder: str
    look: dict | None = None
    ease: dict[str, float] | None = None


def load_spec(data) -> GarmentSpec:
    """Validate spec JSON (or pass a GarmentSpec through)."""
    if isinstance(data, GarmentSpec):
        return data
    return GarmentSpec.model_validate(data)


def apply_look(spec, look: dict | None) -> GarmentSpec:
    """The owner's colour/fabric choice on every piece (see fitme.garment.colourways)."""
    from fitme.garment.colourways import apply_look as _apply_look

    return _apply_look(load_spec(spec), look)


def build_outfit(spec, body: "Body", *, ease: dict[str, float] | None = None,
                 detail: float = 1.0) -> "Dressed":
    """Cut `spec` for `body` and place it on the same body (custom tailoring)."""
    from fitme.garment.outfit import assemble, frame_for

    frame = frame_for(body)
    return assemble(load_spec(spec), frame, frame, ease=ease, detail=detail)


def build_outfit_from_npz(spec, body_path, *, look: dict | None = None,
                          ease: dict[str, float] | None = None,
                          folder=None) -> tuple["Dressed", dict]:
    """build_outfit from a body.npz; optionally save cloths + summary + manifest."""
    from fitme.body.model import Body

    dressed = build_outfit(apply_look(spec, look), Body.load(body_path), ease=ease)
    # Canonical colour record (srgb + Lab + physical TCX/Coloro match) when
    # the look chose a colour — exported in summary.json and manifest.json
    # so factory production never relies on the raw screen hex alone.
    color_spec = None
    if look:
        try:
            from fitme.garment.colourways import clean_look

            color_spec = clean_look(look).get("color_spec")
        except Exception:
            color_spec = None
    summary: dict = {"cloths": [{"index": i, "name": c.name, "fabric": dressed.fabrics[i],
                                 "piece_index": dressed.piece_of[i]}
                                for i, c in enumerate(dressed.cloths)]}
    if color_spec:
        summary["color_spec"] = color_spec
    if folder is not None:
        from fitme.contracts.manifests import write_manifest

        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        for i, cloth in enumerate(dressed.cloths):
            cloth.save(folder / f"cloth-{i:02d}.npz")
        summary["folder"] = str(folder)
        (folder / "summary.json").write_text(json.dumps(summary, indent=2) + "\n",
                                             encoding="utf-8")
        write_manifest(folder, subject_type="outfit", subject_id=folder.name,
                       producer="fitme.garment", color_spec=color_spec)
        summary["manifest"] = str(folder / "manifest.json")
    return dressed, summary


def run_job(req: GarmentJobRequest) -> dict:
    _dressed, summary = build_outfit_from_npz(req.spec, req.body, look=req.look,
                                              ease=req.ease, folder=req.folder)
    return summary


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="fitme.garment.service",
                                description="Cut and place one outfit on a built body.")
    p.add_argument("job", nargs="?", help="request JSON: {spec, body, folder, look?, ease?}")
    p.add_argument("--check", action="store_true", help="validate spec+look and stop")
    p.add_argument("--probe", action="store_true", help="report catalogue size and stop")
    a = p.parse_args(argv)
    if a.probe:
        from fitme.garment.catalogue import entries

        print(json.dumps({"component": "fitme.garment", "catalogue_entries": len(entries())},
                         indent=1))
        return 0
    if not a.job:
        p.error("give a request JSON, or --check, or --probe")
    try:
        req = GarmentJobRequest.model_validate(json.loads(Path(a.job).read_text(encoding="utf-8")))
        apply_look(req.spec, req.look)  # validation only; the build re-applies it
    except Exception as e:
        print(f"the request was refused: {e}", file=sys.stderr)
        return 2
    if a.check:
        print(f"valid: would dress {Path(req.body).name} into {req.folder}")
        return 0
    try:
        result = run_job(req)
    except ModuleNotFoundError as e:
        print(f"missing dependency {e.name!r}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"the garment build broke: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
