#!/usr/bin/env python3
"""The edit queue: the only channel into the repo that isn't a Claude session.

The web service cannot write the repo. It is bind-mounted `:ro`. So the
browser writes *intents* here, on a separate read-write volume outside the
repo, and `bin/alfred_apply.py` is the single process that turns an intent
into a Markdown edit.

Layout under $ALFRED_STATE_ROOT (default ${XDG_STATE_HOME:-~/.local/state}/alfred):

    pending/     <epoch_ms>-<uuid>.json   intents from the website
    proposals/   edits a loop job was unsure of, awaiting /review
    inflight/    claimed by a run, via os.replace
    applied/     moved here after a successful commit, pruned to 14 days
    failed/      conflicts, dead targets, rejects, each with a .error.txt
    ledger.json  applied intent_ids, so a replay is a no-op
    state.json   per-source freshness, the applier's last drain and error
    loop.json    the loop session's heartbeat
    busy.json    the lease, while the loop session is on a job
    watermarks.json
    refs.json    PR and Jira titles for the website's hover previews
    trigger      touched by the service to ask for a drain
    sweep-trigger  touched by "Check now" to ask for a sweep
    notes/       web notes waiting for the loop's review
    asks/        prompts typed into the homepage box, awaiting the model
    asks/done/   the same, with what the model did about them
    runs/        logs

One file per intent, never an append-only log. Creating one is write-temp then
`os.replace`, which is atomic, so there is no locking on this side and no way to
interleave two writers into one corrupt line. Draining is `sorted(listdir())` —
chronological, because the epoch-ms prefix is fixed width. A single poisoned
intent moves aside without rewriting anything else.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any

STATE_ROOT = Path(os.environ.get("ALFRED_STATE_ROOT", str(Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "alfred")))

PENDING = "pending"
PROPOSALS = "proposals"
INFLIGHT = "inflight"
APPLIED = "applied"
FAILED = "failed"

NOTES = "notes"
ASKS = "asks"
ASKS_DONE = "asks/done"

SUBDIRS = (PENDING, PROPOSALS, INFLIGHT, APPLIED, FAILED, NOTES, ASKS, ASKS_DONE, "runs")

# Ops the applier knows how to execute. Deliberately closed: an unknown op is
# rejected at the boundary.
OPS = (
    "task.update",
    "task.note",
    "task.describe",
    "task.create",
    "rank.set",
    "project.rank",
    "project.create",
    "project.note",
    "person.upsert",
)

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")

MAX_NOTE = 8192
MAX_PENDING = 500


def root() -> Path:
    return STATE_ROOT


def ensure() -> Path:
    for name in SUBDIRS:
        (STATE_ROOT / name).mkdir(parents=True, exist_ok=True)
    return STATE_ROOT


def _dir(name: str) -> Path:
    path = STATE_ROOT / name
    path.mkdir(parents=True, exist_ok=True)
    return path


# --------------------------------------------------------------------------
# writing
# --------------------------------------------------------------------------

def write_intent(
    op: str,
    target: dict[str, Any] | None = None,
    changes: dict[str, Any] | None = None,
    note: str | None = None,
    base: dict[str, Any] | None = None,
    payload: dict[str, Any] | None = None,
    origin: str = "web",
    bucket: str = PENDING,
) -> str:
    """Create one intent file. Returns its intent_id.

    `base` carries the field values the client saw when it rendered the page.
    The applier merges at field granularity against it, so a sweep appending a
    Log line never collides with a deadline edit made in a stale tab.
    """
    if op not in OPS:
        raise ValueError(f"unknown op: {op}")
    if note is not None and len(note) > MAX_NOTE:
        raise ValueError(f"note too long ({len(note)} bytes, max {MAX_NOTE})")

    pending_count = len(list(_dir(PENDING).glob("*.json")))
    if bucket == PENDING and pending_count >= MAX_PENDING:
        raise ValueError(f"queue is full ({pending_count} pending); run a sync first")

    intent_id = str(uuid.uuid4())
    record = {
        "intent_id": intent_id,
        "seq": time.time_ns(),
        "ts": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "origin": origin,
        "op": op,
        "target": target or {},
        "changes": changes or {},
        "base": base or {},
    }
    if note is not None:
        record["note"] = note
    if payload:
        record["payload"] = payload

    name = f"{int(time.time() * 1000):013d}-{intent_id}.json"
    _write_json(_dir(bucket) / name, record)
    return intent_id


def _write_json(path: Path, data: Any) -> None:
    """Atomic create: temp file beside the target, fsync, rename."""
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w") as handle:
        json.dump(data, handle, indent=2, sort_keys=False, default=str)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def touch_trigger(immediate: bool = False) -> None:
    """Ask for a drain. `alfred_apply.py --loop` watches this file.

    `immediate` means the owner pressed the button. The loop then skips the
    settle window that batches a burst of clicks into one commit.
    """
    ensure()
    marker = "immediate\n" if immediate else ""
    (STATE_ROOT / "trigger").write_text(
        marker + dt.datetime.now().astimezone().isoformat(timespec="seconds") + "\n")


def queue_note_for_review(task_id: str, note: str, intent_id: str) -> None:
    """Record that a note is waiting to be looked over by the model."""
    _write_json(_dir(NOTES) / f"{intent_id}.json", {
        "intent_id": intent_id,
        "task_id": task_id,
        "note": note,
        "ts": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    })


def notes_for_review() -> list[dict[str, Any]]:
    return _load_dir(NOTES)


def retire_note(record: dict[str, Any]) -> None:
    path = Path(str(record.get("_path") or ""))
    try:
        path.unlink()
    except OSError:
        pass


MAX_ASK = 4000


def write_ask(text: str) -> str:
    """Queue a prompt from the homepage box. Returns its ask_id.

    Not an intent. The applier has no model and cannot read "push the release one
    to Friday". The loop session handles it with `routines/ask.md`, and
    writes the outcome to asks/done/ for the page to show.
    """
    text = (text or "").strip()
    if not text:
        raise ValueError("nothing to ask")
    if len(text) > MAX_ASK:
        raise ValueError(f"prompt too long ({len(text)} chars, max {MAX_ASK})")
    ask_id = str(uuid.uuid4())
    name = f"{int(time.time() * 1000):013d}-{ask_id}.json"
    _write_json(_dir(ASKS) / name, {
        "ask_id": ask_id,
        "text": text,
        "ts": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    return ask_id


def asks_waiting() -> list[dict[str, Any]]:
    return _load_dir(ASKS)


def finish_ask(record: dict[str, Any], result: dict[str, Any]) -> None:
    """Move an ask to asks/done/ with its result. Done before anything else is
    retried, so a prompt that crashed the model is never re-run forever."""
    path = Path(str(record.get("_path") or ""))
    done = {k: v for k, v in record.items() if not k.startswith("_")}
    done["result"] = result
    done["finished"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    _write_json(_dir(ASKS_DONE) / path.name, done)
    try:
        path.unlink()
    except OSError:
        pass


def ask_status(ask_id: str) -> dict[str, Any] | None:
    """Where one ask is: waiting, or done with a result. None if unknown."""
    if not re.fullmatch(r"[0-9a-f-]{36}", ask_id or ""):
        return None
    for path in _dir(ASKS_DONE).glob(f"*-{ask_id}.json"):
        data = _read_json(path, None)
        if isinstance(data, dict):
            return {"state": "done", **data}
    for path in _dir(ASKS).glob(f"*-{ask_id}.json"):
        data = _read_json(path, None)
        if isinstance(data, dict):
            return {"state": "waiting", **data}
    return None


def recent_asks(limit: int = 5) -> list[dict[str, Any]]:
    """Newest first, waiting ones included, for the box's history."""
    rows = [{"state": "waiting", **r} for r in _load_dir(ASKS)]
    rows += [{"state": "done", **r} for r in _load_dir(ASKS_DONE)]
    rows.sort(key=lambda r: Path(str(r.get("_path") or "")).name, reverse=True)
    return rows[:limit]


