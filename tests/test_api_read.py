"""Tests for the JSON API (read side) with the FastAPI test client.

The app reads ALFRED_DATA_ROOT and ALFRED_STATE_ROOT when it is imported, so
this module points both at a temp dir first. Nothing here touches the live repo or queue.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_BOX = Path(tempfile.mkdtemp(prefix="alfred-api-test-"))
DATA = _BOX / "data"
QUEUE = _BOX / "queue"
shutil.copytree(REPO / "tests" / "fixture", DATA)
(DATA / "bin").symlink_to(REPO / "bin")
QUEUE.mkdir()
(DATA / "journal" / "2026" / "10").mkdir(parents=True)
(DATA / "journal" / "2026" / "10" / "2026-10-05.md").write_text("# Notes\n\nWrote the API.\n")
(DATA / "journal" / "events" / "2026-10.jsonl").write_text(
    '{"ts": "2026-10-05T09:00:00-07:00", "actor": "web", "kind": "task.note",'
    ' "target": "fix-login-timeout", "summary": "checked the logs"}\n')
os.environ["ALFRED_DATA_ROOT"] = str(DATA)
os.environ["ALFRED_STATE_ROOT"] = str(QUEUE)

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_status(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert body["agent"] == "alfred"
    assert body["version"] == "0.1.0"
    assert body["online"] is False
    # `applier` now comes from the shared owner.py/applier.py skeleton (build_status in
    # app/shared.py), not store.status_summary()'s legacy running/unavailable/blocked/error
    # states: it is "running" when the owner process is online, else "offline".
    assert body["applier"] in ("running", "offline")
    assert body["asks"] == 0


def test_search_index(client):
    r = client.get("/api/search-index")
    assert r.status_code == 200
    items = r.json()["items"]
    kinds = {i["kind"] for i in items}
    assert kinds == {"task", "project", "person"}
    task = next(i for i in items if i["kind"] == "task")
    assert set(task) == {"kind", "id", "title", "href", "hint"}
    assert task["href"] == f"/tasks/{task['id']}"


def test_client_error(client):
    r = client.post("/api/client-error", json={"message": "boom", "stack": "at x", "url": "/board"})
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_error_shape_under_api(client):
    r = client.get("/api/no-such-route")
    assert r.status_code == 404
    assert set(r.json()) == {"error"}
    r = client.post("/api/client-error", json={"message": 5})
    assert r.status_code == 422
    assert isinstance(r.json()["error"], str)


TASK = "fix-login-timeout"


def test_home(client):
    r = client.get("/api/home")
    assert r.status_code == 200
    body = r.json()
    assert {"today", "owner", "overdue", "focus", "ranked", "upcoming", "proposals", "failed",
            "pending"} <= set(body)
    assert {"days", "later", "count", "horizon"} == set(body["upcoming"])
    assert {"timeline", "projects", "reading", "reviews"} <= set(body)


def test_home_merged_lists_each_task_once(client):
    body = client.get("/api/home").json()
    # overdue is a subset of focus, so it stays out of the once-only count.
    main = (body["focus"] + body["ranked"]
            + [t for b in body["timeline"] for t in b["tasks"]]
            + [t for g in body["projects"] for t in g["tasks"]])
    ids = [t["id"] for t in main]
    assert ids and len(ids) == len(set(ids))
    assert all(t["kind"] not in ("reading", "review") for t in main)
    assert all(t["deadline"] for b in body["timeline"] for t in b["tasks"])
    assert not any(t["deadline"] for g in body["projects"] for t in g["tasks"])
    side = body["reading"]["review"] + body["reading"]["rest"] + body["reviews"]["rest"]
    assert all(t["kind"] in ("reading", "review") for t in side)
    assert len(body["reading"]["review"] + body["reading"]["rest"]) == body["reading"]["total"]
    assert len(body["reviews"]["rest"]) == body["reviews"]["total"]
    assert all("created" in t for t in side)
    assert not set(ids) & {t["id"] for t in side}


def test_board(client):
    r = client.get("/api/board")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] > 0
    assert any(t["id"] == TASK for g in body["groups"] + body["columns"] for t in g["tasks"]) or any(
        t["id"] == TASK for t in body["focus"] + body["ranked"])
    assert {"review", "rest", "total"} == set(body["reading"])
    assert {"rest", "total"} == set(body["reviews"])
    assert isinstance(body["timeline"], list)


def test_task(client):
    r = client.get(f"/api/tasks/{TASK}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == TASK and body["project"] == "work"
    assert body["title"]
    assert isinstance(body["log"], list) and isinstance(body["links"], list)
    assert any(e["kind"] == "task.note" for e in body["history"])
    miss = client.get("/api/tasks/no-such-task")
    assert miss.status_code == 404
    assert set(miss.json()) == {"error"}


def test_projects(client):
    rows = client.get("/api/projects").json()
    assert {p["slug"] for p in rows} >= {"work", "general"}
    assert {"open", "overdue", "focus", "ranked", "side"} == set(rows[0]["stats"])
    one = client.get("/api/projects/work")
    assert one.status_code == 200
    assert one.json()["name"] == "Work"
    assert any(t["id"] == TASK for t in one.json()["tasks"])
    assert client.get("/api/projects/nope").status_code == 404
    assert set(client.get("/api/projects/nope").json()) == {"error"}


def test_people(client):
    rows = client.get("/api/people").json()
    assert {p["slug"] for p in rows} == {"alex-example", "sam-sample"}
    one = client.get("/api/people/alex-example")
    assert one.status_code == 200
    assert one.json()["name"] == "Alex Example"
    assert isinstance(one.json()["tasks"], list)
    miss = client.get("/api/people/nobody")
    assert miss.status_code == 404
    assert set(miss.json()) == {"error"}


def test_log(client):
    index = client.get("/api/log").json()
    assert "2026-10-05" in [d["date"] for d in index["days"]]
    assert index["feed"][0]["kind"] == "task.note"
    day = client.get("/api/log/2026-10-05")
    assert day.status_code == 200
    body = day.json()
    assert "Wrote the API" in body["journal_html"]
    assert len(body["events"]) == 1
    miss = client.get("/api/log/2001-01-01")
    assert miss.status_code == 404
    assert set(miss.json()) == {"error"}


def test_review_and_history(client):
    from app import store
    store.queue_mod.write_intent(
        op="task.update", target={"kind": "task", "id": TASK}, changes={"priority": 2},
        origin="loop", bucket=store.queue_mod.PROPOSALS)
    review = client.get("/api/review")
    assert review.status_code == 200
    assert set(review.json()) == {"proposals", "failed"}
    prop = review.json()["proposals"][0]
    assert prop["target"] == TASK and prop["op"] == "task.update" and prop["title"]
    history = client.get("/api/history")
    assert history.status_code == 200
    assert set(history.json()) == {"commits", "auto"}


def test_asks_sync_changes_index_preview(client):
    from app import store
    ask_id = store.queue_mod.write_ask("hello alfred")
    asks = client.get("/api/asks").json()["asks"]
    assert asks[0]["ask_id"] == ask_id and asks[0]["state"] == "waiting"
    one = client.get(f"/api/asks/{ask_id}")
    assert one.status_code == 200
    assert one.json()["text"] == "hello alfred"
    assert client.get("/api/status").json()["asks"] == 1
    gone = client.get("/api/asks/00000000-0000-0000-0000-000000000000")
    assert gone.status_code == 404
    assert set(gone.json()) == {"error"}

    sync = client.get("/api/sync").json()
    assert {"available", "pending", "failed", "loop", "signature"} <= set(sync)

    changes = client.get("/api/changes", params={"since": "2000-01-01T00:00:00+00:00"}).json()
    assert changes["changes"][0]["target"] == TASK
    assert client.get("/api/changes").json()["changes"] == []

    index = client.get("/api/index").json()
    assert set(index) == {"tasks", "projects", "people"}

    pv = client.get("/api/preview", params={"ref": TASK})
    assert pv.status_code == 200
    assert pv.json()["kind"] == "task"
    miss = client.get("/api/preview", params={"ref": "nope#1"})
    assert miss.status_code == 404
    assert set(miss.json()) == {"error"}




def test_drawer_count_matches_today_pending(client):
    """The sidebar count (`/api/status` asks) is the Today pending list plus open asks."""
    from alfred import queue as Q
    from app import store

    def counts():
        listed = len(client.get("/api/home").json()["pending"])
        return client.get("/api/status").json()["asks"], listed

    assert counts() == (0, 0)

    for i in range(3):
        Q.enqueue("task.update", {"target": {"kind": "task", "id": TASK},
                                  "changes": {"deadline": f"2026-02-0{i + 1}"}})
    assert counts() == (3, 3)

    store.queue_mod.write_ask("what is waiting?")
    assert counts() == (4, 3)  # the open ask adds one to the drawer, not to Today's pending list


def test_pending_has_iso_ts_and_target_title(client):
    """Today's pending rows carry an ISO ts (not unix seconds) and the task title."""
    import datetime as dt
    from alfred import queue as Q

    Q.enqueue("task.update", {"target": {"kind": "task", "id": TASK},
                              "changes": {"deadline": "2026-03-01"}})
    rows = [p for p in client.get("/api/home").json()["pending"] if p["target"] == TASK]
    assert rows
    for p in rows:
        assert p["target_title"]
        parsed = dt.datetime.fromisoformat(p["ts"])
        assert parsed.tzinfo is not None


