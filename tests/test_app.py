"""The shared health check and the SPA fallback. The built app is a temp dir, never web/dist."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.setdefault("ALFRED_DATA_ROOT", tempfile.mkdtemp(prefix="alfred-app-test-"))
os.environ.setdefault("ALFRED_STATE_ROOT", tempfile.mkdtemp(prefix="alfred-app-test-queue-"))

import pytest
from fastapi.testclient import TestClient

from app import main

INDEX = "<!doctype html><title>Alfred</title><div id=root></div>"


@pytest.fixture
def static_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point `STATIC_DIR` at a fresh, empty temp dir before the app is built.

    `app.spa.install` reads `STATIC_DIR` once, at `create_app()` time, so the env var has to
    be set before that call, not after (there is no `main.STATIC` attribute to monkeypatch
    post-import any more).
    """
    root = tmp_path / "static"
    root.mkdir()
    monkeypatch.setenv("STATIC_DIR", str(root))
    return root


@pytest.fixture
def client(static_dir: Path):
    with TestClient(main.create_app()) as c:
        yield c


@pytest.fixture
def static(static_dir: Path) -> Path:
    """The same dir `client` already pointed `STATIC_DIR` at, now with a built app in it."""
    (static_dir / "index.html").write_text(INDEX)
    (static_dir / "favicon.svg").write_text("<svg/>")
    (static_dir / "site.webmanifest").write_text('{"name": "Alfred"}')
    return static_dir


def test_healthz(client: TestClient) -> None:
    assert client.get("/healthz").status_code == 200


@pytest.mark.parametrize("path", [
    "/", "/board", "/projects", "/projects/work", "/people", "/people/alex-example",
    "/tasks/fix-login-timeout", "/log", "/log/2026-10-05", "/review", "/history",
    "/no/such/page",
])
def test_every_page_serves_the_app(client: TestClient, static: Path, path: str) -> None:
    r = client.get(path)
    assert r.status_code == 200
    assert r.text == INDEX


def test_root_files_are_served(client: TestClient, static: Path) -> None:
    assert client.get("/favicon.svg").text == "<svg/>"
    manifest = client.get("/site.webmanifest")
    assert manifest.headers["content-type"].startswith("application/manifest+json")
    assert manifest.json() == {"name": "Alfred"}


def test_unknown_api_path_is_a_json_404(client: TestClient, static: Path) -> None:
    for path in ("/api/nope", "/api"):
        r = client.get(path)
        assert r.status_code == 404
        assert r.json() == {"error": "not found"}


def test_path_cannot_leave_the_static_dir(client: TestClient, static: Path) -> None:
    (static.parent / "secret.txt").write_text("secret")
    r = client.get("/..%2fsecret.txt")
    assert "secret" not in r.text


def test_no_build_is_a_json_404(client: TestClient) -> None:
    """`static_dir` exists but is empty (no `index.html`): a build that never ran."""
    r = client.get("/")
    assert r.status_code == 404
    assert r.json() == {"error": "not found"}


def test_jinja_leftovers_serve_the_app(client: TestClient, static: Path) -> None:
    """The old /static and /partials routes are gone. They fall through to the app like any path."""
    assert client.get("/static/app.js").text == INDEX
    assert client.get("/partials/status").text == INDEX
