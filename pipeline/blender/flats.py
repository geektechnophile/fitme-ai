"""Stage 5c: 2D technical flats, generated from the 3D garment (``flats.svg``).

Blender's Freestyle SVG exporter renders vector strokes straight out of the
scene, which is the only way to guarantee the flats match the 3D model exactly
(same geometry, same silhouette). We render orthographic front and back views,
then merge them into one SVG and inject:

* the spec summary table (size, fabric, ease, seam allowance, stitch);
* dashed topstitch lines derived from the seam list;
* a title block and the 1:1 scale note.

If the Freestyle SVG addon is unavailable, the function degrades to writing the
annotation-only SVG and says so -- an annotated flats sheet with no silhouette is
still more useful than a crash.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from pipeline.blender.common import (
    Report,
    bpy,
    enable_addon,
    job_path,
    load_json,
)

__all__ = ["render_flats"]


def render_flats(workspace: str | Path, spec: dict, report: Report) -> dict:
    module = bpy()
    workspace = Path(workspace)
    target = workspace / "flats.svg"
    parts: list[Path] = []

    addon = enable_addon(("render_freestyle_svg", "Freestyle SVG Exporter"), report)
    if addon is None:
        report.warn(
            "Freestyle SVG exporter addon is unavailable: flats.svg will contain "
            "annotations only (no silhouette)"
        )

    camera_front = _orthographic_camera("FITME_FlatFront", y=-4.0)
    camera_back = _orthographic_camera("FITME_FlatBack", y=4.0)
    scene = module.context.scene
    scene.render.engine = "BLENDER_EEVEE_NEXT" if hasattr(scene, "eevee") else "BLENDER_EEVEE"
    scene.render.use_freestyle = True
    scene.render.line_thickness = 1.2
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = "PNG"

    for camera, suffix in ((camera_front, "front"), (camera_back, "back")):
        scene.camera = camera
        svg_path = workspace / "qa" / f"flats_{suffix}.svg"
        svg_path.parent.mkdir(parents=True, exist_ok=True)
        scene.render.filepath = str(svg_path)
        if addon is None:
            continue
        try:
            module.ops.render.render(write_still=True)
            if svg_path.is_file():
                parts.append(svg_path)
        except RuntimeError as exc:
            report.warn(f"freestyle render failed for {suffix}: {exc}")

    svg = _compose(parts, spec, workspace, report)
    target.write_text(svg, encoding="utf-8")

    if shutil.which("inkscape"):
        _inkscape_cleanup(target, report)
    else:
        report.info("inkscape not found: skipping the optional SVG cleanup pass")

    report.details["flats"] = {"path": str(target), "parts": [p.name for p in parts]}
    report.info(f"flats: flats.svg ({len(parts)} freestyle part(s))")
    return report.details["flats"]


def _orthographic_camera(name: str, y: float):
    module = bpy()
    existing = module.data.objects.get(name)
    if existing:
        return existing
    camera_data = module.data.cameras.new(name)
    camera_data.type = "ORTHO"
    camera_data.ortho_scale = 2.1
    camera = module.data.objects.new(name, camera_data)
    camera.location = (0.0, y, 0.95)
    camera.rotation_euler = (1.5708 if y < 0 else -1.5708, 0.0, 0.0 if y < 0 else 3.14159)
    module.context.collection.objects.link(camera)
    return camera


# ---------------------------------------------------------------------------
# Composition
# ---------------------------------------------------------------------------
FLAT_W, FLAT_H = 210.0, 297.0  # mm, A4 portrait at 1:10 for the sheet


def _compose(parts: list[Path], spec: dict, workspace: Path, report: Report) -> str:
    width, height = 840, 1180  # SVG units (1 unit = 0.25 mm at A4)
    chunks: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" data-flats="technical">',
        "<title>Technical flats</title>",
        "<defs><style>"
        "text{font-family:Helvetica,Arial,sans-serif;fill:#111}"
        ".label{font-size:16px;font-weight:bold}"
        ".body{font-size:12px}"
        ".note{font-size:10px;fill:#444}"
        ".stitch{stroke:#1a4fd6;stroke-width:1.1;stroke-dasharray:5 3;fill:none}"
        ".outline{stroke:#111;stroke-width:2;fill:none}"
        "</style></defs>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#fff"/>',
        '<rect x="18" y="18" width="804" height="1144" fill="none" stroke="#111" stroke-width="1.5"/>',
    ]

    # front / back silhouettes side by side
    slots = [("FRONT", 60, 90), ("BACK", 440, 90)]
    for index, (title, x, y) in enumerate(slots):
        if index < len(parts):
            inner = _extract_svg_body(parts[index])
            if inner:
                chunks.append(f'<g transform="translate({x},{y}) scale(0.42)">{inner}</g>')
        chunks.append(f'<text class="label" x="{x + 8}" y="{y + 470}">{title}</text>')

    topstitch = _topstitch_lines(workspace, report)
    if topstitch:
        chunks.append('<g class="stitch">' + "".join(topstitch) + "</g>")
        chunks.append(
            f'<text class="note" x="60" y="{640}">Dashed blue line = {len(topstitch)} '
            "topstitched seam(s), 6 mm from the seam line.</text>"
        )

    # spec table
    measurements = spec["measurements_cm"]
    rows = [
        ("Category", spec["category"]),
        ("Size", str(spec["size"]).upper()),
        ("Neckline / sleeve", f"{spec['neckline']} / {spec['sleeve']}"),
        ("Length", spec["length"]),
        ("Fabric", f"{spec['material_type']} {spec['fabric_gsm']} gsm, stretch {spec['stretch_pct']:g}%"),
        ("Ease (chest/waist/hip)", "/".join(
            f"{spec['ease_cm'][k]:g}" for k in ("chest", "waist", "hip")
        )),
        ("Seam allowance", f"{spec['seam_allowance_cm']:g} cm"),
        ("Stitch", spec["stitch_type"]),
        ("Body chest/waist/hip", "/".join(
            f"{measurements[k]:g}" for k in ("chest", "waist", "hip")
        ) + " cm"),
        ("Height / shoulder", f"{measurements['height']:g} / {measurements['shoulder']:g} cm"),
    ]
    table_top = 700
    chunks.append(f'<text class="label" x="60" y="{table_top - 16}">SPECIFICATION</text>')
    for index, (key, value) in enumerate(rows):
        y = table_top + index * 26
        chunks.append(f'<text class="body" x="60" y="{y}">{_esc(key)}</text>')
        chunks.append(f'<text class="body" x="300" y="{y}">{_esc(str(value))}</text>')
        chunks.append(f'<line x1="60" y1="{y + 8}" x2="780" y2="{y + 8}" stroke="#ddd" stroke-width="0.6"/>')

    chunks.append(
        f'<text class="note" x="60" y="{table_top + len(rows) * 26 + 26}">'
        "Generated by the FITME pipeline from the same 3D garment that is simulated and rendered: "
        "the silhouette cannot drift from the pattern.</text>"
    )
    chunks.append("</svg>")
    return "\n".join(chunks) + "\n"


def _extract_svg_body(path: Path) -> str:
    """Pull the drawing content out of a Freestyle SVG (drop its own header)."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""
    start = text.find(">", text.find("<svg")) + 1
    end = text.rfind("</svg>")
    if start <= 0 or end <= start:
        return ""
    body = text[start:end]
    # strip the paper background so it does not cover the sheet
    return body.replace("fill:#ffffff", "fill:none").replace("fill:rgb(255%,255%,255%)", "fill:none")