def touch_sweep_trigger() -> None:
    """Ask for a sweep now. The waiter sees the mtime change and wakes the loop.

    A drain only writes queued edits. A sweep reads GitHub, Jira, Slack and the
    rest, so a browser edit never triggers one.
    """
    ensure()
    (STATE_ROOT / "sweep-trigger").write_text(
        dt.datetime.now().astimezone().isoformat(timespec="seconds") + "\n"
    )


def trigger_is_immediate() -> bool:
    try:
        return (STATE_ROOT / "trigger").read_text().startswith("immediate")
    except OSError:
        return False


def trigger_mtime(name: str = "trigger") -> float:
    try:
        return (STATE_ROOT / name).stat().st_mtime
    except OSError:
        return 0.0


# --------------------------------------------------------------------------
# reading
# --------------------------------------------------------------------------

def _load_dir(name: str) -> list[dict[str, Any]]:
    out = []
    for path in sorted(_dir(name).glob("*.json")):
        if path.name.startswith("."):
            continue
        try:
            record = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(record, dict):
            record["_path"] = str(path)
            out.append(record)
    return out


def pending() -> list[dict[str, Any]]:
    return _load_dir(PENDING)


def proposals() -> list[dict[str, Any]]:
    return _load_dir(PROPOSALS)


def inflight() -> list[dict[str, Any]]:
    return _load_dir(INFLIGHT)


