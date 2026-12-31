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


def resolve_avatar_folder(root: Path | str, db, value: str) -> Path:
    """The folder that actually holds an avatar's body.npz.

    Accepts a folder path or a bare avatar_id. Candidates, in order: the value
    itself (absolute, or relative to the data root / cwd), the avatar row's
    folder, then the canonical `<root>/avatars/<avatar_id>`. The first
    candidate containing body.npz wins, and the avatar row is healed to point
    at it when it pointed somewhere else — older async builds registered to
    their job folder, which is how fits ended up chasing
    `<root>/jobs/avatar-<job>/body.npz` (2026-12-31). Raises ValueError
    listing every tried location when no candidate has a body.
    """
    root = Path(root)
    value = str(value)
    path = Path(value)
    candidates: list[Path] = []
    if path.is_absolute():
        candidates.append(path)
    else:
        candidates.append(root / path)
        candidates.append(path)
    avatar_id = None
    if db is not None:
        row = None
        for key in (value, path.name):
            if not key:
                continue
            try:
                row = db.avatar(key) or row
            except Exception:
                row = row
            if row:
                break
        if row is None:
            try:
                row = db.avatar_by_folder(str(path))
            except Exception:
                row = None
        if row:
            avatar_id = row["avatar_id"]
            candidates.append(Path(row["folder"]))
    if avatar_id is None and "/" not in value and "\\" not in value \
            and SAFE.fullmatch(path.name):
        avatar_id = path.name
    if avatar_id:
        candidates.append(root / "avatars" / avatar_id)
    seen: set[Path] = set()
    unique: list[Path] = []
    for candidate in candidates:
        if candidate not in seen:
            seen.add(candidate)
            unique.append(candidate)
    for folder in unique:
        if (folder / "body.npz").is_file():
            if db is not None and avatar_id:
                try:
                    row = db.avatar(avatar_id)
                    if row and Path(row["folder"]) != folder:
                        db.set_avatar_folder(avatar_id, str(folder))
                except Exception:
                    pass
            return folder
    raise ValueError(
        f"no avatar body found for {value!r} (body.npz missing in every known "
        f"folder: {', '.join(str(c) for c in unique)}) — rebuild the avatar "
        "with POST /api/avatars")


def heal_avatar_folders(db, root: Path | str) -> int:
    """Startup repair for avatar rows registered before the canonical-folder
    fix: point each row at `<root>/avatars/<avatar_id>` when the body lives
    there but the row's own folder lost it. Returns how many rows healed."""
    root = Path(root)
    healed = 0
    try:
        rows = db.conn.execute(
            "SELECT avatar_id, folder FROM avatars").fetchall()
    except Exception:
        return 0
    for row in rows:
        folder = Path(row["folder"])
        if (folder / "body.npz").is_file():
            continue
        canonical = root / "avatars" / row["avatar_id"]
        if (canonical / "body.npz").is_file():
            db.set_avatar_folder(row["avatar_id"], str(canonical))
            healed += 1
    return healed
