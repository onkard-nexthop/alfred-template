"""Shared endpoints: /healthz, /api/status, /api/search-index, /api/client-error. Every agent has them.

The agent supplies `app/agent.py`: NAME, VERSION, PKG (its library package), health(),
status_extra(), search_items(), ROUTERS and startup(). The core library comes from `agent.PKG`.
"""

from __future__ import annotations

import importlib
import logging
from types import ModuleType

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from . import agent
from .models import ClientError, Health, Ok, SearchIndex, SearchItem, Status

router = APIRouter()
log = logging.getLogger("uvicorn.error")


def lib(name: str) -> ModuleType:
    return importlib.import_module(f"{agent.PKG}.{name}")


def build_status() -> Status:
    owner, applier, queue = lib("owner"), lib("applier"), lib("queue")
    online = owner.is_online()
    sweep = applier.read_sweep()
    data = {
        "agent": agent.NAME,
        "version": agent.VERSION,
        "online": online,
        "applier": "running" if online else "offline",
        "asks": 0,
        "owner_pid": owner.read_owner().get("pid"),
        "last_sweep": sweep.get("last"),
        "next_sweep": sweep.get("next"),
        "queued": queue.count(),
    }
    data.update(agent.status_extra())
    return Status.model_validate(data)


@router.get("/healthz", response_model=Health)
def healthz():
    # 200 when ok, 503 when not. The 503 body is {"ok": false} so probes read one shape.
    ok = bool(agent.health())
    return JSONResponse({"ok": ok}, status_code=200 if ok else 503)


@router.get("/api/status", response_model=Status)
def api_status():
    return build_status()


@router.get("/api/search-index", response_model=SearchIndex)
def api_search_index():
    return SearchIndex(items=[SearchItem.model_validate(i) for i in agent.search_items()])


@router.post("/api/client-error", response_model=Ok)
def client_error(e: ClientError):
    # One log line. Newlines in the stack become " | " so the line stays whole.
    stack = (e.stack or "").replace("\n", " | ")
    log.warning("client-error url=%s message=%s stack=%s", e.url, e.message, stack)
    return Ok()
