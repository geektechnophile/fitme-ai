"""Deterministic stand-in for SwiftTailor.

Same two stages, same artifacts, no weights and no GPU:

* `pattern()` writes a sewing-pattern specification in **SwiftTailor's own JSON
  schema** (`pattern.panels` / `pattern.stitches` / `properties.units_in_meter`),
  built from the body chart and the garment family.
* `sewer()` turns that spec into a garment mesh (`.obj`) plus a geometry image
  in UV space (`.gim.png`), the same pair of deliverables GarmentSewer emits.

It exists for three reasons: the app has to be demoable on a machine with no
CUDA, the test suite must exercise the agents without a 2B-parameter model, and
every renderer, validator and exporter then has real data to chew on. It is
labelled `mock` everywhere — in the API, in the log, and in the artifact
manifest — so it can never be mistaken for a model result.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .base import MeshOutput, PatternOutput, TimedStage

SPEC_PROPERTIES = {
    "curvature_coords": "relative",
    "normalize_panel_translation": False,
    "normalized_edge_loops": True,
    "units_in_meter": 100,
}

FAMILY_WORDS = {
    "skirt": ("skirt", "kilt", "petticoat", "sarong"),
    "bottom": ("trouser", "pant", "jean", "short", "chino", "cargo",
               "legging", "culotte", "bermuda", "jogger", "salopette"),
    "dress": ("dress", "gown", "robe", "kaftan", "caftan", "kaftan", "jumpsuit",
              "overall", "dungaree", "romper", "abaya", "kimono", "kaftan"),
    "inner": ("bra", "bralette", "brief", "underwear", "camisole", "slip",
              "lingerie", "corset", "basque", "tanga", "thong", "boyleg"),
    "top": ("shirt", "tee", "t-shirt", "blouse", "hoodie", "sweater", "jumper",
            "blazer", "jacket", "coat", "parka", "vest", "cardigan", "tunic",
            "polo", "pullover", "trench", "parka", "anorak", "gilet"),
}


def family_of(garment: str) -> str:
    name = garment.lower()
    for family, words in FAMILY_WORDS.items():
        if any(word in name for word in words):
            return family
    return "top"


# --------------------------------------------------------------------------
# sewing pattern
# --------------------------------------------------------------------------
@dataclass
class Panel:
    name: str
    points: list[tuple[float, float]]
    translation: tuple[float, float, float] = (0.0, 0.0, 0.0)

    def as_spec(self) -> dict[str, Any]:
        vertices = [[round(x, 2), round(y, 2)] for x, y in self.points]
        edges = []
        count = len(vertices)
        for i in range(count):
            # GarmentCode's own shape: flat index pairs, the last edge closing to 0
            edges.append({"endpoints": [i, (i + 1) % count]})
        return {
            "translation": [round(v, 2) for v in self.translation],
            "rotation": [0, 0, 0],
            "vertices": vertices,
            "edges": edges,
        }

    @property
    def area(self) -> float:
        pts = self.points
        return abs(sum(pts[i][0] * pts[(i + 1) % len(pts)][1]
                       - pts[(i + 1) % len(pts)][0] * pts[i][1]
                       for i in range(len(pts)))) / 2.0


def _rounded(width: float, height: float, neck: float = 0.0, hem_flare: float = 0.0,
             steps: int = 8) -> list[tuple[float, float]]:
    """A panel outline: square shoulders, a scooped neckline, optional flare."""
    half = width / 2.0
    pts: list[tuple[float, float]] = [(0.0, height)]
    # neckline scooped by `neck` cm over the middle third of the top edge
    for i in range(1, steps):
        frac = i / steps
        x = width * frac
        dip = neck * math.sin(math.pi * frac)
        pts.append((x, height - dip))
    pts.append((width, height))
    pts.append((width + hem_flare, 0.0))
    pts.append((-hem_flare, 0.0))
    return pts


def build_spec(garment: str, measurements: dict[str, float], size: str,
               max_panels: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compose the sewing pattern for one family from the body chart."""
    family = family_of(garment)
    chest = measurements.get("chest", 88.0)
    waist = measurements.get("waist", 70.0)
    hip = measurements.get("hip", 96.0)
    torso = measurements.get("torso", 60.0)
    arm = measurements.get("arm", 58.0)
    inseam = measurements.get("inseam", 76.0)
    ease = 4.0

    panels: list[Panel] = []
    stitches: list[list[dict[str, Any]]] = []

    if family == "top":
        body_w = chest / 2.0 + ease
        panels.append(Panel("front", _rounded(body_w, torso, neck=9.0), (0, 0, 0)))
        panels.append(Panel("back", _rounded(body_w, torso, neck=3.0), (0, 0, chest + 8)))
        sleeve_w = max(12.0, chest / 5.0 + 6.0)
        panels.append(Panel("sleeve_l", _rounded(sleeve_w, arm, hem_flare=1.5),
                            (-body_w / 2 - sleeve_w - 6, 0, 0)))
        panels.append(Panel("sleeve_r", _rounded(sleeve_w, arm, hem_flare=1.5),
                            (body_w / 2 + 6, 0, 0)))
        stitches.append([{"panel": "front", "edge": 1}, {"panel": "back", "edge": 1}])
        stitches.append([{"panel": "front", "edge": 3}, {"panel": "back", "edge": 3}])
        stitches.append([{"panel": "front", "edge": len(panels[0].points) - 2},
                         {"panel": "sleeve_l", "edge": 0}])
        stitches.append([{"panel": "back", "edge": len(panels[1].points) - 2},
                         {"panel": "sleeve_r", "edge": 0}])

    elif family == "skirt":
        waist_w = waist / 2.0 + ease
        length = inseam * 0.66
        panels.append(Panel("front", _rounded(waist_w, length, hem_flare=18.0), (0, 0, 0)))
        panels.append(Panel("back", _rounded(waist_w, length, hem_flare=18.0), (0, 0, hip + 10)))
        panels.append(Panel("waistband", _rounded(waist + ease, 5.0), (0, length + 4, 0)))
        stitches.append([{"panel": "front", "edge": 1}, {"panel": "back", "edge": 1}])
        stitches.append([{"panel": "front", "edge": 3}, {"panel": "back", "edge": 3}])
        stitches.append([{"panel": "front", "edge": 0}, {"panel": "waistband", "edge": 0}])

    elif family == "bottom":
        leg_w = hip / 4.0 + ease
        length = inseam
        panels.append(Panel("front", _rounded(leg_w, length, hem_flare=2.0), (0, 0, 0)))
        panels.append(Panel("back", _rounded(leg_w, length, hem_flare=2.5), (0, 0, hip + 10)))
        panels.append(Panel("waistband", _rounded(waist + ease, 8.0), (0, length + 4, 0)))
        stitches.append([{"panel": "front", "edge": 1}, {"panel": "back", "edge": 1}])
        stitches.append([{"panel": "front", "edge": len(panels[0].points) - 1},
                         {"panel": "waistband", "edge": 0}])

    elif family == "dress":
        body_w = chest / 2.0 + ease
        panels.append(Panel("front", _rounded(body_w, torso + 40, neck=10.0, hem_flare=14.0),
                            (0, 0, 0)))
        panels.append(Panel("back", _rounded(body_w, torso + 40, neck=4.0, hem_flare=14.0),
                            (0, 0, chest + 10)))
        panels.append(Panel("belt", _rounded(waist + ease, 6.0), (0, torso / 2, 0)))
        stitches.append([{"panel": "front", "edge": 1}, {"panel": "back", "edge": 1}])
        stitches.append([{"panel": "front", "edge": 3}, {"panel": "back", "edge": 3}])

    else:  # inner
        panels.append(Panel("front", _rounded(chest / 4.0 + 2, 18.0, neck=6.0), (0, 0, 0)))
        panels.append(Panel("back", _rounded(chest / 4.0 + 2, 16.0, neck=2.0), (0, 0, 30)))
        panels.append(Panel("band", _rounded(chest / 2.0, 6.0), (0, 20, 0)))
        stitches.append([{"panel": "front", "edge": 1}, {"panel": "back", "edge": 1}])
        stitches.append([{"panel": "band", "edge": 0}, {"panel": "front", "edge": 0}])

    panels = panels[: max(1, max_panels)]
    spec = {
        "pattern": {
            "panels": {p.name: p.as_spec() for p in panels},
            "stitches": stitches,
        },
        "parameters": {"size": size, "garment": garment, "family": family},
        "parameter_order": ["size", "garment", "family"],
        "properties": dict(SPEC_PROPERTIES),
    }
    geometry = {
        "family": family,
        "panels": len(panels),
        "stitches": len(stitches),
        "area_cm2": round(sum(p.area for p in panels), 1),
        "bbox_cm": [round(max(x for p in panels for x, _ in p.points), 1),
                    round(max(y for p in panels for _, y in p.points), 1)],
    }
    return spec, geometry


