"""The built web app can be served from the API process (single origin for every client)."""

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
def web_dir(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>MIRA</title>")
    (tmp_path / "assets" / "app-abc123.js").write_text("console.log(1)")
    return tmp_path


async def _client(settings):
    app = create_app(settings)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_serves_index_assets_and_spa_routes(web_dir):
    async with await _client(Settings(web_dir=str(web_dir))) as c:
        root = await c.get("/")
        assert root.status_code == 200 and "<title>MIRA</title>" in root.text
        assert root.headers["cache-control"] == "no-cache"

        asset = await c.get("/assets/app-abc123.js")
        assert asset.text == "console.log(1)"
        assert "immutable" in asset.headers["cache-control"]

        deep = await c.get("/tasks/123")
        assert "<title>MIRA</title>" in deep.text


async def test_api_paths_are_not_swallowed(web_dir):
    async with await _client(Settings(web_dir=str(web_dir))) as c:
        missing = await c.get("/api/v1/does-not-exist")
        assert missing.status_code == 404
        assert "<title>" not in missing.text
        health = await c.get("/api/v1/health/live")
        assert health.status_code == 200


async def test_path_traversal_falls_back_to_index(web_dir, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside") / "private.txt"
    outside.write_text("do not serve")
    async with await _client(Settings(web_dir=str(web_dir))) as c:
        r = await c.get(f"/..%2F{outside.parent.name}%2Fprivate.txt")
        assert "do not serve" not in r.text


async def test_without_web_dir_root_is_404():
    async with await _client(Settings()) as c:
        assert (await c.get("/")).status_code == 404
