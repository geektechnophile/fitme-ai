"""The upgrade prototype is a separate, safely served frontend."""
from pathlib import Path
import sys
import json
import re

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
    upgrade = tmp_path / "upgrade"
    monkeypatch.setattr(api, "UPGRADE_ROOT", upgrade)
    monkeypatch.setattr(api, "UPGRADE_DIST", upgrade / "built")
    monkeypatch.setattr(api, "UPGRADE_MODELS", upgrade / "assets-obj")
    return api.App(db, root, builder=lambda *args, **kwargs: None, agent=lambda *args: None)


def get(app, path, method="GET"):
    return app.dispatch(method, path, {}, b"")


def test_missing_upgrade_files_are_reported(app):
    page = get(app, "/upgrade")
    assert page.status == 503
    assert "files are missing" in page.body and "client/upgrade/built" in page.body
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
    dist.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "private.js").write_text("private")
    (dist / "assets").symlink_to(outside, target_is_directory=True)
    assert get(app, "/upgrade/assets/private.js").status == 404


def test_upgrade_models_are_discovered_and_restricted(app, tmp_path):
    models = api.UPGRADE_MODELS
    models.mkdir(parents=True)
    (models / "one.obj").write_bytes(b"v 0 0 0\n")
    (models / "two.OBJ").write_bytes(b"v 1 0 0\n")
    (models / "private.txt").write_text("not a model")
    outside = tmp_path / "outside.obj"
    outside.write_text("private")
    (models / "link.obj").symlink_to(outside)
    manifest = get(app, "/upgrade/models.json")
    assert manifest.status == 200
    assert json.loads(manifest.body) == {"models": ["one.obj", "two.OBJ"]}
    assert get(app, "/upgrade/assets-obj/one.obj").body == b"v 0 0 0\n"
    assert get(app, "/upgrade/assets-obj/two.OBJ", "HEAD").status == 200
    for route in ("/upgrade/assets-obj/../outside.obj", "/upgrade/assets-obj/link.obj",
                  "/upgrade/assets-obj/private.txt", "/upgrade/assets-obj/missing.obj"):
        assert get(app, route).status == 404
    # The server discovers a newly added model without rebuilding the frontend.
    (models / "new.obj").write_text("v 2 0 0\n")
    assert "new.obj" in json.loads(get(app, "/upgrade/models.json").body)["models"]


def test_shipped_upgrade_bundle_and_models_work_without_node(tmp_path):
    root = DataRoot(tmp_path / "data")
    db = Database(root.root / "app.db")
    application = api.App(db, root, builder=lambda *args, **kwargs: None, agent=lambda *args: None)
    page = get(application, "/upgrade")
    assert page.status == 200
    urls = re.findall(r'(?:src|href)="(/upgrade/assets/[^" ]+)"', page.body)
    assert len(urls) >= 2
    for url in urls:
        response = get(application, url)
        assert response.status == 200
        if url.endswith(".js"):
            assert b"models.json" in response.body and b"assets-obj/" in response.body
    models = json.loads(get(application, "/upgrade/models.json").body)["models"]
    assert "EmperorSketchfab.obj" in models
    assert get(application, "/upgrade/assets-obj/EmperorSketchfab.obj").status == 200
