"""Alfred's side of the applier: turning queued website intents into one commit, with no
model, no network and no credentials. Ported from the old standalone `bin/alfred_apply.py`
into the shared loop's module boundary (`applier.py` calls `start`, `tick`, `heartbeat_extra`
and `loop_settings`).

Every website edit is a scalar assignment into YAML: set a status, set a deadline, renumber
a list, append a Log line. A model adds nothing to that. Judgment calls arrive as *proposals*
and wait for the owner on /review.

Website intents are `alfred/queue.py` requests whose `kind` is one of `state.OPS`, with
`payload = {target, changes, note, base, payload}` (the inner `payload` key holds
op-specific fields such as a new task's title). They are claimed, applied and retired just
like any other queue request — `queue/claimed/` is the old `inflight/`, and retiring one is
the old move to `applied/`.

This module and `jobs_agent.py` both need git/event/tidy helpers and the ledger/state/
proposals/failed side files. Those live in `alfred/state.py`, which imports neither of
these two modules, so this one does not import `jobs_agent` (nor the reverse).
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import paths
from . import queue as Q
from . import rules as R
from . import state
from .days import DayError, DayFile
from .state import OPS, MAX_NOTE, Abort, valid_slug  # re-exported: callers used these names here

REPO_ROOT = state.REPO_ROOT

SETTLE_SECONDS = 10
MAX_SETTLE_SECONDS = 60


# ---- conflict detection -------------------------------------------------------------

def conflicts(task: R.TaskFile, intent: dict) -> list[str]:
    base = intent.get("base") or {}
    out = []
    for f, expected in base.items():
        if f not in (intent.get("changes") or {}):
            continue
        current = task.get(f)
        if _canon(f, current) != _canon(f, expected):
            out.append(f"{f}: expected {expected!r}, found {current!r}")
    return out


def _canon(field_name: str, value):
    try:
        return R.coerce(field_name, value)
    except ValueError:
        return None if value in (None, "") else str(value)


# ---- the ops ---------------------------------------------------------------------------

def apply_intent(intent: dict, ref: dt.date, touched: set[Path]) -> str:
    op = str(intent.get("op") or "")
    if op not in OPS:
        raise Abort(f"unknown op {op!r}")
    return _HANDLERS[op](intent, ref, touched)


def _is_day(intent: dict) -> bool:
    return (intent.get("target") or {}).get("kind") == "day"


def _target_id(intent: dict) -> str:
    """A task, project or person slug. A day id (YYYY-MM-DD) passes only for kind `day`."""
    value = str((intent.get("target") or {}).get("id") or "").strip()
    if _is_day(intent):
        if not state.valid_date(value):
            raise Abort(f"invalid day {value!r}")
        return value
    if not valid_slug(value) or state.valid_date(value):
        raise Abort(f"invalid target id {value!r}")
    return value


def _stamp(task: R.TaskFile, ref: dt.date) -> None:
    now = dt.datetime.now().astimezone()
    task.set_field("updated", ref)
    task.set_field("updated_at", now.isoformat(timespec="seconds"))


def _op_task_update(intent, ref, touched) -> str:
    task_id = _target_id(intent)
    task = R.find_task(task_id, REPO_ROOT)
    if task is None:
        raise Abort(f"no such task: {task_id}")
    changes = intent.get("changes") or {}
    if not changes:
        raise Abort("task.update with no changes")
    bad = conflicts(task, intent)
    if bad:
        raise Abort("changed underneath this edit — " + "; ".join(bad))
    applied = []
    for f, raw in changes.items():
        value = R.coerce(f, raw)
        if task.set_field(f, value):
            applied.append(f"{f}={value}")
    if not applied:
        return f"{task_id}: already current"
    if changes.get("status") == "done" and not task.get("completed"):
        task.set_field("completed", ref)
    _stamp(task, ref)
    note = (intent.get("note") or "").strip()
    fields = ", ".join(applied)
    task.prepend_log(f"{note} [{fields}]" if note else f"website: {fields}")
    task.save()
    touched.add(task.path)
    new_path = _relocate(task, ref, touched)
    state.append_event(actor=intent.get("origin", "web"), kind="task.update", target=task_id,
                       summary=", ".join(applied), intent=intent.get("intent_id"))
    return f"{task_id}: {', '.join(applied)}" + (f" -> {new_path}" if new_path else "")


def _relocate(task: R.TaskFile, ref: dt.date, touched: set[Path]) -> str:
    status = str(task.get("status") or "active")
    if status == "active":
        kind = str(task.get("kind") or "task")
        dest_dir = REPO_ROOT / "tasks" / "active"
        if kind in ("reading", "review"):
            dest_dir = dest_dir / ("reading" if kind == "reading" else "reviews")
    elif status == "done":
        completed = R.as_date(task.get("completed")) or ref
        dest_dir = REPO_ROOT / "tasks" / "done" / f"{completed:%Y}" / f"{completed:%m}"
    else:
        dest_dir = REPO_ROOT / "tasks" / "archived"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / task.path.name
    if dest.resolve() == task.path.resolve():
        return ""
    state.git_write("mv", str(task.path.relative_to(REPO_ROOT)), str(dest.relative_to(REPO_ROOT)))
    touched.add(dest)
    touched.discard(task.path)
    task.path = dest
    return str(dest.relative_to(REPO_ROOT))


def _op_task_note(intent, ref, touched) -> str:
    task_id = _target_id(intent)
    if _is_day(intent):
        return _day_note(task_id, intent, touched)
    task = R.find_task(task_id, REPO_ROOT)
    if task is None:
        raise Abort(f"no such task: {task_id}")
    note = (intent.get("note") or "").strip()
    if not note:
        raise Abort("task.note with no text")
    if len(note) > MAX_NOTE:
        raise Abort(f"note too long ({len(note)} bytes)")
    task.prepend_log(note)
    _stamp(task, ref)
    task.save()
    touched.add(task.path)
    state.append_event(actor=intent.get("origin", "web"), kind="task.note", target=task_id,
                       summary=note[:200], intent=intent.get("intent_id"))
    state.queue_note_for_review(task_id, note, str(intent.get("intent_id") or ""))
    return f"{task_id}: note added"


def _op_task_describe(intent, ref, touched) -> str:
    task_id = _target_id(intent)
    if _is_day(intent):
        return _day_describe(task_id, intent, touched)
    task = R.find_task(task_id, REPO_ROOT)
    if task is None:
        raise Abort(f"no such task: {task_id}")
    text = str((intent.get("payload") or {}).get("body") or "").strip()
    if not text:
        raise Abort("task.describe with no text")
    if len(text) > 8000:
        raise Abort(f"description too long ({len(text)} bytes)")
    before = task.title
    if not task.set_intro(text):
        return f"{task_id}: description unchanged"
    _stamp(task, ref)
    task.prepend_log(f"description set from the website (was: {before[:120]})")
    task.save()
    touched.add(task.path)
    state.append_event(actor=intent.get("origin", "web"), kind="task.describe", target=task_id,
                       summary=text[:200], intent=intent.get("intent_id"))
    return f"{task_id}: description set"


def _day_note(date: str, intent, touched) -> str:
    note = (intent.get("note") or "").strip()
    if not note:
        raise Abort("task.note with no text")
    if len(note) > MAX_NOTE:
        raise Abort(f"note too long ({len(note)} bytes)")
    day = DayFile(date, REPO_ROOT)
    day.prepend_log(note)
    touched.update(day.save())
    state.append_event(actor=intent.get("origin", "web"), kind="task.note", target=date,
                       summary=note[:200], intent=intent.get("intent_id"))
    return f"{date}: note added"


def _day_describe(date: str, intent, touched) -> str:
    text = str((intent.get("payload") or {}).get("body") or "").strip()
    if not text:
        raise Abort("task.describe with no text")
    if len(text.encode()) > state.MAX_REPORT_BODY:
        raise Abort(f"report too long ({len(text.encode())} bytes)")
    day = DayFile(date, REPO_ROOT)
    try:
        changed = day.set_intro(text)
    except DayError as exc:
        raise Abort(str(exc)) from None
    if not changed:
        return f"{date}: report unchanged"
    touched.update(day.save())
    fields = {"body": day.new_report} if day.draft else {}
    # A draft is gitignored. Its event carries the full text, so git keeps the owner's words.
    state.append_event(actor=intent.get("origin", "web"), kind="task.describe", target=date,
                       summary=f"report for {date} edited from the website",
                       intent=intent.get("intent_id"), **fields)
    return f"{date}: report set"


def _op_task_create(intent, ref, touched) -> str:
    payload = intent.get("payload") or {}
    slug = str((intent.get("target") or {}).get("id") or "").strip()
    if not valid_slug(slug):
        raise Abort(f"invalid task id {slug!r}")
    if R.find_task(slug, REPO_ROOT) is not None:
        raise Abort(f"task already exists: {slug}")
    title = str(payload.get("title") or "").strip()
    if not title:
        raise Abort("task.create needs a title")
    project = str(payload.get("project") or "").strip()
    names = R.project_names(REPO_ROOT)
    if project and project not in names:
        raise Abort(f"unknown project {project!r} — create the project first")
    kind = R.coerce("kind", payload.get("kind") or "task")
    dest_dir = REPO_ROOT / "tasks" / "active" / {"reading": "reading", "review": "reviews"}.get(kind, "")
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{slug}.md"
    lines = ["---", f"id: {slug}", f"kind: {kind}",
            f"project: {project}" if project else "project: ''", "status: active",
            "priority: null", "deadline: null", f"created: '{ref}'", f"updated: '{ref}'",
            "completed: null", "jira: null", "pr: null", "tags: []", "source: website",
            "---", "", title, "", "## Log", ""]
    paths.check_repo_write(path)
    path.write_text("\n".join(lines))
    task = R.TaskFile(path)
    for f in ("deadline", "priority", "focus_today", "jira", "pr"):
        if payload.get(f) not in (None, ""):
            task.set_field(f, R.coerce(f, payload[f]))
    detail = str(payload.get("body") or intent.get("note") or "").strip()
    task.prepend_log("created from the website" + (f" — {detail[:600]}" if detail else ""))
    _stamp(task, ref)
    task.save()
    touched.add(path)
    state.append_event(actor=intent.get("origin", "web"), kind="task.create", target=slug,
                       summary=title[:200], intent=intent.get("intent_id"))
    return f"{slug}: created"


def _op_rank_set(intent, ref, touched) -> str:
    payload = intent.get("payload") or {}
    scope = str(payload.get("scope") or "board")
    field_name = "project_order" if scope.startswith("project:") else "priority"
    order = payload.get("order") or []
    if not isinstance(order, list) or not order:
        raise Abort("rank.set needs an order list")
    if len(order) > 300:
        raise Abort(f"rank.set order too long ({len(order)})")
    seen: set[str] = set()
    tasks = []
    for task_id in order:
        task_id = str(task_id)
        if task_id in seen:
            raise Abort(f"duplicate id in order: {task_id}")
        seen.add(task_id)
        task = R.find_task(task_id, REPO_ROOT)
        if task is None:
            raise Abort(f"no such task in order: {task_id}")
        tasks.append(task)
    changed = []
    for index, task in enumerate(tasks, start=1):
        if task.set_field(field_name, index):
            _stamp(task, ref)
            task.save()
            touched.add(task.path)
            changed.append(f"{task.id}->{index}")
    if not changed:
        return f"{scope}: already in that order"
    state.append_event(actor=intent.get("origin", "web"), kind="rank.set", target=scope,
                       summary=f"{len(changed)} moved ({field_name})", intent=intent.get("intent_id"))
    return f"{scope}: " + ", ".join(changed[:8]) + (" …" if len(changed) > 8 else "")


def _op_project_rank(intent, ref, touched) -> str:
    order = (intent.get("payload") or {}).get("order") or []
    if not isinstance(order, list) or not order:
        raise Abort("project.rank needs an order list")
    if len(order) > 200:
        raise Abort(f"project.rank order too long ({len(order)})")
    seen: set[str] = set()
    pages = []
    for slug in order:
        slug = str(slug)
        if slug in seen:
            raise Abort(f"duplicate slug in order: {slug}")
        seen.add(slug)
        if not valid_slug(slug):
            raise Abort(f"invalid project slug: {slug}")
        path = REPO_ROOT / "projects" / f"{slug}.md"
        if not path.is_file():
            raise Abort(f"no such project: {slug}")
        pages.append(R.TaskFile(path))
    changed = []
    for index, page in enumerate(pages, start=1):
        if page.set_field("order", index):
            page.save()
            touched.add(page.path)
            changed.append(f"{page.path.stem}->{index}")
    if not changed:
        return "projects: already in that order"
    state.append_event(actor=intent.get("origin", "web"), kind="project.rank", target="projects",
                       summary=f"{len(changed)} moved", intent=intent.get("intent_id"))
    return "projects: " + ", ".join(changed[:8]) + (" …" if len(changed) > 8 else "")


def _op_project_create(intent, ref, touched) -> str:
    slug = _target_id(intent)
    payload = intent.get("payload") or {}
    name = str(payload.get("name") or slug).strip()
    path = REPO_ROOT / "projects" / f"{slug}.md"
    if path.exists():
        raise Abort(f"project already exists: {slug}")
    objectives = str(payload.get("objectives") or "").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    paths.check_repo_write(path)
    path.write_text("\n".join([
        "---", f"slug: {slug}", f"name: {name}", "status: active", "---", "",
        f"# {name}", "", "## Description", "", str(payload.get("description") or "_(to fill in)_"), "",
        "## Objectives", "", objectives or "- _(to fill in)_", "",
        "## Timeline", "", f"- {ref}: created from the website", "", "## Notes", "",
    ]))
    touched.add(path)
    _add_project_to_config(slug, name, touched)
    state.append_event(actor=intent.get("origin", "web"), kind="project.create", target=slug,
                       summary=name, intent=intent.get("intent_id"))
    return f"{slug}: project created"


def _add_project_to_config(slug: str, name: str, touched: set[Path]) -> None:
    path = REPO_ROOT / "config.yaml"
    if not path.is_file():
        return
    text = path.read_text()
    if f"\n  {slug}:" in text:
        return
    lines = text.split("\n")
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith("projects:"))
    except StopIteration:
        return
    end, last = start + 1, start
    while end < len(lines):
        line = lines[end]
        if line.strip() and not line.startswith(" "):
            break
        if line.startswith("  ") and line.strip() and not line.strip().startswith("#"):
            last = end
        end += 1
    lines.insert(last + 1, f"  {slug}: {name}")
    paths.check_repo_write(path)
    path.write_text("\n".join(lines))
    touched.add(path)


def _op_project_note(intent, ref, touched) -> str:
    slug = _target_id(intent)
    note = (intent.get("note") or "").strip()
    if not note:
        raise Abort("project.note with no text")
    path = REPO_ROOT / "projects" / f"{slug}.md"
    if not path.is_file():
        raise Abort(f"no such project: {slug}")
    text = path.read_text().rstrip("\n")
    if "## Notes" in text:
        head, _, tail = text.partition("## Notes")
        text = head + "## Notes\n\n- " + f"{ref}: {note}" + "\n" + tail.lstrip("\n")
    else:
        text += f"\n\n## Notes\n\n- {ref}: {note}\n"
    paths.check_repo_write(path)
    path.write_text(text.rstrip("\n") + "\n")
    touched.add(path)
    state.append_event(actor=intent.get("origin", "web"), kind="project.note", target=slug,
                       summary=note[:200], intent=intent.get("intent_id"))
    return f"{slug}: note added"


def _op_person_upsert(intent, ref, touched) -> str:
    slug = _target_id(intent)
    payload = intent.get("payload") or {}
    note = (intent.get("note") or "").strip()
    path = REPO_ROOT / "memory" / "people" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    if path.is_file():
        person = R.TaskFile(path)
        for f in ("slack_id", "org", "role", "name"):
            if payload.get(f):
                person.set_field(f, str(payload[f]))
        person.set_field("updated_at", now)
        if note:
            person.prepend_log(note)
        person.save()
        action = "updated"
    else:
        name = str(payload.get("name") or slug).strip()
        lines = ["---", f"slug: {slug}", f"name: {name}"]
        for f in ("role", "org", "slack_id"):
            value = str(payload.get(f) or "").replace("'", "''")
            lines.append(f"{f}: '{value}'")
        lines += [f"created: '{ref}'", f"updated_at: '{now}'", "aliases: []", "---", "",
                 name, "", "## Log", ""]
        paths.check_repo_write(path)
        path.write_text("\n".join(lines))
        if note:
            person = R.TaskFile(path)
            person.prepend_log(note)
            person.save()
        action = "created"
    touched.add(path)
    state.append_event(actor=intent.get("origin", "web"), kind="person.upsert", target=slug,
                       summary=note[:200] or action, intent=intent.get("intent_id"))
    return f"{slug}: person {action}"


_HANDLERS: dict[str, Callable] = {
    "task.update": _op_task_update, "task.note": _op_task_note, "task.describe": _op_task_describe,
    "task.create": _op_task_create, "rank.set": _op_rank_set, "project.rank": _op_project_rank,
    "project.create": _op_project_create, "project.note": _op_project_note,
    "person.upsert": _op_person_upsert,
}


# ---- the drain: claim every pending website intent, apply, one commit -------------------

def _drain_now_marker() -> Path:
    return paths.home() / "drain-now"


def request_immediate_drain() -> None:
    """The website's "Write now" button. Skips the settle window on the next tick."""
    _drain_now_marker().parent.mkdir(parents=True, exist_ok=True)
    _drain_now_marker().touch()


