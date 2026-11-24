"""Filesystem layout. Standard library only, so the web container can import it.

Alfred already used `ALFRED_DATA_ROOT` (the read-only repo mount, `/data` in the
container) and `ALFRED_STATE_ROOT` (the read-write state volume) before this package
existed. Those two names are kept so the container env (`service/compose.yaml`) and
every existing caller need no change. `ALFRED_REPO` is the shared name the other
agents' `paths.py` use (see Warden's `tests/test_gitops.py`); `repo_root()` honors it
first and falls back to `ALFRED_DATA_ROOT`.
"""

from __future__ import annotations

import functools
import os
import subprocess
import sys
from pathlib import Path

_FALLBACK_LIVE_REPO = Path.home() / "alfred"


class LiveStateRefused(RuntimeError):
    """Code that must not touch live data tried to. Raised under pytest, or from a worktree."""


def unsafe_context() -> bool:
    """True under pytest, or when this file lives in a `.claude/worktrees` checkout."""
    return ("PYTEST_CURRENT_TEST" in os.environ or "pytest" in sys.modules
            or "/.claude/worktrees/" in str(Path(__file__).resolve()))


def live_state_default() -> Path:
    """The state dir a plain run uses. It ignores ALFRED_STATE_ROOT."""
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return (Path(base) / "alfred").resolve()


@functools.lru_cache(maxsize=1)
def _main_checkout() -> Path:
    here = Path(__file__).resolve().parent
    try:
        out = subprocess.run(["git", "-C", str(here), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                             capture_output=True, text=True, timeout=10)
        if out.returncode == 0 and out.stdout.strip():
            return Path(out.stdout.strip()).resolve().parent
    except (OSError, subprocess.SubprocessError):
        pass
    return _FALLBACK_LIVE_REPO


def live_repo() -> Path:
    """The live data repo: the main checkout. Tests monkeypatch this."""
    return _main_checkout()


def check_state_write(path: Path | str) -> None:
    """Refuse a write into the live state dir from an unsafe context."""
    if not unsafe_context():
        return
    live = live_state_default()
    p = Path(path).resolve()
    if p == live or live in p.parents:
        raise LiveStateRefused(f"refusing to touch live state {p} from a test or worktree")


def check_repo_write(path: Path | str) -> None:
    """Refuse a write into the live data repo from a test. Linked worktrees inside it stay allowed."""
    # In-process only. A child process inherits PYTEST_CURRENT_TEST, and a clone's own applier
    # would see the clone as the main checkout and refuse its own repo.
    if "pytest" not in sys.modules:
        return
    live = Path(live_repo()).resolve()
    p = Path(path).resolve()
    if p != live and live not in p.parents:
        return
    if (live / ".claude" / "worktrees") in p.parents:
        return
    raise LiveStateRefused(f"refusing to write the live data repo {p} from a test")


def repo_root() -> Path:
    return Path(
        os.environ.get("ALFRED_REPO")
        or os.environ.get("ALFRED_DATA_ROOT")
        or Path(__file__).resolve().parent.parent
    )


def home() -> Path:
    h = Path(os.environ.get("ALFRED_STATE_ROOT") or Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "alfred")
    check_state_write(h)
    return h


def queue_dir() -> Path:
    return home() / "queue"


def runs_dir() -> Path:
    return home() / "runs"


def lock_file() -> Path:
    return home() / "applier.lock"


def waiter_lock_file() -> Path:
    return home() / "waiter.lock"


def heartbeat_file() -> Path:
    return home() / "heartbeat"


def owner_file() -> Path:
    return home() / "owner.json"


def ensure_dirs() -> None:
    for d in (home(), queue_dir(), queue_dir() / "claimed", runs_dir()):
        d.mkdir(parents=True, exist_ok=True)
