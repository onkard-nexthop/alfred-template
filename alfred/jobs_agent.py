"""Alfred's side of the shared job machinery: what the waiter hands the owner, and what
happens when a job ends. The shared `waiter.py` and `jobs.py` call into this module; see
their docstrings for the contract.

A "job" is a kind the waiter can wake the owner for: `sweep`, `ask`, `note-review`,
`reporter`. Each is one `alfred/queue.py` request. Claiming it (the file moving to
`queue/claimed/`) is the only lease Alfred needs: a crashed session leaves the file there,
and `cli.py`'s takeover recovers it (`recover` below) the next time a session boots.

The job's own `id` is a string (`alfred/queue.py`'s `new_id()`), but the shared `cli.py`
parses `finish-job <job>` as an int (Warden's own jobs are sqlite row ids). So the request
gets annotated with an integer `job` number — `int(time.time() * 1000)` — the moment it is
claimed, and that is what the waiter line and `finish-job` both use. `Q.claimed(job)` finds
it again by that annotation.

The git/event/tidy helpers this needs for `after_finish` live in `alfred/state.py`, which
`applier_agent.py` also uses — this module does not import `applier_agent`, so there is no
cycle between the two.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any

from . import paths
from . import queue as Q
from . import state

WAITER_KINDS = state.WAITER_KINDS  # re-exported: this module's own public name for it

MAX_ASK = 4000


def now() -> dt.datetime:
    return dt.datetime.now().astimezone()


def _iso(t: dt.datetime | None = None) -> str:
    return (t or now()).isoformat(timespec="seconds")


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, default=str)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return default


# ---- asks: one Q request per prompt, kind "ask" -----------------------------------------
#
# asks/done/<id>.json holds the reply once an alfred-asker subagent finishes, for the
# website's ask_status() poll. The queue request itself is retired by `finish-job` like any
# other job; the reply text is recorded separately by `finish-ask` (below), which runs first.

def _asks_done_dir() -> Path:
    d = paths.home() / "asks" / "done"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_ask(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError("nothing to ask")
    if len(text) > MAX_ASK:
        raise ValueError(f"prompt too long ({len(text)} chars, max {MAX_ASK})")
    return Q.enqueue("ask", {"text": text}, origin="web")


def ask_status(ask_id: str) -> dict[str, Any] | None:
    """Where one ask is: waiting, claimed (in progress), or done. None if unknown."""
    done = _asks_done_dir() / f"{ask_id}.json"
    if done.is_file():
        return {"state": "done", **_read_json(done, {})}
    for r in Q.pending("ask"):
        if r.id == ask_id:
            return {"state": "waiting", "ask_id": ask_id, "text": r.payload.get("text", "")}
    for r in Q.claimed_all(("ask",)):
        if r.id == ask_id:
            return {"state": "working", "ask_id": ask_id, "text": r.payload.get("text", "")}
    return None


def recent_asks(limit: int = 5) -> list[dict[str, Any]]:
    rows = [{"state": "waiting", "ask_id": r.id, "text": r.payload.get("text", ""), "ts": r.ts}
            for r in Q.pending("ask")]
    rows += [{"state": "working", "ask_id": r.id, "text": r.payload.get("text", ""), "ts": r.ts}
             for r in Q.claimed_all(("ask",))]
    for p in sorted((_asks_done_dir()).glob("*.json"), reverse=True)[:limit]:
        rows.append({"state": "done", **_read_json(p, {})})
    rows.sort(key=lambda r: r.get("ts") or 0, reverse=True)
    return rows[:limit]


def finish_ask(job: int, reply: str, applied: int = 0, held: int = 0, error: str = "") -> bool:
    """Record an ask's result before `finish-job` retires its queue entry.

    Called by the `alfred-asker` subagent (via `alfred finish-ask`), before the generic
    `alfred finish-job`. A miss (no claimed `ask` with this job number) returns False.
    """
    req = Q.claimed(job)
    if req is None or req.kind != "ask":
        return False
    _write_json(_asks_done_dir() / f"{req.id}.json", {
        "ask_id": req.id, "text": req.payload.get("text", ""),
        "ok": not error, "reply": reply.strip()[:2000], "applied": applied, "held": held,
        "error": error, "finished": _iso(),
    })
    return True


# ---- usage, broken out by job kind (the shared `jobs.py` only logs the total) -------------

def _kind_usage_path() -> Path:
    return paths.runs_dir() / "usage_by_kind.jsonl"


def record_kind_usage(job: int, kind: str, tokens: int) -> None:
    paths.runs_dir().mkdir(parents=True, exist_ok=True)
    with open(_kind_usage_path(), "a") as f:
        f.write(json.dumps({"job": job, "kind": kind, "tokens": tokens, "ts": _iso()}) + "\n")


def usage_by_kind(days: int = 7) -> dict[str, dict[str, int]]:
    cutoff = now() - dt.timedelta(days=days)
    out: dict[str, dict[str, int]] = {}
    try:
        lines = _kind_usage_path().read_text().splitlines()
    except OSError:
        return out
    for raw in lines:
        try:
            row = json.loads(raw)
            if dt.datetime.fromisoformat(row["ts"]) < cutoff:
                continue
            slot = out.setdefault(str(row["kind"]), {"jobs": 0, "tokens": 0})
            slot["jobs"] += 1
            slot["tokens"] += int(row["tokens"])
        except (ValueError, KeyError, TypeError):
            continue
    return out


# ---- the waiter's claimer ------------------------------------------------------------

ROUTINE = {"sweep": "routines/sweep.md", "ask": "routines/ask.md",
          "note-review": "routines/note-review.md", "reporter": "routines/reporter.md"}


def _claim_with_job(kind: str) -> dict[str, Any] | None:
    req = Q.claim(kind)
    if req is None:
        return None
    job = int(time.time() * 1000)
    Q.annotate(req, job=job)
    return {"kind": kind, "job": job, "routine": ROUTINE[kind], **req.payload}


def _maybe_queue_note_review() -> None:
    notes = state.notes_for_review()
    if notes and not Q.pending("note-review") and not Q.claimed_all(("note-review",)):
        Q.enqueue("note-review", {"count": len(notes)}, origin="loop")


def _next_job() -> dict[str, Any] | None:
    # A crashed session's claimed job sits in queue/claimed/ until a new owner's
    # `cli.boot`/`takeover` recovers it (see `recover` below). Nothing to do here.
    if state.working_tree_dirty():
        return None  # someone is mid-edit; never wake the model onto a dirty tree
    job = _claim_with_job("ask")
    if job:
        return job
    _maybe_queue_note_review()
    job = _claim_with_job("note-review")
    if job:
        return job
    job = _claim_with_job("sweep")
    if job:
        return job
    return _claim_with_job("reporter")


@contextlib.contextmanager
def claimer():
    yield _next_job


# ---- the schedule's evidence gate -----------------------------------------------------

def due(slot: str) -> bool:
    """Alfred's sweep is purely time-based: every due slot fires. No evidence gate."""
    return True


