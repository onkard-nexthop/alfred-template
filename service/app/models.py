"""Pydantic models for the JSON API.

Every route in app/api/ names one of these as its `response_model`, so the
OpenAPI schema is typed. Read models first, shared endpoint models at the top.
"""
from __future__ import annotations

import datetime as dt
from typing import Any

from pydantic import BaseModel, ConfigDict

from . import store


class Health(BaseModel):
    ok: bool


class Ok(BaseModel):
    ok: bool = True


class ErrorBody(BaseModel):
    error: str


#: `responses=` for a route that answers 404 with {"error": ...}.
NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"model": ErrorBody}}


class Status(BaseModel):
    agent: str
    version: str
    online: bool
    applier: str
    asks: int
    owner_pid: int | None = None
    last_sweep: str | None = None
    next_sweep: str | None = None
    lines: list[str] = []
    queued: int = 0


class SearchItem(BaseModel):
    kind: str
    id: str
    title: str
    href: str
    hint: str


class SearchIndex(BaseModel):
    items: list[SearchItem]


class ClientError(BaseModel):
    message: str = ""
    stack: str = ""
    url: str = ""


# --------------------------------------------------------------------------
# read models
# --------------------------------------------------------------------------

def _s(value: Any) -> str | None:
    return None if value in (None, "") else str(value)


def _iso(value: Any) -> str | None:
    """A unix-seconds timestamp (number or numeric string) as local ISO-8601. Strings pass through."""
    if value in (None, ""):
        return None
    if not isinstance(value, bool):
        try:
            seconds = float(value)
        except (TypeError, ValueError):
            return str(value)
        return dt.datetime.fromtimestamp(seconds).astimezone().isoformat(timespec="seconds")
    return str(value)


class LinkRef(BaseModel):
    kind: str
    label: str
    url: str
    ref: str


class TaskSummary(BaseModel):
    """One task as a list row shows it."""
    id: str
    title: str
    project: str
    project_name: str
    color: str
    kind: str
    status: str
    priority: int | None
    deadline: str | None
    focus: bool
    overdue: bool
    deprioritized: bool
    review: bool
    pending: bool
    updated: str | None
    created: str | None

    @classmethod
    def of(cls, task: Any, ref: dt.date, names: dict[str, str]) -> TaskSummary:
        return cls(
            id=task.id, title=task.title, project=task.project,
            project_name=str(names.get(task.project, task.project)),
            color=store.project_color(task.project), kind=task.kind, status=task.status,
            priority=task.priority, deadline=_s(task.deadline), focus=task.is_focus(ref),
            overdue=task.is_overdue(ref), deprioritized=bool(task.meta.get("deprioritized")),
            review=bool(task.meta.get("review")), pending=task.pending,
            updated=_s(task.meta.get("updated_at") or task.meta.get("updated")),
            created=_s(task.meta.get("created")),
        )


def task_rows(tasks: list[Any], ref: dt.date, names: dict[str, str]) -> list[TaskSummary]:
    return [TaskSummary.of(t, ref, names) for t in tasks]


class Pending(BaseModel):
    """An edit waiting in the queue."""
    intent_id: str
    op: str
    target: str
    target_title: str
    desc: str
    ts: str | None

    @classmethod
    def of(cls, item: dict[str, Any]) -> Pending:
        return cls(intent_id=str(item.get("intent_id") or ""), op=str(item.get("op") or ""),
                   target=str(item.get("_target") or ""),
                   target_title=str(item.get("_target_title") or ""),
                   desc=str(item.get("_desc") or ""), ts=_iso(item.get("ts")))


class Event(BaseModel):
    """One recorded change, with a title and a link for the feed."""
    ts: str
    kind: str
    target: str
    actor: str
    summary: str
    family: str
    verb: str
    title: str
    link: str
    is_task: bool

    @classmethod
    def of(cls, item: dict[str, Any]) -> Event:
        return cls(
            ts=str(item.get("ts") or ""), kind=str(item.get("kind") or ""),
            target=str(item.get("target") or ""), actor=str(item.get("actor") or ""),
            summary=str(item.get("summary") or ""), family=str(item.get("_family") or ""),
            verb=str(item.get("_verb") or ""), title=str(item.get("_title") or ""),
            link=str(item.get("_link") or ""), is_task=bool(item.get("_task")))


def events_out(items: list[dict[str, Any]]) -> list[Event]:
    return [Event.of(i) for i in items]


class LogEntry(BaseModel):
    stamp: str
    text: str
    html: str
    auto: bool
    origin: str
    origin_label: str
    origin_title: str