# --------------------------------------------------------------------------
# mesh + geometry image
# --------------------------------------------------------------------------
def _tube(levels: list[tuple[float, float, float, float]], segments: int,
          tilt: float = 0.0) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    """A tube through elliptical rings.

    `levels` is (circumference, y, x_centre, z_centre). `tilt` pushes the ring
    centre outwards as it goes down, which is how a sleeve or a leg hangs in a
    relaxed A-pose. Tubes never bridge to each other: a garment made of separate
    surfaces reads cleanly in the ink renderer, while a twisted bridge turns into
    a big X across the chest.
    """
    theta = np.linspace(0.0, 2 * math.pi, segments, endpoint=False)
    verts: list[np.ndarray] = []
    y_top = levels[0][1]
    for circumference, y, cx, cz in levels:
        radius = circumference / (2 * math.pi) * 1.15
        drift = tilt * (y_top - y)
        ring = np.stack([
            cx + drift + radius * np.cos(theta),
            np.full_like(theta, y),
            cz + radius * 0.66 * np.sin(theta),
        ], axis=1)
        verts.append(ring)

    faces: list[tuple[int, ...]] = []
    for k in range(len(verts) - 1):
        a, b = k * segments, (k + 1) * segments
        for i in range(segments):
            j = (i + 1) % segments
            faces.append((a + i, a + j, b + j, b + i))
    return np.concatenate(verts, axis=0), faces


