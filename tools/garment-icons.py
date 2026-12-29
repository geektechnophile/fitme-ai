"""Render the garment drawer: 4 bodies × 2 layers × 20 garments = 160 graphite studies.

The drawer is not 160 separately photographed garments — it is **forty base studies**, and
each of the twenty garments on a rack is one of them. Two things are true and worth stating:

1. A garment here is *a block plus numbers*, so several garments share a block: the greatcoat,
   the storm coat and the carrick are the same coat block at three lengths, and their icons
   are the same study **cropped at that length**. The crop is not a stand-in, it is the
   garment.
2. Each body redraws the study at its own proportion (a boy's coat is narrower and shorter
   than a man's), so the four bodies each get their own file.

Sources, in order of preference:

    raw-icons/<layer>-<slug>.png   a fresh study shot on a black ground (matte'd here)
    src/assets/icons/<kind>.png    the per-block renders the atelier already ships

Output: src/assets/icons/garment/<layer>-<slug>-<body>.png at --size square, transparent,
one ink — the same medium as every other chooser icon (`tools/sketch.py`).

    python3 tools/garment-icons.py                 # all 160
    python3 tools/garment-icons.py --sheet         # + docs/garment-drawer.png contact sheet
    python3 tools/garment-icons.py --only inner-undervest-man
"""
import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import matte  # noqa: E402  (tools/matte.py — the black-ground key)
import sketch  # noqa: E402  (tools/sketch.py — colour render → graphite)

RAW = ROOT / "raw-icons"
KINDS = ROOT / "src/assets/icons"
OUT = ROOT / "src/assets/icons/garment"

BODIES = ["man", "woman", "boy", "girl"]
LAYERS = ["inner", "outer"]

# how each body redraws a base study: width, height, as a fraction of the grown figure
BODY_SCALE = {
    "man": (1.0, 1.0),
    "woman": (0.94, 1.0),
    "boy": (0.88, 0.92),
    "girl": (0.85, 0.90),
}

# crop = (top, bottom) as fractions of the study's silhouette height; wide = width factor;
# flip = mirror, which is how the same block is turned into a different garment (a wrap front
# opens the other way) without pretending it is a different block
RECIPES = {
    "inner": {
        "undervest": ("raw:inner-undervest", 0.0, 1.0, 1.0, False),
        "field-tee": ("raw:inner-field-tee", 0.0, 1.0, 1.0, False),
        "henley": ("raw:inner-henley", 0.0, 1.0, 1.0, False),
        "camisole": ("raw:inner-camisole", 0.0, 1.0, 1.0, False),
        "blouse": ("raw:inner-blouse", 0.0, 1.0, 1.0, False),
        "shirt": ("kind:shirt", 0.0, 1.0, 1.0, False),
        "tunic": ("raw:inner-tunic", 0.0, 1.0, 1.0, False),
        "shift": ("raw:inner-shift", 0.0, 1.0, 1.0, False),
        "gown": ("kind:dress", 0.0, 1.0, 1.0, False),
        "circle-skirt": ("kind:skirt", 0.0, 1.0, 1.0, False),
        "trousers": ("kind:trousers", 0.0, 1.0, 1.0, False),
        "leggings": ("kind:trousers", 0.0, 0.92, 0.82, False),
        "shorts": ("kind:shorts", 0.0, 1.0, 1.0, False),
        "suit": ("kind:jumpsuit", 0.0, 1.0, 1.0, False),
        "waistcoat": ("kind:vest", 0.0, 0.84, 1.0, False),
        "hood": ("kind:hoodie", 0.0, 1.0, 1.0, False),
        "robe": ("kind:robe", 0.0, 0.95, 1.0, False),
        "stays": ("kind:vest", 0.0, 0.56, 0.9, False),
        "pinafore": ("kind:dress", 0.0, 0.8, 1.06, False),
        "chemise": ("kind:robe", 0.0, 0.86, 0.94, True),
    },
    "outer": {
        "greatcoat": ("raw:outer-greatcoat", 0.0, 1.0, 1.0, False),
        "carrick": ("raw:outer-greatcoat", 0.0, 0.78, 1.0, False),
        "stormcoat": ("kind:coat", 0.0, 1.0, 1.0, False),
        "cloak": ("kind:cape", 0.0, 1.0, 1.0, False),
        "mantle": ("kind:cape", 0.0, 0.6, 1.0, False),
        "ritual-robe": ("kind:robe", 0.0, 1.0, 1.04, True),
        "open-robe": ("kind:robe", 0.0, 0.8, 1.0, False),
        "gilet": ("kind:vest", 0.0, 1.0, 1.0, False),
        "field-vest": ("kind:vest", 0.0, 0.72, 1.04, False),
        "hooded-coat": ("kind:hoodie", 0.0, 1.0, 1.02, False),
        "hearth-hood": ("kind:hoodie", 0.0, 0.8, 1.0, False),
        "overshirt": ("kind:shirt", 0.0, 1.0, 1.0, True),
        "shacket": ("kind:shirt", 0.0, 0.82, 1.06, False),
        "coverall": ("kind:jumpsuit", 0.0, 1.0, 1.04, False),
        "over-trousers": ("kind:trousers", 0.0, 1.0, 1.12, False),
        "overdress": ("kind:dress", 0.0, 1.0, 1.02, False),
        "surcoat": ("kind:dress", 0.0, 0.78, 1.0, True),
        "apron-skirt": ("kind:skirt", 0.0, 0.95, 1.05, False),
        "poncho": ("kind:cape", 0.0, 0.8, 1.15, False),
        "over-tunic": ("raw:inner-tunic", 0.0, 1.0, 1.08, True),
    },
}