def failures() -> list[dict[str, Any]]:
    out = _load_dir(FAILED)
    for record in out:
        err = Path(str(record["_path"])).with_suffix(".error.txt")
        record["_error"] = err.read_text().strip() if err.is_file() else ""
    return out


def cancel(intent_id: str) -> bool:
    """Drop a not-yet-applied intent. A missing file means a run already
    claimed it, which the UI reports as "already syncing"."""
    if not re.fullmatch(r"[0-9a-f-]{36}", intent_id or ""):
        return False
    for name in (PENDING, PROPOSALS):
        for path in _dir(name).glob(f"*-{intent_id}.json"):
            try:
                path.unlink()
                return True
            except OSError:
                return False
    return False


# --------------------------------------------------------------------------
# claiming and retiring
# --------------------------------------------------------------------------

def claim() -> list[dict[str, Any]]:
    """Move every pending intent into inflight/ and return them in order.

    The move is the claim. If a run dies after this, the files sit in inflight/
    and the next run recovers them — nothing is lost, and because every intent
    is an absolute assignment, replaying one is harmless.
    """
    staged = _dir(INFLIGHT)
    for path in sorted(_dir(PENDING).glob("*.json")):
        if path.name.startswith("."):
            continue
        try:
            os.replace(path, staged / path.name)
        except OSError:
            continue
    return sorted(inflight(), key=lambda r: (r.get("seq") or 0, r.get("_path", "")))


def recover() -> int:
    """Return orphaned inflight intents to pending/ after a crash."""
    moved = 0
    for path in sorted(_dir(INFLIGHT).glob("*.json")):
        try:
            os.replace(path, _dir(PENDING) / path.name)
            moved += 1
        except OSError:
            pass
    return moved


def retire(record: dict[str, Any], bucket: str = APPLIED, error: str = "") -> None:
    path = Path(str(record.get("_path") or ""))
    if not path.is_file():
        return
    dest = _dir(bucket) / path.name
    try:
        os.replace(path, dest)
    except OSError:
        return
    if error:
        dest.with_suffix(".error.txt").write_text(error.strip() + "\n")


