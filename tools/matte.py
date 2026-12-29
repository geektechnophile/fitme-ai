"""
Turn a generated "transparent background" render into a real RGBA icon.

The models paint a checkerboard instead of alpha, and often let it show *through* the
cloth. So the pipeline is:

1. find the checkerboard's two grey tones and match pixels against them;
2. take the biggest non-checker blob as the subject and fill its holes, so the
   silhouette is solid even where the fabric was rendered semi-transparent;
3. repaint those holes with their nearest real cloth pixel (nearest-neighbour in-fill),
   erode and feather the edge, crop, pad, resize and save.

    python3 tools/matte.py raw-icons/foo.png src/assets/icons/foo.png --size 640
"""
import sys

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage


def checker_tones(a):
    """The two neutral greys the model uses for its fake checkerboard."""
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    neutral = (mx - mn) <= 16
    if neutral.sum() < 1000:
        return []
    values = a[neutral][:, 0].astype(np.int32)
    bins = values // 12
    counts = np.bincount(bins)
    tones = []
    for idx in np.argsort(-counts)[:2]:
        if counts[idx] < neutral.sum() * 0.06:
            continue
        sel = neutral & ((a[:, :, 0] // 12) == idx)
        tones.append(np.median(a[sel], axis=0).astype(np.int16))
    return tones


def matte(path, out, size=640, pad=0.04, tol=14):
    img = Image.open(path).convert("RGB")
    a = np.asarray(img).astype(np.int16)
    tones = checker_tones(a)
    if not tones:
        raise SystemExit(f"{path}: no neutral checker tones found")

    checker = np.zeros(a.shape[:2], dtype=bool)
    for tone in tones:
        checker |= np.abs(a - tone).max(axis=2) <= tol
    checker |= (a.max(axis=2) - a.min(axis=2) <= 6) & (a.min(axis=2) >= 244)

    # merge the squares into a field
    checker = ndimage.binary_closing(checker, np.ones((7, 7)), iterations=2)

    # Background: the big checker fields (the outer one, and any patch the model left
    # inside the frame). Speckles of checker inside the cloth stay — they are holes to
    # patch, not background, and dropping them would eat the garment.
    labels, count = ndimage.label(checker)
    if count:
        sizes = ndimage.sum(checker, labels, range(1, count + 1))
        border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
        big = np.where(sizes >= 400, np.arange(1, count + 1), 0)
        big = np.concatenate([big, np.where(np.isin(np.arange(1, count + 1), border), np.arange(1, count + 1), 0)])
        background = np.isin(labels, big[big > 0])
    else:
        background = checker

    free = ~background
    labels, count = ndimage.label(free)
    if not count:
        raise SystemExit(f"{path}: no subject found")
    sizes = ndimage.sum(free, labels, range(1, count + 1))
    subject = labels == (int(np.argmax(sizes)) + 1)

    silhouette = ndimage.binary_fill_holes(subject)
    silhouette = ndimage.binary_closing(silhouette, np.ones((5, 5)), iterations=1)
    silhouette = ndimage.binary_dilation(silhouette, np.ones((3, 3)), iterations=1)

    # where the cloth was see-through, paint it with the nearest solid cloth pixel
    holes = silhouette & checker
    solid = ~checker
    rgb = a.astype(np.uint8).copy()
    if holes.any():
        _, (iy, ix) = ndimage.distance_transform_edt(holes, return_indices=True)
        filled = rgb.copy()
        filled[holes] = rgb[iy[holes], ix[holes]]
        _ = solid
        # soften the patch so it does not look stamped
        blurred = np.asarray(Image.fromarray(filled).filter(ImageFilter.GaussianBlur(2.2)))
        filled[holes] = blurred[holes]
        rgb = filled

    alpha = np.where(silhouette, 255, 0).astype(np.uint8)
    alpha_img = Image.fromarray(alpha, "L").filter(ImageFilter.GaussianBlur(0.9))

    rgba = Image.merge("RGBA", (*Image.fromarray(rgb).split(), alpha_img))
    bbox = rgba.split()[-1].getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    side = max(rgba.size)
    canvas = Image.new("RGBA", (int(side * (1 + pad * 2)), int(side * (1 + pad * 2))), (0, 0, 0, 0))
    canvas.paste(rgba, ((canvas.width - rgba.width) // 2, (canvas.height - rgba.height) // 2), rgba)
    canvas = canvas.resize((size, size), Image.LANCZOS)
    canvas.save(out, optimize=True)

    covered = (np.asarray(canvas)[:, :, 3] > 8).mean()
    print(f"{out}: tones={len(tones)}, subject {covered:.0%}, patched {int(holes.sum())} px, {len(open(out, 'rb').read()) // 1024} KB")


def matte_dark(path, out, size=640, pad=0.04, tol=11):
    """
    For renders asked to sit on a *solid black* background. The key is a colour
    distance from the background sampled at the border, so a navy robe or a charcoal
    vest survives - only pixels that really match the ground are removed. Anything that
    still shows the ground *inside* the silhouette (dark folds, shadow gaps) is repainted
    from the nearest real cloth pixel.
    """
    img = Image.open(path).convert("RGB")
    a = np.asarray(img).astype(np.int16)
    h, w = a.shape[:2]
    band = max(4, min(h, w) // 90)
    ring = np.concatenate(
        [a[:band].reshape(-1, 3), a[-band:].reshape(-1, 3), a[:, :band].reshape(-1, 3), a[:, -band:].reshape(-1, 3)]
    )
    ground = np.median(ring, axis=0)
    near = np.abs(a - ground).max(axis=2) <= tol

    labels, count = ndimage.label(near)
    if count:
        border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
        background = np.isin(labels, border[border > 0])
    else:
        background = near
    # deep shadows inside folds look like the ground; closing the *subject* back over
    # them and filling holes is much safer than deleting every big dark patch.
    background = ndimage.binary_opening(background, np.ones((3, 3)))

    free = ~background
    labels, count = ndimage.label(free)
    if not count:
        raise SystemExit(f"{path}: nothing lit against the ground")
    sizes = ndimage.sum(free, labels, range(1, count + 1))
    silhouette = ndimage.binary_fill_holes(labels == (int(np.argmax(sizes)) + 1))
    silhouette = ndimage.binary_dilation(silhouette, np.ones((3, 3)), iterations=1)

    rgb = a.astype(np.float32)
    holes = silhouette & background
    if holes.any():
        _, (iy, ix) = ndimage.distance_transform_edt(background, return_indices=True)
        rgb[holes] = rgb[iy[holes], ix[holes]]
        for c in range(3):
            rgb[:, :, c] = ndimage.gaussian_filter(rgb[:, :, c], 1.6)

    alpha = np.where(silhouette, 255, 0).astype(np.uint8)
    alpha_img = Image.fromarray(alpha, "L").filter(ImageFilter.GaussianBlur(0.8))
    rgba = Image.merge("RGBA", (*Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8), "RGB").split(), alpha_img))
    bbox = rgba.split()[-1].getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    side = max(rgba.size)
    canvas = Image.new("RGBA", (int(side * (1 + pad * 2)), int(side * (1 + pad * 2))), (0, 0, 0, 0))
    canvas.paste(rgba, ((canvas.width - rgba.width) // 2, (canvas.height - rgba.height) // 2), rgba)
    canvas = canvas.resize((size, size), Image.LANCZOS)
    canvas.save(out, optimize=True)
    covered = (np.asarray(canvas)[:, :, 3] > 8).mean()
    print(f"{out}: black key, ground {tuple(int(v) for v in ground)}, subject {covered:.0%}, patched {int(holes.sum())} px")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    size = 640
    for flag in sys.argv[1:]:
        if flag.startswith("--size"):
            size = int(flag.split("=")[1])
    if "--key=black" in sys.argv:
        matte_dark(args[0], args[1], size=size)
    else:
        matte(args[0], args[1], size=size)
