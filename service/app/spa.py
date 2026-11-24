"""The static mount and the SPA fallback. Shared by every agent.

`STATIC_DIR` names the built web app (default /srv/static). Call `install` last: the fallback
matches every path the API routes did not take.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .errors import error_body


def install(app: FastAPI) -> None:
    static = Path(os.environ.get("STATIC_DIR", "/srv/static"))
    if (static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            return error_body(404, "not found")
        root = static.resolve()
        f = (root / path).resolve()
        if path and f.is_file() and root in f.parents:
            # Root files from web/public: favicon set and the manifest.
            if f.suffix == ".webmanifest":
                return FileResponse(f, media_type="application/manifest+json")
            return FileResponse(f)
        index = root / "index.html"
        if not index.is_file():
            return error_body(404, "not found")
        return FileResponse(index)
