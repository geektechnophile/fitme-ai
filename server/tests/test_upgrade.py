"""The upgrade prototype is a separate, safely served frontend."""
from pathlib import Path
import sys

import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.server import api  # noqa: E402
from fitme.server.db import Database  # noqa: E402
from fitme.server.storage import DataRoot  # noqa: E402


@pytest.fixture
def app(tmp_path, monkeypatch):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    monkeypatch.setattr(api, "UPGRADE_DIST", tmp_path / "upgrade-dist")
    return api.App(db, root, builder=lambda *args, **kwargs: None, agent=lambda *args: None)


def get(app, path, method="GET"):
    return app.dispatch(method, path, {}, b"")


def test_missing_upgrade_build_explains_how_to_build(app):
    page = get(app, "/upgrade")
    assert page.status == 503
    assert "npm ci" in page.body and "client/upgrade" in page.body
    assert get(app, "/upgrade/assets/missing.js").status == 404


def test_upgrade_page_and_assets_are_isolated(app, tmp_path):
    dist = api.UPGRADE_DIST
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<script src="/upgrade/assets/main-123.js"></script>')
    (dist / "assets" / "main-123.js").write_bytes(b"export {};")
    (dist / "assets" / "style-123.css").write_bytes(b"body{}")
    (dist / "assets" / "man-123.obj").write_bytes(b"v 0 0 0\n")
    secret = tmp_path / "secret.js"
    secret.write_text("private")
    (dist / "assets" / "link.js").symlink_to(secret)
    for route in ("/upgrade", "/upgrade/"):
        page = get(app, route)
        assert page.status == 200 and '/upgrade/assets/main-123.js' in page.body
        assert get(app, route, "HEAD").status == 200
    for name, mime in (("main-123.js", "text/javascript"), ("style-123.css", "text/css"),
                       ("man-123.obj", "text/plain")):
        response = get(app, "/upgrade/assets/" + name)
        assert response.status == 200 and response.ctype.startswith(mime)
        assert isinstance(response.body, bytes)
    for route in ("/upgrade/assets/../index.html", "/upgrade/assets/../../secret.js",
                  "/upgrade/assets/link.js", "/upgrade/assets/missing.js", "/upgrade/index.html"):
        assert get(app, route).status == 404


def test_upgrade_rejects_symlinked_asset_directory(app, tmp_path):
    dist = api.UPGRADE_DIST
    dist.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.js").write_text("private")
    (dist / "assets").symlink_to(outside, target_is_directory=True)
    assert get(app, "/upgrade/assets/private.js").status == 404