def test_people_slack_ids_map_to_names(client):
    """The web turns <@U...> mentions into names from /api/people, so it must carry slack_id."""
    people = DATA / "memory" / "people"
    head = "---\nslug: {s}\nname: '{n}'\nrole: ''\norg: ''\n{x}created: '2026-09-01'\n"
    tail = "updated_at: '2026-09-01T09:00:00+00:00'\naliases: []\n---\n\nNote.\n"
    added = [people / "slack-sam.md", people / "no-slack.md"]
    added[0].write_text(head.format(s="slack-sam", n="Slack Sam", x="slack_id: 'U0SLACKSAM1'\n") + tail)
    added[1].write_text(head.format(s="no-slack", n="No Slack", x="") + tail)
    try:
        rows = client.get("/api/people").json()
    finally:
        for f in added:
            f.unlink()
    by_id = {r["slack_id"]: r for r in rows if r["slack_id"]}
    assert by_id["U0SLACKSAM1"]["name"] == "Slack Sam"
    assert by_id["U0SLACKSAM1"]["slug"] == "slack-sam"
    assert "U0UNKNOWN" not in by_id
    assert not any(r["slug"] == "no-slack" and r["slack_id"] for r in rows)
    assert any(r["slug"] == "no-slack" for r in rows)


def test_project_stats_count_side_tasks_apart(client):
    general = next(p for p in client.get("/api/projects").json() if p["slug"] == "general")
    assert general["stats"]["side"] >= 1
    detail = client.get("/api/projects/general").json()
    assert general["stats"]["open"] == len(detail["tasks"])
    assert general["stats"]["side"] == len(detail["side"])
    assert all(t["kind"] not in ("reading", "review") for t in detail["tasks"])
    assert detail["side"] and all(t["kind"] in ("reading", "review") for t in detail["side"])
    assert "read-twelve-factor-app" in {t["id"] for t in detail["side"]}
