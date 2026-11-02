"""Alfred's website: a view of the repo that edits through a queue.

The repo is bind-mounted read-only, so this process cannot modify it. Edits go
to the queue as *intents*, on a separate volume, and bin/alfred_apply.py turns
them into commits. See ROADMAP.md, and docs/ui-revamp.md for the pages.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import edit, store

APP_DIR = Path(__file__).resolve().parent
STATIC = APP_DIR / "static"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger("alfred")

app = FastAPI(title="Alfred", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))


def _asset_version() -> str:
    """A hash of the stylesheet and script, appended to their URLs.

    Static files carry no Cache-Control, so a browser may keep an old
    stylesheet for hours after a deploy, and new markup against old CSS renders
    as a jumble. The files are baked into the image, so hashing once at startup
    is enough.
    """
    digest = hashlib.sha256()
    for name in ("app.css", "app.js", "favicon.svg"):
        try:
            digest.update((STATIC / name).read_bytes())
        except OSError:
            pass
    return digest.hexdigest()[:10]


# --------------------------------------------------------------------------
# template helpers
# --------------------------------------------------------------------------

_DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def due_info(value: Any, ref: dt.date | None = None) -> dict[str, str] | None:
    """Label, colour class and tooltip for a deadline chip."""
    day = store.as_date(value)
    if day is None:
        return None
    ref = ref or store.today()
    delta = (day - ref).days
    exact = day.strftime("%A, %B ") + str(day.day) + day.strftime(", %Y")
    if delta < 0:
        label = "Yesterday" if delta == -1 else f"{-delta}d overdue"
        return {"label": label, "cls": "overdue", "title": f"Was due {exact}"}
    if delta == 0:
        return {"label": "Today", "cls": "today", "title": f"Due today, {exact}"}
    if delta == 1:
        return {"label": "Tomorrow", "cls": "soon", "title": f"Due {exact}"}
    if delta < 7:
        return {"label": _DOW[day.weekday()], "cls": "week", "title": f"Due {exact}"}
    label = day.strftime("%b ") + str(day.day)
    if day.year != ref.year:
        label += day.strftime(" %Y")
    return {"label": label, "cls": "later", "title": f"Due {exact}"}


def nice_date(value: Any, with_dow: bool = True) -> str:
    day = store.as_date(value)
    if day is None:
        return str(value or "")
    text = day.strftime("%b ") + str(day.day)
    if day.year != store.today().year:
        text += day.strftime(", %Y")
    return (_DOW[day.weekday()] + ", " + text) if with_dow else text


def rel_time(value: Any) -> str:
    """"3m ago", "yesterday", "Oct 2". Exact time goes in a tooltip."""
    if not value:
        return ""
    text = str(value)
    if len(text) == 10:
        day = store.as_date(text)
        if day is None:
            return text
        delta = (store.today() - day).days
        if delta == 0:
            return "today"
        if delta == 1:
            return "yesterday"
        if 0 < delta < 7:
            return f"{delta}d ago"
        return nice_date(day, with_dow=False)
    then = store._parse_ts(text)
    if then is None:
        return text
    seconds = (dt.datetime.now().astimezone() - then).total_seconds()
    if seconds < 0:
        future = -seconds
        if future < 3600:
            return f"in {int(future // 60) or 1}m"
        if future < 86400:
            return f"in {int(future // 3600)}h"
        return nice_date(then.date(), with_dow=False)
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)}h ago"
    if seconds < 7 * 86400:
        return f"{int(seconds // 86400)}d ago"
    return nice_date(then.date(), with_dow=False)


def exact_time(value: Any) -> str:
    then = store._parse_ts(value) if value and len(str(value)) > 10 else None
    if then is None:
        return nice_date(value) if value else ""
    return then.strftime("%a %b %-d %Y, %H:%M")


def initials(name: str) -> str:
    parts = [p for p in str(name or "").replace("-", " ").split() if p[:1].isalnum()]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def avatar_hue(name: str) -> int:
    import zlib
    return zlib.crc32(str(name or "").encode()) % 360


templates.env.globals.update(
    asset_v=_asset_version(), due_info=due_info, nice_date=nice_date,
    rel_time=rel_time, exact_time=exact_time, initials=initials,
    avatar_hue=avatar_hue, pcolor=store.project_color,
    log_with_origin=store.log_with_origin,
)


# --------------------------------------------------------------------------
# middleware
# --------------------------------------------------------------------------

@app.middleware("http")
async def access_log(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = (time.perf_counter() - started) * 1000
    log.info("%s %s -> %s %.1fms", request.method, request.url.path, response.status_code, elapsed)
    return response


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------

def _shell() -> dict[str, Any]:
    """What the sidebar and top bar need on every page.

    One function, so a new shared variable cannot be half-wired: `page` and
    `fragment` once each set their own defaults and drifted apart.
    """
    ref = store.today()
    runner = store.runner_state()
    board = store.task_board(ref)
    names = store.project_names()
    counts: dict[str, int] = {}
    for task in board["focus"] + board["ranked"] + board["deprioritized"]:
        counts[task.project] = counts.get(task.project, 0) + 1
    for _name, slug, items in board["groups"]:
        counts[slug] = counts.get(slug, 0) + len(items)
    side_projects = [
        {"slug": p["slug"], "name": p["name"], "color": store.project_color(p["slug"]),
         "count": counts.get(p["slug"], 0)}
        for p in store.projects() if p["status"] == "active" or counts.get(p["slug"])]
    order = store.project_order()
    side_projects.sort(key=lambda p: (order.get(p["slug"], 10_000), p["name"].lower()))
    review_n = (runner.get("proposals") or 0) + (runner.get("failed") or 0)
    return {
        "runner": runner,
        "review_n": review_n,
        "nav_counts": {"review": review_n, "overdue": len(board["overdue"])},
        "side_projects": side_projects,
        "project_names": names,
    }


def fragment(request: Request, name: str, **context) -> HTMLResponse:
    """Render a partial for the page script to swap in.

    A partial gets what its caller hands it, plus today. It never builds the
    sidebar and top bar, which only a full page needs.
    """
    context.setdefault("today", store.today())
    return templates.TemplateResponse(request, name, context)


def page(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
    """Render a full page: the shell, then the page's own context."""
    context.setdefault("owner", store.owner_name())
    context.setdefault("nav", request.url.path)
    context.setdefault("today", store.today())
    context.setdefault("pending_intents", store.pending_intents())
    for key, value in _shell().items():
        context.setdefault(key, value)
    return templates.TemplateResponse(request, name, context, status_code=status_code)


