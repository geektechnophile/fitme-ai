"""Blueprint sheet furniture: grid, rulers, frames, panels, dimensions."""

import math

from .core import (f, add, sub, mul, unit, lerp, perp, esc, arrow_head, arrow_line,
                   INK, SA, GRAIN, FOLD, NOTCH, STITCH, DIM, GRID, MUTED,
                   LIGHT, ACCENT, FONT, MONO)


class Panel:
    def __init__(self, sheet, x, y, w, h, title, pad=12):
        self.s = sheet
        self.x, self.y, self.w, self.h = x, y, w, h
        self.pad = pad
        sheet.parts.append(
            f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" '
            f'fill="#ffffff" stroke="{LIGHT}" stroke-width="0.6"/>')
        sheet.parts.append(
            f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="20" '
            f'fill="#f2f4f7" stroke="{LIGHT}" stroke-width="0.6"/>')
        sheet.text(x + 8, y + 13.5, title, 8.2, weight=700, spacing=1.5,
                   family=MONO, fill=INK)

    def text(self, dx, dy, s, size=8, **kw):
        kw.setdefault("family", MONO)
        self.s.text(self.x + self.pad + dx, self.y + 20 + self.pad + dy, s,
                    size, **kw)

    def rule(self, dy, w=0.5, color=LIGHT):
        self.s.parts.append(
            f'<line x1="{f(self.x + 1)}" y1="{f(self.y + 20 + dy)}" '
            f'x2="{f(self.x + self.w - 1)}" y2="{f(self.y + 20 + dy)}" '
            f'stroke="{color}" stroke-width="{f(w)}"/>')


