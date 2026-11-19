"""Alfred's side of the shared app core. `main.py` and `shared.py` read these names.

The repo is bind-mounted read-only, so the web process cannot modify it. Edits go to a
queue as *intents*, on a separate volume, and `alfred.applier_agent` (run by the host
applier, `bin/alfred apply`) turns them into commits. See service/README.md, "The rule"."""

from __future__ import annotations

from fastapi import APIRouter

from . import store
from .api import feed, log as log_api, pages, writes

NAME = "alfred"
VERSION = "0.1.0"
PKG = "alfred"
ROUTERS: list[APIRouter] = [pages.router, log_api.router, feed.router, writes.router]
# Errors of this agent that the web answers with their own message: exception type -> status.
ERRORS: dict[type[Exception], int] = {}


def startup() -> None:
    pass  # Alfred has no database. The repo mount is read-only; nothing to init.


def health() -> bool:
    return store.DATA_ROOT.is_dir()


def status_extra() -> dict:
    """`asks`: edits and Tell Alfred prompts waiting for Alfred (`store.waiting_count()`: the queued
    edits Today lists as pending plus open prompts). The shell shows this as a badge.
    `lines`: the status popover's text (edits queued, last/next sweep) — ui-round2.md item 6.

    `online`, `applier` and `queued` come from the generic skeleton (owner.py/applier.py/
    queue.py) now, not from here.
    """
    return {"asks": store.waiting_count(), "lines": store.status_lines()}


def search_items() -> list[dict]:
    """Tasks, projects and people, for the command palette."""
    return store.search_items()
