"""Compose the garment drawer's studies: 50 garments, drawn at two body proportions.

This is the *source* step, not the output step. `tools/garment-sprite.py` traces what this
module composes into one SVG sprite (100 symbols); no per-garment image files are written.

The old header, for the record: 4 bodies × 2 layers × 20 garments = 160 graphite studies.

The drawer is not 500 separately photographed garments — it is **fifty base studies**, and
each of the twenty-five garments on a rack is one of them. Two things are true and worth stating:

1. A garment here is *a block plus numbers*, so several garments share a block: the greatcoat,
   the storm coat and the carrick are the same coat block at three lengths, and their icons
   are the same study **cropped at that length**. The crop is not a stand-in, it is the
   garment.
2. Each body redraws the study at its own proportion (a boy's coat is narrower and shorter
   than a man's), so the four bodies each get their own file.

Sources, in order of preference:

    raw-icons/<layer>-<slug>.png   a fresh study shot on a black ground (matte'd here)
    src/assets/icons/<kind>.png    the per-block renders the atelier already ships

Two proportion classes stand in for the four bodies: **adult** (man, woman) and **child**
(boy, girl). They are the same garment cut at two proportions, which is exactly what the
drawer shows — 50 garments × 2 classes = the sprite's 100 symbols.

    python3 tools/garment-sprite.py      # compose + trace + write src/assets/garment-sprite.svg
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

# the four bodies are drawn as two proportion classes: the drawer's glyph does not care
# whether the wearer is a man or a woman, only whether the coat is an adult's or a child's
CLASSES = {"adult": ("man", "woman"), "child": ("boy", "girl")}
CLASS_SCALE = {"adult": BODY_SCALE["man"], "child": BODY_SCALE["boy"]}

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
        "leggings": ("raw:inner-leggings", 0.0, 1.0, 1.0, False),
        "shorts": ("kind:shorts", 0.0, 1.0, 1.0, False),
        "suit": ("kind:jumpsuit", 0.0, 1.0, 1.0, False),
        "waistcoat": ("raw:inner-waistcoat", 0.0, 1.0, 1.0, False),
        "hood": ("kind:hoodie", 0.0, 1.0, 1.0, False),
        "robe": ("kind:robe", 0.0, 0.95, 1.0, False),
        "stays": ("raw:inner-stays", 0.0, 1.0, 1.0, False),
        "pinafore": ("raw:inner-pinafore", 0.0, 1.0, 1.0, False),
        "thermal": ("raw:inner-henley", 0.0, 0.94, 1.1, False),
        "pajama": ("raw:inner-shirt", 0.0, 0.86, 1.12, True),
        "brief": ("kind:shorts", 0.0, 0.44, 0.88, False),
        "bloomer": ("kind:shorts", 0.0, 0.52, 1.08, True),
        "bodysuit": ("raw:inner-field-tee", 0.0, 0.86, 0.9, True),
        "slip": ("raw:inner-chemise", 0.0, 0.9, 0.97, True),
    },
    "outer": {
        "greatcoat": ("raw:outer-greatcoat", 0.0, 1.0, 1.0, False),
        "carrick": ("raw:outer-carrick", 0.0, 1.0, 1.0, False),
        "stormcoat": ("kind:coat", 0.0, 1.0, 1.0, False),
        "cloak": ("kind:cape", 0.0, 1.0, 1.0, False),

        "ritual-robe": ("kind:robe", 0.0, 1.0, 1.04, True),
        "open-robe": ("kind:robe", 0.0, 0.8, 1.0, False),
        "gilet": ("kind:vest", 0.0, 1.0, 1.0, False),
        "field-vest": ("raw:outer-field-vest", 0.0, 1.0, 1.0, False),
        "hooded-coat": ("kind:hoodie", 0.0, 1.0, 1.02, False),
        "hearth-hood": ("kind:hoodie", 0.0, 0.8, 1.0, False),
        "overshirt": ("kind:shirt", 0.0, 1.0, 1.0, True),
        "shacket": ("raw:outer-shacket", 0.0, 1.0, 1.0, False),

        "over-trousers": ("kind:trousers", 0.0, 1.0, 1.12, False),
        "overdress": ("kind:dress", 0.0, 1.0, 1.02, False),
        "surcoat": ("kind:dress", 0.0, 0.78, 1.0, True),
        "apron-skirt": ("kind:skirt", 0.0, 0.95, 1.05, False),
        "poncho": ("raw:outer-poncho", 0.0, 1.0, 1.0, False),
        "parka": ("kind:coat", 0.0, 1.0, 1.14, False),
        "puffer": ("kind:coat", 0.0, 0.72, 1.18, True),
        "blazer": ("kind:coat", 0.0, 0.7, 0.98, False),
        "cardigan": ("kind:robe", 0.0, 0.74, 0.96, True),
        "gown": ("kind:dress", 0.0, 1.0, 0.9, False),
        "chino": ("kind:trousers", 0.0, 0.94, 0.98, False),
        "cargo": ("kind:shorts", 0.0, 0.54, 1.16, False),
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
    """One garment at one body's proportion, on a transparent square."""
    img = study(ref)
    w, h = img.size
    img = img.crop((0, int(h * top), w, max(int(h * top) + 4, int(h * bottom))))
    if flip:
        img = img.transpose(Image.FLIP_LEFT_RIGHT)
    bw, bh = CLASS_SCALE.get(body, BODY_SCALE.get(body, (1.0, 1.0)))
    # the garment is redrawn at the body's proportion about its hem, so a boy's coat keeps
    # its hem and loses its width, rather than floating
    target_w = max(8, int(img.size[0] * wide * bw))
    target_h = max(8, int(img.size[1] * bh))
    img = img.resize((target_w, target_h), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(img, ((size - target_w) // 2, size - target_h))
    return canvas


def studies():
    """Every garment the drawer shows, with the recipe that draws it.

    Yields `(layer, slug, body_class, reference, crop_top, crop_bottom, wide, flip)`; the
    sprite tool consumes exactly this, and it is the only place the 80 are enumerated.
    """
    for layer in LAYERS:
        for slug, (ref, top, bottom, wide, flip) in RECIPES[layer].items():
            for body_class in CLASSES:
                yield layer, slug, body_class, ref, top, bottom, wide, flip


def main(argv):
    parser = argparse.ArgumentParser(description="compose the drawer's studies (no files written)")
    parser.add_argument("--size", type=int, default=1024)
    args = parser.parse_args(argv)
    print(f"{len(list(studies()))} studies · {len(RECIPES['inner'])} innerwear + {len(RECIPES['outer'])} outerwear × {len(CLASSES)} classes")


if __name__ == "__main__":
    main(sys.argv[1:])
