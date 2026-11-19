"""Alfred's own host commands. `cli.py` dispatches to `COMMANDS`; every command takes the
remaining arguments and returns an exit code.

  people <name> [--lines N]   one person: identity line and recent Log lines (read-only)
  collect [...]                GitHub/Jira/transcript collection for the sweep (was bin/collectors.py)
  propose JSON                 put an unsure edit on /review (AGENTS.md rule 9 lands here)
  freshness SOURCE ok|error    record one source's health
  advance-watermark WHEN SRC.. move sources' watermarks to a time
  state key=value ...          set top-level state.json keys, or show it
  next-sweep [--from ISO] [--cron EXPR]   next fire time of loop.sweep_cron
  asks                         prompts waiting for an answer (JSON)
  finish-ask JOB --reply TEXT [--applied N] [--held N] [--error E]   record an ask's result
  notes                        notes waiting for review (JSON)
  retire-note INTENT_ID        mark one note as reviewed
  usage [--days N]             token use per job kind, overrides the generic `usage`
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

from . import jobs_agent, state
from . import rules as R

_DATE = __import__("re").compile(r"^- (\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?")


# ---- people ---------------------------------------------------------------------------
#
# AGENTS.md rule 9: "never pick the likeliest match". Several hits is exit 2, ask which.

def _norm(text: object) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


class _Bare:
    """A person file with no frontmatter. The slug is the filename and the body is all of it."""

    def __init__(self, path: Path):
        self.path = path
        self.body = path.read_text()
        self.meta: dict = {}

    def get(self, key: str, default=None):
        return default


def _load_people(root: Path) -> list:
    people = []
    folder = root / "memory" / "people"
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        try:
            people.append(R.TaskFile(path))
        except ValueError:
            people.append(_Bare(path))
        except R.yaml.YAMLError:
            continue
    return people


def _find_people(people: list, query: str) -> list:
    q = _norm(query)
    if not q:
        return []

    def names(p) -> list[str]:
        aliases = p.get("aliases") or []
        if isinstance(aliases, str):
            aliases = [aliases]
        return [_norm(p.get("slug") or p.path.stem), _norm(p.get("name")), *[_norm(a) for a in aliases]]

    exact = [p for p in people if q in names(p)]
    return exact or [p for p in people if any(q in n for n in names(p) if n)]


def _log_entries(body: str) -> list[str]:
    match = re.search(r"^##+\s+Log\s*$", body, re.MULTILINE)
    tail = body[match.end():] if match else body
    entries: list[str] = []
    for line in tail.splitlines():
        if line.startswith("- "):
            entries.append(line.rstrip())
        elif line.strip() and entries:
            entries[-1] += " " + line.strip()
    return entries


def _recent_lines(entries: list[str], n: int) -> list[str]:
    def key(item: tuple[int, str]) -> tuple:
        m = _DATE.match(item[1])
        return (m.group(1), m.group(2) or "", item[0]) if m else ("", "", item[0])
    return [e for _, e in sorted(enumerate(entries), key=key, reverse=True)[:n]]


def _identity(person) -> str:
    name = str(person.get("name") or person.path.stem)
    bits = [str(person.get(f) or "").strip() for f in ("role", "org")]
    slack = str(person.get("slack_id") or "").strip()
    if slack:
        bits.append(f"<@{slack}>")
    aliases = person.get("aliases") or []
    if aliases:
        bits.append("aka " + ", ".join(map(str, aliases)))
    bits.append(f"memory/people/{person.path.name}")
    return f"{name} ({str(person.get('slug') or person.path.stem)}): " + ", ".join(b for b in bits if b)


def cmd_people(rest: list[str]) -> int:
    """alfred people <name> [--lines N]: one person's identity line and recent Log lines."""
    ap = argparse.ArgumentParser(prog="alfred people")
    ap.add_argument("name", nargs="+", help="slug, name or alias")
    ap.add_argument("--lines", type=int, default=5, help="recent Log lines (default 5)")
    a = ap.parse_args(rest)
    hits = _find_people(_load_people(state.REPO_ROOT), " ".join(a.name))
    if not hits:
        print(f"no person matches {' '.join(a.name)!r}", file=sys.stderr)
        return 1
    if len(hits) > 1:
        print("several people match. Ask which one (rule 9):", file=sys.stderr)
        for p in hits:
            print("  " + _identity(p), file=sys.stderr)
        return 2
    person = hits[0]
    print(_identity(person))
    for line in _recent_lines(_log_entries(person.body), a.lines):
        print(line)
    return 0


# ---- collect ----------------------------------------------------------------------------

def cmd_collect(rest: list[str]) -> int:
    """alfred collect [...]: GitHub/Jira/transcript collection for the sweep."""
    from . import collectors

    return collectors.main(rest)


# ---- propose, freshness, watermark, state -----------------------------------------------

def cmd_propose(rest: list[str]) -> int:
    """alfred propose JSON: put an unsure edit on /review."""
    ap = argparse.ArgumentParser(prog="alfred propose")
    ap.add_argument("json", help='e.g. {"op":"task.update","target":{"id":"x"},'
                                 '"changes":{"status":"archived"},"note":"why"}')
    a = ap.parse_args(rest)
    row = json.loads(a.json)
    print(state.propose(op=row["op"], target=row.get("target") or {},
                                changes=row.get("changes") or {}, payload=row.get("payload") or {},
                                note=row.get("note"), base=row.get("base") or {}))
    return 0


