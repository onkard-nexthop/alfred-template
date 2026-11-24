"""Write endpoints. Each one queues an intent; none touches the repo.

A write that goes through the queue answers 202 with `{"intent_id", "op", "payload"}`.
The applier turns the intent into a commit within seconds. `GET /api/sync` shows when
it lands. A write the service applies itself (a trigger, a file move in the queue dir)
answers 200 with the updated object.

Validation lives in app/intents.py, shared with the Jinja form routes. A refusal becomes
an HTTPException, so the /api/ error handler answers `{"error": message}`.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from .. import intents, models, store
from ..intents import Refused

router = APIRouter(prefix="/api")

#: `responses=` for routes that answer 404 or 422 with {"error": ...}.
ERRORS: dict[int | str, dict[str, Any]] = {404: {"model": models.ErrorBody},
                                           422: {"model": models.ErrorBody}}


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except Refused as exc:
        raise HTTPException(exc.status, exc.message) from None


def _queued(fn, *args, **kwargs) -> models.Queued:
    return models.Queued(**_call(fn, *args, **kwargs))


def _need(found: Any, what: str, ident: str) -> None:
    if found is None:
        raise HTTPException(404, f"No {what} {ident!r}.")


# --------------------------------------------------------------------------
# tasks
# --------------------------------------------------------------------------

@router.post("/tasks/new", status_code=202, response_model=models.Queued, responses=ERRORS)
def new_task(body: models.NewTask) -> models.Queued:
    """Quick add. The new task's id is `payload.id`. It exists once the applier commits."""
    return _queued(intents.new_task, body.model_dump())


@router.post("/tasks/rank", status_code=202, response_model=models.Queued, responses=ERRORS)
def rank_tasks(body: models.Rank) -> models.Queued:
    """One intent carries the whole resulting order."""
    return _queued(intents.rank_tasks, body.order, body.scope)


@router.post("/tasks/{task_id}/field", status_code=202, response_model=models.Queued,
             responses=ERRORS)
def set_field(task_id: str, body: models.FieldChange) -> models.Queued:
    """Change one task field: status, focus_today, deadline, project, priority and the rest."""
    return _queued(intents.set_field, task_id, body.field, body.value, body.base)


@router.post("/tasks/{task_id}/describe", status_code=202, response_model=models.Queued,
             responses=ERRORS)
def describe_task(task_id: str, body: models.Describe) -> models.Queued:
    """Replace the text above `## Log`."""
    return _queued(intents.describe_task, task_id, body.body)


@router.post("/tasks/{task_id}/note", status_code=202, response_model=models.Queued,
             responses=ERRORS)
def task_note(task_id: str, body: models.TextNote) -> models.Queued:
    """Add a note to the task's Log. The loop session reads it and applies what it states."""
    return _queued(intents.task_note, task_id, body.text)


@router.post("/bulk", status_code=202, response_model=models.BulkQueued, responses=ERRORS)
def bulk(body: models.BulkChange) -> models.BulkQueued:
    """One task.update per task, so a conflict on one leaves the others applied."""
    made, skipped = _call(intents.bulk_field, body.ids, body.field, body.value, body.bases)
    if not made:
        raise HTTPException(404, "Nothing queued: " + ", ".join(skipped))
    return models.BulkQueued(
        op="task.update", payload={"field": body.field, "value": body.value},
        made=[models.BulkMade(id=i, intent_id=n) for i, n in made], skipped=skipped)


# --------------------------------------------------------------------------
# days
# --------------------------------------------------------------------------

@router.post("/days/{date}/describe", status_code=202, response_model=models.Queued,
             responses=ERRORS)
def describe_day(date: str, body: models.Describe) -> models.Queued:
    """Replace the day's report. The title and `**Status:**` line stay."""
    return _queued(intents.describe_day, date, body.body)


@router.post("/days/{date}/note", status_code=202, response_model=models.Queued, responses=ERRORS)
def day_note(date: str, body: models.TextNote) -> models.Queued:
    """Add a note to the day's Log in its journal file."""
    return _queued(intents.day_note, date, body.text)