def ask_item(request: Request, item: dict[str, Any]) -> HTMLResponse:
    """One Tell Alfred prompt, as the dialog lists it."""
    return fragment(request, "_ask_item.html", a=item, runner=store.runner_state())


def not_found(request: Request, what: str) -> HTMLResponse:
    return page(request, "error.html", status_code=404, message=what)


# Write routes live in edit.py. They queue intents onto a separate volume and
# never touch the repo, which stays :ro to this process.
edit.render_fragment = fragment
edit.render_ask_item = ask_item
app.include_router(edit.router)


# --------------------------------------------------------------------------
# open paths: health and icons
# --------------------------------------------------------------------------

@app.get("/healthz")
def healthz() -> JSONResponse:
    # Every agent answers {"ok": bool, ...}: 200 when ok, 503 when not. The rest is Alfred's own.
    data = {"ok": store.DATA_ROOT.is_dir(), **store.stats()}
    return JSONResponse(data, status_code=200 if data["ok"] else 503)


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """Browsers ask for this at the root whatever the page links."""
    return FileResponse(STATIC / "favicon.ico", media_type="image/x-icon",
                        headers={"Cache-Control": "public, max-age=86400"})


@app.get("/apple-touch-icon.png", include_in_schema=False)
def apple_touch_icon() -> Response:
    return FileResponse(STATIC / "apple-touch-icon.png", media_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})


@app.get("/site.webmanifest", include_in_schema=False)
def manifest() -> Response:
    return FileResponse(STATIC / "site.webmanifest", media_type="application/manifest+json")


# --------------------------------------------------------------------------
# pages
# --------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    """The home page: Today, then Upcoming, side by side on a wide screen."""
    ref = store.today()
    board = store.task_board(ref)
    items = store.review_items()
    known = store.titles()
    for item in items["proposals"] + items["failed"]:
        item["_title"] = store.title_for(str((item.get("target") or {}).get("id") or ""), known)
    focus_ids = {t.id for t in board["focus"]}
    return page(
        request, "home.html", board=board, ranked=board["ranked"],
        upcoming=store.upcoming(ref, 14, skip=focus_ids),
        proposals=items["proposals"], failed=items["failed"],
    )


def _timeline(tasks: list[store.Task], ref: dt.date) -> list[tuple[str, str, list[store.Task]]]:
    """Active tasks bucketed by deadline, for the Timeline view."""
    monday_next = ref + dt.timedelta(days=7 - ref.weekday())
    buckets: dict[str, list[store.Task]] = {k: [] for k in (
        "overdue", "today", "tomorrow", "week", "next", "later", "none")}
    for task in tasks:
        due = task.deadline
        if due is None:
            buckets["none"].append(task)
        elif due < ref:
            buckets["overdue"].append(task)
        elif due == ref:
            buckets["today"].append(task)
        elif due == ref + dt.timedelta(days=1):
            buckets["tomorrow"].append(task)
        elif due < monday_next:
            buckets["week"].append(task)
        elif due < monday_next + dt.timedelta(days=7):
            buckets["next"].append(task)
        else:
            buckets["later"].append(task)
    labels = {"overdue": "Overdue", "today": "Today", "tomorrow": "Tomorrow",
              "week": "Later this week", "next": "Next week", "later": "Later",
              "none": "No deadline"}
    out = []
    for key, items in buckets.items():
        items.sort(key=lambda t: (t.deadline or dt.date.max, store._sort_key(t)))
        if items:
            out.append((key, labels[key], items))
    return out


