"""Queue writes shared by the JSON API (app/api/writes.py).

Every function here ends in `alfred.queue.enqueue`, which drops one request file onto the
queue volume (`alfred/applier_agent.py`'s `OPS` kinds). The host applier, run with no model,
turns that into a Markdown edit and a commit. The repo stays bind-mounted `:ro` to this
process, so the website never writes it.

Functions raise `Refused` with a message meant for the owner and an HTTP status. The
callers turn that into an HTTPException or an HTML fragment.
"""

from __future__ import annotations

import json
import re
from typing import Any

from alfred import applier_agent, jobs_agent, state
from alfred import queue as Q

from . import store


class Refused(Exception):
    """A write the site will not queue. `status` is the HTTP status to answer with."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.message = message
        self.status = status


def max_note() -> int:
    """The applier's own cap. A longer accept or reject note is trimmed to it."""
    return applier_agent.MAX_NOTE


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:72].strip("-")


def coerce(field: str, value: Any) -> Any:
    """Validate through the same code the applier uses.

    A bad value shows at once, before it can fail on /review after a write.
    The applier validates again. This is the fast feedback. The boundary is
    the applier.
    """
    try:
        return store.rules_mod.coerce(field, value)
    except ValueError as exc:
        raise Refused(str(exc)) from None


def _write(*, op: str, trigger: str = "normal", target: dict | None = None,
          changes: dict | None = None, note: str | None = None, base: dict | None = None,
          payload: dict | None = None) -> dict[str, Any]:
    """Queue one intent and, for "immediate", skip the applier's settle window.

    Returns what the API answers with: the intent id, the op, and a payload that
    echoes what was queued (changes, payload, note, and the target id as `id`).
    """
    if op not in applier_agent.OPS:
        raise Refused(f"unknown op: {op}")
    if note is not None and len(note) > max_note():
        raise Refused(f"note too long ({len(note)} bytes, max {max_note()})")
    pending = len(Q.pending())
    if pending >= 500:
        raise Refused(f"queue is full ({pending} pending); run a sync first")
    # alfred.queue.enqueue writes with plain json.dumps (no `default=`, same as warden's shared
    # queue.py) — coerce()'d values like a date aren't natively JSON-safe, so stringify them here.
    record = json.loads(json.dumps({"target": target or {}, "changes": changes or {}, "note": note,
                                    "base": base or {}, "payload": payload or {}}, default=str))
    intent_id = Q.enqueue(op, record, origin="web")
    if trigger == "immediate":
        applier_agent.request_immediate_drain()
    echo: dict[str, Any] = {}
    target_id = (target or {}).get("id")
    if target_id:
        echo["id"] = target_id
    echo.update(changes or {})
    echo.update(payload or {})
    if note:
        echo["note"] = note
    return {"intent_id": intent_id, "op": op, "payload": echo}


def _base_of(task, field: str) -> Any:
    """The file's value for a field, in the form the page would have sent."""
    value = task.meta.get(field)
    if isinstance(value, bool):
        return "1" if value else "0"
    if value is None:
        return None
    return str(value)


def _need_task(task_id: str):
    task = store.get_task(task_id)
    if task is None:
        raise Refused(f"No task {task_id!r}.", 404)
    return task


def _need_project(parsed: Any) -> None:
    if parsed and parsed not in store.project_names():
        raise Refused(f"No project {parsed!r}. Create it first.")