class Sheet:
    def __init__(self, w, h, margin=26):
        self.w, self.h, self.margin = w, h, margin
        self.parts = []

    # -- primitives --------------------------------------------------------
    def text(self, x, y, s, size=9, weight=400, fill=INK, anchor="start",
             spacing=None, family=FONT, rotate=None, opacity=None, halo=False):
        sp = f' letter-spacing="{f(spacing)}"' if spacing else ""
        tr = f' transform="rotate({f(rotate)} {f(x)} {f(y)})"' if rotate else ""
        op = f' opacity="{f(opacity)}"' if opacity is not None else ""
        st = (f' stroke="#ffffff" stroke-width="{f(size * 0.34)}" '
              f'paint-order="stroke" stroke-linejoin="round"') if halo else ""
        self.parts.append(
            f'<text x="{f(x)}" y="{f(y)}" font-family="{family}" '
            f'font-size="{f(size)}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}"{sp}{tr}{op}{st}>{esc(s)}</text>')

    def line(self, p0, p1, color=INK, w=0.6, dash=None, cap="butt"):
        dd = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<line x1="{f(p0[0])}" y1="{f(p0[1])}" x2="{f(p1[0])}" '
            f'y2="{f(p1[1])}" stroke="{color}" stroke-width="{f(w)}" '
            f'stroke-linecap="{cap}"{dd}/>')

    def box(self, x, y, w, h, fill="none", stroke=LIGHT, sw=0.6, rx=0):
        self.parts.append(
            f'<rect x="{f(x)}" y="{f(y)}" width="{f(w)}" height="{f(h)}" '
            f'rx="{f(rx)}" fill="{fill}" stroke="{stroke}" stroke-width="{f(sw)}"/>')

    # -- sheet furniture ---------------------------------------------------
    def background(self):
        self.parts.append(f'<rect x="0" y="0" width="{f(self.w)}" '
                          f'height="{f(self.h)}" fill="#ffffff"/>')

    def grid(self, step=100, minor=20):
        m = self.margin
        p = self.parts
        p.append('<g>')
        x = 0.0
        while x <= self.w + 0.1:
            p.append(f'<line x1="{f(x)}" y1="0" x2="{f(x)}" y2="{f(self.h)}" '
                     f'stroke="{GRID}" stroke-width="0.45"/>')
            x += step
        y = 0.0
        while y <= self.h + 0.1:
            p.append(f'<line x1="0" y1="{f(y)}" x2="{f(self.w)}" y2="{f(y)}" '
                     f'stroke="{GRID}" stroke-width="0.45"/>')
            y += step
        p.append('</g>')

    def frame(self):
        m = self.margin
        self.box(m, m, self.w - 2 * m, self.h - 2 * m, "none", INK, 1.1)
        self.box(m + 5, m + 5, self.w - 2 * m - 10, self.h - 2 * m - 10,
                 "none", LIGHT, 0.5)
        # registration crosses
        for (cx, cy) in [(m, m), (self.w - m, m), (m, self.h - m),
                         (self.w - m, self.h - m)]:
            self.line((cx - 9, cy), (cx + 9, cy), MUTED, 0.5)
            self.line((cx, cy - 9), (cx, cy + 9), MUTED, 0.5)

    def ruler(self, step=100):
        """cm ticks along the top & left inner frame"""
        m = self.margin + 5
        y = m
        x = m
        while x <= self.w - m - 0.1:
            self.line((x, y), (x, y + 7), MUTED, 0.5)
            cm = int(round((x) / 10))
            if cm % 20 == 0:
                self.text(x, y + 17, str(cm), 6.5, anchor="middle",
                          fill=MUTED, family=MONO)
            x += step
        x = m
        y = m
        while y <= self.h - m - 0.1:
            self.line((x, y), (x + 7, y), MUTED, 0.5)
            cm = int(round(y / 10))
            if cm % 20 == 0:
                self.text(x + 12, y + 2.6, str(cm), 6.5, anchor="start",
                          fill=MUTED, family=MONO)
            y += step


    def scale_bar(self, x, y, blocks=5, unit=100):
        for i in range(blocks):
            self.box(x + i * unit, y, unit, 8,
                     "#101418" if i % 2 == 0 else "#ffffff", INK, 0.5)
        for i in range(blocks + 1):
            if i % 1 == 0:
                self.text(x + i * unit, y + 19, str(i * unit // 10), 6.5,
                          anchor="middle", fill=MUTED, family=MONO)
        self.text(x + blocks * unit + 20, y + 6.5, "CM  ·  1:1 TRUE SIZE",
                  7, fill=MUTED, family=MONO, spacing=1.2, weight=700)

    # -- dimensions --------------------------------------------------------
    def dim_h(self, x1, x2, y, text, y_ref=None, ext=10, size=7.2, flip=False):
        """horizontal dimension at y, extension lines from y_ref if given"""
        if y_ref is not None:
            sg = 1 if y > y_ref else -1
            self.line((x1, y_ref + 3 * sg), (x1, y + 5 * sg), DIM, 0.4,
                      "3 3")
            self.line((x2, y_ref + 3 * sg), (x2, y + 5 * sg), DIM, 0.4,
                      "3 3")
        self.line((x1, y), (x2, y), DIM, 0.5)
        self.parts.append(arrow_head((x1, y), (-1, 0), 5.2, DIM))
        self.parts.append(arrow_head((x2, y), (1, 0), 5.2, DIM))
        ty = y - 5 if not flip else y + 12
        self.text((x1 + x2) / 2, ty, text, size, anchor="middle", fill=DIM,
                  family=MONO, weight=700, halo=True)

    def dim_v(self, y1, y2, x, text, x_ref=None, ext=10, size=7.2, flip=False):
        if x_ref is not None:
            sg = 1 if x > x_ref else -1
            self.line((x_ref + 3 * sg, y1), (x + 5 * sg, y1), DIM, 0.4, "3 3")
            self.line((x_ref + 3 * sg, y2), (x + 5 * sg, y2), DIM, 0.4, "3 3")
        self.line((x, y1), (x, y2), DIM, 0.5)
        self.parts.append(arrow_head((x, y1), (0, -1), 5.2, DIM))
        self.parts.append(arrow_head((x, y2), (0, 1), 5.2, DIM))
        tx = x - 5 if not flip else x + 5
        rot = -90 if not flip else 90
        self.text(tx, (y1 + y2) / 2, text, size, anchor="middle", fill=DIM,
                  family=MONO, weight=700, rotate=rot, halo=True)

    def dim_seg(self, p0, p1, text, gap=20, size=7.6, flip=False):
        """dimension parallel to an arbitrary segment, offset outwards"""
        d = unit(sub(p1, p0))
        nrm = perp(d)
        # offset away from sheet centre-left origin
        if nrm[1] > 0:
            nrm = mul(nrm, -1)
        q0 = add(p0, mul(nrm, gap))
        q1 = add(p1, mul(nrm, gap))
        self.line(add(p0, mul(nrm, 4)), add(q0, mul(nrm, 4)), DIM, 0.4, "3 3")
        self.line(add(p1, mul(nrm, 4)), add(q1, mul(nrm, 4)), DIM, 0.4, "3 3")
        self.line(q0, q1, DIM, 0.5)
        self.parts.append(arrow_head(q0, mul(d, -1), 5.2, DIM))
        self.parts.append(arrow_head(q1, d, 5.2, DIM))
        mid = lerp(q0, q1, 0.5)
        ang = math.degrees(math.atan2(d[1], d[0]))
        if ang > 90 or ang < -90:
            ang += 180
        self.text(mid[0], mid[1] - 4, text, size, anchor="middle", fill=DIM,
                  family=MONO, weight=700, rotate=ang, halo=True)

    # -- legend ------------------------------------------------------------
    def legend_row(self, panel, dy, kind, label, extra=""):
        px = panel.x + panel.pad
        py = panel.y + 20 + panel.pad + dy
        yc = py - 3
        if kind == "cut":
            self.line((px, yc), (px + 42, yc), INK, 1.2)
        elif kind == "sa":
            self.line((px, yc), (px + 42, yc), SA, 0.9, "7 4")
        elif kind == "grain":
            self.parts.append(arrow_line((px, yc), (px + 42, yc), GRAIN, 0.9,
                                         both=True, size=4.6))
        elif kind == "fold":
            self.line((px, yc), (px + 42, yc), FOLD, 1.0, "14 3 2.5 3")
        elif kind == "notch":
            for k in (0, 8):
                self.line((px + 14 + k, yc - 5), (px + 14 + k, yc + 5),
                          NOTCH, 1.2)
            self.line((px + 4, yc), (px + 38, yc), INK, 1.0)
        elif kind == "stitch":
            self.line((px, yc), (px + 42, yc), STITCH, 0.7, "5 3")
        elif kind == "topstitch":
            self.line((px, yc), (px + 42, yc), INK, 1.0)
            self.line((px + 3, yc - 5), (px + 39, yc - 5), STITCH, 0.7, "5 3")
        elif kind == "button":
            self.parts.append(f'<circle cx="{f(px + 10)}" cy="{f(yc)}" r="4" '
                              f'fill="none" stroke="{INK}" stroke-width="0.7"/>')
            self.parts.append(f'<circle cx="{f(px + 10)}" cy="{f(yc)}" r="1" '
                              f'fill="{INK}"/>')
            self.parts.append(f'<rect x="{f(px + 24)}" y="{f(yc - 1.7)}" '
                              f'width="16" height="3.4" rx="1.7" fill="none" '
                              f'stroke="{INK}" stroke-width="0.7"/>')
        elif kind == "dim":
            self.line((px, yc), (px + 42, yc), DIM, 0.5)
            self.parts.append(arrow_head((px, yc), (-1, 0), 5, DIM))
            self.parts.append(arrow_head((px + 42, yc), (1, 0), 5, DIM))
        self.text(px + 54, py, label, 7.4, fill=INK, family=MONO, weight=700,
                  spacing=0.6)
        if extra:
            self.text(panel.x + panel.w - panel.pad, py, extra, 6.8,
                      anchor="end", fill=MUTED, family=MONO)

    # -- output ------------------------------------------------------------
    def svg(self, title="", extra_style=""):
        style = f"""
  .cut{{fill:#ffffff;stroke:{INK};stroke-width:1.15;stroke-linejoin:round}}
  .cutline{{fill:none;stroke:{INK};stroke-width:1.15;stroke-linejoin:round}}
  .sa{{fill:none;stroke:{SA};stroke-width:0.7;stroke-dasharray:7 4}}
  .stitch{{fill:none;stroke:{STITCH};stroke-width:0.6;stroke-dasharray:4.5 3}}
  .mark{{fill:none;stroke:{INK};stroke-width:0.6}}
  .faint{{fill:none;stroke:{LIGHT};stroke-width:0.5}}
  {extra_style}
"""
        body = "\n".join(self.parts)
        return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<svg xmlns="http://www.w3.org/2000/svg" '
                f'width="{f(self.w)}mm" height="{f(self.h)}mm" '
                f'viewBox="0 0 {f(self.w)} {f(self.h)}" '
                f'role="img" aria-label="{esc(title)}">\n'
                f'<title>{esc(title)}</title>\n'
                f'<style>{style}</style>\n{body}\n</svg>\n')
