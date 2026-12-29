"""
Turn a generated "transparent background" render into a real RGBA icon.

Image models draw a checkerboard instead of alpha, so the background is keyed out:
neutral, bright pixels that are connected to the border become transparent, the edge is
eroded by a pixel and feathered so no light fringe survives, and the result is cropped,
padded and downscaled to a consistent icon size.

    python3 tools/matte.py raw-icons/foo.png src/assets/icons/foo.png --size 640
"""
import sys
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage


def matte(path, out, size=640, pad=0.04, threshold_neutral=16, threshold_light=150):
    img = Image.open(path).convert("RGB")
    a = np.asarray(img).astype(np.int16)
    mx = a.max(axis=2)
    mn = a.min(axis=2)
    neutral = (mx - mn) <= threshold_neutral
    light = mn >= threshold_light
    candidate = neutral & light

    # keep only the background blob: candidates that touch the image border
    labels, count = ndimage.label(candidate)
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    background = np.isin(labels, border[border > 0])

    # close tiny gaps then erode one pixel so the anti-aliased rim goes with the background
    background = ndimage.binary_closing(background, np.ones((3, 3)), iterations=1)
    background = ndimage.binary_dilation(background, np.ones((3, 3)), iterations=1)

    alpha = np.where(background, 0, 255).astype(np.uint8)
    alpha_img = Image.fromarray(alpha, "L").filter(ImageFilter.GaussianBlur(0.8))

    rgba = Image.merge("RGBA", (*img.split(), alpha_img))
    bbox = rgba.split()[-1].getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    side = max(rgba.size)
    canvas = Image.new("RGBA", (int(side * (1 + pad * 2)), int(side * (1 + pad * 2))), (0, 0, 0, 0))
    canvas.paste(rgba, ((canvas.width - rgba.width) // 2, (canvas.height - rgba.height) // 2), rgba)
    canvas = canvas.resize((size, size), Image.LANCZOS)
    canvas.save(out, optimize=True)
    covered = (np.asarray(canvas)[:, :, 3] > 8).mean()
    print(f"{out}: {canvas.size}, subject covers {covered:.0%}, {len(open(out,'rb').read())//1024} KB")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    size = 640
    for flag in sys.argv[1:]:
        if flag.startswith("--size"):
            size = int(flag.split("=")[1])
    matte(args[0], args[1], size=size)
