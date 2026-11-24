"""The web app. It holds no credentials. It reads and writes the state dir and serves the UI.

Shared by every agent. The agent's behavior comes from `app/agent.py`.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import agent, errors, shared, spa


@asynccontextmanager
async def lifespan(_):
    agent.startup()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title=agent.NAME.capitalize(), version=agent.VERSION, docs_url=None, redoc_url=None,
                  lifespan=lifespan)
    errors.install(app)
    app.include_router(shared.router)
    for router in agent.ROUTERS:
        app.include_router(router)
    spa.install(app)
    return app


app = create_app()
