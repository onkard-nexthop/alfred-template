"""Write routes. They queue intents; they never touch the repo.

Every handler here ends in `queue.write_intent`, which drops one JSON file onto
the queue volume. `bin/alfred_apply.py`, run on the host by the apply-loop with
no model, is what turns that into a Markdown edit and a commit. The repo stays
bind-mounted `:ro` to this process, so the website itself never writes it.

Form routes answer with HTML fragments, which the page swaps straight in. The
`/api/...` routes at the bottom are the same writes in JSON, for the
optimistic UI: they answer with the intent id, so the page can offer Undo.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Body, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from . import store

router = APIRouter()

#: Set by main.py, so fragments render through the same Jinja env as pages.
render_fragment = None
render_ask_item = None


def _queue():
    if store.queue_mod is None:
        raise RuntimeError("queue unavailable: bin/alfred_queue.py not importable")
    return store.queue_mod


def _coerce(field: str, value: Any) -> Any:
    """Validate through the same code the applier uses.

    A bad value shows at once, before it can fail on /review after a write.
    The applier validates again. This is the fast feedback. The boundary is
    the applier.
    """
    return store.rules_mod.coerce(field, value)


def _max_note() -> int:
    """The queue's own cap. A longer accept or reject note is trimmed to it."""
    return _queue().MAX_NOTE


def _fragment(request: Request, name: str, **context) -> HTMLResponse:
    if render_fragment is None:
        return HTMLResponse("", status_code=204)
    return render_fragment(request, name, **context)


def _esc(text: str) -> str:
    import html
    return html.escape(text, quote=True)


def _error(message: str, status: int = 422) -> HTMLResponse:
    return HTMLResponse(f'<span class="err">{_esc(message)}</span>', status_code=status)


# --------------------------------------------------------------------------
# task edits
# --------------------------------------------------------------------------

@router.post("/tasks/{task_id}/note", response_class=HTMLResponse)
def add_note(request: Request, task_id: str, text: str = Form(...)) -> HTMLResponse:
    """Record a note in the task's Log.

    The applier writes it within seconds and queues it for note review. The
    loop session reads it and applies what it states outright.
    """
    if store.get_task(task_id) is None:
        return _error(f"No task {task_id!r}.", 404)
    text = text.strip()
    if not text:
        return _error("Nothing to add.")
    try:
        _queue().write_intent(op="task.note", target={"kind": "task", "id": task_id},
                              note=text, origin="web")
    except (ValueError, RuntimeError) as exc:
        return _error(str(exc))
    _queue().touch_trigger(immediate=True)
    return _fragment(request, "_note_result.html")


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:72].strip("-")


# --------------------------------------------------------------------------
# the prompt box
# --------------------------------------------------------------------------

@router.post("/ask", response_class=HTMLResponse)
def ask(request: Request, text: str = Form(...)) -> HTMLResponse:
    """Queue a prompt for the Alfred loop session.

    Not an intent: nothing in this process or the applier can read English.
    bin/alfred_wait.py wakes the loop session within seconds, which runs
    `routines/ask.md` with full access and edits the repo directly. The page
    script watches /api/asks/<id> until that is done.
    """
    try:
        ask_id = _queue().write_ask(text)
    except (ValueError, RuntimeError) as exc:
        return _error(str(exc))
    return render_ask_item(request, _queue().ask_status(ask_id))


# --------------------------------------------------------------------------
# reordering
# --------------------------------------------------------------------------