_cache = {}


def normalize(img):
    """Lift every study into one tonal range before it is drawn.

    Some of the blocks are rendered in dark cloth (a navy robe, a wine coat) and a pencil
    does not record cloth colour — it records light. Stretching each study's own luminance
    inside the silhouette to the same paper-to-graphite band is what makes the drawer read as
    one hand, and it is the same rule `tools/sketch.py` applies per icon, done per study so a
    dark garment is not inked solid.
    """
    arr = np.asarray(img).astype(np.float32)
    rgb, alpha = arr[:, :, :3], arr[:, :, 3]
    inside = alpha > 128
    if inside.sum() < 128:
        return img
    lum = 0.2126 * rgb[:, :, 0] + 0.7152 * rgb[:, :, 1] + 0.0722 * rgb[:, :, 2]
    lo, hi = np.percentile(lum[inside], [4, 96])
    if hi - lo < 12:  # a flat, very dark cloth: a plain gain, no crushing
        scale, offset = 208.0 / max(24.0, hi), 6.0
    else:
        scale, offset = 226.0 / (hi - lo), 8.0
    rgb = np.clip((rgb - lo) * scale + offset, 0, 255)
    return Image.fromarray(np.dstack([rgb, alpha]).astype(np.uint8), "RGBA")


def study(ref):
    """One base study as RGBA, matte'd and cropped to its silhouette."""
    if ref in _cache:
        return _cache[ref]
    how, name = ref.split(":")
    if how == "raw":
        path = RAW / f"{name}.png"
        if not path.exists():
            raise SystemExit(f"missing study {path} — see docs/glyphs.md for its prompt")
        keyed = ROOT / ".garment-key" / f"{name}.png"
        keyed.parent.mkdir(exist_ok=True)
        matte.matte_dark(str(path), str(keyed), size=1024)
        img = Image.open(keyed).convert("RGBA")
    else:
        img = Image.open(KINDS / f"{name}.png").convert("RGBA")
    box = img.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
    if box:
        img = img.crop(box)
    img = normalize(img)
    _cache[ref] = img
    return img


def compose(ref, top, bottom, wide, flip, body, size):
    img = study(ref)
    w, h = img.size
    img = img.crop((0, int(h * top), w, max(int(h * top) + 4, int(h * bottom))))
    if flip:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    bw, bh = BODY_SCALE[body]
    # the garment is redrawn at the body's proportion about its hem, so a boy's coat keeps
    # its hem and loses its width, rather than floating
    target_w = max(8, int(img.size[0] * wide * bw))
    target_h = max(8, int(img.size[1] * bh))
    img = img.resize((target_w, target_h), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(img, ((size - target_w) // 2, size - target_h))
    return canvas


def contact_sheet(size=112):
    cols, gap, pad = 20, 8, 96
    rows = len(LAYERS) * len(BODIES)
    cell = size + gap
    sheet = Image.new("RGB", (pad + cols * cell, 60 + rows * (cell + 18)), (246, 242, 234))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 11)
    except OSError:  # pragma: no cover - font fallback
        font = ImageFont.load_default()
    row = 0
    for layer in LAYERS:
        for body in BODIES:
            y = 40 + row * (cell + 18)
            draw.text((10, y + cell // 2), f"{body}\n{layer}", fill=(24, 24, 24), font=font)
            for col, slug in enumerate(RECIPES[layer]):
                path = OUT / f"{layer}-{slug}-{body}.png"
                if not path.exists():
                    continue
                tile = Image.open(path).convert("RGBA")
                tile = tile.resize((size, size), Image.LANCZOS)
                x = pad + col * cell
                sheet.paste(tile, (x, y), tile)
            row += 1
    out = ROOT / "docs" / "garment-drawer.png"
    out.parent.mkdir(exist_ok=True)
    sheet.save(out)
    print(f"{out} · {sheet.size[0]}×{sheet.size[1]} · {rows} racks of {cols}")


def main(argv):
    parser = argparse.ArgumentParser(description="160 graphite garment thumbnails")
    parser.add_argument("--size", type=int, default=320)
    parser.add_argument("--only", default=None, help="one output name, e.g. inner-undervest-man")
    parser.add_argument("--sheet", action="store_true", help="also write docs/garment-drawer.png")
    parser.add_argument("--tone", type=float, default=0.56)
    args = parser.parse_args(argv)

    OUT.mkdir(parents=True, exist_ok=True)
    made = 0
    for layer in LAYERS:
        for slug, (ref, top, bottom, wide, flip) in RECIPES[layer].items():
            for body in BODIES:
                name = f"{layer}-{slug}-{body}"
                if args.only and args.only != name:
                    continue
                square = compose(ref, top, bottom, wide, flip, body, 1024)
                tmp = ROOT / ".garment-key" / f"{name}.png"
                tmp.parent.mkdir(exist_ok=True)
                square.save(tmp)
                out = OUT / f"{name}.png"
                sketch.sketch(str(tmp), str(out), size=args.size, tone=args.tone)
                made += 1
    print(f"{made} thumbnail(s) · {args.size}px · {OUT.relative_to(ROOT)}")
    if args.sheet:
        contact_sheet()


if __name__ == "__main__":
    main(sys.argv[1:])
