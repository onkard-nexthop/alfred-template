"""The waiter. A background command of the owner session that blocks until there is model work.
The same in every agent.

It prints one JSON line and exits. Claude Code wakes an idle session when its background
command exits, so the exit is the wake-up. Polling here costs no model turns.

    {"kind": "<kind>", "job": 12, "routine": "routines/<name>.md", ...fields the agent adds}
    {"kind": "error", "detail": ...}

`jobs_agent.claimer()` owns everything about the agent's jobs. It yields a function that claims
the next job and returns its line as a dict (or None). The claim is done when the line is
printed (the queue file moved to `claimed/`), so the next waiter does not hand out the same job.
The waiter holds `waiter.lock` and exits when the owner session is gone. The session starts a new
waiter after it has launched the subagent.
"""

from __future__ import annotations

import json
import logging
import signal
import sys
import time
import traceback

from . import jobs_agent, owner, paths, proc

PKG = (__package__ or "agent").split(".")[0]
POLL_SECONDS = 2

log = logging.getLogger(f"{PKG}.waiter")


def emit(kind: str, **fields) -> int:
    print(json.dumps({"kind": kind, **fields}), flush=True)
    return 0


def wait(poll: float = POLL_SECONDS, max_seconds: float | None = None) -> int:
    paths.ensure_dirs()
    lock = owner.acquire_waiter_lock()
    if lock is None:
        return emit("error", detail="a waiter is already running")
    owner_pid = proc.claude_ancestor()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    start = time.time()
    try:
        with jobs_agent.claimer() as next_job:
            while True:
                if owner_pid and not proc.is_claude(owner_pid):
                    log.info("owner session %s is gone, exiting", owner_pid)
                    return 0
                job = next_job()
                if job:
                    kind = job.pop("kind")
                    _log(f"wake {kind} {json.dumps(job)}")
                    return emit(kind, **job)
                if max_seconds is not None and time.time() - start > max_seconds:
                    return 0
                time.sleep(poll)
    finally:
        lock.close()


def _log(line: str) -> None:
    try:
        with open(paths.runs_dir() / "wait.log", "a") as f:
            f.write(f"{time.strftime('%F %T')} {line}\n")
    except OSError:
        pass


def main() -> int:
    try:
        return wait()
    except KeyboardInterrupt:
        return emit("error", detail="interrupted")
    except Exception:
        return emit("error", detail=traceback.format_exc()[-800:])