def build_mesh(garment: str, measurements: dict[str, float],
               segments: int = 32) -> tuple[np.ndarray, list[tuple[int, ...]]]:
    """A garment silhouette assembled from tubes: torso, sleeves, legs, skirt."""
    family = family_of(garment)
    chest = measurements.get("chest", 88.0)
    waist = measurements.get("waist", 70.0)
    hip = measurements.get("hip", 96.0)
    torso = measurements.get("torso", 60.0)
    arm = measurements.get("arm", 58.0)
    inseam = measurements.get("inseam", 76.0)
    ease = 4.0

    parts: list[np.ndarray] = []
    faces: list[tuple[int, ...]] = []
    cursor = 0

    def add(levels, tilt=0.0):
        nonlocal cursor
        verts, local = _tube(levels, segments, tilt=tilt)
        parts.append(verts)
        faces.extend(tuple(i + cursor for i in face) for face in local)
        cursor += len(verts)

    if family == "skirt":
        length = inseam * 0.66
        add([(hip * 1.55, 0.0, 0.0, 0.0),
             (waist * 1.35, length * 0.45, 0.0, 0.0),
             (waist * 1.06, length * 0.92, 0.0, 0.0),
             (waist * 1.02, length, 0.0, 0.0)])

    elif family == "bottom":
        leg_top = inseam * 0.55
        half = hip / 8.0
        add([(hip * 0.98, inseam, 0.0, 0.0),
             (waist * 1.02, leg_top, 0.0, 0.0),
             (waist * 1.04, leg_top * 0.9, 0.0, 0.0)])
        for sign in (-1, 1):
            add([(hip / 1.9, leg_top * 0.95, sign * half * 0.35, 0.0),
                 (hip / 2.6, inseam * 0.35, sign * half, 0.0),
                 (hip / 2.9, 0.0, sign * half * 1.15, 0.0)], tilt=0.0)

    elif family == "dress":
        height = torso + 46
        add([(hip * 1.5, 0.0, 0.0, 0.0),
             (waist * 1.3, height * 0.35, 0.0, 0.0),
             (waist * 1.05, height * 0.62, 0.0, 0.0),
             (chest * 1.02, height * 0.86, 0.0, 0.0),
             (chest * 0.92, height, 0.0, 0.0)])

    elif family == "inner":
        add([(waist * 1.05, 0.0, 0.0, 0.0),
             (chest * 0.94, 12.0, 0.0, 0.0),
             (chest * 0.88, 20.0, 0.0, 0.0)])

    else:  # top
        height = torso
        add([(hip * 0.98, 0.0, 0.0, 0.0),
             (waist * 1.04, height * 0.45, 0.0, 0.0),
             (chest * 1.06, height * 0.82, 0.0, 0.0),
             (chest * 0.94, height, 0.0, 0.0)])
        shoulder = height * 0.9
        for sign in (-1, 1):
            add([(chest * 0.55, shoulder, sign * chest * 0.19, 0.0),
                 (arm * 0.42, shoulder - arm * 0.55, sign * (chest * 0.19 + arm * 0.22), 0.0),
                 (arm * 0.34, shoulder - arm * 0.92, sign * (chest * 0.19 + arm * 0.44), 0.0)],
                tilt=0.0)

    return np.concatenate(parts, axis=0), faces


def write_obj(vertices: np.ndarray, faces: np.ndarray, path: Path, name: str) -> None:
    lines = [f"# fitme-studio · {name} · mock engine", f"o {name}"]
    for x, y, z in vertices:
        lines.append(f"v {x:.3f} {y:.3f} {z:.3f}")
    for face in faces:
        lines.append("f " + " ".join(str(int(i) + 1) for i in face))
    path.write_text("\n".join(lines) + "\n")


