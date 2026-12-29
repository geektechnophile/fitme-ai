"""Turn a colour render into a graphite sketch on transparency.

The atelier now speaks in one medium: every icon on the chooser screens is a photo-real
render reduced to **pencil** — graphite tone for the form, a hard edge for the contour,
nothing else. This script is the only place that edit happens, so the six icons stay in
the same hand.

    python3 tools/sketch.py src/assets/icons/figure-man.png src/assets/icons/sketch-figure-man.png

What it does, in order:

1. read the render's *real* alpha (tools/matte.py already produced it) and its luminance;
2. build a contour map with a Sobel pass over a slightly blurred copy, which is what a
   pencil actually records: the edges, not the colour;
3. build a tone map — the inverse of luminance, gamma-bent so the mid-tones read as
   graphite rather than as a grey fill;
4. add tooth: a low-frequency noise layer multiplied into the tone, so flat areas are not
   airbrushed slabs but paper under a pencil;
5. composite tone + contour into a single warm-black ink, and multiply the alpha by the
   ink density — a highlight becomes transparent, a shadow becomes solid;
6. keep the original silhouette alpha as a hard ceiling, so nothing bleeds outside the
   render's own edge.

`--tone` / `--edge` weight the two contributions; `--grain` sets the tooth; `--size`
resizes (the chooser shows thumbnails, so 512 is plenty).
"""
import argparse
import sys

import numpy as np
from PIL import Image
from scipy import ndimage

INK = np.array([38, 30, 24], dtype=np.float32)  # warm black — graphite on a paper page


def luminance(rgb):
    return (0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]) / 255.0


def tooth(shape, scale=3.0, seed=7):
    """Low-frequency paper grain, normalised to 0.85–1.15."""
    rng = np.random.default_rng(seed)
    h, w = shape
    small = rng.normal(0, 1, (max(2, int(h / scale / 6)), max(2, int(w / scale / 6))))
    grown = np.array(
        Image.fromarray(((small - small.min()) / (np.ptp(small) + 1e-6) * 255).astype(np.uint8)).resize(
            (w, h), Image.BICUBIC
        ),
        dtype=np.float32,
    )
    grown = (grown - grown.min()) / (np.ptp(grown) + 1e-6)
    return 0.85 + 0.30 * grown


def sketch(path, out, size=512, tone=0.62, edge=0.95, grain=1.0, pad=8):
    img = Image.open(path).convert("RGBA")
    arr = np.array(img, dtype=np.float32)
    rgb, alpha = arr[:, :, :3], arr[:, :, 3] / 255.0

    if alpha.max() < 0.9:  # a render that came in as a white-backed JPEG
        alpha = np.ones_like(alpha)

    lum = luminance(rgb)

    # tone: stretch the render's own narrow luminance band across the page, so the pale
    # wooden body still reads as graphite — a percentile stretch, not a gamma on raw values
    inside_seed = alpha > 0.5
    if inside_seed.sum() > 64:
        lo, hi = np.percentile(lum[inside_seed], [3, 97])
    else:
        lo, hi = float(lum.min()), float(lum.max())
    tone_map = np.clip((lum - lo) / max(1e-6, hi - lo), 0.0, 1.0)
    depth = np.clip((1.0 - tone_map) ** 1.35, 0.0, 1.0)
    # contour: the pencil's line, taken from a blurred copy so noise is not drawn as detail
    soft = ndimage.gaussian_filter(lum * alpha, sigma=max(1.0, size / 220))
    gx = ndimage.sobel(soft, axis=1)
    gy = ndimage.sobel(soft, axis=0)
    contour = np.hypot(gx, gy)
    contour = contour / (np.percentile(contour[alpha > 0.2], 98) + 1e-6) if (alpha > 0.2).any() else contour
    contour = np.clip(contour, 0.0, 1.0) ** 0.75

    density = np.clip(tone * depth + edge * 0.55 * contour, 0.0, 1.0)
    density *= tooth(density.shape, seed=int(size) % 97) if grain else 1.0
    density = np.clip(density, 0.0, 1.0) ** 0.92

    # a highlight on the object is not a hole in the object: keep a faint floor inside the
    # silhouette so the figure reads as drawn, not as a stencil
    inside = ndimage.binary_erosion(alpha > 0.5, iterations=max(1, size // 160))
    density = np.where(inside, np.maximum(density, 0.05), density)

    out_alpha = np.clip(alpha * np.clip(density * 1.9, 0.0, 1.0), 0.0, 1.0)
    out_rgb = np.broadcast_to(INK, out_alpha.shape + (3,)).copy()

    rgba = np.dstack([out_rgb, out_alpha * 255.0]).astype(np.uint8)
    result = Image.fromarray(rgba, "RGBA")

    bbox = result.getchannel("A").point(lambda v: 255 if v > 12 else 0).getbbox()
    if bbox:
        result = result.crop(bbox)
    canvas = Image.new("RGBA", result.size, (0, 0, 0, 0))
    canvas.paste(result, (0, 0))

    w, h = canvas.size
    scale = (size - pad * 2) / max(w, h)
    if scale < 1 or scale > 1:
        canvas = canvas.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    square = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    square.paste(canvas, ((size - canvas.size[0]) // 2, (size - canvas.size[1]) // 2))
    square.save(out)
    return square


def main(argv):
    parser = argparse.ArgumentParser(description="colour render → graphite sketch icon")
    parser.add_argument("source")
    parser.add_argument("target")
    parser.add_argument("--size", type=int, default=512)
    parser.add_argument("--tone", type=float, default=0.56)
    parser.add_argument("--edge", type=float, default=0.95)
    parser.add_argument("--grain", type=float, default=1.0)
    args = parser.parse_args(argv)

    result = sketch(args.source, args.target, size=args.size, tone=args.tone, edge=args.edge, grain=args.grain)
    print(f"{args.target} · {result.size[0]}×{result.size[1]} · {result.getchannel('A').getextrema()}")


if __name__ == "__main__":
    main(sys.argv[1:])
