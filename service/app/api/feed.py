"""Read endpoints for the status feed: sync, changes, asks, preview and the palette index."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import models, store

router = APIRouter(prefix="/api")


@router.get("/sync", response_model=models.Sync)
def sync() -> models.Sync:
    """Which intents still wait, which failed, and whether a drain has landed."""
    return models.Sync(**store.sync_state())


@router.get("/index", response_model=models.PaletteIndex)
def index() -> models.PaletteIndex:
    """Titles for the command palette."""
    return models.PaletteIndex(**store.palette_index())


@router.get("/changes", response_model=models.Changes)
def changes(since: str = "") -> models.Changes:
    """The "since you last looked" list on Today."""
    items = store.events_since(since, limit=40) if since else []
    return models.Changes(since=since, changes=models.events_out(items))


@router.get("/asks", response_model=models.AskList)
def asks() -> models.AskList:
    """Recent Tell Alfred prompts and their replies."""
    return models.AskList(asks=[models.AskState.of(a) for a in store.recent_asks(5)])


@router.get("/asks/{ask_id}", response_model=models.AskState, responses=models.NOT_FOUND)
def ask(ask_id: str) -> models.AskState:
    item = store.ask_status(ask_id)
    if item is None:
        raise HTTPException(404, "Ask not found")
    return models.AskState.of(item)


@router.get("/preview", response_model=models.Preview, responses=models.NOT_FOUND)
def preview(ref: str = "") -> models.Preview:
    """What a hover card shows for one reference."""
    found = store.preview(ref)
    if found is None:
        raise HTTPException(404, "No preview for that reference")
    return models.Preview(**found)
