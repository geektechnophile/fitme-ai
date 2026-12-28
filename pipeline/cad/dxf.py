"""ASTM/AAMA-style DXF export with strict layer separation.

Layers (fixed by the data contract, because downstream tools -- Seamly2D,
Valentina, Optitex, Lectra -- look for these numbers):

===== ============= =========================================================
Layer Meaning       Contents
===== ============= =========================================================
``1``  Cut line      boundary *including* seam allowance (what the knife cuts)
``8``  Sew line      raw panel outline (the seam the needle follows)
``4``  Notches       notch ticks crossing the sew line, quarter/mid points
``7``  Grainline     double-arrow grain direction
``11`` Annotation    panel name, cut count, size, seam allowance, stitch type
===== ============= =========================================================

Coordinates are centimetres, Y up; ``$INSUNITS`` is set to 4 (centimetres) so a
CAD package opens the file at 1:1 without scaling.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from pipeline.cad.panels import PanelGeometry

__all__ = ["LAYERS", "DxfExportError", "export_dxf", "read_back_summary"]

Point = tuple[float, float]

LAYERS: dict[str, tuple[int, str, str]] = {
    # name: (ACI colour, line type, description)
    "1": (1, "CONTINUOUS", "CUT LINE - boundary incl. seam allowance"),
    "8": (5, "DASHED", "SEW LINE - raw panel outline"),
    "4": (3, "CONTINUOUS", "NOTCHES"),
    "7": (2, "CONTINUOUS", "GRAINLINE"),
    "11": (7, "CONTINUOUS", "ANNOTATION - labels, title block"),
}


class DxfExportError(RuntimeError):
    pass


@dataclass
class DxfSummary:
    path: Path
    entities: dict[str, int]
    layers: list[str]
    sheet_cm: tuple[float, float]

    def as_dict(self) -> dict:
        return {
            "path": str(self.path),
            "entities_by_layer": self.entities,
            "layers": self.layers,
            "sheet_cm": [round(self.sheet_cm[0], 2), round(self.sheet_cm[1], 2)],
        }


def export_dxf(
    path: str | Path,
    panels: Sequence[PanelGeometry],
    title: dict,
    sheet_cm: tuple[float, float] | None = None,
) -> DxfSummary:
    """Write ``pattern_aama.dxf``. Panels must already be laid out (non-overlapping)."""
    try:
        import ezdxf
        from ezdxf.enums import TextEntityAlignment
    except ModuleNotFoundError as exc:  # pragma: no cover - environment guard
        raise DxfExportError(
            "ezdxf is required for DXF export: pip install '.[cad]'"
        ) from exc

    if not panels:
        raise DxfExportError("no panels to export")

    doc = ezdxf.new("R2000", setup=True)
    doc.header["$INSUNITS"] = 4  # centimetres
    doc.header["$MEASUREMENT"] = 1  # metric
    doc.header["$LUNITS"] = 2  # decimal
    doc.header["$LUPREC"] = 4
    doc.header["$AUNITS"] = 0
    doc.header["$TEXTSIZE"] = 0.6

    for name, (colour, linetype, description) in LAYERS.items():
        if linetype not in doc.linetypes:
            linetype = "CONTINUOUS"
        layer = doc.layers.add(name, color=colour, linetype=linetype)
        layer.description = description

    for key, value in (
        ("FITME_JOB", str(title.get("job_id", ""))),
        ("FITME_SPEC_HASH", str(title.get("spec_hash", ""))),
        ("FITME_SIZE", str(title.get("size", ""))),
        ("FITME_SA_CM", str(title.get("seam_allowance_cm", ""))),
        ("FITME_STITCH", str(title.get("stitch_type", ""))),
    ):
        try:
            doc.header.custom_vars.append(key, value[:250])
        except Exception:  # pragma: no cover - ezdxf version drift
            pass

    msp = doc.modelspace()
    counts: dict[str, int] = {name: 0 for name in LAYERS}

    def polyline(points: Sequence[Point], layer: str, closed: bool = False) -> None:
        if len(points) < 2:
            return
        msp.add_lwpolyline(
            [(x, y) for x, y in points],
            close=closed,
            dxfattribs={"layer": layer},
        )
        counts[layer] += 1

    def segment(a: Point, b: Point, layer: str) -> None:
        msp.add_line((a[0], a[1]), (b[0], b[1]), dxfattribs={"layer": layer})
        counts[layer] += 1

    def text(value: str, at: Point, height: float, align) -> None:
        entity = msp.add_text(value, height=height, dxfattribs={"layer": "11"})
        entity.set_placement((at[0], at[1]), align=align)
        counts["11"] += 1

    for panel in panels:
        polyline(panel.cut_line, "1", closed=True)
        polyline(panel.sew_line, "8", closed=True)
        for a, b in panel.notches:
            segment(a, b, "4")
        for a, b in panel.grain:
            segment(a, b, "7")
        for label in panel.labels:
            text(label.text, label.at, label.height_cm, TextEntityAlignment.MIDDLE_CENTER)

    # ---- title block ---------------------------------------------------
    width, height = sheet_cm or _sheet_from_panels(panels, padding=12.0)
    frame = [(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)]
    polyline(frame, "11", closed=True)
    block_top = height
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"{title.get('title', 'FITME PATTERN')}  |  JOB {title.get('job_id', '-')}",
        f"1:1  |  UNITS cm  |  SIZE {str(title.get('size', '?')).upper()}  |  "
        f"SA {title.get('seam_allowance_cm', '?')} cm  |  "
        f"{str(title.get('stitch_type', '?')).upper()}",
        f"SPEC {title.get('spec_hash', '-')}  |  {stamp}  |  "
        f"{len(panels)} panel(s)  |  {title.get('notes', '')}".rstrip(" |"),
    ]
    for index, line in enumerate(lines):
        text(line, (2.0, block_top - 1.5 - index * 1.1), 0.55, TextEntityAlignment.LEFT)

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(target)

    entity_counts = {name: count for name, count in counts.items() if count}
    return DxfSummary(
        path=target,
        entities=entity_counts,
        layers=sorted(LAYERS),
        sheet_cm=(width, height),
    )


def _sheet_from_panels(panels: Iterable[PanelGeometry], padding: float) -> tuple[float, float]:
    boxes = [panel.bbox for panel in panels]
    x_max = max(b[2] for b in boxes) + padding
    y_max = max(b[3] for b in boxes) + padding
    return (max(x_max, 30.0), max(y_max, 30.0))


def read_back_summary(path: str | Path) -> dict:
    """Reopen the DXF and count entities per layer (used by the tests and report)."""
    import ezdxf

    doc = ezdxf.readfile(str(path))
    msp = doc.modelspace()
    per_layer: dict[str, int] = {}
    kinds: dict[str, int] = {}
    for entity in msp:
        layer = entity.dxf.layer
        per_layer[layer] = per_layer.get(layer, 0) + 1
        kinds[entity.dxftype()] = kinds.get(entity.dxftype(), 0) + 1
    return {
        "entities_by_layer": dict(sorted(per_layer.items())),
        "entities_by_type": dict(sorted(kinds.items())),
        "layers_declared": sorted(layer.dxf.name for layer in doc.layers),
        "insunits": doc.header.get("$INSUNITS"),
    }
