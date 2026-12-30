"""Archive-level checks; these are not pattern or fit certification."""
import hashlib
import io
from pathlib import Path
import zipfile

import pytest

PROJECT = Path(__file__).resolve().parents[2] / 'uploads' / 'Pink Drees #14.zprj'


def test_pink_dress_native_container_integrity():
    if not PROJECT.exists():
        pytest.skip('optional user-provided Pink Drees project not present')
    with zipfile.ZipFile(PROJECT) as project:
        assert project.testzip() is None
        assert 'Pink Drees #14.zpac' in project.namelist()
        assert 'Pink Drees #14_0.avt' in project.namelist()
        with zipfile.ZipFile(io.BytesIO(project.read('Pink Drees #14.zpac'))) as garment:
            assert garment.testzip() is None
            data = garment.read('Pink Drees #14.pac')
            assert len(data) == 11804487
            assert hashlib.sha256(data).hexdigest() == '4b5b23ae4a8e32f1d4415b3d6ed84b9d8270915002d0c6635caedde62103a385'
        with zipfile.ZipFile(io.BytesIO(project.read('Pink Drees #14_0.avt'))) as avatar:
            assert avatar.testzip() is None
            assert 'Pink Drees #14_0.dan' in avatar.namelist()