@app.get("/board", response_class=HTMLResponse)
def board_page(request: Request, view: str = "list"):
    """Every active task, in the order rules/tasks.md describes."""
    ref = store.today()
    board = store.task_board(ref)
    view = view if view in ("list", "projects", "timeline", "reading", "reviews") else "list"
    everything = (board["focus"] + board["ranked"]
                  + [t for _n, _s, items in board["groups"] for t in items]
                  + board["deprioritized"])
    columns = []
    if view == "projects":
        by_slug: dict[str, list[store.Task]] = {}
        for task in everything:
            by_slug.setdefault(task.project or "unassigned", []).append(task)
        names = store.project_names()
        order = store.project_order()
        for slug, items in by_slug.items():
            items.sort(key=lambda t: (bool(t.meta.get("deprioritized")), store._sort_key(t)))
            columns.append((names.get(slug, slug or "Unassigned"), slug, items))
        columns.sort(key=lambda c: (order.get(c[1], 10_000), c[0].lower()))
    return page(request, "board.html", board=board, view=view, columns=columns,
                timeline=_timeline(everything, ref) if view == "timeline" else [],
                reading=store.reading_list() if view == "reading" else None,
                reviews=store.review_list() if view == "reviews" else None,
                all_count=len(everything))


@app.get("/log", response_class=HTMLResponse)
def log_index(request: Request):
    """Journal days, activity reports and recorded events, merged by date."""
    days = store.log_days()
    known = store.titles()
    feed = [store.decorate_event(e, known) for e in store.events(limit=40)]
    return page(request, "log.html", days=days, feed=feed)


@app.get("/log/{date}", response_class=HTMLResponse)
def log_detail(request: Request, date: str):
    day = store.log_day(date)
    if day is None:
        return not_found(request, f"Nothing is recorded on {date}.")
    known = store.titles()
    day["events"] = [store.decorate_event(e, known) for e in day["events"]]
    newer, older = store.log_neighbours(date)
    return page(request, "logday.html", day=day, newer=newer, older=older)


def _task_context(task: store.Task) -> dict[str, Any]:
    known = store.titles()
    return {
        "task": task,
        "names": store.project_names(),
        "queued": store.pending_for(task.id),
        "history": [store.decorate_event(e, known) for e in store.events(limit=30, task_id=task.id)],
    }


@app.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_detail(request: Request, task_id: str):
    task = store.get_task(task_id)
    if task is None:
        return not_found(request, "There is no task at this address.")
    return page(request, "task.html", **_task_context(task))


@app.get("/tasks/{task_id}/panel", response_class=HTMLResponse)
def task_panel(request: Request, task_id: str):
    """The same detail, as the slide-over fragment."""
    task = store.get_task(task_id)
    if task is None:
        return HTMLResponse('<div class="panel-missing">That task is gone.</div>', status_code=404)
    return fragment(request, "_task_panel.html", **_task_context(task))


@app.get("/projects", response_class=HTMLResponse)
def projects(request: Request):
    ref = store.today()
    stats: dict[str, dict[str, int]] = {}
    for task in store.active_tasks():
        if task.status != "active" or task.kind in store.rules_mod.SIDE_KINDS:
            continue
        row = stats.setdefault(task.project, {"open": 0, "overdue": 0, "focus": 0, "ranked": 0})
        row["open"] += 1
        row["overdue"] += 1 if task.is_overdue(ref) else 0
        row["focus"] += 1 if task.is_focus(ref) else 0
        row["ranked"] += 1 if task.priority else 0
    order = store.project_order()
    items = sorted(store.projects(), key=lambda p: (
        p["status"] != "active", order.get(p["slug"], 10_000), p["name"].lower()))
    for item in items:
        item["stats"] = stats.get(item["slug"], {"open": 0, "overdue": 0, "focus": 0, "ranked": 0})
        item["color"] = store.project_color(item["slug"])
    return page(request, "projects.html", projects=items)


@app.get("/projects/{slug}", response_class=HTMLResponse)
def project_detail(request: Request, slug: str):
    project = store.get_project(slug)
    if project is None:
        return not_found(request, "There is no project page at this address.")
    return page(request, "project.html", project=project)