class TaskDetail(TaskSummary):
    """What the task page and the slide-over panel show."""
    title_html: str
    intro_raw: str
    description_html: str
    error: str | None
    links: list[LinkRef]
    log: list[LogEntry]
    queued: list[Pending]
    history: list[Event]
    meta: dict[str, Any]
    file: str

    @classmethod
    def build(cls, view: dict[str, Any], ref: dt.date) -> TaskDetail:
        task = view["task"]
        base = TaskSummary.of(task, ref, view["names"])
        return cls(
            **base.model_dump(), title_html=task.title_html, intro_raw=task.intro_raw,
            description_html=task.details_html, error=task.error,
            links=[LinkRef(**r) for r in task.refs],
            log=[LogEntry(**{k: e.get(k, "") for k in LogEntry.model_fields})
                 for e in store.log_with_origin(task)],
            queued=[Pending.of(i) for i in view["queued"]],
            history=events_out(view["history"]),
            meta={k: _json_safe(v) for k, v in task.meta.items()},
            file=task.path.name)


def _json_safe(value: Any) -> Any:
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


class ReviewItem(BaseModel):
    """A proposal awaiting a decision, or an intent that failed to apply."""
    intent_id: str
    op: str
    origin: str
    ts: str | None
    target: str
    title: str
    desc: str
    note: str
    error: str

    @classmethod
    def of(cls, item: dict[str, Any]) -> ReviewItem:
        return cls(
            intent_id=str(item.get("intent_id") or ""), op=str(item.get("op") or ""),
            origin=str(item.get("origin") or ""), ts=_s(item.get("ts")),
            target=str((item.get("target") or {}).get("id") or ""),
            title=str(item.get("_title") or ""), desc=str(item.get("_desc") or ""),
            note=str(item.get("note") or ""), error=str(item.get("_error") or ""))


class Review(BaseModel):
    proposals: list[ReviewItem]
    failed: list[ReviewItem]


class UpcomingDay(BaseModel):
    date: str
    tasks: list[TaskSummary]


class Upcoming(BaseModel):
    days: list[UpcomingDay]
    later: int
    count: int
    horizon: int


class ProjectGroup(BaseModel):
    name: str
    slug: str
    tasks: list[TaskSummary]


class TimelineBucket(BaseModel):
    key: str
    label: str
    tasks: list[TaskSummary]


class ReadingList(BaseModel):
    review: list[TaskSummary]
    rest: list[TaskSummary]
    total: int


class ReviewList(BaseModel):
    rest: list[TaskSummary]
    total: int


class Home(BaseModel):
    """The home page: Today, then Upcoming."""
    today: str
    owner: str
    overdue: list[TaskSummary]
    focus: list[TaskSummary]
    ranked: list[TaskSummary]
    upcoming: Upcoming
    proposals: list[ReviewItem]
    failed: list[ReviewItem]
    pending: list[Pending]
    # The merged Today column: dated tasks by bucket, undated tasks by project.
    timeline: list[TimelineBucket]
    projects: list[ProjectGroup]
    # The side channel. Read-only lists of kind reading and review tasks.
    reading: ReadingList
    reviews: ReviewList


class Board(BaseModel):
    """Every active task in the order rules/tasks.md describes, in each view."""
    today: str
    total: int
    focus: list[TaskSummary]
    ranked: list[TaskSummary]
    groups: list[ProjectGroup]
    deprioritized: list[TaskSummary]
    overdue: list[TaskSummary]
    columns: list[ProjectGroup]
    timeline: list[TimelineBucket]
    reading: ReadingList
    reviews: ReviewList


class ProjectStats(BaseModel):
    open: int
    overdue: int
    focus: int
    ranked: int
    side: int  # review and reading tasks, which `open` leaves out


class ProjectSummary(BaseModel):
    slug: str
    name: str
    status: str
    color: str
    stats: ProjectStats


class ProjectDetail(BaseModel):
    slug: str
    name: str
    status: str
    color: str
    html: str
    error: str | None
    meta: dict[str, Any]
    tasks: list[TaskSummary]
    side: list[TaskSummary]  # the project's review and reading tasks


class PersonSummary(BaseModel):
    slug: str
    name: str
    role: str
    org: str
    slack_id: str
    summary: str

    @classmethod
    def of(cls, p: Any) -> PersonSummary:
        return cls(slug=p.slug, name=p.name, role=p.role, org=p.org,
                   slack_id=p.slack_id, summary=p.summary)


class PersonDetail(PersonSummary):
    html: str
    error: str | None
    meta: dict[str, Any]
    tasks: list[TaskSummary]
    side: list[TaskSummary]  # review and reading tasks that name the person


class ReportSummary(BaseModel):
    status_kind: str
    status_label: str
    draft: bool
    preview: str


class LogDaySummary(BaseModel):
    date: str
    has_journal: bool
    report: ReportSummary | None
    event_count: int
    preview: str


