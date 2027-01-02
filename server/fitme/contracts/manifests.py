"""Artifact manifests: the handoff contract between pipeline stages (Phase 2).

Today producers and consumers meet in a shared folder and exchange files by
path convention. A manifest makes that explicit and verifiable: when a stage
finishes, it writes ``manifest.json`` into its output folder listing every
artifact (relative name, sha256, size, producer, schema version). Consumers
read the manifest instead of listing the directory, and `verify_manifest`
detects missing or changed files before a downstream stage trusts them.

The manifest never lists itself, and the walk bake ``cache/`` subtree is
excluded by default: it is mutable working state shared between the bake and
render phases, not a produced artifact (hashing hundreds of cache frames on
every job would also dwarf the job itself).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

MANIFEST_SCHEMA = "1.0"
MANIFEST_NAME = "manifest.json"
DEFAULT_EXCLUDE_DIRS = ("cache",)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ArtifactEntry(Strict):
    name: str  # path relative to the subject folder, posix separators
    sha256: str
    bytes: int
    producer: str | None = None
    schema_version: str | None = None  # the producer's contract version, when it has one


class ArtifactManifest(Strict):
    schema_version: str = MANIFEST_SCHEMA
    subject_type: str  # job | avatar | outfit | upload | misc
    subject_id: str
    producer: str
    created_at: float = Field(default_factory=time.time)
    artifacts: list[ArtifactEntry] = []
    # Canonical colour record (fitme.contracts.color) for garment/outfit
    # manifests: srgb_hex + cie_lab + the physical TCX/Coloro match, so
    # production never relies on the raw screen hex alone.
    color_spec: dict | None = None


def hash_file(path: Path) -> tuple[str, int]:
    h, total = hashlib.sha256(), 0
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
            total += len(chunk)
    return h.hexdigest(), total


def _safe_rel(folder: Path, path: Path) -> str | None:
    try:
        rel = path.resolve().relative_to(folder.resolve())
    except (ValueError, OSError):
        return None
    return rel.as_posix()


def write_manifest(folder, *, subject_type: str, subject_id: str, producer: str,
                   schema_version: str | None = None,
                   exclude_dirs: tuple[str, ...] = DEFAULT_EXCLUDE_DIRS,
                   extra_excludes: tuple[str, ...] = (),
                   color_spec: dict | None = None) -> ArtifactManifest:
    """Hash every regular file under `folder` and atomically write manifest.json.

    Symlinks are skipped (a manifest must describe bytes, not indirections) and
    top-level `exclude_dirs` subtrees are skipped entirely. Writing is atomic:
    a reader either sees the old manifest or the new one, never half of one.
    """
    folder = Path(folder)
    entries: list[ArtifactEntry] = []
    if folder.is_dir():
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()):
            rel = _safe_rel(folder, path)
            if rel is None or rel == MANIFEST_NAME or rel in extra_excludes:
                continue
            if rel.split("/", 1)[0] in exclude_dirs:
                continue
            sha, size = hash_file(path)
            entries.append(ArtifactEntry(name=rel, sha256=sha, bytes=size,
                                         producer=producer, schema_version=schema_version))
    manifest = ArtifactManifest(subject_type=subject_type, subject_id=str(subject_id),
                                producer=producer, artifacts=entries, color_spec=color_spec)
    tmp = folder / (MANIFEST_NAME + ".tmp")
    tmp.write_text(json.dumps(manifest.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, folder / MANIFEST_NAME)
    return manifest


def load_manifest(folder) -> ArtifactManifest | None:
    """The folder's manifest, or None when there is none. Invalid JSON raises."""
    path = Path(folder) / MANIFEST_NAME
    if not path.is_file():
        return None
    return ArtifactManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))


def verify_manifest(folder, manifest: ArtifactManifest | None = None) -> dict:
    """Re-hash the folder and report missing/changed artifacts against the manifest."""
    folder = Path(folder)
    manifest = manifest or load_manifest(folder)
    if manifest is None:
        return {"ok": False, "checked": 0, "missing": [], "changed": [],
                "error": "no manifest"}
    missing: list[str] = []
    changed: list[str] = []
    for entry in manifest.artifacts:
        rel = Path(entry.name)
        if rel.is_absolute() or ".." in rel.parts:
            changed.append(entry.name)
            continue
        path = folder / rel
        if not path.is_file() or path.is_symlink():
            missing.append(entry.name)
        elif path.stat().st_size != entry.bytes or hash_file(path)[0] != entry.sha256:
            changed.append(entry.name)
    return {"ok": not missing and not changed, "checked": len(manifest.artifacts),
            "missing": missing, "changed": changed}