# ---- takeover recovery (cli.py's `boot`) ------------------------------------------------

def recover(c=None) -> dict[str, int]:
    """Put back any job a dead session had claimed. `c` is `alfred/db.py`'s stub connection,
    accepted only so `cli.py`'s takeover (shared, byte-identical to Warden's) keeps working;
    Alfred has nothing to read from it."""
    got = Q.recover(kinds=WAITER_KINDS)
    return {"requeued": len(got), "interrupted": 0}


# ---- before the commit (the shared `jobs.py` calls this to learn what to commit) ----------

def changed_paths(job: int) -> list[str]:
    """Tidy, then say what changed. Raises `state.Abort` on an invariant failure: `jobs.py`
    does not catch it, so nothing commits and the job stays claimed — the same as the old
    "tidy failure keeps the lease" behaviour, now by way of an uncaught exception instead of
    a caught one, since the shared `jobs.finish_job` commits before calling `after_finish`."""
    req = Q.claimed(job)
    kind = req.kind if req else "job"
    touched = state.tidy()
    wanted = list(touched)
    wanted += [p for p in state.changed_paths() if p not in wanted]
    if wanted and any(state.path_changed(p) for p in wanted):
        event_path = state.append_event(actor="loop", kind=kind, target=str(job), summary=f"job {job}")
        if event_path not in wanted:
            wanted.append(event_path)
    return wanted


# ---- after the commit (the shared `jobs.py` calls this before it retires the claim) -------

def after_finish(job: int, tokens: int) -> bool:
    req = Q.claimed(job)
    if req is None:
        return False
    record_kind_usage(job, req.kind, tokens)
    if req.kind == "sweep":
        state.end_sweep(_iso())
        if not Q.pending("reporter") and not Q.claimed_all(("reporter",)):
            Q.enqueue("reporter", {}, origin="sweep")
    return True