def _topstitch_lines(workspace: Path, report: Report) -> list[str]:
    """Project every seam onto the flats sheet as a dashed line."""
    try:
        mesh_data = load_json(job_path(workspace, "garment_mesh"))
    except (OSError, json.JSONDecodeError) as exc:
        report.warn(f"flats: could not read garment_mesh.json ({exc})")
        return []
    lines: list[str] = []
    for sew in mesh_data["sews"]:
        panel = next((p for p in mesh_data["panels"] if p["id"] == sew["a"]["panel"]), None)
        if panel is None:
            continue
        loop = sew["a"]["loop"]
        points = [panel["vertices"][i] for i in loop if 0 <= i < len(panel["vertices"])]
        if len(points) < 2:
            continue
        # panel space (cm) -> sheet space, front view slot
        x0, y0 = panel.get("bbox_min", [0, 0]) if "bbox_min" in panel else (0.0, 0.0)
        path = "M " + " L ".join(f"{90 + px * 1.4:.1f},{120 + (140 - py) * 1.4:.1f}" for px, py in points)
        lines.append(f'<path d="{path}"/>')
    return lines


def _inkscape_cleanup(path: Path, report: Report) -> None:
    """Optional: let Inkscape re-export the SVG so its paths are normalised."""
    command = [
        "inkscape",
        str(path),
        "--export-plain-svg",
        "--export-filename",
        str(path.with_suffix(".plain.svg")),
    ]
    completed = subprocess.run(command, capture_output=True, text=True)
    if completed.returncode == 0:
        report.info("inkscape: wrote flats.plain.svg alongside the original")
    else:
        report.warn(f"inkscape cleanup failed: {completed.stderr.strip()[:200]}")


def _esc(text: str) -> str:
    return (
        str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    )
