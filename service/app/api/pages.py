"""Read endpoints for what the pages show: home, board, tasks, projects, people, review, history."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import models, store

router = APIRouter(prefix="/api")


@router.get("/home", response_model=models.Home)
def home() -> models.Home:
    """Today and Upcoming, as the home page shows them."""
    ref = store.today()
    view = store.home_view(ref)
    board = view["board"]
    names = store.project_names()
    rows = lambda tasks: models.task_rows(tasks, ref, names)
    timeline, projects = store.home_merged(board, ref)
    reading = store.reading_list()
    reviews = store.review_list()
    return models.Home(
        today=ref.isoformat(), owner=store.owner_name(),
        overdue=models.task_rows(board["overdue"], ref, names),
        focus=models.task_rows(board["focus"], ref, names),
        ranked=models.task_rows(board["ranked"], ref, names),
        upcoming=_upcoming(view["upcoming"], ref, names),
        proposals=[models.ReviewItem.of(i) for i in view["proposals"]],
        failed=[models.ReviewItem.of(i) for i in view["failed"]],
        pending=[models.Pending.of(i) for i in store.pending_intents()],
        timeline=[models.TimelineBucket(key=k, label=label, tasks=rows(t)) for k, label, t in timeline],
        projects=[models.ProjectGroup(name=n, slug=s, tasks=rows(t)) for n, s, t in projects],
        reading=models.ReadingList(review=rows(reading["review"]), rest=rows(reading["rest"]),
                                   total=reading["total"]),
        reviews=models.ReviewList(rest=rows(reviews["rest"]), total=reviews["total"]),
    )


def _upcoming(data: dict, ref, names) -> models.Upcoming:
    return models.Upcoming(
        days=[models.UpcomingDay(date=d["date"].isoformat(),
                                 tasks=models.task_rows(d["tasks"], ref, names))
              for d in data["days"]],
        later=data["later"], count=data["count"], horizon=data["horizon"])


@router.get("/board", response_model=models.Board)
def board() -> models.Board:
    """Every active task, grouped as each board view shows it, plus the reading and review lists."""
    ref = store.today()
    data = store.task_board(ref)
    names = store.project_names()
    everything = store.board_everything(data)
    rows = lambda tasks: models.task_rows(tasks, ref, names)
    reading = store.reading_list()
    reviews = store.review_list()
    return models.Board(
        today=ref.isoformat(), total=data["total"],
        focus=rows(data["focus"]), ranked=rows(data["ranked"]),
        groups=[models.ProjectGroup(name=n, slug=s, tasks=rows(t)) for n, s, t in data["groups"]],
        deprioritized=rows(data["deprioritized"]), overdue=rows(data["overdue"]),
        columns=[models.ProjectGroup(name=n, slug=s, tasks=rows(t))
                 for n, s, t in store.board_columns(everything)],
        timeline=[models.TimelineBucket(key=k, label=label, tasks=rows(t))
                  for k, label, t in store.board_timeline(everything, ref)],
        reading=models.ReadingList(review=rows(reading["review"]), rest=rows(reading["rest"]),
                                   total=reading["total"]),
        reviews=models.ReviewList(rest=rows(reviews["rest"]), total=reviews["total"]),
    )


@router.get("/tasks/{task_id}", response_model=models.TaskDetail, responses=models.NOT_FOUND)
def task(task_id: str) -> models.TaskDetail:
    found = store.get_task(task_id)
    if found is None:
        raise HTTPException(404, "Task not found")
    return models.TaskDetail.build(store.task_view(found), store.today())


@router.get("/projects", response_model=list[models.ProjectSummary])
def projects() -> list[models.ProjectSummary]:
    return [models.ProjectSummary(slug=p["slug"], name=p["name"], status=p["status"],
                                  color=p["color"], stats=models.ProjectStats(**p["stats"]))
            for p in store.project_list(store.today())]


@router.get("/projects/{slug}", response_model=models.ProjectDetail, responses=models.NOT_FOUND)
def project(slug: str) -> models.ProjectDetail:
    found = store.get_project(slug)
    if found is None:
        raise HTTPException(404, "Project not found")
    meta = models._json_safe(found.get("meta") or {})
    main, side = store.split_side(found["tasks"])
    names, ref = store.project_names(), store.today()
    return models.ProjectDetail(
        slug=found["slug"], name=found["name"], status=str(meta.get("status") or "active"),
        color=store.project_color(slug), html=found.get("html") or "",
        error=found.get("error"), meta=meta,
        tasks=models.task_rows(main, ref, names), side=models.task_rows(side, ref, names))


@router.get("/people", response_model=list[models.PersonSummary])
def people() -> list[models.PersonSummary]:
    return [models.PersonSummary.of(p) for p in store.people()]


@router.get("/people/{slug}", response_model=models.PersonDetail, responses=models.NOT_FOUND)
def person(slug: str) -> models.PersonDetail:
    found = store.get_person(slug)
    if found is None:
        raise HTTPException(404, "Person not found")
    ref = store.today()
    main, side = store.split_side(store.mentions(found))
    names = store.project_names()
    return models.PersonDetail(
        **models.PersonSummary.of(found).model_dump(), html=found.html, error=found.error,
        meta=models._json_safe(found.meta),
        tasks=models.task_rows(main, ref, names), side=models.task_rows(side, ref, names))


@router.get("/review", response_model=models.Review)
def review() -> models.Review:
    """Proposals awaiting a decision and intents that failed to apply."""
    items = store.titled_review_items()
    return models.Review(proposals=[models.ReviewItem.of(i) for i in items["proposals"]],
                         failed=[models.ReviewItem.of(i) for i in items["failed"]])


@router.get("/history", response_model=models.History)
def history() -> models.History:
    commits = store.auto_commits(80)
    return models.History(commits=[models.Commit(**c) for c in commits],
                          auto=sum(1 for c in commits if c["auto"]))