def prune(days: int = 14) -> int:
    """Age out applied/, answered asks and failed/resolved/.

    None of it is the record of what happened. journal/events/ and git are.
    """
    cutoff = time.time() - days * 86400
    removed = 0
    for name in (APPLIED, ASKS_DONE, f"{FAILED}/resolved"):
        folder = STATE_ROOT / name
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            try:
                if path.is_file() and path.stat().st_mtime < cutoff:
                    path.unlink()
                    removed += 1
            except OSError:
                pass
    return removed


# --------------------------------------------------------------------------
# ledger, state, watermarks
# --------------------------------------------------------------------------

def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return default


def ledger() -> set[str]:
    data = _read_json(STATE_ROOT / "ledger.json", {})
    ids = data.get("applied") if isinstance(data, dict) else None
    return set(ids or [])


def record_applied(intent_ids: list[str], keep: int = 5000) -> None:
    """Append to the applied ledger.

    Written *after* the repo edit, deliberately. A crash in between replays an
    idempotent assignment; the other order would lose the write.
    """
    data = _read_json(STATE_ROOT / "ledger.json", {})
    existing = list(data.get("applied") or []) if isinstance(data, dict) else []
    existing.extend(i for i in intent_ids if i not in existing)
    _write_json(STATE_ROOT / "ledger.json", {"applied": existing[-keep:]})


def state() -> dict[str, Any]:
    data = _read_json(STATE_ROOT / "state.json", {})
    return data if isinstance(data, dict) else {}


@contextlib.contextmanager
def _locked(name: str):
    """Serialize a read-modify-write on one queue file.

    state.json has three writers: the apply-loop, the loop session's CLI calls
    and the website. Unlocked, each would overwrite the others' keys.
    """
    ensure()
    with open(STATE_ROOT / f".{name}.lock", "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def write_state(**updates: Any) -> dict[str, Any]:
    with _locked("state"):
        current = state()
        current.update(updates)
        current["updated"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        _write_json(STATE_ROOT / "state.json", current)
    return current


def set_freshness(source: str, ok: bool, error: str = "", counts: dict | None = None) -> None:
    """Record one source's health. The website's freshness bar shows it."""
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    with _locked("state"):
        current = state()
        fresh = current.setdefault("freshness", {})
        entry = fresh.get(source) or {}
        entry.update({"last_attempt": now, "status": "ok" if ok else "error",
                      "error": error or None})
        if ok:
            entry["last_ok"] = now
        if counts is not None:
            entry["counts"] = counts
        fresh[source] = entry
        current["updated"] = now
        _write_json(STATE_ROOT / "state.json", current)


# --------------------------------------------------------------------------
# the loop session: heartbeat and lease
# --------------------------------------------------------------------------
#
# loop.json is the loop's own file, apart from state.json. The waiter touches it
# every couple of seconds, which would otherwise race every other writer.
#
# busy.json is the lease. It exists while the loop session is working on a job.
# The applier defers while it is fresh, so it never commits the session's
# half-done edits under [auto]. The website shows "Alfred is working".

LEASE_MAX_SECONDS = 30 * 60


def loop_state() -> dict[str, Any]:
    data = _read_json(STATE_ROOT / "loop.json", {})
    return data if isinstance(data, dict) else {}


def write_loop(**updates: Any) -> dict[str, Any]:
    with _locked("loop"):
        current = loop_state()
        current.update(updates)
        _write_json(STATE_ROOT / "loop.json", current)
    return current


def lease() -> dict[str, Any] | None:
    """The current lease, or None when there is none or it has gone stale."""
    data = _read_json(STATE_ROOT / "busy.json", None)
    if not isinstance(data, dict):
        return None
    try:
        since = dt.datetime.fromisoformat(str(data.get("since")))
    except ValueError:
        return None
    age = (dt.datetime.now().astimezone() - since).total_seconds()
    return data if age < LEASE_MAX_SECONDS else None


def lease_file_exists() -> bool:
    return (STATE_ROOT / "busy.json").exists()


def take_lease(job: str, detail: str = "") -> dict[str, Any]:
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    record = {"job": job, "detail": detail, "since": now}
    _write_json(STATE_ROOT / "busy.json", record)
    write_loop(phase="busy", job=job, since=now)
    return record


def release_lease() -> None:
    try:
        (STATE_ROOT / "busy.json").unlink()
    except OSError:
        pass
    write_loop(phase="idle", job=None,
               since=dt.datetime.now().astimezone().isoformat(timespec="seconds"))


def watermarks() -> dict[str, str]:
    data = _read_json(STATE_ROOT / "watermarks.json", {})
    return data if isinstance(data, dict) else {}


def set_watermark(source: str, when: str) -> None:
    """Advance one source's watermark.

    Only ever called for a source that actually returned data. A failed fetch
    looks identical to a quiet one, so advancing on failure silently loses that
    window for good — which is the single worst bug this system could have.
    """
    data = watermarks()
    data[source] = when
    _write_json(STATE_ROOT / "watermarks.json", data)


def valid_slug(value: str) -> bool:
    return bool(_ID_RE.match(value or ""))


# --------------------------------------------------------------------------
# the loop's schedule — config.yaml `loop:`
# --------------------------------------------------------------------------

DEFAULT_SWEEP_CRON = "3 8 * * *"

# minute, hour, day of month, month, day of week (0 or 7 = Sunday)
_CRON_FIELDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))


