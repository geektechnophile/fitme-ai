"""Shared contracts (decomposition Phase 2): the versioned schemas every
component speaks, behind one lazy facade.

Canonical homes stay where they are (`fitme.job`, `fitme.garment.spec`,
`fitme.avatar`) — this package is the stable import surface for other
components, so they never depend on a producer's internals. Attributes are
resolved lazily: importing `fitme.contracts` pulls in nothing heavy, and
`fitme.contracts.manifests` (artifact handoff) is a plain submodule.
"""

from __future__ import annotations

__all__ = ["JOB_SCHEMA", "TEMPLATES", "Job", "split", "GarmentSpec", "Person",
           "ColorSpec", "PhysicalMatch", "normalize_color_spec", "match_color"]

_MAP = {
    "JOB_SCHEMA": ("fitme.job", "JOB_SCHEMA"),
    "TEMPLATES": ("fitme.job", "TEMPLATES"),
    "Job": ("fitme.job", "Job"),
    "split": ("fitme.job", "split"),
    "GarmentSpec": ("fitme.garment.spec", "GarmentSpec"),
    "Person": ("fitme.avatar", "Person"),
    "ColorSpec": ("fitme.contracts.color", "ColorSpec"),
    "PhysicalMatch": ("fitme.contracts.color", "PhysicalMatch"),
    "normalize_color_spec": ("fitme.contracts.color", "normalize_color_spec"),
    "match_color": ("fitme.contracts.color", "match_color"),
}


def __getattr__(name: str):
    if name in _MAP:
        module_name, attr = _MAP[name]
        import importlib

        return getattr(importlib.import_module(module_name), attr)
    raise AttributeError(f"module 'fitme.contracts' has no attribute {name!r}")


def __dir__():
    return sorted({*globals(), *_MAP})