def _clean(text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise Refused("Nothing to add.")
    return text


# --------------------------------------------------------------------------
# tasks
# --------------------------------------------------------------------------

def task_note(task_id: str, text: str) -> dict[str, Any]:
    """Record a note in the task's Log. The loop session reads it and applies what it states."""
    _need_task(task_id)
    return _write(op="task.note", target={"kind": "task", "id": task_id},
                  note=_clean(text), trigger="immediate")


def _update(task, field: str, parsed: Any, base: Any) -> dict[str, Any]:
    return _write(op="task.update", target={"kind": "task", "id": task.id},
                  changes={field: parsed},
                  base={field: base if base not in ("", None) else None})


def set_field(task_id: str, field: str, raw: Any, base: Any) -> dict[str, Any]:
    """One task.update intent for one field."""
    task = _need_task(task_id)
    parsed = coerce(field, "" if raw is None else raw)
    if field == "project":
        _need_project(parsed)
    return _update(task, field, parsed, base)


def bulk_field(ids: list[str], field: str, raw: Any,
               bases: dict[str, Any]) -> tuple[list[tuple[str, str]], list[str]]:
    """One task.update per task. Never one intent for many tasks: each task's
    `base` is its own, so a conflict on one leaves the others applied.

    Returns (task id, intent id) pairs and the skipped entries.
    """
    if not ids or len(ids) > 200:
        raise Refused("ids must be a list of 1 to 200 task ids")
    parsed = coerce(field, "" if raw is None else raw)
    if field == "project":
        _need_project(parsed)
    made: list[tuple[str, str]] = []
    skipped: list[str] = []
    for task_id in dict.fromkeys(str(i) for i in ids):
        task = store.get_task(task_id)
        if task is None:
            skipped.append(task_id)
            continue
        base = bases.get(task_id, _base_of(task, field))
        try:
            made.append((task_id, _update(task, field, parsed, base)["intent_id"]))
        except Refused as exc:
            skipped.append(f"{task_id}: {exc.message}")
    return made, skipped


def describe_task(task_id: str, body: str) -> dict[str, Any]:
    """Replace the text above `## Log`. The applier logs what it said before."""
    _need_task(task_id)
    body = (body or "").strip()
    if not body:
        raise Refused("A description cannot be empty.")
    if len(body) > max_note():
        raise Refused("That description is too long.")
    return _write(op="task.describe", target={"kind": "task", "id": task_id},
                  payload={"body": body})


def _need_day(date: str) -> str:
    if not state.valid_date(date or ""):
        raise Refused("A date looks like 2026-11-13.")
    return date


def day_note(date: str, text: str) -> dict[str, Any]:
    """Add a line to the day's Log, the way a task takes a note."""
    _need_day(date)
    return _write(op="task.note", target={"kind": "day", "id": date},
                  note=_clean(text), trigger="immediate")


def describe_day(date: str, body: str) -> dict[str, Any]:
    """Replace the day's report. A draft is edited in place. An approved report is committed."""
    _need_day(date)
    if store.get_report(date) is None:
        raise Refused(f"There is no report for {date} to edit.", 404)
    body = (body or "").strip()
    if not body:
        raise Refused("A report cannot be empty.")
    if len(body.encode()) > state.MAX_REPORT_BODY:
        raise Refused("That report is too long.")
    return _write(op="task.describe", target={"kind": "day", "id": date}, payload={"body": body})


def new_task(fields: dict[str, Any]) -> dict[str, Any]:
    """Quick add. The page parses the syntax; this validates every field again.

    The result's payload carries the new task's id as `id`.
    """
    title = str(fields.get("title") or "").strip()
    if not title:
        raise Refused("A title is required.")
    if len(title) > 300:
        raise Refused("That title is too long.")
    slug = slugify(title)
    if not slug:
        raise Refused("Could not make an id from that title.")
    base_slug, n = slug, 2
    while store.get_task(slug) is not None:
        slug = f"{base_slug[:68]}-{n}"
        n += 1
    project = str(fields.get("project") or "").strip()
    _need_project(project)
    kind = str(fields.get("kind") or "task")
    out: dict[str, Any] = {"title": title, "project": project, "kind": kind,
                           "body": str(fields.get("body") or "").strip()}
    coerce("kind", kind)
    for field in ("deadline", "priority", "focus_today", "jira", "pr"):
        raw = fields.get(field)
        if raw not in (None, ""):
            out[field] = str(coerce(field, raw))
    return _write(op="task.create", target={"kind": "task", "id": slug}, payload=out)


# --------------------------------------------------------------------------
# ordering
# --------------------------------------------------------------------------

def _ids(order: list[str], what: str) -> list[str]:
    ids = [str(x) for x in order]
    if not ids:
        raise Refused("order must be a non-empty list")
    if len(set(ids)) != len(ids):
        raise Refused(f"duplicate {what} in order")
    return ids


def rank_tasks(order: list[str], scope: str) -> dict[str, Any]:
    """Drag-and-drop. One intent carrying the whole resulting order, never one per moved row.

    `rules/tasks.md` renumbers the entire list whenever the set changes, so N
    independent priority writes would each be stale by the time the next
    applied. One intent means one renumbering pass.

    "focus" and "ranked" write the global priority. "project:<slug>" writes the
    soft within-project order, so dragging inside a project cannot promote a
    task into the ranked list.
    """
    ids = _ids(order, "id")
    scope = scope or "board"
    if not re.fullmatch(r"focus|ranked|board|project:[a-z0-9][a-z0-9._-]*", scope):
        raise Refused(f"bad scope {scope!r}")
    return _write(op="rank.set", payload={"order": ids, "scope": scope})


def rank_projects(order: list[str]) -> dict[str, Any]:
    """Reorder the project sections themselves."""
    slugs = _ids(order, "slug")
    return _write(op="project.rank", payload={"order": slugs})


# --------------------------------------------------------------------------
# projects and people
# --------------------------------------------------------------------------

def new_project(name: str, objectives: str = "", description: str = "") -> dict[str, Any]:
    name = (name or "").strip()
    slug = slugify(name)
    if not slug:
        raise Refused("A name is required.")
    if (store.DATA_ROOT / "projects" / f"{slug}.md").exists():
        raise Refused(f"Project {slug!r} already exists.")
    return _write(
        op="project.create", target={"kind": "project", "id": slug},
        payload={"name": name, "objectives": (objectives or "").strip(),
                 "description": (description or "").strip()})


def project_note(slug: str, text: str) -> dict[str, Any]:
    return _write(op="project.note", target={"kind": "project", "id": slug}, note=_clean(text))


def person_note(slug: str, text: str) -> dict[str, Any]:
    return _write(op="person.upsert", target={"kind": "person", "id": slug}, note=_clean(text))


def new_person(name: str, role: str = "", org: str = "", slack_id: str = "",
               text: str = "") -> dict[str, Any]:
    name = (name or "").strip()
    slug = slugify(name)
    if not slug:
        raise Refused("A name is required.")
    return _write(
        op="person.upsert", target={"kind": "person", "id": slug},
        payload={"name": name, "role": (role or "").strip(), "org": (org or "").strip(),
                 "slack_id": (slack_id or "").strip()},
        note=(text or "").strip() or None)


# --------------------------------------------------------------------------
# the prompt box, sync, sweep
# --------------------------------------------------------------------------

def ask(text: str) -> dict[str, Any]:
    """Queue a prompt for the Alfred loop session.

    Not an applier intent: nothing in this process or the applier can read English. The
    waiter wakes the loop session within seconds, which runs `routines/ask.md`, handing it
    to an `alfred-asker` subagent that edits the repo.
    """
    try:
        ask_id = jobs_agent.write_ask(text)
    except ValueError as exc:
        raise Refused(str(exc)) from None
    return {"intent_id": ask_id, "op": "ask", "payload": {"text": text.strip()}}


def sync() -> None:
    """Ask the applier to drain now, skipping its settle window."""
    applier_agent.request_immediate_drain()


def sweep() -> None:
    """Ask the Alfred loop session for a full sweep now.

    A different job from sync. Draining writes queued edits with no model.
    Sweeping reads Slack, GitHub and Jira and spends a model session. Separate
    queue kinds keep a browser edit from causing a sweep.
    """
    if not Q.pending("sweep"):
        Q.enqueue("sweep", {}, origin="web")


# --------------------------------------------------------------------------
# pending edits and review
# --------------------------------------------------------------------------

def cancel(intent_id: str) -> None:
    """Drop a queued edit. A miss means a run already claimed it, or it never existed."""
    if not state.cancel_pending(intent_id):
        raise Refused("already syncing or gone", 404)


def _proposal(intent_id: str) -> dict[str, Any]:
    for item in state.proposals():
        if item.get("intent_id") == intent_id:
            return item
    raise Refused("That proposal is gone.", 404)


def accept(intent_id: str, comment: str = "") -> dict[str, Any]:
    """Re-issue a proposal as the owner's own edit, and drop the proposal.

    Returns the new intent, as `_write` does.
    """
    item = _proposal(intent_id)
    comment = (comment or "").strip()
    # The comment goes into the note, so it lands in the task's own Log next to
    # the change it justifies. Why it was accepted is worth as much as that it was.
    note = "accepted from /review"
    if comment:
        note += f": {comment}"
    if item.get("note"):
        note += f" (Alfred said: {item['note']})"
    queued = _write(
        op=item["op"], target=item.get("target") or {},
        changes=item.get("changes") or {}, payload=item.get("payload") or {},
        note=note[:max_note()], base=item.get("base") or {})
    state.drop_proposal(intent_id)
    return queued


def reject(intent_id: str, comment: str = "") -> None:
    """Reject a proposal, and record why on the task it was about.

    A silent discard loses the most useful thing in the exchange. The sweep will
    propose something similar again, and the reason it was wrong belongs in the
    task's Log where the next reader, or the next sweep, will see it.

    """
    item = _proposal(intent_id)
    comment = (comment or "").strip()
    desc = store.describe_intent(item)
    target_id = str((item.get("target") or {}).get("id") or "")
    if comment and target_id and item.get("op", "").startswith("task."):
        reason = f"rejected a background proposal ({desc}): {comment}"
        try:
            _write(op="task.note", target={"kind": "task", "id": target_id},
                             note=reason[:max_note()])
        except Refused:
            pass  # the rejection itself still stands
    state.reject_proposal(intent_id)


def hide_failure(intent_id: str) -> None:
    """Hide a failed edit from /review. Nothing is lost: the event log keeps it."""
    if not state.dismiss_failure(intent_id):
        raise Refused("That item is already gone.", 404)


def restore_review(intent_id: str) -> None:
    """Undo a reject or a hide: put the proposal or the failed edit back on /review."""
    if not (state.restore_proposal(intent_id) or state.restore_failure(intent_id)):
        raise Refused("That item is already gone.", 404)