def run_drain() -> None:
    """Claim every pending website intent and apply it as one commit. Safe to call from a
    worker thread; `state.git` only touches the repo, never Python state shared with the
    event loop."""
    import logging

    log = logging.getLogger("alfred.applier")
    held = Q.claimed_all(state.WAITER_KINDS)
    if held:
        state.write_state(deferred=f"Alfred is working: {held[0].kind}")
        return
    state.write_state(deferred=None)
    if state.working_tree_dirty():
        state.write_state(blocked="uncommitted changes in the repo")
        return
    state.write_state(blocked=None)
    recovered = Q.recover(kinds=OPS)
    if recovered:
        log.info("recovered %d orphaned intent(s)", len(recovered))

    claimed = [r for r in (Q.claim_item(p) for p in Q.pending() if p.kind in OPS) if r]
    ref = R.today(REPO_ROOT)
    touched: set[Path] = set()
    results: list[str] = []
    applied_ids: list[str] = []
    done = state.ledger()

    for req in claimed:
        intent = {"op": req.kind, "intent_id": req.id, "origin": req.origin, **req.payload}
        if req.id in done:
            Q.retire(req)
            results.append(f"{req.id[:8]}: already applied, skipped")
            continue
        try:
            message = apply_intent(intent, ref, touched)
        except Abort as exc:
            state.write_failed(intent, str(exc))
            Q.retire(req)
            results.append(f"FAILED {req.kind} {req.id[:8]}: {exc}")
            state.append_event(actor="apply", kind="intent.failed",
                               target=str((intent.get("target") or {}).get("id") or ""),
                               summary=str(exc)[:300], intent=req.id)
            continue
        except Exception as exc:
            state.write_failed(intent, f"{type(exc).__name__}: {exc}")
            Q.retire(req)
            results.append(f"ERROR {req.kind} {req.id[:8]}: {exc}")
            continue
        results.append(message)
        applied_ids.append(req.id)
        Q.retire(req)

    touched |= state._EVENT_PATHS
    if touched:
        state.renumber_board(ref, touched)
        state.reindex(ref, touched)

    if not touched:
        state.write_state(last_drain=dt.datetime.now().astimezone().isoformat(timespec="seconds"))
        return

    problems = state.check_invariants() + state.check_no_large_deletions()
    if problems:
        state.write_state(last_error="invariant check failed: " + problems[0])
        log.error("drain: invariant check failed, leaving the tree dirty: %s", problems[0])
        return

    run_id = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    summary = results[0] if len(results) == 1 else f"{len(applied_ids)} edits"
    body = "\n".join(f"- {line}" for line in results[:40])
    message = (f"[loop] web: {summary}\n\n{body}\n\nAlfred-Run: {run_id}\n"
              f"Alfred-Intents: {' '.join(i[:8] for i in applied_ids) or 'none'}\n")
    state.git_write("add", "-A")
    if state.git("diff", "--cached", "--name-only", check=False):
        state.git_write("commit", "-q", "-m", message)
        if applied_ids:
            state.record_applied(applied_ids)
        state.write_state(last_drain=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                          last_error=None, last_commit=state.git("rev-parse", "--short", "HEAD", check=False),
                          last_applied=len(applied_ids), last_summary=summary)
    Q.prune(7 * 86400)
    state.prune()


