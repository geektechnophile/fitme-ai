"""Async avatar template (decomposition Phase 5): Person -> finished avatar, as a worker job.

The synchronous `fitme.avatar.build_avatar` does the whole Output-1 build in
the caller's process (body solve, textures, Blender GLB export subprocess).
This template wraps exactly that build so the job queue can run it instead:
one legacy job JSON in (see fitme.job.split), the avatar artifacts
(avatar.glb, body.npz, measurements.json) + check.json + manifest.json in the
job folder out. Exit codes mirror fitme.worker: 0 built, 1 broke (including
missing torch/anny/warp), 2 refused (bad person / duplicate avatar).
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path


def _place(folder: Path, value) -> Path:
    p = Path(value)
    return p if p.is_absolute() else folder / p


def main(job_file: str) -> int:
    from fitme import avatar as avatar_mod

    try:
        legacy = json.loads(Path(job_file).read_text(encoding="utf-8"))
        folder = Path(legacy["folder"])
        avatar_id = str(legacy["avatar_id"])
        person = avatar_mod.Person(**legacy["person"])
    except Exception as e:
        print(f"the avatar job was refused: {e}", file=sys.stderr)
        return 2
    skin = legacy.get("skin")
    folder.mkdir(parents=True, exist_ok=True)
    staging = folder.parent / f".{folder.name}.avatar-src"
    try:
        report = avatar_mod.build_avatar(person, staging, avatar_id=avatar_id, skin=skin)
    except FileExistsError as e:
        print(f"the avatar job was refused: {e}", file=sys.stderr)
        return 2
    except ModuleNotFoundError as e:
        print(f"missing dependency {e.name!r}: the avatar build needs torch/anny/warp",
              file=sys.stderr)
        return 1
    except Exception as e:
        print(f"the avatar build broke: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    try:
        src = staging / avatar_id
        missing = [name for name in ("avatar.glb", "body.npz", "measurements.json")
                   if not (src / name).is_file()]
        if missing:
            # Fail loudly instead of filing a hollow job folder that registers
            # as an avatar whose body.npz does not exist (2026-12-31).
            print(f"the avatar build broke: the builder did not produce "
                  f"{', '.join(missing)} in {src}", file=sys.stderr)
            return 1
        for name in ("avatar.glb", "body.npz", "measurements.json"):
            if (src / name).is_file():
                shutil.copyfile(src / name, folder / name)
        output = _place(folder, legacy.get("output") or "avatar.glb")
        if output.name != "avatar.glb" and (folder / "avatar.glb").is_file():
            shutil.copyfile(folder / "avatar.glb", output)
        if skin:
            (folder / "appearance.json").write_text(
                json.dumps({"skin": str(skin).lower()}) + "\n", encoding="utf-8")
        check = report.file_check.model_dump(mode="json")
        _place(folder, legacy.get("report") or "check.json").write_text(
            json.dumps({"avatar_id": avatar_id, **check}, indent=2) + "\n", encoding="utf-8")
        from fitme.contracts.manifests import write_manifest

        write_manifest(folder, subject_type="avatar", subject_id=avatar_id,
                       producer="fitme.avatar_job")
    except Exception as e:
        print(f"the avatar build broke while filing artifacts: {type(e).__name__}: {e}",
              file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    print(f"{avatar_id}: avatar built")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