def data_root() -> Path:
    return Path(os.environ.get("ALFRED_DATA_ROOT", str(Path(__file__).resolve().parent.parent)))


def loop_config() -> dict[str, Any]:
    """`loop:` from config.yaml, with defaults for a missing key.

    Without the block the loop is on and sweeps daily at 08:03.
    """
    block: dict[str, Any] = {}
    path = data_root() / "config.yaml"
    if path.is_file():
        try:
            import yaml
            block = (yaml.safe_load(path.read_text()) or {}).get("loop") or {}
        except Exception:  # noqa: BLE001
            block = {}
    enabled = block.get("enabled", True)
    cron = str(block.get("sweep_cron") or DEFAULT_SWEEP_CRON).strip()
    return {"enabled": enabled is not False, "sweep_cron": cron}


def _cron_field(text: str, low: int, high: int) -> set[int]:
    """One cron field as the set of values it allows.

    Covers `*`, `N`, `a-b`, lists of those, and a `/step` on any of them.
    """
    values: set[int] = set()
    for part in text.split(","):
        part, _, step_text = part.partition("/")
        step = int(step_text) if step_text else 1
        if step < 1:
            raise ValueError(f"bad step in {text!r}")
        if part == "*":
            start, end = low, high
        elif "-" in part:
            a, b = part.split("-", 1)
            start, end = int(a), int(b)
        else:
            start = int(part)
            end = high if step_text else start
        if not (low <= start <= end <= high):
            raise ValueError(f"{text!r} is outside {low}-{high}")
        values.update(range(start, end + 1, step))
    return values


def next_fire(expr: str, after: dt.datetime) -> dt.datetime:
    """The first time strictly after `after` that a 5-field cron matches.

    Local time, like Claude Code's CronCreate. Plain stdlib, no croniter.
    Day-of-month and day-of-week follow cron's rule: when both are restricted,
    a day matching either one counts.
    """
    fields = expr.split()
    if len(fields) != 5:
        raise ValueError(f"cron needs 5 fields, got {len(fields)}: {expr!r}")
    minutes, hours, doms, months, dows = (
        _cron_field(f, lo, hi) for f, (lo, hi) in zip(fields, _CRON_FIELDS))
    if 7 in dows:
        dows.add(0)
    dom_any, dow_any = fields[2] == "*", fields[4] == "*"

    # A naive `after` is read as local time. Seconds are dropped, so a fire at
    # the same minute as `after` is already in the past.
    base = after.astimezone().replace(tzinfo=None, second=0, microsecond=0)
    day = base.date()
    for _ in range(366 * 5):
        cron_dow = (day.weekday() + 1) % 7  # Python Monday=0, cron Sunday=0
        dom_ok, dow_ok = day.day in doms, cron_dow in dows
        if dom_any or dow_any:
            day_ok = dom_ok and dow_ok
        else:
            day_ok = dom_ok or dow_ok
        if day.month in months and day_ok:
            for hour in sorted(hours):
                for minute in sorted(minutes):
                    candidate = dt.datetime.combine(day, dt.time(hour, minute))
                    if candidate > base:
                        return candidate.astimezone()
        day += dt.timedelta(days=1)
    raise ValueError(f"cron {expr!r} never fires")


