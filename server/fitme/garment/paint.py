"""Prints, weaves and stitching, painted on the flat pattern the way cloth is really printed.

Every pattern piece gets a rectangle in one picture per garment. Positions are in metres on the
piece, so a 2 cm stripe is 2 cm wide on every size.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy.ndimage import gaussian_filter

from fitme.garment.fabrics import PRESETS
from fitme.garment.spec import Fabric, Look

DENSITY = 1500.0  # pixels per metre of cloth
LARGEST = 4096  # widest picture a phone still opens
MARGIN = 0.012  # painted beyond the edge of a piece, so no gap shows at the seams


def rgb(colour: str) -> np.ndarray:
    return np.array([int(colour[i:i + 2], 16) for i in (1, 3, 5)], np.float32) / 255


def hexa(c: np.ndarray) -> str:
    return "#" + "".join(f"{int(round(float(x) * 255)):02x}" for x in np.clip(c, 0, 1))


def mix(a, b, t):
    return a + (b - a) * t


def light(colour: str) -> float:
    """How light a colour looks, 0 to 1."""
    return float(rgb(colour) @ [0.299, 0.587, 0.114])


def band(t: np.ndarray, low: float, high: float, soft: float) -> np.ndarray:
    """1 between low and high, with edges one pixel soft."""
    return np.clip((t - low) / soft + 0.5, 0, 1) * np.clip((high - t) / soft + 0.5, 0, 1)


# ---------------------------------------------------------------- where each piece goes


@dataclass
class Layout:
    """Rectangles of all pattern pieces on one picture."""

    density: float
    size: tuple[int, int]
    place: dict[str, tuple[int, int, float, float, int, int]] = field(default_factory=dict)

    @classmethod
    def pack(cls, boxes: dict[str, tuple[float, float, float, float]]) -> Layout:
        d = DENSITY
        while True:
            need = {k: (int(np.ceil((b[2] - b[0] + 2 * MARGIN) * d)) + 2,
                        int(np.ceil((b[3] - b[1] + 2 * MARGIN) * d)) + 2) for k, b in boxes.items()}
            order = sorted(need, key=lambda k: -need[k][1])
            widest = max(w for w, _ in need.values())
            area = sum(w * h for w, h in need.values())
            best = None
            for width in np.unique(np.linspace(widest, max(widest, 2.2 * area**0.5), 24).astype(int)):
                x = y = row = 0
                spots, used = {}, 0
                for k in order:
                    w, h = need[k]
                    if x + w > width:
                        x, y, row = 0, y + row, 0
                    spots[k] = (x, y)
                    x, row, used = x + w, max(row, h), max(used, x + w)
                side = (max(used, y + row), used * (y + row))
                if best is None or side < best[0]:
                    best = (side, spots, (used, y + row))
            _, spots, size = best
            if max(size) <= LARGEST:
                break
            d *= 0.995 * LARGEST / max(size)
        return cls(d, size, {k: (*spots[k], boxes[k][0] - MARGIN, boxes[k][3] + MARGIN, *need[k])
                             for k in boxes})

    def uv(self, name: str, xy: np.ndarray) -> np.ndarray:
        left, top, x0, y1, _, _ = self.place[name]
        return np.stack([(left + 1 + (xy[..., 0] - x0) * self.density) / self.size[0],
                         1 - (top + 1 + (y1 - xy[..., 1]) * self.density) / self.size[1]], -1)


# ---------------------------------------------------------------- patterns


def _noise(shape, sigma, seed: int) -> np.ndarray:
    """Smooth random field with mean 0 and spread 1 that repeats at its edges."""
    x = gaussian_filter(np.random.default_rng(seed).standard_normal(shape), sigma, mode="wrap")
    return ((x - x.mean()) / x.std()).astype(np.float32)


@cache
def _flowers() -> tuple:
    """Flower and leaf positions on a repeat of 1 x 1, spread evenly."""
    r = np.random.default_rng(7)
    spots: list = []
    for size, count in ((0.085, 9), (0.052, 16), (0.030, 26)):
        tries = 0
        while sum(s[2] == size for s in spots) < count and tries < 4000:
            tries += 1
            x, y = r.random(2)
            gap = [np.hypot((x - a + 0.5) % 1 - 0.5, (y - b + 0.5) % 1 - 0.5) - 1.08 * (size + c)
                   for a, b, c, _ in spots]
            if not gap or min(gap) > 0:
                spots.append((x, y, size, r.random() * 6.28))
    return tuple(spots)


@cache
def floral(colour: str, second_colour: str, n: int) -> np.ndarray:
    """One repeat of the flower print, `n` pixels square."""
    ground, second = rgb(colour), rgb(second_colour)
    heart = mix(second, rgb("#e0b040"), 0.8) if light(second_colour) > 0.5 else mix(second, rgb("#f6d58a"), 0.7)
    leaf = mix(ground, rgb("#3e5c40") if light(colour) > 0.35 else rgb("#8fae86"), 0.62)
    out = np.broadcast_to(ground, (n, n, 3)).astype(np.float32).copy()
    u, v = np.meshgrid((np.arange(n) + 0.5) / n, (np.arange(n) + 0.5) / n)
    edge = 1.5 / n

    def lay(mask, paint, strength=1.0):
        out[:] = mix(out, paint, (mask * strength)[..., None])

    for a, b, size, turn in _flowers():
        dx, dy = (u - a + 0.5) % 1 - 0.5, (v - b + 0.5) % 1 - 0.5
        r = np.hypot(dx, dy)
        near = r < 2.0 * size
        if size < 0.04:  # a pair of leaves on a short stem
            q = (dx * np.cos(turn) + dy * np.sin(turn)) / size
            s = (-dx * np.sin(turn) + dy * np.cos(turn)) / size
            for side in (-1, 1):
                along, off = (q - 0.45 * side) / 0.55, s - 0.18 * side
                shape = 0.30 * np.clip(1 - along**2, 0, 1) * (1 - 0.35 * along * side)
                lay(np.clip((shape - np.abs(off)) * size / edge + 0.5, 0, 1) * near * (np.abs(along) < 1), leaf, 0.9)
            continue
        t = np.arctan2(dy, dx) + turn
        reach = size * (0.56 + 0.44 * np.abs(np.cos(2.5 * t)) ** 0.7)
        petal = np.clip((reach - r) / edge + 0.5, 0, 1) * near
        lay(petal, second)
        lay(petal * np.clip(1 - np.abs(np.cos(2.5 * t)) * 1.5, 0, 1) * (r > 0.2 * size), mix(second, ground, 0.55), 0.7)
        lay(np.clip((0.21 * size - r) / edge + 0.5, 0, 1) * near, heart)
    return out


def pattern(look: Look, x: np.ndarray, y: np.ndarray, across: bool, k: float) -> np.ndarray:
    """(H, W, 3) colours of the cloth at x (W,) and y (H,) metres; `across` runs stripes sideways."""
    ground, second = rgb(look.colour), rgb(look.pattern_colour)
    soft = abs(float(x[1] - x[0])) if len(x) > 1 else 1e-3
    out = np.broadcast_to(ground, (len(y), len(x), 3)).astype(np.float32).copy()
    xx, yy = np.meshgrid(x, y)

    def lay(mask, colour, strength=1.0):
        out[:] = mix(out, colour, (mask * strength)[..., None])

    if look.pattern == "stripe":
        if across:
            p = 0.034 * k
            lay(band((yy / p) % 1 * p, 0.20 * p, 0.62 * p, soft), second)
        else:
            p = 0.0145 * max(k, 0.7)
            lay(band((xx / p) % 1 * p, 0.32 * p, 0.68 * p, soft), second)
    elif look.pattern == "check":
        p = 0.046 * max(k, 0.7)
        for t in (xx, yy):
            u = (t / p + 0.25) % 1 * p
            lay(band(u, 0.05 * p, 0.42 * p, soft), second, 0.38)
            lay(band(u, 0.68 * p, 0.74 * p, soft), mix(ground, 0.0 * ground, 0.45), 0.75)
            lay(band(u, 0.80 * p, 0.84 * p, soft), second, 0.80)
    elif look.pattern == "dots":
        p = 0.027 * k
        j = np.round(yy / (0.866 * p))
        u = (xx / p + 0.5 * (j % 2) + 0.5) % 1 - 0.5
        r = np.hypot(u * p, yy - j * 0.866 * p)
        lay(np.clip((0.175 * p - r) / soft + 0.5, 0, 1), second)
    elif look.pattern == "floral":
        p = 0.235 * k
        tile = floral(look.colour, look.pattern_colour, max(int(round(1.5 * p / soft)), 64))
        n = len(tile)
        out = tile[((y / p) % 1 * n).astype(int) % n][:, ((x / p) % 1 * n).astype(int) % n].copy()
    elif look.pattern == "zari":
        p = 0.070 * k
        j = np.round(yy / p)
        u, v = ((xx / p + 0.5 * (j % 2) + 0.5) % 1 - 0.5) * p, yy - j * p
        r = np.abs(u) + 0.72 * np.abs(v)
        a = 0.0105 * k
        lay(np.clip((a - r) / soft + 0.5, 0, 1) * (1 - np.clip((0.62 * a - r) / soft + 0.5, 0, 1)), second)
        lay(np.clip((0.36 * a - r) / soft + 0.5, 0, 1), second)
        for s in (-1, 1):
            lay(np.clip((0.0016 * k - np.hypot(u, v - s * 1.75 * a)) / soft + 0.5, 0, 1), second)
    elif look.pattern == "heather":
        n = _noise(out.shape[:2], (0.5, 1.3), 3) + 0.7 * _noise(out.shape[:2], (0.5, 3.0), 4)
        lay(np.clip(0.16 + 0.10 * n, 0, 0.45), second)
    return out


def emblem(xx, yy, soft, look: Look, r: float) -> tuple[np.ndarray, np.ndarray]:
    """The graphic of a printed tee: a low sun behind hills. Returns colours and coverage."""
    main = rgb(look.pattern_colour)
    glow = mix(rgb("#e8633a"), main, 0.15)
    ink = lambda m, c, base: mix(base, c, m[..., None])  # noqa: E731
    d = np.hypot(xx, yy)
    disc = np.clip((r - d) / soft + 0.5, 0, 1)
    slot = np.zeros_like(xx)
    for i in range(4):  # gaps that widen towards the horizon
        y = -r * (0.06 + 0.20 * i)
        slot = np.maximum(slot, band(yy, y - r * (0.020 + 0.012 * i), y, soft))
    sun = disc * (1 - slot)
    colour = ink(np.clip(0.5 - yy / (1.6 * r), 0, 1), glow, np.broadcast_to(rgb("#f3b23e"), (*xx.shape, 3)))
    far = -0.42 * r + 0.30 * r * np.abs(((xx / (0.92 * r) + 0.30) % 1) * 2 - 1)
    close = -0.62 * r + 0.34 * r * np.abs(((xx / (1.30 * r) + 0.85) % 1) * 2 - 1)
    frame = np.clip((1.22 * r - np.abs(xx)) / soft + 0.5, 0, 1) * np.clip((yy + 0.98 * r) / soft + 0.5, 0, 1)
    hills = np.clip((far - yy) / soft + 0.5, 0, 1) * frame
    front = np.clip((close - yy) / soft + 0.5, 0, 1) * frame
    colour = ink(hills, mix(main, rgb("#2f8f8a"), 0.75), colour)
    colour = ink(front, main, colour)
    return colour, np.maximum(np.maximum(sun, hills), front)


# ---------------------------------------------------------------- painting


class Canvas:
    """One pattern piece being painted. Everything is given in metres on that piece."""

    def __init__(self, box: tuple[float, float, float, float], density: float, size: tuple[int, int]):
        self.density, (self.w, self.h) = density, size
        self.x0, self.y1 = box[0] - MARGIN, box[3] + MARGIN
        self.x = self.x0 + (np.arange(self.w) - 0.5) / density
        self.y = self.y1 - (np.arange(self.h) - 0.5) / density
        self.rgb = np.zeros((self.h, self.w, 3), np.float32)

    def cloth(self, look: Look, fabric: Fabric, across: bool, k: float, seed: int, plain=False) -> None:
        """Pattern plus the small unevenness every real fabric has."""
        if plain:
            look = look.model_copy(update={"pattern": "solid" if look.pattern != "heather" else "heather"})
        self.rgb = pattern(look, self.x, self.y, across, k)
        shape = self.rgb.shape[:2]
        n = 0.010 * _noise(shape, 0.7, seed) + 0.008 * _noise(shape, 26, seed + 1)
        if fabric == Fabric.denim:
            xx, yy = np.meshgrid(self.x, self.y)
            wale = np.sin(2 * np.pi * (xx + 1.6 * yy) * PRESETS[fabric].weave_scale * 0.53)
            n += 0.055 * wale + 0.05 * _noise(shape, (9, 0.6), seed + 2) + 0.03 * _noise(shape, (0.6, 5), seed + 3)
        elif fabric == Fabric.linen:
            n += 0.030 * _noise(shape, (12, 0.6), seed + 2) + 0.030 * _noise(shape, (0.6, 12), seed + 3)
        elif fabric == Fabric.wool:
            n += 0.030 * _noise(shape, 0.8, seed + 2)
        elif fabric in (Fabric.fleece, Fabric.leather):
            n += 0.022 * _noise(shape, 3.5, seed + 2)
        self.rgb *= (1 + n)[..., None]

    def _pixels(self, pts: np.ndarray, zoom: int) -> list:
        p = np.asarray(pts, float)
        return [((x - self.x0) * self.density * zoom + zoom * 0.5, (self.y1 - y) * self.density * zoom + zoom * 0.5)
                for x, y in p]

    def lines(self, paths: list, width: float, dash: tuple[float, float] | None = None,
              blur: float = 0.0) -> np.ndarray:
        """Coverage of drawn lines, 0 to 1."""
        zoom = 1 if blur else 2
        im = Image.new("L", (self.w * zoom, self.h * zoom), 0)
        d = ImageDraw.Draw(im)
        wide = max(int(round(width * self.density * zoom)), 1)
        for path in paths:
            for part in ([path] if dash is None else dashes(np.asarray(path, float), *dash)):
                d.line(self._pixels(part, zoom), fill=255, width=wide, joint="curve")
        if blur:
            im = im.filter(ImageFilter.GaussianBlur(blur * self.density))
        else:
            im = im.resize((self.w, self.h), Image.BOX)
        return np.asarray(im, np.float32) / 255

    def area(self, outline: np.ndarray, blur: float = 0.0) -> np.ndarray:
        im = Image.new("L", (self.w * 2, self.h * 2), 0)
        ImageDraw.Draw(im).polygon(self._pixels(outline, 2), fill=255)
        im = im.resize((self.w, self.h), Image.BOX)
        if blur:
            im = im.filter(ImageFilter.GaussianBlur(blur * self.density))
        return np.asarray(im, np.float32) / 255

    def blend(self, mask: np.ndarray, colour, strength: float = 1.0) -> None:
        self.rgb = mix(self.rgb, np.asarray(colour, np.float32), (mask * strength)[..., None])

    def shade(self, mask: np.ndarray, amount: float) -> None:
        """Darken (positive) or lighten (negative) where the mask is."""
        self.rgb *= (1 - amount * mask)[..., None]


def dashes(path: np.ndarray, on: float, off: float) -> list[np.ndarray]:
    step = np.linalg.norm(np.diff(path, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(step)])
    if s[-1] < 1e-6:
        return []
    a = np.arange(0, s[-1], on + off)
    b = np.minimum(a + on, s[-1])
    at = lambda t: np.stack([np.interp(t, s, path[:, i]) for i in (0, 1)], 1)  # noqa: E731
    return list(np.stack([at(a), at((a + b) / 2), at(b)], 1))


# ---------------------------------------------------------------- the fine weave, as a small repeat


def _to_normal(h: np.ndarray, strength: float) -> Image.Image:
    """Normal map (red to the right, green up) from a repeating height field in pixels."""
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) / 2 * strength
    dy = (np.roll(h, 1, 0) - np.roll(h, -1, 0)) / 2 * strength
    n = np.stack([-dx, -dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return Image.fromarray(((n * 0.5 + 0.5) * 255).round().astype(np.uint8))


@cache
def weave(kind: str, scale: float, bump: float) -> tuple[Image.Image, float]:
    """Repeating normal map of a weave, and how many metres of cloth it covers."""
    n = 512
    y, x = np.mgrid[0:n, 0:n] / n
    y = 1 - y
    rough = _noise((n, n), 1.2, 11)
    if kind == "rib":  # knitted ribs run up the cloth, about 4.5 mm apart
        ribs, metres = 16, 0.072
        h = np.abs(np.cos(np.pi * ribs * x)) ** 0.6 * 9 + 0.8 * np.sin(2 * np.pi * 36 * y) + 0.4 * rough
        return _to_normal(h, 0.85), metres
    if kind == "gather":  # elastic pulls the cloth into small upright folds
        h = 0
        r = np.random.default_rng(5)
        for f in (7, 9, 11, 14, 17):
            h = h + np.sin(2 * np.pi * (f * x + 0.05 * np.sin(2 * np.pi * (y + r.random()))) + 6.3 * r.random())
        return _to_normal(h * 5.0 + 0.3 * rough, 0.8), 0.11
    threads = {"twill": 32, "knit": 40, "fleece": 26, "grain": 30}.get(kind, 48)
    metres = threads / scale
    u, v = threads * x, threads * y
    if kind == "plain":
        over = (np.floor(u) + np.floor(v)) % 2
        h = np.where(over, np.sin(np.pi * (u % 1)) * (0.6 + 0.4 * np.sin(np.pi * (v % 1))),
                     np.sin(np.pi * (v % 1)) * (0.6 + 0.4 * np.sin(np.pi * (u % 1)))) * 2.6 + 0.25 * rough
    elif kind == "twill":
        h = np.abs(np.sin(np.pi * (u + v))) ** 0.7 * 3.4 + 0.5 * np.sin(4 * np.pi * v) + 0.45 * rough
    elif kind == "satin":
        h = 0.8 * _noise((n, n), (0.8, 9), 12) + 0.3 * rough
    elif kind == "knit":  # columns of small V stitches
        side = np.abs((u % 1) - 0.5)
        h = np.sin(np.pi * ((v + 1.3 * side) % 1)) * 1.8 + np.sin(np.pi * (u % 1)) ** 0.7 * 2.6 + 0.3 * rough
    elif kind == "fleece":
        h = 2.6 * _noise((n, n), 4.2, 13) + 1.3 * _noise((n, n), 1.8, 14)
    else:  # leather: small rounded cells
        r = np.random.default_rng(6)
        p = r.random((threads * threads, 2))
        from scipy.spatial import cKDTree

        d, _ = cKDTree(p, boxsize=1.0).query(np.stack([x % 1, y % 1], -1).reshape(-1, 2) % 1.0, k=2)
        h = np.clip((d[:, 1] - d[:, 0]).reshape(n, n) * threads * 1.8, 0, 1) ** 0.5 * 4 + 0.3 * rough
    return _to_normal(h, 2.2 * bump), metres
