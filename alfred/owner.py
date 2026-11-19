"""Ownership, process locks and the applier heartbeat. Standard library only.

The first session to boot owns the loop. `owner.json` holds `{pid, session, started}`.
A second session sees a live owner and stays a plain session.

The waiter and the applier each hold an flock on a lock file. The file holds the holder's
pid. The flock is the liveness test: it dies with the process. The web container probes
the same files read-only. Importing this module runs no subprocess.
"""

from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path
from typing import IO

from . import paths, proc

HEARTBEAT_STALE_SECONDS = 30


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


# ---- owner -----------------------------------------------------------------

def read_owner() -> dict:
    try:
        data = json.loads(paths.owner_file().read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_owner(pid: int, session: str = "") -> None:
    paths.home().mkdir(parents=True, exist_ok=True)
    _atomic_write(paths.owner_file(), json.dumps({"pid": pid, "session": session, "started": time.time()}))


def clear_owner() -> None:
    try:
        paths.owner_file().unlink()
    except FileNotFoundError:
        pass


def owner_state(me: int | None = None) -> str:
    """`owner` (this session owns), `other <pid>` (a live session owns) or `none`."""
    me = proc.claude_ancestor() if me is None else me
    cur = int(read_owner().get("pid") or 0)
    if cur and cur == me:
        return "owner"
    if cur and proc.is_claude(cur):
        return f"other {cur}"
    return "none"


# ---- locks -----------------------------------------------------------------

def acquire(path: Path) -> IO[str] | None:
    """Take the flock on `path` and write this pid into it. None when another process holds it.
    Keep the returned file open for as long as the lock should last."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")
    for attempt in range(4):
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            if attempt == 3:
                f.close()
                return None
            time.sleep(0.05)  # a probe holds the lock for a moment
    f.seek(0)
    f.truncate()
    f.write(str(os.getpid()))
    f.flush()
    return f


def held(path: Path) -> bool:
    """True when a process holds the flock on `path`. Opens read-only and never creates the file."""
    try:
        f = open(path)
    except OSError:
        return False
    try:
        fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        f.close()
    return False


def holder_pid(path: Path) -> int:
    """The pid in the lock file, or 0. It names the holder only while `held(path)` is true."""
    try:
        return int(path.read_text().strip())
    except (OSError, ValueError):
        return 0


def stop_holder(path: Path, timeout: float = 10.0) -> bool:
    """Stop the process that holds `path`. True when the lock is free afterwards."""
    pid = holder_pid(path)
    if pid and held(path):
        proc.stop(pid, timeout)
    end = time.time() + 2
    while held(path) and time.time() < end:
        time.sleep(0.1)
    return not held(path)


def acquire_waiter_lock() -> IO[str] | None:
    return acquire(paths.waiter_lock_file())


def waiter_alive() -> bool:
    return held(paths.waiter_lock_file())


def waiter_pid() -> int:
    return holder_pid(paths.waiter_lock_file())


def acquire_applier_lock() -> IO[str] | None:
    return acquire(paths.lock_file())


def applier_alive() -> bool:
    return held(paths.lock_file())


def applier_pid() -> int:
    return holder_pid(paths.lock_file())


def stop_applier(timeout: float = 10.0) -> bool:
    return stop_holder(paths.lock_file(), timeout)


def stop_waiter(timeout: float = 10.0) -> bool:
    return stop_holder(paths.waiter_lock_file(), timeout)


# ---- heartbeat -------------------------------------------------------------

def write_heartbeat(extra: dict | None = None) -> None:
    _atomic_write(paths.heartbeat_file(), json.dumps({"ts": time.time(), "pid": os.getpid(), **(extra or {})}))


def read_heartbeat() -> dict:
    try:
        return json.loads(paths.heartbeat_file().read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def heartbeat_age(now: float | None = None) -> float | None:
    hb = read_heartbeat()
    if not hb.get("ts"):
        return None
    return (now if now is not None else time.time()) - float(hb["ts"])


def is_online(now: float | None = None) -> bool:
    age = heartbeat_age(now)
    return age is not None and age < HEARTBEAT_STALE_SECONDS