# --------------------------------------------------------------------------
# CLI — what the loop session calls, so it never edits queue JSON by hand
# --------------------------------------------------------------------------

def _find(bucket: str, ident: str) -> dict[str, Any] | None:
    for record in _load_dir(bucket):
        if ident in (record.get("ask_id"), record.get("intent_id")) or \
                Path(str(record.get("_path"))).stem.endswith(ident):
            return record
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Queue operations for the Alfred loop.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("asks", help="list prompts waiting for an answer (JSON)")
    fin = sub.add_parser("finish-ask", help="record the reply to one prompt")
    fin.add_argument("ask_id")
    fin.add_argument("--reply", required=True)
    fin.add_argument("--applied", type=int, default=0, help="changes made")
    fin.add_argument("--held", type=int, default=0, help="items put on /review")
    fin.add_argument("--error", default="")

    sub.add_parser("notes", help="list notes waiting for review (JSON)")
    ret = sub.add_parser("retire-note", help="mark one note as reviewed")
    ret.add_argument("intent_id")

    prop = sub.add_parser("propose", help="put an unsure edit on /review")
    prop.add_argument("json", help='intent JSON, e.g. {"op":"task.update","target":{"id":"x"},'
                                   '"changes":{"status":"archived"},"note":"why"}')

    fr = sub.add_parser("freshness", help="record one source's health")
    fr.add_argument("source")
    fr.add_argument("status", choices=["ok", "error"])
    fr.add_argument("--error", default="")
    fr.add_argument("--counts", default="", help="JSON object")

    wm = sub.add_parser("advance-watermark", help="move sources' watermarks to a time")
    wm.add_argument("when", help="ISO timestamp, usually the sweep's start")
    wm.add_argument("sources", nargs="+")

    st = sub.add_parser("state", help="set top-level state.json keys (key=value)")
    st.add_argument("pairs", nargs="+")

    ls = sub.add_parser("lease", help="take or release the busy lease")
    ls.add_argument("action", choices=["take", "release", "show"])
    ls.add_argument("job", nargs="?", default="")

    lp = sub.add_parser("loop", help="set loop.json keys (key=value), or show it")
    lp.add_argument("pairs", nargs="*")

    sub.add_parser("status", help="queue depth, last sweep and drain, per-source freshness")

    ns = sub.add_parser("next-sweep",
                        help="next fire time of config.yaml loop.sweep_cron, as ISO")
    ns.add_argument("--from", dest="from_", metavar="ISO",
                    help="compute from this time (default: now)")
    ns.add_argument("--cron", help="use this expression, not config.yaml's")

    args = parser.parse_args(argv)

    if args.cmd == "next-sweep":
        return _next_sweep_cli(args.from_, args.cron)

    ensure()

    if args.cmd == "asks":
        rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in asks_waiting()]
        print(json.dumps(rows, indent=1))
    elif args.cmd == "finish-ask":
        record = _find(ASKS, args.ask_id)
        if record is None:
            print(f"no waiting ask {args.ask_id}", file=__import__("sys").stderr)
            return 1
        finish_ask(record, {"ok": not args.error, "reply": args.reply.strip()[:2000],
                            "applied": args.applied, "held": args.held,
                            "error": args.error, "drain_before": state().get("last_drain") or ""})
    elif args.cmd == "notes":
        rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in notes_for_review()]
        print(json.dumps(rows, indent=1))
    elif args.cmd == "retire-note":
        record = _find(NOTES, args.intent_id)
        if record is not None:
            retire_note(record)
    elif args.cmd == "propose":
        row = json.loads(args.json)
        intent_id = write_intent(
            op=row["op"], target=row.get("target") or {}, changes=row.get("changes") or {},
            payload=row.get("payload") or {}, note=row.get("note"), base=row.get("base") or {},
            origin="loop", bucket=PROPOSALS)
        print(intent_id)
    elif args.cmd == "freshness":
        counts = json.loads(args.counts) if args.counts else None
        set_freshness(args.source, args.status == "ok", args.error, counts)
    elif args.cmd == "advance-watermark":
        for source in args.sources:
            set_watermark(source, args.when)
    elif args.cmd == "state":
        write_state(**_pairs(args.pairs))
    elif args.cmd == "lease":
        if args.action == "take":
            print(json.dumps(take_lease(args.job or "job")))
        elif args.action == "release":
            release_lease()
        else:
            print(json.dumps(lease()))
    elif args.cmd == "loop":
        if args.pairs:
            write_loop(**_pairs(args.pairs))
        print(json.dumps(loop_state(), indent=1))
    elif args.cmd == "status":
        _status()
    return 0


