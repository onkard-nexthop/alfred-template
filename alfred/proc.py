"""Process inspection for Linux and macOS. Standard library only.

Linux reads /proc first, which is fast. Everything else goes through `ps`, which both
platforms ship. Nothing here runs at import time.

`claude_ancestor` honours `<PACKAGE>_OWNER_PID`, where PACKAGE is this package's name
in upper case. Tests and scratch runs use it to name a fake owner.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from pathlib import Path

_ENV_OWNER = f"{(__package__ or 'agent').split('.')[0].upper()}_OWNER_PID"
_MAX_DEPTH = 16


def _ps(*args: str) -> str:
    try:
        return subprocess.run(["ps", *args], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _proc_stat(pid: int) -> tuple[str, int] | None:
    """(state, ppid) from /proc, or None when /proc has no answer."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
        rest = stat.rsplit(")", 1)[1].split()
        return rest[0], int(rest[1])
    except (OSError, ValueError, IndexError):
        return None


def parent_of(pid: int) -> int:
    st = _proc_stat(pid)
    if st:
        return st[1]
    out = _ps("-o", "ppid=", "-p", str(pid)).strip()
    return int(out) if out.isdigit() else 0


def argv_of(pid: int) -> list[str]:
    """The command line as a list. Empty when the process is gone."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        if raw:
            return [a for a in raw.decode(errors="replace").split("\0") if a]
    except OSError:
        pass
    return _ps("-o", "command=", "-p", str(pid)).split()


def alive(pid: int) -> bool:
    """True when the pid is a running process. A zombie is not running."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    st = _proc_stat(pid)
    return not (st and st[0] in ("Z", "X"))


def is_claude(pid: int) -> bool:
    """True for a Claude Code process: the native binary, or node running the npm build."""
    if pid <= 1 or not alive(pid):
        return False
    argv = argv_of(pid)
    if not argv:
        return False
    name = Path(argv[0]).name
    if name in ("claude", "claude.exe"):
        return True
    if name == "node":
        return any(Path(a).name == "claude" or "claude-code" in a for a in argv[1:])
    return False


def claude_ancestor(start: int | None = None) -> int:
    """The pid of the Claude Code process this runs under, or 0."""
    override = os.environ.get(_ENV_OWNER)
    if override:
        return int(override)
    pid = start if start is not None else os.getppid()
    for _ in range(_MAX_DEPTH):
        if pid <= 1:
            return 0
        if is_claude(pid):
            return pid
        pid = parent_of(pid)
    return 0


def stop(pid: int, timeout: float = 10.0) -> bool:
    """SIGTERM, wait up to `timeout`, then SIGKILL. True when the process is gone."""
    if not alive(pid):
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    end = time.time() + timeout
    while time.time() < end:
        if not alive(pid):
            return True
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    time.sleep(0.2)
    return not alive(pid)