def geometry_image(vertices: np.ndarray, size: int = 256) -> np.ndarray:
    """A UV-space position map in SwiftTailor's spirit (RGB = xyz, 8 bit).

    The real GIM comes out of GarmentSewer's DPT head; this one is a direct
    resampling of the mock surface, which is enough for the viewer, the PNG
    encoder and the QA agent to be exercised end to end.
    """
    grid = np.zeros((size, size, 3), dtype=np.uint8)
    lo = vertices.min(axis=0)
    hi = vertices.max(axis=0)
    span = np.where((hi - lo) == 0, 1.0, hi - lo)
    norm = (vertices - lo) / span
    # order vertices by angle so the unwrap reads left→right, height bottom→top
    angle = np.arctan2(vertices[:, 2], vertices[:, 0])
    order = np.argsort(angle)
    cols = np.linspace(0, size - 1, len(order)).astype(int)
    grid[0, :] = 0
    for col, index in zip(cols, order):
        point = norm[index]
        y0 = int(norm[index, 1] * (size - 1))
        shade = (point * 255).astype(np.uint8)
        grid[:, col] = shade
        grid[max(0, y0 - 1):min(size, y0 + 2), col] = 255
    return grid


# --------------------------------------------------------------------------
class MockEngine:
    name = "mock"

    def ready(self) -> tuple[bool, str]:
        return True, "deterministic stand-in — set SWIFTTAILOR_ROOT and weights for the real model"

    def pattern(self, *, prompt: str, negative: str, measurements: dict[str, float],
                max_panels: int, out_dir: Path, hint: str = "",
                garment: str = "", size: str = "M") -> PatternOutput:
        stage = TimedStage()
        out_dir.mkdir(parents=True, exist_ok=True)
        garment = garment or (prompt.split(",")[0].replace("a ", "", 1) if prompt else "garment")
        spec, geometry = build_spec(garment, measurements, size, max_panels)
        path = out_dir / "pattern_specification.json"
        path.write_text(json.dumps(spec, indent=1))
        log = (f"[mock.pattern] {geometry['family']} · {geometry['panels']} panels · "
               f"{geometry['stitches']} seams · {geometry['area_cm2']:.0f} cm²")
        if hint:
            log += f"\n[mock.pattern] repaired after: {hint}"
        return PatternOutput(path=path, seconds=stage.seconds, log=log,
                             metrics=geometry, spec=spec,
                             command={"stage": "pattern", "exit": 0,
                                      "seconds": stage.seconds,
                                      "note": "mock engine · no subprocess was run"})

    def sewer(self, *, spec_path: Path, out_dir: Path, hint: str = "") -> MeshOutput:
        stage = TimedStage()
        out_dir.mkdir(parents=True, exist_ok=True)
        spec = json.loads(Path(spec_path).read_text())
        params = spec.get("parameters", {})
        garment = str(params.get("garment", "garment"))
        family = str(params.get("family", family_of(garment)))
        from .. import measure

        audience = "women"
        measurements = measure.chart(audience, str(params.get("size", "M")))
        vertices, faces = build_mesh(garment, measurements)
        obj_path = out_dir / "garment.obj"
        write_obj(vertices, faces, obj_path, f"{garment}-{params.get('size', 'M')}")

        from ..settings import settings
        gim = geometry_image(vertices, size=settings.gim_size)
        gim_path = out_dir / "garment.gim.png"
        from PIL import Image
        Image.fromarray(gim, mode="RGB").save(gim_path)

        metrics = {
            "family": family,
            "vertices": int(len(vertices)),
            "faces": int(len(faces)),
            "height_cm": round(float(vertices[:, 1].max() - vertices[:, 1].min()), 1),
            "width_cm": round(float(vertices[:, 0].max() - vertices[:, 0].min()), 1),
            "gim": [int(gim.shape[1]), int(gim.shape[0])],
        }
        log = (f"[mock.sewer] {family} · {metrics['vertices']} v / {metrics['faces']} f · "
               f"{metrics['height_cm']:.0f} cm tall · GIM {metrics['gim'][0]}²")
        if hint:
            log += f"\n[mock.sewer] reran after: {hint}"
        return MeshOutput(path=obj_path, seconds=stage.seconds, log=log, metrics=metrics,
                          geometry={"gim": str(gim_path), **metrics},
                          command={"stage": "sewer", "exit": 0,
                                   "seconds": stage.seconds,
                                   "note": "mock engine · no subprocess was run"})
