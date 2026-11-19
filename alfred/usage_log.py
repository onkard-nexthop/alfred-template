"""The token log: `runs/usage.jsonl` in the state root, one JSON line per finished job.

`jobs.py` (shared) calls `record` and `totals`. An agent that stores usage another way supplies
its own `usage_log.py` with the same two functions.
"""

from __future__ import annotations

import json
import time

from . import paths

DAY = 86400


def _log_path():
    return paths.runs_dir() / "usage.jsonl"


def record(job: int, tokens: int, now: float | None = None) -> None:
    paths.runs_dir().mkdir(parents=True, exist_ok=True)
    line = json.dumps({"ts": time.time() if now is None else now, "job": job, "tokens": tokens})
    with open(_log_path(), "a") as f:
        f.write(line + "\n")


def totals(now: float | None = None) -> dict[str, int]:
    """Token totals from the log: since local midnight, and over the last seven days."""
    now = time.time() if now is None else now
    midnight = time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1))
    out = {"today": 0, "week": 0}
    try:
        lines = _log_path().read_text().splitlines()
    except OSError:
        return out
    for ln in lines:
        try:
            rec = json.loads(ln)
            ts, n = float(rec["ts"]), int(rec["tokens"])
        except (ValueError, KeyError, TypeError):
            continue
        if ts >= midnight:
            out["today"] += n
        if ts >= now - 7 * DAY:
            out["week"] += n
    return out
