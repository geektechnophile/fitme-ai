"""Draws fitme/data/body_regions.png: which parts of the skin are vest, shorts, eye, iris and pupil.

The map is drawn once, on an average adult, in the body's texture space. Every body shares that
texture space, so the suit sits on the same patch of skin whatever the wearer's size or age.
"""

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import distance_transform_edt

sys.path.insert(0, str(Path(__file__).parent.parent))

from fitme.body import model  # noqa: E402
from fitme.body.measure import Measurer  # noqa: E402
from fitme.body.model import ARM, Shape  # noqa: E402

SIZE, OVER = 1024, 2  # final width in pixels, and how finely edges are drawn before shrinking


def rasterise(uv: np.ndarray, values: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Interpolate per-corner `values` (T, 3, K) over triangles `uv` (T, 3, 2)."""
    out = np.zeros((n, n, values.shape[2]), np.float32)
    hit = np.zeros((n, n), bool)
    p = np.stack([uv[..., 0] * n, (1 - uv[..., 1]) * n], -1)  # image rows run downwards
    for t, val in zip(p, values, strict=True):
        x0, y0 = np.floor(t.min(0)).astype(int).clip(0, n - 1)
        x1, y1 = np.ceil(t.max(0)).astype(int).clip(0, n - 1)
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        a, b, c = t
        den = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(den) < 1e-12:
            continue
        w0 = ((b[1] - c[1]) * (gx - c[0]) + (c[0] - b[0]) * (gy - c[1])) / den
        w1 = ((c[1] - a[1]) * (gx - c[0]) + (a[0] - c[0]) * (gy - c[1])) / den
        w2 = 1 - w0 - w1
        inside = (w0 >= -1e-3) & (w1 >= -1e-3) & (w2 >= -1e-3)
        rows, cols = np.nonzero(inside)
        w = np.stack([w0[inside], w1[inside], w2[inside]], 1)
        out[y0 + rows, x0 + cols] = w @ val
        hit[y0 + rows, x0 + cols] = True
    return out, hit


def main() -> None:
    b = model.build(Shape(sex="female", age=30))
    m = Measurer.of(b)
    v, st = b.vertices, b.stature
    bones = np.array(b.bones)

    def share(prefixes) -> np.ndarray:
        """How much of each vertex follows the bones with these names."""
        own = np.array([n.startswith(prefixes) for n in bones])
        return (own[b.weight_idx] * b.weight_val).sum(1)

    data = np.column_stack([v, share(ARM), share(("eye",))])
    f = b.faces
    tri = np.concatenate([f[:, [0, 1, 2]], f[:, [0, 2, 3]]])
    uv = np.concatenate([b.uv[:, [0, 1, 2]], b.uv[:, [0, 2, 3]]])
    n = SIZE * OVER
    img, hit = rasterise(uv, data[tri], n)
    near = distance_transform_edt(~hit, return_distances=False, return_indices=True)
    img = img[near[0], near[1]]  # carry colours past the edges of each island, so no seams show
    x, y, z = np.abs(img[..., 0]), img[..., 1], img[..., 2]
    arm, eye = img[..., 3], img[..., 4]

    # neckline: a shallow scoop in front, higher at the back
    trunk = ~(m.is_arm | m.is_head)
    half = 0.046 * st
    ridge = v[trunk & (np.abs(np.abs(v[:, 0]) - half) < 0.008 * st)]
    top = ridge[ridge[:, 2].argmax()]
    depth = np.where(y < top[1], 0.055 * st, 0.018 * st)
    drop = np.clip((top[2] - z) / depth, 0, 1)
    neck = (z > top[2]) | ((x < half * np.sqrt(1 - drop**2)) & (drop < 1))
    # armholes run from the shoulder strap down to the armpit
    pit = v[m.arm_seam][v[m.arm_seam][:, 2].argmin()]
    t = np.clip((z - pit[2]) / (top[2] - pit[2]), 0, 1)
    edge = abs(pit[0]) * 1.03 + (half + 0.036 * st - abs(pit[0]) * 1.03) * np.sqrt(t)
    sleeve = (arm > 0.5) | ((x > edge) & (z > pit[2]))
    # legs end above the knee, square to the thigh
    hip, knee = b.bone("upperleg01.L"), b.bone("lowerleg01.L")
    axis = knee - hip
    down = ((x - hip[0]) * axis[0] + (y - hip[1]) * axis[1] + (z - hip[2]) * axis[2]) / (axis @ axis)
    eye = eye > 0.5
    suit = ~neck & ~sleeve & (down < 0.52) & ~eye & (z < top[2])

    # iris and pupil: rings round the direction of gaze
    iris, pupil = np.zeros_like(eye), np.zeros_like(eye)
    centre = b.bone("eye.L")
    ball = v[share(("eye.L",)) > 0.5]
    centre = (ball.max(0) + ball.min(0)) / 2
    ray = np.stack([x - centre[0], y - centre[1], z - centre[2]], -1)
    ray /= np.maximum(np.linalg.norm(ray, axis=-1, keepdims=True), 1e-9)
    angle = np.degrees(np.arccos(np.clip(-ray[..., 1], -1, 1)))
    iris, pupil = eye & (angle < 25), eye & (angle < 11)

    upper = z > m.landmarks(v)["waist"]
    layers = np.stack([suit & upper, suit & ~upper, eye, iris, pupil], -1).astype(np.float32)
    layers = layers.reshape(SIZE, OVER, SIZE, OVER, -1).mean((1, 3))
    path = Path(__file__).parent.parent / "fitme" / "data" / "body_regions.png"
    # stored as grey strips stacked in one picture, so no viewer can premultiply the channels
    Image.fromarray((layers.transpose(2, 0, 1).reshape(-1, SIZE) * 255).round().astype(np.uint8),
                    "L").save(path, optimize=True)
    print("wrote", path, path.stat().st_size // 1024, "KB; suit covers",
          f"{layers[..., :2].sum(-1).mean():.0%} of the texture")


if __name__ == "__main__":
    main()
