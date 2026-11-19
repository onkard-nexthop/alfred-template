"""Git commands that write the index or refs, safe against a leftover `index.lock`. The same in every agent.

A git command killed in flight leaves an empty `index.lock` behind, and every later write fails
with exit 128. `git_write` clears the way first. A lock gets `WAIT_SECONDS` to go away. A lock that
stays, is older than `STALE_SECONDS` and has no live git command in the repo is removed, with one
warning line. Any other lock raises `GitBusy`, an OSError, so callers that catch OSError keep working.

Standard library only. Linux reads /proc; other systems use `ps`.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from pathlib import Path

from . import paths, proc

log = logging.getLogger(f"{(__package__ or 'agent').split('.')[0]}.gitops")
WAIT_SECONDS = 10.0
STALE_SECONDS = 120.0
POLL_SECONDS = 0.1


class GitBusy(OSError):
    """The repo's index lock is held and is not safe to remove."""


def lock_path(repo: Path | str) -> Path | None:
    """The index lock of `repo` (a worktree has its own), or None when `repo` is not a repo."""
    try:
        r = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-path", "index.lock"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.strip()
    if r.returncode != 0 or not out:
        return None
    p = Path(out)
    return p if p.is_absolute() else Path(repo) / p


def _git_commands() -> list[tuple[list[str], str]]:
    """(argv, cwd) of every running `git` command. The cwd is empty when it is not known."""
    out: list[tuple[list[str], str]] = []
    if Path("/proc/self").exists():
        for d in Path("/proc").iterdir():
            if not d.name.isdigit() or int(d.name) == os.getpid():
                continue
            try:
                argv = [a for a in (d / "cmdline").read_bytes().decode(errors="replace").split("\0") if a]
            except OSError:
                continue
            if argv and Path(argv[0]).name == "git":
                try:
                    cwd = os.readlink(d / "cwd")
                except OSError:
                    cwd = ""
                out.append((argv, cwd))
        return out
    for line in proc._ps("-axo", "pid=,command=").splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0] != str(os.getpid()):
            argv = parts[1].split()
            if argv and Path(argv[0]).name == "git":
                out.append((argv, ""))
    return out


def git_in_use(repo: Path | str) -> bool:
    """True when a running `git` command mentions `repo` or has its cwd inside it."""
    names = {str(repo), os.path.realpath(repo)}
    for argv, cwd in _git_commands():
        if any(n in a for n in names for a in argv):
            return True
        if cwd and any(cwd == n or cwd.startswith(n.rstrip("/") + "/") for n in names):
            return True
    return False


def clear_index_lock(repo: Path | str) -> None:
    """Return when `repo` has no index lock in the way. Raises `GitBusy` otherwise."""
    lock = lock_path(repo)
    if lock is None or not lock.exists():
        return
    end = time.monotonic() + WAIT_SECONDS
    while lock.exists() and time.monotonic() < end:
        time.sleep(POLL_SECONDS)
    try:
        age = time.time() - lock.stat().st_mtime
    except FileNotFoundError:
        return
    if age > STALE_SECONDS and not git_in_use(repo):
        try:
            lock.unlink()
        except FileNotFoundError:
            return
        log.warning("removed a stale git index.lock, %ds old", int(age))
        return
    raise GitBusy(f"git is busy: {lock}")


def git_write(repo: Path | str, *args: str, check: bool = True, timeout: float = 60,
              env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run `git -C repo <args>` for a command that writes the index or refs. Output is captured as text."""
    paths.check_repo_write(repo)
    clear_index_lock(repo)
    return subprocess.run(["git", "-C", str(repo), *args], check=check, capture_output=True, text=True,
                          timeout=timeout, env=env)
