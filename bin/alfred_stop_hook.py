#!/usr/bin/env python3
"""Stop hook: the session that owns the loop may not go idle without its waiter.

The loop's one silent failure mode is a job that finishes without restarting
bin/alfred_wait.py. The session then sits idle forever, prompts from the
website pile up, and nothing says why. So when the owning session tries to end
a turn with no waiter alive, this blocks the stop and tells it what to do.

Sessions that don't own the loop (a second terminal) are never blocked, and
nothing is when config.yaml sets `loop.enabled: false`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import alfred_queue as Q  # noqa: E402
from alfred_wait import claude_ancestor  # noqa: E402


def waiter_alive() -> bool:
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            cmd = (proc / "cmdline").read_bytes()
        except OSError:
            continue
        if b"alfred_wait.py" in cmd and b"alfred_stop_hook" not in cmd:
            return True
    return False


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        event = {}
    if event.get("stop_hook_active"):
        return 0  # already continued once because of this hook; don't loop
    if not Q.loop_config()["enabled"]:
        return 0  # loop.enabled: false in config.yaml, so no waiter is expected

    owner = int(Q.loop_state().get("owner_pid") or 0)
    if not owner or owner != claude_ancestor():
        return 0
    if waiter_alive():
        return 0

    print(json.dumps({
        "decision": "block",
        "reason": ("This session owns Alfred's loop and the waiter is not running, so "
                   "website prompts and notes would go unanswered. Finish routines/loop.md's "
                   "after-job steps: commit, `python3 bin/alfred_queue.py lease release`, then "
                   "start `python3 bin/alfred_wait.py` with run_in_background."),
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
