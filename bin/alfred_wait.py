#!/usr/bin/env python3
"""Block until the loop session has work, then print one JSON line and exit.

The loop session (the `alfred` agent, see routines/loop.md) runs this as a
background command and goes idle. Claude Code re-invokes an idle session when
its background command exits, so this exiting *is* the wake-up. Checking the
queue here costs nothing; checking it from the model would cost a turn.

    {"kind": "ask",   "ids": [...],  "routine": "routines/ask.md"}
    {"kind": "notes", "count": N,    "routine": "routines/note-review.md"}
    {"kind": "sweep", "reason": ..., "routine": "routines/sweep.md"}
    {"kind": "recover_dirty", ...,   "routine": "routines/loop.md"}
    {"kind": "error", "detail": ...}

The daily sweep is not here. Claude Code's own CronCreate fires /alfred-sweep;
this only wakes for the website: prompts, notes, and "Check now".

Rules it keeps:
- Never wake the model while the tree has uncommitted changes. Someone else is
  mid-edit, and the model's commit would sweep their work up.
- Never wake while a fresh lease is held. The session is already busy (a cron
  sweep, say); the work waits for it.
- Take the lease before exiting, so the applier defers from this moment on.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import alfred_queue as Q  # noqa: E402

REPO = Path(os.environ.get("ALFRED_DATA_ROOT", str(Path(__file__).resolve().parent.parent)))
POLL_SECONDS = 2


def claude_ancestor() -> int:
    """The pid of the Claude Code process this runs under, or 0."""
    pid = os.getppid()
    for _ in range(12):
        if pid <= 1:
            return 0
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            return 0
        if "claude" in cmd.split(" ")[0] or " claude" in f" {cmd}":
            if "alfred_wait" not in cmd:
                return pid
        pid = int(stat.rsplit(")", 1)[1].split()[1])
    return 0


def tree_dirty() -> str:
    result = subprocess.run(["git", "-C", str(REPO), "status", "--porcelain"],
                            capture_output=True, text=True, timeout=30)
    return result.stdout.strip()


def emit(kind: str, **fields) -> int:
    print(json.dumps({"kind": kind, **fields}), flush=True)
    return 0


def wait() -> int:
    Q.ensure()
    owner = claude_ancestor()
    seen_sweep = Q.loop_state().get("seen_sweep_trigger") or Q.trigger_mtime("sweep-trigger")

    # A lease left over from the last job. A clean tree means the job finished
    # and the session forgot to release it; a dirty one means it stopped mid-edit.
    if Q.lease_file_exists():
        if tree_dirty():
            return emit("recover_dirty", detail=tree_dirty()[:400],
                        routine="routines/loop.md")
        Q.release_lease()

    Q.write_loop(owner_pid=owner, phase="idle", job=None,
                 seen_sweep_trigger=seen_sweep)
    while True:
        held = Q.lease()
        Q.write_loop(heartbeat=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                     phase="busy" if held else "idle",
                     job=(held or {}).get("job"))
        if not held:
            job = next_job(seen_sweep)
            if job:
                dirty = tree_dirty()
                if dirty:
                    Q.write_loop(waiting="uncommitted changes in the repo")
                else:
                    Q.write_loop(waiting=None)
                    kind, fields = job
                    if kind == "sweep":
                        Q.write_loop(seen_sweep_trigger=Q.trigger_mtime("sweep-trigger"))
                    Q.take_lease(kind, detail=json.dumps(fields)[:200])
                    return emit(kind, **fields)
        time.sleep(POLL_SECONDS)


def next_job(seen_sweep: float):
    asks = Q.asks_waiting()
    if asks:
        return "ask", {"ids": [a.get("ask_id") for a in asks],
                       "routine": "routines/ask.md"}
    notes = Q.notes_for_review()
    if notes:
        return "notes", {"count": len(notes), "routine": "routines/note-review.md"}
    if Q.trigger_mtime("sweep-trigger") > (seen_sweep or 0):
        return "sweep", {"reason": "Check now clicked on the website",
                         "routine": "routines/sweep.md"}
    return None


def main() -> int:
    try:
        return wait()
    except KeyboardInterrupt:
        return emit("error", detail="interrupted")
    except Exception:  # noqa: BLE001 - the session must always get a line
        return emit("error", detail=traceback.format_exc()[-800:])


if __name__ == "__main__":
    sys.exit(main())