def _ago(value: str | None, now: dt.datetime) -> str:
    if not value:
        return "never"
    try:
        then = dt.datetime.fromisoformat(value)
    except ValueError:
        return value
    if then.tzinfo is None:
        then = then.astimezone()
    seconds = (now - then).total_seconds()
    if seconds < 90:
        return f"{int(seconds)}s ago"
    if seconds < 5400:
        return f"{int(seconds // 60)}m ago"
    if seconds < 172800:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"


def _status() -> None:
    """What the website's freshness bar shows, as text."""
    current = state()
    now = dt.datetime.now().astimezone()
    print(f"pending intents  {len(pending())}")
    print(f"proposals        {len(proposals())}")
    print(f"failed / review  {len(failures())}")
    print(f"last sweep       {_ago(current.get('last_sweep'), now)}")
    print(f"last drain       {_ago(current.get('last_drain'), now)}")
    print(f"next sweep       {current.get('next_sweep') or 'unscheduled'}")
    if current.get("last_error"):
        print(f"last error       {current['last_error']}")
    print("\nper-source freshness")
    freshness = current.get("freshness") or {}
    if not freshness:
        print("  (no sweep has run yet)")
    for name in sorted(freshness):
        entry = freshness[name] or {}
        mark = "ok  " if entry.get("status") == "ok" else "FAIL"
        counts = ", ".join(f"{k}={v}" for k, v in (entry.get("counts") or {}).items())
        print(f"  {mark} {name:8} {_ago(entry.get('last_ok'), now):>9}  {counts}"
              + (f"  [{entry.get('error')}]" if entry.get("error") else ""))


def _next_sweep_cli(when: str | None, cron: str | None) -> int:
    """Print the next sweep time. Prints nothing when the loop is off."""
    import sys
    cfg = loop_config()
    if not cron and not cfg["enabled"]:
        print("loop.enabled is false: no sweep is scheduled", file=sys.stderr)
        return 0
    try:
        after = dt.datetime.fromisoformat(when) if when else dt.datetime.now().astimezone()
        print(next_fire(cron or cfg["sweep_cron"], after).isoformat(timespec="seconds"))
    except ValueError as exc:
        print(f"next-sweep: {exc}", file=sys.stderr)
        return 2
    return 0


def _pairs(pairs: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for pair in pairs:
        key, _, raw = pair.partition("=")
        try:
            out[key] = json.loads(raw)
        except json.JSONDecodeError:
            out[key] = raw
    return out


if __name__ == "__main__":
    raise SystemExit(main())
