"""Parametric body built on Anny (Apache-2.0).

Units are metres, Z is up, the body faces -Y and its left side is +X. The rest pose is an A-pose.
Torch and Anny are imported lazily so the API process never loads them.
"""

from __future__ import annotations

import functools
import warnings
from dataclasses import asdict, dataclass, field

import numpy as np

# Anny ships this WHO-calibrated mapping between years and its own age axis.
AGE_YEARS = np.array([0, 1, 4, 11, 16, 18, 64, 110], float)
AGE_PARAM = np.array([0, 0.05, 0.22, 0.42, 0.67, 0.77, 0.83, 1.0], float)

# Local controls the solvers may use. Everything else stays at the model average.
LOCAL_CONTROLS = (
    "measure-bust-circ-incr",
    "measure-underbust-circ-incr",
    "measure-waist-circ-incr",
    "measure-hips-circ-incr",
    "measure-neck-circ-incr",
    "measure-thigh-circ-incr",
    "measure-calf-circ-incr",
    "measure-upperarm-circ-incr",
    "measure-shoulder-dist-incr",
    "upperlegs-height-incr",
    "lowerlegs-height-incr",
    "torso-scale-depth-incr",
    "hip-scale-depth-incr",
    "stomach-pregnant-incr",
    "buttocks-volume-incr",
    "measure-upperarm-length-incr",
    "measure-lowerarm-length-incr",
    "measure-wrist-circ-incr",
    "measure-ankle-circ-incr",
    "measure-napetowaist-dist-incr",
    "hip-scale-vert-incr",
    "head-scale-horiz-incr",
    "head-scale-depth-incr",
    "head-scale-vert-incr",
)

ARM = ("upperarm", "lowerarm", "wrist", "finger", "metacarpal")
HEAD = ("neck02", "neck03", "head", "eye")
FOOT = ("foot", "toe")


@dataclass
class Shape:
    """Everything needed to rebuild a body exactly."""

    sex: str = "female"
    age: float = 30.0
    weight: float = 0.5
    muscle: float = 0.5
    height: float = 0.5
    proportions: float = 0.5
    local: dict[str, float] = field(default_factory=dict)
    scale: float = 1.0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> Shape:
        return cls(**data)

    @property
    def gender_axis(self) -> float:
        """0 is male and 1 is female. Bodies only differ clearly from puberty on."""
        maturity = float(np.interp(self.age, [8, 16], [0.35, 1.0]))
        return 0.5 + (0.5 if self.sex == "female" else -0.5) * maturity


@dataclass
class Body:
    vertices: np.ndarray  # (V, 3)
    faces: np.ndarray  # (F, 4) quads
    bones: list[str]
    parents: list[int]
    heads: np.ndarray  # (B, 3)
    poses: np.ndarray  # (B, 4, 4) rest orientation of every bone
    weight_idx: np.ndarray  # (V, K)
    weight_val: np.ndarray  # (V, K)
    uv: np.ndarray  # (F, 4, 2)
    shape: Shape

    @property
    def stature(self) -> float:
        return float(np.ptp(self.vertices[:, 2]))

    def bone(self, name: str) -> np.ndarray:
        return self.heads[self.bones.index(name)]

    def save(self, path) -> None:
        import json

        np.savez_compressed(
            path,
            vertices=self.vertices.astype(np.float32),
            faces=self.faces.astype(np.int32),
            bones=np.array(self.bones),
            parents=np.array(self.parents, np.int32),
            heads=self.heads.astype(np.float32),
            poses=self.poses.astype(np.float32),
            weight_idx=self.weight_idx.astype(np.int16),
            weight_val=self.weight_val.astype(np.float32),
            uv=self.uv.astype(np.float32),
            shape=json.dumps(self.shape.to_dict()),
        )

    @classmethod
    def load(cls, path) -> Body:
        import json

        with np.load(path, allow_pickle=False) as d:
            return cls(
                vertices=d["vertices"].astype(np.float64),
                faces=d["faces"],
                bones=[str(b) for b in d["bones"]],
                parents=[int(p) for p in d["parents"]],
                heads=d["heads"].astype(np.float64),
                poses=d["poses"].astype(np.float64),
                weight_idx=d["weight_idx"].astype(np.int64),
                weight_val=d["weight_val"].astype(np.float64),
                uv=d["uv"].astype(np.float64),
                shape=Shape.from_dict(json.loads(str(d["shape"]))),
            )


@functools.lru_cache(maxsize=1)
def _anny():
    warnings.filterwarnings("ignore")
    import warp

    # set before anny starts it: a missing graphics card is not a problem here
    warp.config.log_level = warp.LOG_ERROR
    import anny
    import torch

    model = anny.Anny(local_changes=list(LOCAL_CONTROLS), topology="anny-quads")
    return model.to(torch.float32).eval()


def topology() -> dict:
    """Mesh data that never changes between bodies."""
    m = _anny()
    parents = [int(p) for p in m.bone_parents]
    uv = m.texture_coordinates.numpy()[m.face_texture_coordinate_indices.numpy()]
    return {
        "faces": m.faces.numpy().astype(np.int64),
        "bones": list(m.bone_labels),
        "parents": parents,
        "weight_idx": m.vertex_bone_indices.numpy().astype(np.int64),
        "weight_val": m.vertex_bone_weights.numpy().astype(np.float64),
        "uv": uv.astype(np.float64),
    }


def _forward(shapes: list[Shape]):
    import torch

    m = _anny()
    n = len(shapes)

    def col(values):
        return torch.tensor(np.asarray(values, np.float32))

    phenotype = {
        "gender": col([s.gender_axis for s in shapes]),
        "age": col([np.interp(s.age, AGE_YEARS, AGE_PARAM) for s in shapes]),
        "muscle": col([s.muscle for s in shapes]),
        "weight": col([s.weight for s in shapes]),
        "height": col([s.height for s in shapes]),
        "proportions": col([s.proportions for s in shapes]),
    }
    local = {k: col([s.local.get(k, 0.0) for s in shapes]) for k in LOCAL_CONTROLS}
    pose = torch.eye(4)[None, None].repeat(n, m.bone_count, 1, 1)
    with torch.no_grad():
        return m(pose_parameters=pose, phenotype_kwargs=phenotype, local_changes_kwargs=local)


def batch(shapes: list[Shape]) -> tuple[np.ndarray, np.ndarray]:
    """Vertices (N, V, 3) and bone heads (N, B, 3) for many shapes, feet on the ground."""
    out = _forward(shapes)
    v = out["rest_vertices"].numpy().astype(np.float64)
    heads = out["rest_bone_heads"].numpy().astype(np.float64)
    scale = np.array([s.scale for s in shapes])[:, None, None]
    v *= scale
    heads *= scale
    floor = v[..., 2].min(axis=1)[:, None]
    v[..., 2] -= floor
    heads[..., 2] -= floor
    return v, heads


def build(shape: Shape) -> Body:
    out = _forward([shape])
    v = out["rest_vertices"][0].numpy().astype(np.float64) * shape.scale
    heads = out["rest_bone_heads"][0].numpy().astype(np.float64) * shape.scale
    poses = out["rest_bone_poses"][0].numpy().astype(np.float64)
    floor = v[:, 2].min()
    v[:, 2] -= floor
    heads[:, 2] -= floor
    poses[:, :3, 3] = heads
    return Body(vertices=v, heads=heads, poses=poses, shape=shape, **topology())
