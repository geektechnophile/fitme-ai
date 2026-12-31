"""The body component as one callable (decomposition Phase 5, step 1).

`build_body` is the Person->body step that used to be open-coded inside
`fitme.avatar.build_avatar`: fit a body shape to typed measurements and
measure the result. Everything downstream of the body (skin textures, the
Blender GLB export, the avatar report) stays with the caller — which is what
makes this the future RPC seam: measurements in, (Body, measurements) out,
torch/anny loaded lazily inside the solve and never at import time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only, keeps import torch-free
    from fitme.body.model import Body


def build_body(sex: str, age: float, targets: dict[str, float], *,
               max_iter: int = 40) -> tuple["Body", dict[str, float]]:
    """Fit a body to `targets` (internal measurement names, metres/kg) and measure it."""
    from fitme.body.solve import from_measurements, measurer

    body = from_measurements(sex, age, targets, max_iter=max_iter)
    measured = measurer().measure(body.vertices, body.heads)
    return body, measured
