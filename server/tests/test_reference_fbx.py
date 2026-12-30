"""The developer reference audit handles transforms and never assumes UVs are patterns."""
import importlib.util
from collections import namedtuple
from enum import Enum
from pathlib import Path
from types import SimpleNamespace as NS

import pytest


path = Path(__file__).resolve().parents[2] / 'tools' / 'pattern-reference' / 'inspect_fbx.py'
spec = importlib.util.spec_from_file_location('inspect_reference_fbx', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Axis(Enum):
    POSITIVE_X = 0
    POSITIVE_Y = 1
    POSITIVE_Z = 2


Matrix = namedtuple('Matrix', 'c0 c1 c2 c3')


def scene(scale=100, unit=.01, uv=True):
    matrix = Matrix((scale, 0, 0), (0, scale, 0), (0, 0, scale), (10, 0, 0))
    mesh = NS(name='dress', vertices=[(0, 0, 0), (1, 2, 3)], num_vertices=2, num_faces=1,
              num_triangles=1, vertex_uv=NS(exists=uv, values=[(0, 0), (1, 1)]),
              uv_sets=[1] if uv else [], materials=[], skin_deformers=[], blend_deformers=[],
              instances=[NS(name='dress', geometry_to_world=matrix)])
    return NS(settings=NS(unit_meters=unit, axes=NS(right=Axis.POSITIVE_X, up=Axis.POSITIVE_Y,
                                                    front=Axis.POSITIVE_Z)),
              anim_stacks=[], meshes=[mesh])


def test_transforms_and_file_units_are_both_applied():
    result = module.inspect_scene(scene())
    mesh = result['meshes'][0]
    assert mesh['instances'][0]['world_bounds_m']['min'] == pytest.approx([.1, 0, 0])
    assert mesh['instances'][0]['world_bounds_m']['extent'] == pytest.approx([1, 2, 3])
    assert mesh['uv_bounds']['extent'] == [1, 1]
    assert not mesh['instances'][0]['scale_warning']
    assert 'do not establish pattern' in result['limitations'][0]


def test_extreme_scale_missing_uv_and_invalid_values_are_not_hidden():
    result = module.inspect_scene(scene(scale=10000, uv=False))
    mesh = result['meshes'][0]
    assert mesh['instances'][0]['scale_warning'] and mesh['uv_bounds'] is None
    with pytest.raises(ValueError, match='unit scale'):
        module.inspect_scene(scene(unit=float('nan')))
    with pytest.raises(ValueError, match='non-finite'):
        module._bounds(module.np.array([[float('inf'), 0, 0]]))


def test_supplied_clo_exports_when_optional_reader_and_files_are_available():
    pytest.importorskip('ufbx')
    upload = Path(__file__).resolve().parents[2] / 'uploads'
    files = [upload / f'dress{i}.fbx' for i in (2, 3, 4)]
    if not all(p.is_file() for p in files):
        pytest.skip('optional user reference files not present')
    reports = [module.inspect_file(p) for p in files]
    assert [len(r['meshes']) for r in reports] == [1, 1, 1]
    assert [r['meshes'][0]['vertices'] for r in reports] == [160104, 200443, 187896]
    assert [r['meshes'][0]['instances'][0]['scale_warning'] for r in reports] == [False, False, True]
    assert all(r['meshes'][0]['uv_sets'] == 1 for r in reports)