def cmd_freshness(rest: list[str]) -> int:
    """alfred freshness SOURCE ok|error [--error E] [--counts JSON]: record one source's health."""
    ap = argparse.ArgumentParser(prog="alfred freshness")
    ap.add_argument("source")
    ap.add_argument("status", choices=["ok", "error"])
    ap.add_argument("--error", default="")
    ap.add_argument("--counts", default="")
    a = ap.parse_args(rest)
    counts = json.loads(a.counts) if a.counts else None
    state.set_freshness(a.source, a.status == "ok", a.error, counts)
    return 0


def cmd_advance_watermark(rest: list[str]) -> int:
    """alfred advance-watermark WHEN SOURCE...: move sources' watermarks to a time."""
    ap = argparse.ArgumentParser(prog="alfred advance-watermark")
    ap.add_argument("when", help="ISO timestamp, usually the sweep's start")
    ap.add_argument("sources", nargs="+")
    a = ap.parse_args(rest)
    for source in a.sources:
        state.set_watermark(source, a.when)
    return 0


def _pairs(pairs: list[str]) -> dict:
    out: dict = {}
    for pair in pairs:
        key, _, raw = pair.partition("=")
        try:
            out[key] = json.loads(raw)
        except json.JSONDecodeError:
            out[key] = raw
    return out


def cmd_state(rest: list[str]) -> int:
    """alfred state [key=value ...]: set top-level state.json keys, or show it."""
    if rest:
        state.write_state(**_pairs(rest))
    print(json.dumps(state.read_state(), indent=1))
    return 0


def cmd_next_sweep(rest: list[str]) -> int:
    """alfred next-sweep [--from ISO] [--cron EXPR]: next fire time of loop.sweep_cron."""
    from . import cron as cronmod

    ap = argparse.ArgumentParser(prog="alfred next-sweep")
    ap.add_argument("--from", dest="from_", metavar="ISO")
    ap.add_argument("--cron")
    a = ap.parse_args(rest)
    cfg = state.loop_config()
    if not a.cron and not cfg["enabled"]:
        print("loop.enabled is false: no sweep is scheduled", file=sys.stderr)
        return 0
    try:
        after = dt.datetime.fromisoformat(a.from_) if a.from_ else dt.datetime.now().astimezone()
        print(cronmod.next_fire(a.cron or cfg["sweep_cron"], after).isoformat(timespec="seconds"))
    except ValueError as exc:
        print(f"next-sweep: {exc}", file=sys.stderr)
        return 2
    return 0


# ---- asks, finish-ask, notes --------------------------------------------------------------

def cmd_asks(rest: list[str]) -> int:
    """alfred asks: prompts waiting for an answer (JSON)."""
    from . import queue as Q

    rows = [{"ask_id": r.id, "text": r.payload.get("text", ""), "ts": r.ts} for r in Q.pending("ask")]
    print(json.dumps(rows, indent=1))
    return 0


def cmd_finish_ask(rest: list[str]) -> int:
    """alfred finish-ask JOB --reply TEXT [--applied N] [--held N] [--error E]:
    record an ask's result. Run before the generic `alfred finish-job`."""
    ap = argparse.ArgumentParser(prog="alfred finish-ask")
    ap.add_argument("job", type=int)
    ap.add_argument("--reply", required=True)
    ap.add_argument("--applied", type=int, default=0)
    ap.add_argument("--held", type=int, default=0)
    ap.add_argument("--error", default="")
    a = ap.parse_args(rest)
    if not jobs_agent.finish_ask(a.job, a.reply, a.applied, a.held, a.error):
        print(f"no claimed ask job {a.job}", file=sys.stderr)
        return 1
    return 0


def cmd_notes(rest: list[str]) -> int:
    """alfred notes: notes waiting for review (JSON)."""
    rows = [{k: v for k, v in r.items() if not k.startswith("_")} for r in state.notes_for_review()]
    print(json.dumps(rows, indent=1))
    return 0


def cmd_retire_note(rest: list[str]) -> int:
    """alfred retire-note INTENT_ID: mark one note as reviewed."""
    ap = argparse.ArgumentParser(prog="alfred retire-note")
    ap.add_argument("intent_id")
    a = ap.parse_args(rest)
    for record in state.notes_for_review():
        if record.get("intent_id") == a.intent_id:
            state.retire_note(record)
            return 0
    print(f"no waiting note {a.intent_id}", file=sys.stderr)
    return 1


# ---- usage, broken out by job kind (overrides cli.py's generic total-only version) ---------

def cmd_usage(rest: list[str]) -> int:
    """alfred usage [--days N]: token use per job kind, the last N days (default 7)."""
    ap = argparse.ArgumentParser(prog="alfred usage")
    ap.add_argument("--days", type=int, default=7)
    a = ap.parse_args(rest)
    summary = jobs_agent.usage_by_kind(a.days)
    if not summary:
        print(f"no jobs in the last {a.days} days")
        return 0
    for kind, row in sorted(summary.items()):
        print(f"{kind}: {row['jobs']} jobs, {row['tokens']} tokens, {row['tokens'] // max(row['jobs'], 1)} avg")
    return 0


COMMANDS: dict[str, Callable[[list[str]], int]] = {
    "people": cmd_people,
    "collect": cmd_collect,
    "propose": cmd_propose,
    "freshness": cmd_freshness,
    "advance-watermark": cmd_advance_watermark,
    "state": cmd_state,
    "next-sweep": cmd_next_sweep,
    "asks": cmd_asks,
    "finish-ask": cmd_finish_ask,
    "notes": cmd_notes,
    "retire-note": cmd_retire_note,
    "usage": cmd_usage,
}