@router.post("/rank")
def set_rank(payload: dict = Body(...)) -> Response:
    """Drag-and-drop.

    One intent carrying the whole resulting order, never one per moved row.
    `rules/tasks.md` renumbers the entire list whenever the set changes, so N
    independent priority writes would each be stale by the time the next
    applied. One intent means one renumbering pass.
    """
    order = payload.get("order")
    if not isinstance(order, list) or not order:
        return JSONResponse({"error": "order must be a non-empty list"}, status_code=422)
    ids = [str(x) for x in order]
    if len(set(ids)) != len(ids):
        return JSONResponse({"error": "duplicate id in order"}, status_code=422)
    scope = str(payload.get("scope") or "board")
    # "focus"/"ranked" write the global priority; "project:<slug>" writes the
    # soft within-project order instead, so dragging inside a project cannot
    # promote a task into the ranked list.
    if not re.fullmatch(r"focus|ranked|board|project:[a-z0-9][a-z0-9._-]*", scope):
        return JSONResponse({"error": f"bad scope {scope!r}"}, status_code=422)
    try:
        _queue().write_intent(op="rank.set",
                              payload={"order": ids, "scope": scope},
                              origin="web")
    except (ValueError, RuntimeError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    _queue().touch_trigger()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# projects, people, sync, pending
# --------------------------------------------------------------------------

@router.post("/projects/rank")
def rank_projects(payload: dict = Body(...)) -> Response:
    """Reorder the project sections themselves."""
    order = payload.get("order")
    if not isinstance(order, list) or not order:
        return JSONResponse({"error": "order must be a non-empty list"}, status_code=422)
    slugs = [str(x) for x in order]
    if len(set(slugs)) != len(slugs):
        return JSONResponse({"error": "duplicate slug in order"}, status_code=422)
    try:
        _queue().write_intent(op="project.rank", payload={"order": slugs}, origin="web")
    except (ValueError, RuntimeError) as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    _queue().touch_trigger()
    return Response(status_code=204)


@router.post("/projects/new", response_class=HTMLResponse)
def new_project(name: str = Form(...), objectives: str = Form(""),
                description: str = Form("")) -> HTMLResponse:
    name = name.strip()
    slug = _slugify(name)
    if not slug:
        return _error("A name is required.")
    if (store.DATA_ROOT / "projects" / f"{slug}.md").exists():
        return _error(f"Project {slug!r} already exists.")
    try:
        _queue().write_intent(
            op="project.create", target={"kind": "project", "id": slug},
            payload={"name": name, "objectives": objectives.strip(),
                     "description": description.strip()},
            origin="web")
    except (ValueError, RuntimeError) as exc:
        return _error(str(exc))
    _queue().touch_trigger()
    return HTMLResponse(f'<p class="queued">Queued “{_esc(name)}”. The page appears '
                        f'after the next write.</p>')


@router.post("/projects/{slug}/note", response_class=HTMLResponse)
def project_note(slug: str, text: str = Form(...)) -> HTMLResponse:
    text = text.strip()
    if not text:
        return _error("Nothing to add.")
    try:
        _queue().write_intent(op="project.note", target={"kind": "project", "id": slug},
                              note=text, origin="web")
    except (ValueError, RuntimeError) as exc:
        return _error(str(exc))
    _queue().touch_trigger()
    return HTMLResponse('<p class="queued">Recorded. It lands on the next write.</p>')


@router.post("/people/{slug}/note", response_class=HTMLResponse)
def person_note(slug: str, text: str = Form(...)) -> HTMLResponse:
    text = text.strip()
    if not text:
        return _error("Nothing to add.")
    try:
        _queue().write_intent(op="person.upsert", target={"kind": "person", "id": slug},
                              note=text, origin="web")
    except (ValueError, RuntimeError) as exc:
        return _error(str(exc))
    _queue().touch_trigger()
    return HTMLResponse('<p class="queued">Recorded. It lands on the next write.</p>')


@router.post("/people/new", response_class=HTMLResponse)
def new_person(name: str = Form(...), role: str = Form(""), org: str = Form(""),
               slack_id: str = Form(""), text: str = Form("")) -> HTMLResponse:
    name = name.strip()
    slug = _slugify(name)
    if not slug:
        return _error("A name is required.")
    try:
        _queue().write_intent(
            op="person.upsert", target={"kind": "person", "id": slug},
            payload={"name": name, "role": role.strip(), "org": org.strip(),
                     "slack_id": slack_id.strip()},
            note=text.strip() or None, origin="web")
    except (ValueError, RuntimeError) as exc:
        return _error(str(exc))
    _queue().touch_trigger()
    return HTMLResponse(f'<p class="queued">Queued a note on {_esc(name)}. It appears '
                        f'after the next write.</p>')


@router.post("/sync")
def sync() -> Response:
    """Ask the apply-loop to drain now.

    The write lands a few seconds later in another process. The page watches
    /api/sync until it does.
    """
    _queue().touch_trigger(immediate=True)
    return Response(status_code=204)


@router.post("/sweep")
def sweep() -> Response:
    """Ask the Alfred loop session for a full sweep now.

    A different job from /sync. Draining writes queued edits with no model.
    Sweeping reads Slack, GitHub and Jira and spends a model session. Separate
    triggers keep a browser edit from causing a sweep.
    """
    _queue().touch_sweep_trigger()
    return Response(status_code=204)


@router.delete("/pending/{intent_id}")
def cancel_pending(intent_id: str) -> Response:
    """Drop a queued edit. A miss means a run already claimed it."""
    ok = _queue().cancel(intent_id)
    if not ok:
        return JSONResponse(
            {"error": "already syncing or gone"}, status_code=409)
    return Response(status_code=200)


@router.post("/review/{intent_id}/accept", response_class=HTMLResponse)
def accept_proposal(intent_id: str, comment: str = Form("")) -> HTMLResponse:
    """Re-issue a proposal as the owner's own edit, and drop the proposal."""
    queue = _queue()
    match = [p for p in queue.proposals() if p.get("intent_id") == intent_id]
    if not match:
        return _error("That proposal is gone.", 404)
    item = match[0]
    comment = comment.strip()
    # The comment goes into the note, so it lands in the task's own Log next to
    # the change it justifies. Why it was accepted is worth as much as that it
    # was.
    note = "accepted from /review"
    if comment:
        note += f": {comment}"
    if item.get("note"):
        note += f" (Alfred said: {item['note']})"
    try:
        queue.write_intent(
            op=item["op"], target=item.get("target") or {},
            changes=item.get("changes") or {}, payload=item.get("payload") or {},
            note=note[:_max_note()], base=item.get("base") or {}, origin="web")
    except (ValueError, RuntimeError) as exc:
        return _error(str(exc))
    queue.cancel(intent_id)
    queue.touch_trigger()
    return HTMLResponse('<p class="queued rv-done">Accepted. It applies on the next write.</p>')


@router.post("/review/{intent_id}/reject", response_class=HTMLResponse)
def reject_proposal(intent_id: str, comment: str = Form("")) -> HTMLResponse:
    """Reject a proposal, and record why on the task it was about.

    A silent discard loses the most useful thing in the exchange. The sweep will
    propose something similar again, and the reason it was wrong belongs in the
    task's Log where the next reader — or the next sweep — will see it.
    """
    queue = _queue()
    match = [p for p in queue.proposals() if p.get("intent_id") == intent_id]
    if not match:
        return _error("That proposal is gone.", 404)
    item = match[0]
    comment = comment.strip()
    target_id = str((item.get("target") or {}).get("id") or "")

    if comment and target_id and item.get("op", "").startswith("task."):
        reason = (f"rejected a background proposal ({store.describe_intent(item)}): "
                  f"{comment}")
        try:
            queue.write_intent(op="task.note", target={"kind": "task", "id": target_id},
                               note=reason[:_max_note()], origin="web")
            queue.touch_trigger()
        except (ValueError, RuntimeError):
            pass  # the rejection itself still stands

    queue.cancel(intent_id)
    return HTMLResponse(
        '<p class="queued rv-done">Rejected%s.</p>' % (". The reason goes in the task's Log" if comment else ""))


# --------------------------------------------------------------------------
# task edits, in JSON, for the optimistic UI
#
# Each answers with the intent id, so the page can offer Undo
# (DELETE /pending/<id>) while the intent still waits in pending/, and can tell
# "committed" from "failed" by watching /api/sync.
# --------------------------------------------------------------------------

def _json_error(message: str, status: int = 422) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status)