class LogIndex(BaseModel):
    days: list[LogDaySummary]
    feed: list[Event]


class ReportFull(BaseModel):
    status_kind: str
    status_label: str
    draft: bool
    html: str
    references: str
    #: The report's Markdown source, for the description editor. Empty when unreadable.
    source: str = ""


class LogDayDetail(BaseModel):
    date: str
    journal_html: str
    report: ReportFull | None
    events: list[Event]
    newer: str | None
    older: str | None


class Commit(BaseModel):
    sha: str
    full: str
    at: str
    author: str
    subject: str
    run: str
    auto: bool
    stat: str


class History(BaseModel):
    commits: list[Commit]
    auto: int


class AskState(BaseModel):
    """One Tell Alfred prompt and where it stands."""
    ask_id: str
    text: str
    ts: str | None
    finished: str | None
    state: str
    reply: str
    applied: int
    held: int
    error: str

    @classmethod
    def of(cls, item: dict[str, Any]) -> AskState:
        result = item.get("result") or {}
        return cls(
            ask_id=str(item.get("ask_id") or ""), text=str(item.get("text") or ""),
            ts=_s(item.get("ts")), finished=_s(item.get("finished")),
            state=str(item.get("state") or ""), reply=str(result.get("reply") or ""),
            applied=int(result.get("applied") or 0), held=int(result.get("held") or 0),
            error=str(result.get("error") or ""))


class AskList(BaseModel):
    asks: list[AskState]


class Preview(BaseModel):
    """A hover card for one reference. Cached PR and Jira entries carry extra keys."""
    model_config = ConfigDict(extra="allow")
    kind: str
    title: str = ""
    meta: str = ""
    project: str = ""
    ref: str = ""


class SyncPending(BaseModel):
    intent_id: str | None
    target: str | None
    desc: str | None


class SyncFailed(BaseModel):
    intent_id: str | None
    target: str
    error: str


class Sync(BaseModel):
    """What the optimistic UI watches."""
    available: bool
    last_drain: str | None
    pending: list[SyncPending]
    failed: list[SyncFailed]
    proposals: int
    review: int
    loop: str
    blocked: str | None
    signature: str


class Changes(BaseModel):
    since: str
    changes: list[Event]


class PaletteTask(BaseModel):
    id: str
    title: str
    project: str
    projectName: str
    kind: str
    priority: int | None
    deadline: str
    focus: bool
    color: str


class PaletteProject(BaseModel):
    slug: str
    name: str
    status: str
    color: str


class PalettePerson(BaseModel):
    slug: str
    name: str
    role: str


class PaletteIndex(BaseModel):
    tasks: list[PaletteTask]
    projects: list[PaletteProject]
    people: list[PalettePerson]


# --------------------------------------------------------------------------
# write models
#
# A write that goes through the queue answers 202 with `Queued`. The applier
# commits it within seconds, and `GET /api/sync` shows when it lands. A write
# the service applies itself (a trigger, a file move in the queue dir) answers
# 200 with the updated object.
# --------------------------------------------------------------------------

class Queued(BaseModel):
    """What a queued write answers with."""
    intent_id: str
    op: str
    #: What was queued: the target as `id`, then the changes, payload and note.
    payload: dict[str, Any]


class BulkMade(BaseModel):
    id: str
    intent_id: str


class BulkQueued(BaseModel):
    """One task.update per task. `skipped` names tasks that were missing or refused."""
    op: str
    payload: dict[str, Any]
    made: list[BulkMade]
    skipped: list[str]


class PendingList(BaseModel):
    pending: list[Pending]


class FieldChange(BaseModel):
    """`base` is the value the page saw. The applier merges against it."""
    field: str
    value: str | int | bool | None = None
    base: str | None = None


class BulkChange(BaseModel):
    ids: list[str]
    field: str
    value: str | int | bool | None = None
    bases: dict[str, str | None] = {}


class Describe(BaseModel):
    body: str


class NewTask(BaseModel):
    title: str
    project: str = ""
    kind: str = "task"
    body: str = ""
    deadline: str | None = None
    priority: str | int | None = None
    focus_today: str | None = None
    jira: str | None = None
    pr: str | None = None


class TextNote(BaseModel):
    text: str


class Rank(BaseModel):
    order: list[str]
    scope: str = "board"


class ProjectRank(BaseModel):
    order: list[str]


class NewProject(BaseModel):
    name: str
    objectives: str = ""
    description: str = ""


class NewPerson(BaseModel):
    name: str
    role: str = ""
    org: str = ""
    slack_id: str = ""
    text: str = ""


class Ask(BaseModel):
    text: str


class Decision(BaseModel):
    comment: str = ""
