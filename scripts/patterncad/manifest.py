#!/usr/bin/env python3
"""Manifest + sheet bookkeeping shared by the builders and the dev server.

Every sheet writes a ``<stem>.meta.json`` sidecar next to its SVG/DXF. This
module aggregates those sidecars into ``patterns/manifest.json`` (what the
viewer UI reads) and can remove a sheet again.
"""
import glob
import json
import os
import time

SHEET_EXTENSIONS = (".svg", ".dxf", ".meta.json")


def collect(out_dir):
    """Read every *.meta.json in *out_dir* into one manifest dict."""
    records = []
    for path in sorted(glob.glob(os.path.join(out_dir, "*.meta.json"))):
        try:
            with open(path) as fh:
                records.append(json.load(fh))
        except (OSError, ValueError):
            continue
    records.sort(key=lambda r: r.get("stem", ""))
    return {
        "generated": time.strftime("%Y-%m-%d", time.gmtime()),
        "sheet_count": len(records),
        "piece_count": sum(len(r.get("pieces", [])) for r in records),
        "sheets": records,
    }


def write(out_dir):
    """Aggregate the sidecars and write patterns/manifest.json. -> (path, data)"""
    manifest = collect(out_dir)
    path = os.path.join(out_dir, "manifest.json")
    with open(path, "w") as fh:
        json.dump(manifest, fh, indent=2)
    return path, manifest


def delete_all(out_dir):
    """Remove every generated sheet (svg + dxf + metadata). -> removed names.

    UI assets in the same folder (index.html, app.css, app.js, manifest.json)
    are untouched — only the sheet extensions are cleared.
    """
    removed = []
    for path in sorted(glob.glob(os.path.join(out_dir, "*.meta.json"))):
        stem = os.path.basename(path)[:-len(".meta.json")]
        try:
            removed += delete_sheet(out_dir, stem)
        except ValueError:
            continue
    for ext in (".svg", ".dxf"):                     # strays without a sidecar
        for path in glob.glob(os.path.join(out_dir, "*" + ext)):
            os.remove(path)
            removed.append(os.path.basename(path))
    return removed


def delete_sheet(out_dir, stem):
    """Remove one sheet's SVG, DXF and metadata. -> list of removed filenames.

    *stem* is validated here as a bare filename so a request can never escape
    the patterns directory.
    """
    stem = os.path.basename(str(stem or "").strip())
    if not stem or stem in (".", "..") or "/" in stem or "\\" in stem:
        raise ValueError("invalid sheet id")
    removed = []
    for ext in SHEET_EXTENSIONS:
        path = os.path.join(out_dir, stem + ext)
        if os.path.isfile(path):
            os.remove(path)
            removed.append(os.path.basename(path))
    return removed
