"""
Node 3 — Technical Flat SVG Renderer
====================================

Layer graph -> orthographic vector flats.

Stroke hierarchy (as specified for the tech pack):

    silhouette / structural seam   solid   1.4 / 1.1 px
    topstitching                   dashed  0.7 px, offset from the seam
    hardware, rivets, bar tacks    explicit vector glyphs
    type                           manifest metadata only — never hardcoded

All geometry is in the pattern's millimetres; the viewport is padded, not
scaled, so every sub-component keeps its drafted proportion.
"""
from __future__ import annotations

PAD = 46.0
CAP = 132.0
MIN_W = 780.0

STYLE = """
.sil{fill:#ffffff;stroke:#0d1117;stroke-width:1.45;stroke-linejoin:round}
.seam{fill:none;stroke:#0d1117;stroke-width:1.1;stroke-linejoin:round;
      stroke-linecap:round}
.sleeve{fill:#ffffff;stroke:#0d1117;stroke-width:1.35;stroke-linejoin:round}
.stitch{fill:none;stroke:#0d1117;stroke-width:0.7;stroke-dasharray:7 4;
        stroke-linecap:round}
.st{fill:none;stroke:#0d1117;stroke-width:0.7;stroke-dasharray:7 4}
.t{fill:none;stroke:#0d1117;stroke-width:0.9;stroke-linecap:round;
   stroke-linejoin:round}
.o{fill:#ffffff;stroke:#0d1117;stroke-width:1.45;stroke-linejoin:round}
.cf{fill:none;stroke:#0d1117;stroke-width:1.0;stroke-dasharray:12 5}
.btn,.hardware{fill:#ffffff;stroke:#0d1117;stroke-width:1.1}
.rivet{fill:#0d1117;stroke:#0d1117;stroke-width:0.8}
.bartack{stroke:#0d1117;stroke-width:2.4;stroke-linecap:round}
.title{fill:#0d1117;font:700 7.2px ui-monospace,Menlo,'DejaVu Sans Mono',monospace;
       letter-spacing:.18em;text-transform:uppercase}
.sub{fill:#5b6472;font:500 5.4px ui-monospace,Menlo,'DejaVu Sans Mono',monospace;
     letter-spacing:.14em;text-transform:uppercase}
.tag{fill:#0d1117;font:700 5.6px ui-monospace,Menlo,'DejaVu Sans Mono',monospace;
     letter-spacing:.22em;text-transform:uppercase}
.rule{fill:none;stroke:#c3c9d2;stroke-width:0.8}
"""


def _f(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return s if s and s != "-0" else "0"


def _layer_group(layer):
    return (f'<g id="{layer["id"]}" data-kind="{layer["kind"]}" '
            f'data-count="{layer.get("count", 1)}">{layer["svg"]}</g>')


def view_svg(graph, man, view):
    """One elevation -> positioned <g> plus its extent (mm)."""
    x0, y0, x1, y1 = graph["bbox"]
    w = max(1.0, x1 - x0)
    h = max(1.0, y1 - y0)
    body = "".join(_layer_group(l) for l in
                   sorted(graph["layers"], key=lambda l: l["z"]))
    return {
        "svg": (f'<g transform="translate({_f(-x0)} {_f(-y0)})">{body}</g>'),
        "w": w, "h": h,
        "label": view.upper(),
    }


def _header(man, title, width, score=None):
    meta = (man.get("metadata_line") or "").strip()
    style = (man.get("style_id") or "").strip()
    # the manifest may already carry the style id in its metadata line — never
    # print it twice on the same header
    if style and style.upper() in meta.upper():
        style = ""
    line2 = "  ·  ".join(x for x in (meta, style) if x)
    qa = ""
    if score is not None:
        qa = (f'<text x="{_f(width - 2 * PAD)}" y="30" class="sub" '
              f'text-anchor="end">QA {round(score * 100)}% · '
              f'{(man.get("features") or {}).get("belt_loops") or 0} LOOPS'
              f'</text>')
    return (f'<text x="0" y="16" class="title">{title}</text>'
            f'<text x="0" y="30" class="sub">{line2}</text>{qa}')


def document(views, man, score=None, title=None):
    """Compose one or two elevations into a single SVG document."""
    panels = [v for v in views if v]
    if not panels:
        raise ValueError("nothing to render")
    gap = 40.0
    head = 62.0
    foot = 46.0
    total_w = sum(p["w"] for p in panels) + gap * (len(panels) - 1) + PAD * 2
    # the header and footer are type-set across the sheet: a narrow garment
    # (a bra, a sash) must not push its own caption off the page
    total_w = max(total_w, MIN_W)
    total_h = max(p["h"] for p in panels) + head + foot + PAD * 1.6
    out = [f'<?xml version="1.0" encoding="UTF-8"?>',
           f'<svg xmlns="http://www.w3.org/2000/svg" width="{_f(total_w)}mm" '
           f'height="{_f(total_h)}mm" viewBox="0 0 {_f(total_w)} {_f(total_h)}" '
           f'role="img" aria-label="{man.get("garment", "")} front and back '
           f'technical flat">',
           f"<style>{STYLE}</style>",
           f'<rect x="0" y="0" width="{_f(total_w)}" height="{_f(total_h)}" '
           f'fill="#ffffff"/>',
           f'<g transform="translate({_f(PAD)} 0)">',
           _header(man, title or (man.get("garment") or "").upper(), total_w, score),
           "</g>"]
    x = PAD
    for p in panels:
        out.append(f'<g transform="translate({_f(x)} {_f(head)})">'
                   f'<g transform="translate({_f(p["w"] / 2)} 0)">'
                   f'<text x="0" y="-9" class="tag" text-anchor="middle">'
                   f'{p["label"]}</text></g>'
                   f'{p["svg"]}'
                   f'<rect class="rule" x="0" y="{_f(p["h"] + 8)}" '
                   f'width="{_f(p["w"])}" height="0"/></g>')
        x += p["w"] + gap
    # right-anchored and type-fitted, so the footer stays inside the sheet
    # however narrow the garment is (a bra is ~390 mm wide, a coat ~900 mm)
    foot_txt = (f'{man.get("garment", "").upper()}  ·  '
                f'{len(man.get("pieces") or [])} PIECES  ·  '
                f'{man.get("metadata_line", "")}  ·  '
                f'FITME AI 2D PATTERN CAD')
    avail = total_w - 2 * PAD
    fs = min(5.4, avail / (0.92 * max(1, len(foot_txt))))
    out.append(f'<g transform="translate({_f(PAD)} {_f(total_h - foot + 6)})">'
               f'<text x="{_f(avail)}" y="10" class="sub" text-anchor="end" '
               f'style="font-size:{fs:.2f}px">{foot_txt}</text></g>')
    out.append("</svg>")
    return "\n".join(out)


def single(graph, man, view, score=None):
    p = view_svg(graph, man, view)
    return document([p], man, score, title=f'{man.get("garment", "").upper()} · {view.upper()}')