def _wire(value: Any) -> str:
    """How a coerced value travels back to the page."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    return str(value)


def _queue_update(task, changes: dict[str, Any], base: dict[str, Any]) -> str:
    """One task.update intent. `changes` are already coerced."""
    return _queue().write_intent(
        op="task.update", target={"kind": "task", "id": task.id},
        changes=changes, base=base, origin="web")


def _base_of(task, field: str) -> Any:
    """The file's value for a field, in the form the page would have sent."""
    value = task.meta.get(field)
    if isinstance(value, bool):
        return "1" if value else "0"
    if value is None:
        return None
    return str(value)


@router.post("/api/tasks/{task_id}/field")
def api_set_field(task_id: str, payload: dict = Body(...)) -> JSONResponse:
    task = store.get_task(task_id)
    if task is None:
        return _json_error(f"No task {task_id!r}.", 404)
    field = str(payload.get("field") or "")
    raw = payload.get("value")
    try:
        parsed = _coerce(field, "" if raw is None else raw)
    except ValueError as exc:
        return _json_error(str(exc))
    if field == "project" and parsed and parsed not in store.project_names():
        return _json_error(f"No project {parsed!r}. Create it first.")
    base = payload.get("base")
    try:
        intent_id = _queue_update(task, {field: parsed},
                                  {field: base if base not in ("", None) else None})
    except (ValueError, RuntimeError) as exc:
        return _json_error(str(exc))
    _queue().touch_trigger()
    return JSONResponse({"ok": True, "intent_id": intent_id, "field": field,
                         "value": _wire(parsed),
                         "desc": store.describe_intent({"op": "task.update",
                                                        "changes": {field: parsed}})})