@app.get("/review", response_class=HTMLResponse)
def review(request: Request):
    """What the loop would not decide on its own, and what could not apply."""
    items = store.review_items()
    known = store.titles()
    for item in items["proposals"] + items["failed"]:
        item["_title"] = store.title_for(str((item.get("target") or {}).get("id") or ""), known)
    return page(request, "review.html", proposals=items["proposals"], failed=items["failed"])


@app.get("/history", response_class=HTMLResponse)
def history(request: Request):
    commits = store.auto_commits(80)
    return page(request, "history.html", commits=commits,
                auto=sum(1 for c in commits if c["auto"]))


@app.get("/people", response_class=HTMLResponse)
def people(request: Request):
    return page(request, "people.html", people=store.people())


@app.get("/people/{slug}", response_class=HTMLResponse)
def person_detail(request: Request, slug: str):
    person = store.get_person(slug)
    if person is None:
        return not_found(request, "There is no note on anyone at this address.")
    return page(request, "person.html", person=person, tasks=store.mentions(person))


# --------------------------------------------------------------------------
# small APIs the page script uses. All read-only.
# --------------------------------------------------------------------------

@app.get("/api/status", response_class=HTMLResponse)
def api_status(request: Request):
    """The status pill and its panel, on their own, for the poller."""
    return fragment(request, "_status.html", runner=store.runner_state(),
                    pending_intents=store.pending_intents())


@app.get("/api/sync")
def api_sync() -> JSONResponse:
    """What the optimistic UI watches: which intents still wait, which failed,
    and whether a drain has landed since the page loaded."""
    state = store.runner_state()
    pending = [{"intent_id": i.get("intent_id"), "target": i.get("_target"),
                "desc": i.get("_desc")} for i in store.pending_intents()]
    failed = []
    if store.queue_mod is not None:
        try:
            failed = [{"intent_id": f.get("intent_id"),
                       "target": str((f.get("target") or {}).get("id") or ""),
                       "error": f.get("_error") or ""}
                      for f in store.queue_mod.failures()]
        except Exception:  # noqa: BLE001
            failed = []
    loop = state.get("loop") or {}
    return JSONResponse({
        "available": state.get("available", False),
        "last_drain": state.get("last_drain"),
        "pending": pending,
        "failed": failed,
        "proposals": state.get("proposals", 0),
        "review": (state.get("proposals") or 0) + (state.get("failed") or 0),
        "loop": loop.get("state", "offline"),
        "blocked": state.get("blocked"),
        "signature": "|".join(str(x) for x in (
            state.get("last_drain"), len(pending), state.get("proposals"),
            state.get("failed"), loop.get("state"), loop.get("job"),
            state.get("last_sweep"), state.get("any_failed"), state.get("blocked"))),
    })


@app.get("/api/asks", response_class=HTMLResponse)
def api_asks(request: Request):
    """Recent prompts and their replies, for the Tell Alfred dialog."""
    template = templates.get_template("_ask_item.html")
    runner = store.runner_state()
    return HTMLResponse("".join(template.render(a=a, runner=runner)
                                for a in store.recent_asks(5)))


@app.get("/api/asks/{ask_id}")
def api_ask_state(ask_id: str) -> JSONResponse:
    """One prompt's state as JSON, so the page can say when the reply lands."""
    item = store.queue_mod.ask_status(ask_id) if store.queue_mod is not None else None
    if item is None:
        return JSONResponse({"state": "gone"}, status_code=404)
    result = item.get("result") or {}
    return JSONResponse({"state": item.get("state"), "reply": result.get("reply") or "",
                         "applied": result.get("applied") or 0, "held": result.get("held") or 0,
                         "error": result.get("error") or ""})


@app.get("/api/index")
def api_index() -> JSONResponse:
    """Titles for the command palette."""
    return JSONResponse(store.palette_index())


@app.get("/api/changes", response_class=HTMLResponse)
def api_changes(request: Request, since: str = ""):
    """The "since you last looked" list on Today."""
    items = store.events_since(since, limit=40) if since else []
    return fragment(request, "_changes.html", changes=items, since=since)


@app.get("/api/preview", response_class=HTMLResponse)
def api_preview(request: Request, ref: str = ""):
    """A hover card for one reference.

    Internal task ids resolve from the repo. PR and Jira refs resolve from the
    cache the loop's sweep writes. This service holds no credentials, and a
    browser-side fetch is not an option either: Jira sends no CORS headers for
    arbitrary origins and GitHub's API will not take a session cookie.
    """
    found = store.preview(ref)
    if found is None:
        return HTMLResponse("", status_code=204)
    return fragment(request, "_preview.html", p=found, ref=ref)