# --------------------------------------------------------------------------
# projects and people
# --------------------------------------------------------------------------

@router.post("/projects/new", status_code=202, response_model=models.Queued, responses=ERRORS)
def new_project(body: models.NewProject) -> models.Queued:
    return _queued(intents.new_project, body.name, body.objectives, body.description)


@router.post("/projects/rank", status_code=202, response_model=models.Queued, responses=ERRORS)
def rank_projects(body: models.ProjectRank) -> models.Queued:
    """Reorder the project sections themselves."""
    return _queued(intents.rank_projects, body.order)


@router.post("/projects/{slug}/note", status_code=202, response_model=models.Queued,
             responses=ERRORS)
def project_note(slug: str, body: models.TextNote) -> models.Queued:
    _need(store.get_project(slug), "project", slug)
    return _queued(intents.project_note, slug, body.text)


@router.post("/people/new", status_code=202, response_model=models.Queued, responses=ERRORS)
def new_person(body: models.NewPerson) -> models.Queued:
    return _queued(intents.new_person, body.name, body.role, body.org, body.slack_id, body.text)


@router.post("/people/{slug}/note", status_code=202, response_model=models.Queued,
             responses=ERRORS)
def person_note(slug: str, body: models.TextNote) -> models.Queued:
    _need(store.get_person(slug), "person", slug)
    return _queued(intents.person_note, slug, body.text)


# --------------------------------------------------------------------------
# the prompt box, sync, sweep
# --------------------------------------------------------------------------

@router.post("/ask", status_code=202, response_model=models.Queued, responses=ERRORS)
def ask(body: models.Ask) -> models.Queued:
    """Tell Alfred. `intent_id` is the ask id: watch `GET /api/asks/{id}` for the reply."""
    return _queued(intents.ask, body.text)


@router.post("/sync", response_model=models.Sync)
def sync() -> models.Sync:
    """Ask the apply-loop to drain now. Answers with the sync state as it reads now."""
    _call(intents.sync)
    return models.Sync(**store.sync_state())


@router.post("/sweep", response_model=models.Sync)
def sweep() -> models.Sync:
    """Ask the Alfred loop session for a full sweep now."""
    _call(intents.sweep)
    return models.Sync(**store.sync_state())


# --------------------------------------------------------------------------
# pending edits and review
# --------------------------------------------------------------------------

@router.delete("/pending/{intent_id}", response_model=models.PendingList, responses=ERRORS)
def cancel_pending(intent_id: str) -> models.PendingList:
    """Drop a queued edit. 404 when a run already claimed it or it never existed."""
    _call(intents.cancel, intent_id)
    return models.PendingList(pending=[models.Pending.of(i) for i in store.pending_intents()])


def _review() -> models.Review:
    items = store.titled_review_items()
    return models.Review(proposals=[models.ReviewItem.of(i) for i in items["proposals"]],
                         failed=[models.ReviewItem.of(i) for i in items["failed"]])


@router.post("/review/{intent_id}/accept", status_code=202, response_model=models.Queued,
             responses=ERRORS)
def accept(intent_id: str, body: models.Decision | None = None) -> models.Queued:
    """Re-issue a proposal as the owner's own edit and drop the proposal."""
    return _queued(intents.accept, intent_id, body.comment if body else "")


@router.post("/review/{intent_id}/reject", response_model=models.Review, responses=ERRORS)
def reject(intent_id: str, body: models.Decision | None = None) -> models.Review:
    """Drop a proposal. A comment goes to the task's Log as a note."""
    _call(intents.reject, intent_id, body.comment if body else "")
    return _review()


@router.post("/review/{intent_id}/restore", response_model=models.Review, responses=ERRORS)
def restore_review(intent_id: str) -> models.Review:
    """Undo a reject or a hide: the item returns to the review list."""
    _call(intents.restore_review, intent_id)
    return _review()


@router.post("/review/failed/{intent_id}/hide", response_model=models.Review, responses=ERRORS)
def hide_failure(intent_id: str) -> models.Review:
    """Hide a failed edit from the review list. The event log keeps it."""
    _call(intents.hide_failure, intent_id)
    return _review()