@router.post("/api/bulk")
def api_bulk(payload: dict = Body(...)) -> JSONResponse:
    """One task.update per task. Never one intent for many tasks: each task's
    `base` is its own, so a conflict on one leaves the others applied."""
    ids = payload.get("ids")
    if not isinstance(ids, list) or not ids or len(ids) > 200:
        return _json_error("ids must be a list of 1 to 200 task ids")
    field = str(payload.get("field") or "")
    try:
        parsed = _coerce(field, payload.get("value") if payload.get("value") is not None else "")
    except ValueError as exc:
        return _json_error(str(exc))
    if field == "project" and parsed and parsed not in store.project_names():
        return _json_error(f"No project {parsed!r}. Create it first.")
    bases = payload.get("bases") if isinstance(payload.get("bases"), dict) else {}
    made, skipped = [], []
    for task_id in dict.fromkeys(str(i) for i in ids):
        task = store.get_task(task_id)
        if task is None:
            skipped.append(task_id)
            continue
        base = bases.get(task_id, _base_of(task, field))
        try:
            made.append({"id": task_id, "intent_id": _queue_update(
                task, {field: parsed}, {field: base if base not in ("", None) else None})})
        except (ValueError, RuntimeError) as exc:
            skipped.append(f"{task_id}: {exc}")
    if made:
        _queue().touch_trigger()
    return JSONResponse({"ok": bool(made), "made": made, "skipped": skipped,
                         "field": field, "value": _wire(parsed)})


@router.post("/api/tasks/{task_id}/describe")
def api_describe(task_id: str, payload: dict = Body(...)) -> JSONResponse:
    """Replace the text above `## Log`. The applier logs what it said before."""
    task = store.get_task(task_id)
    if task is None:
        return _json_error(f"No task {task_id!r}.", 404)
    body = str(payload.get("body") or "").strip()
    if not body:
        return _json_error("A description cannot be empty.")
    if len(body) > _max_note():
        return _json_error("That description is too long.")
    try:
        intent_id = _queue().write_intent(
            op="task.describe", target={"kind": "task", "id": task_id},
            payload={"body": body}, origin="web")
    except (ValueError, RuntimeError) as exc:
        return _json_error(str(exc))
    _queue().touch_trigger()
    return JSONResponse({"ok": True, "intent_id": intent_id})


@router.post("/api/tasks/new")
def api_new_task(payload: dict = Body(...)) -> JSONResponse:
    """Quick add. The page parses the syntax; this validates every field again."""
    title = str(payload.get("title") or "").strip()
    if not title:
        return _json_error("A title is required.")
    if len(title) > 300:
        return _json_error("That title is too long.")
    slug = _slugify(title)
    if not slug:
        return _json_error("Could not make an id from that title.")
    base_slug, n = slug, 2
    while store.get_task(slug) is not None:
        slug = f"{base_slug[:68]}-{n}"
        n += 1
    project = str(payload.get("project") or "").strip()
    if project and project not in store.project_names():
        return _json_error(f"No project {project!r}. Create it first.")
    kind = str(payload.get("kind") or "task")
    out: dict[str, Any] = {"title": title, "project": project, "kind": kind,
                           "body": str(payload.get("body") or "").strip()}
    try:
        _coerce("kind", kind)
        for field in ("deadline", "priority", "focus_today", "jira", "pr"):
            raw = payload.get(field)
            if raw not in (None, ""):
                out[field] = str(_coerce(field, raw))
    except ValueError as exc:
        return _json_error(str(exc))
    try:
        intent_id = _queue().write_intent(
            op="task.create", target={"kind": "task", "id": slug},
            payload=out, origin="web")
    except (ValueError, RuntimeError) as exc:
        return _json_error(str(exc))
    _queue().touch_trigger()
    return JSONResponse({"ok": True, "intent_id": intent_id, "id": slug, "title": title})