# ---- the shared loop's hooks --------------------------------------------------------------

@dataclass
class Ctx:
    depth: int = 0
    stable_since: float = 0.0
    draining: bool = False
    next_idle_tidy: float = 0.0


def start(spawn, call_soon, **kwargs) -> Ctx:
    Q.recover(kinds=OPS)
    return Ctx()


def _maybe_drain(x: Ctx, now: float, spawn) -> None:
    pending = [r for r in Q.pending() if r.kind in OPS]
    immediate = _drain_now_marker().exists()
    if not pending and not immediate:
        x.depth, x.stable_since = 0, 0.0
        return
    if len(pending) != x.depth:
        x.depth, x.stable_since = len(pending), now
        return
    stable = x.stable_since and now - x.stable_since >= SETTLE_SECONDS
    overdue = x.stable_since and now - x.stable_since >= MAX_SETTLE_SECONDS
    if x.draining or not (immediate or stable or overdue):
        return
    x.draining = True

    def _run():
        import contextlib

        try:
            if immediate:
                with contextlib.suppress(OSError):
                    _drain_now_marker().unlink()
            run_drain()
        finally:
            x.draining = False
            x.depth = 0

    spawn(_run)


def tick(x: Ctx, now: float, spawn) -> None:
    _maybe_drain(x, now, spawn)
    if now >= x.next_idle_tidy:
        x.next_idle_tidy = now + 60
        if not [r for r in Q.pending() if r.kind in OPS] and not x.draining:
            spawn(_idle_reindex)


def _idle_reindex() -> None:
    ref = R.today(REPO_ROOT)
    touched: set[Path] = set()
    if state.reindex(ref, touched):
        state.git_write("add", "-A")
        if state.git("diff", "--cached", "--name-only", check=False):
            state.git_write("commit", "-q", "-m", "[loop] web: indexes refreshed")


def heartbeat_extra(x: Ctx) -> dict:
    return {"draining": x.draining, "pending": Q.count(OPS)}


def loop_settings(x: Ctx | None = None) -> tuple[bool, str]:
    cfg = state.loop_config()
    return cfg["enabled"], cfg["sweep_cron"]
