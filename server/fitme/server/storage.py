"""Where everything is kept: one data root with three fixed shops."""

from __future__ import annotations

import re
from pathlib import Path

SAFE = re.compile(r"^[A-Za-z0-9_-]{1,120}$")


class DataRoot:
    """`avatars/`, `gallery/` and `jobs/` under one folder. Names are checked before use —
    they end up in file paths and URLs."""

    def __init__(self, root: Path | str):
        self.root = Path(root)
        for name in ("avatars", "gallery", "jobs"):
            (self.root / name).mkdir(parents=True, exist_ok=True)

    def _checked(self, kind: str, name: str) -> Path:
        if not SAFE.fullmatch(name):
            raise ValueError(f"{kind} name must be letters, digits, - and _ up to 120 characters")
        return self.root / kind / name

    def avatar(self, avatar_id: str) -> Path:
        return self._checked("avatars", avatar_id)

    def outfit(self, outfit_id: str) -> Path:
        return self._checked("gallery", outfit_id)

    def job(self, job_id: str) -> Path:
        return self._checked("jobs", job_id)

    def upload(self, name: str) -> Path:
        """A staged capture video or photo under `uploads/`."""
        if "/" in name or "\\" in name or not re.fullmatch(r"[A-Za-z0-9._-]{1,140}", name):
            raise ValueError("upload name must be letters, digits, ., - and _ up to 140 characters")
        (self.root / "uploads").mkdir(parents=True, exist_ok=True)
        return self.root / "uploads" / name

    def artifact(self, folder: Path, name: str) -> Path:
        """A file (or a small subtree) inside `folder` — never escaping it. Subpaths
        like `my-outfit/outfit.glb` are allowed (photo-built outfits live one folder
        down); every segment is checked and the result must stay inside `folder`."""
        parts = [p for p in re.split(r"[/\\]", name) if p != ""]
        if name[:1] in ("/", "\\") or not parts \
                or any(p in (".", "..") or not re.fullmatch(r"[A-Za-z0-9._ -]{1,140}", p)
                       for p in parts) or len(parts) > 4:
            raise ValueError("bad artifact name")
        path = folder.joinpath(*parts).resolve()
        base = folder.resolve()
        if path != base and base not in path.parents:
            raise ValueError("bad artifact name")
        return path

    def free_bytes(self) -> int:
        import shutil

        return shutil.disk_free_space(self.root)
