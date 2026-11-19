"""Tests for the JSON API (write side) with the FastAPI test client.

Each test points the queue at its own temp dir, so nothing here touches the live queue.
The data root is a copy of tests/fixture, set up by whichever test module imports the app first.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _BOX = Path(tempfile.mkdtemp(prefix="alfred-write-test-"))
    shutil.copytree(REPO / "tests" / "fixture", _BOX / "data")
    (_BOX / "data" / "bin").symlink_to(REPO / "bin")
    os.environ["ALFRED_DATA_ROOT"] = str(_BOX / "data")
    os.environ["ALFRED_STATE_ROOT"] = str(_BOX / "queue")

import pytest
from fastapi.testclient import TestClient

from alfred import queue as Q
from alfred import state
from app import store
from app.main import app

TASK = "fix-login-timeout"
PROJECT = "work"
PERSON = "alex-example"
MISSING_ID = "00000000-0000-0000-0000-000000000000"


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def queue_root(tmp_path, monkeypatch):
    """`alfred.paths.home()` reads `ALFRED_STATE_ROOT` fresh on every call. Point it at a
    temp dir per test."""
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setenv("ALFRED_STATE_ROOT", str(root))
    return root


def intent_files(queue_root: Path, bucket: str = "pending") -> list[dict]:
    """Queued intents as the old bucket-directory helper saw them: one flat dict per
    intent, with `target`/`changes`/`note`/`base`/`payload` at the top level.

    `queue_root` is unused now (`alfred.paths.home()` reads `ALFRED_STATE_ROOT`, which the
    `queue_root` fixture already points here); kept as a parameter so call sites don't change.
    """
    if bucket == "pending":
        return [{"intent_id": r.id, "op": r.kind, "origin": r.origin, "ts": r.ts, **r.payload}
                for r in Q.pending()]
    if bucket == "proposals":
        return state.proposals()
    if bucket == "failed":
        return state.failures()
    raise ValueError(f"unknown bucket {bucket!r}")


def only_intent(queue_root: Path) -> dict:
    found = intent_files(queue_root)
    assert len(found) == 1
    return found[0]


def assert_error(r, status: int):
    assert r.status_code == status, r.text
    body = r.json()
    assert list(body) == ["error"]
    assert isinstance(body["error"], str) and body["error"]


# --------------------------------------------------------------------------
# tasks
# --------------------------------------------------------------------------

def test_task_field(client, queue_root):
    r = client.post(f"/api/tasks/{TASK}/field",
                    json={"field": "deadline", "value": "2026-02-01", "base": "2026-01-15"})
    assert r.status_code == 202
    body = r.json()
    assert body["op"] == "task.update"
    assert body["payload"] == {"id": TASK, "deadline": "2026-02-01"}
    intent = only_intent(queue_root)
    assert body["intent_id"] == intent["intent_id"]
    assert intent["op"] == "task.update"
    assert intent["target"] == {"kind": "task", "id": TASK}
    assert intent["changes"] == {"deadline": "2026-02-01"}
    assert intent["base"] == {"deadline": "2026-01-15"}
    assert intent["origin"] == "web"


def test_task_field_validation(client, queue_root):
    assert_error(client.post(f"/api/tasks/{TASK}/field",
                             json={"field": "deadline", "value": "tomorrow"}), 422)
    assert_error(client.post(f"/api/tasks/{TASK}/field",
                             json={"field": "nonsense", "value": "x"}), 422)
    assert_error(client.post(f"/api/tasks/{TASK}/field",
                             json={"field": "project", "value": "no-such-project"}), 422)
    assert_error(client.post(f"/api/tasks/{TASK}/field", json={"value": "x"}), 422)
    assert intent_files(queue_root) == []


def test_task_field_404(client, queue_root):
    assert_error(client.post("/api/tasks/no-such-task/field",
                             json={"field": "deadline", "value": "2026-02-01"}), 404)
    assert intent_files(queue_root) == []


def test_task_done_and_project(client, queue_root):
    r = client.post(f"/api/tasks/{TASK}/field", json={"field": "status", "value": "done"})
    assert r.status_code == 202
    r = client.post(f"/api/tasks/{TASK}/field", json={"field": "project", "value": PROJECT})
    assert r.status_code == 202
    changes = [i["changes"] for i in intent_files(queue_root)]
    assert {"status": "done"} in changes
    assert {"project": PROJECT} in changes


def test_task_describe(client, queue_root):
    r = client.post(f"/api/tasks/{TASK}/describe", json={"body": "# New title\n\nMore text."})
    assert r.status_code == 202
    intent = only_intent(queue_root)
    assert intent["op"] == "task.describe"
    assert intent["target"]["id"] == TASK
    assert intent["payload"] == {"body": "# New title\n\nMore text."}
    assert_error(client.post(f"/api/tasks/{TASK}/describe", json={"body": "   "}), 422)
    assert_error(client.post("/api/tasks/no-such-task/describe", json={"body": "x"}), 404)


def test_task_note(client, queue_root):
    r = client.post(f"/api/tasks/{TASK}/note", json={"text": " checked the logs "})
    assert r.status_code == 202
    intent = only_intent(queue_root)
    assert intent["op"] == "task.note"
    assert intent["target"]["id"] == TASK
    assert intent["note"] == "checked the logs"
    assert_error(client.post(f"/api/tasks/{TASK}/note", json={"text": "  "}), 422)
    assert_error(client.post("/api/tasks/no-such-task/note", json={"text": "x"}), 404)


def test_bulk(client, queue_root):
    r = client.post("/api/bulk", json={
        "ids": [TASK, "write-release-notes", "ghost"], "field": "deadline",
        "value": "2026-03-01", "bases": {TASK: "2026-01-15"}})
    assert r.status_code == 202
    body = r.json()
    assert [m["id"] for m in body["made"]] == [TASK, "write-release-notes"]
    assert body["skipped"] == ["ghost"]
    found = intent_files(queue_root)
    assert {i["intent_id"] for i in found} == {m["intent_id"] for m in body["made"]}
    by_task = {i["target"]["id"]: i for i in found}
    assert by_task[TASK]["base"] == {"deadline": "2026-01-15"}
    assert all(i["changes"] == {"deadline": "2026-03-01"} for i in found)


def test_bulk_errors(client, queue_root):
    assert_error(client.post("/api/bulk", json={"ids": [], "field": "deadline", "value": ""}), 422)
    assert_error(client.post("/api/bulk", json={"ids": [TASK], "field": "deadline",
                                                "value": "soon"}), 422)
    assert_error(client.post("/api/bulk", json={"ids": ["ghost"], "field": "deadline",
                                                "value": "2026-03-01"}), 404)
    assert intent_files(queue_root) == []


def test_new_task(client, queue_root):
    r = client.post("/api/tasks/new", json={
        "title": "Write the quarterly plan", "project": PROJECT, "deadline": "2026-02-10",
        "priority": 3, "body": "Draft first."})
    assert r.status_code == 202
    body = r.json()
    assert body["op"] == "task.create"
    assert body["payload"]["id"] == "write-the-quarterly-plan"
    assert body["payload"]["title"] == "Write the quarterly plan"
    intent = only_intent(queue_root)
    assert intent["target"] == {"kind": "task", "id": "write-the-quarterly-plan"}
    assert intent["payload"]["project"] == PROJECT
    assert intent["payload"]["deadline"] == "2026-02-10"
    assert intent["payload"]["priority"] == "3"


def test_new_task_errors(client, queue_root):
    assert_error(client.post("/api/tasks/new", json={"title": "  "}), 422)
    assert_error(client.post("/api/tasks/new", json={"title": "x", "project": "nope"}), 422)
    assert_error(client.post("/api/tasks/new", json={"title": "x", "deadline": "soon"}), 422)
    assert_error(client.post("/api/tasks/new", json={}), 422)
    assert intent_files(queue_root) == []


def test_rank_tasks(client, queue_root):
    r = client.post("/api/tasks/rank", json={"order": [TASK, "write-release-notes"],
                                             "scope": "ranked"})
    assert r.status_code == 202
    assert r.json()["op"] == "rank.set"
    intent = only_intent(queue_root)
    assert intent["payload"] == {"order": [TASK, "write-release-notes"], "scope": "ranked"}
    assert_error(client.post("/api/tasks/rank", json={"order": []}), 422)
    assert_error(client.post("/api/tasks/rank", json={"order": ["a", "a"]}), 422)
    assert_error(client.post("/api/tasks/rank", json={"order": ["a"], "scope": "Bad Scope"}), 422)


def test_rank_projects(client, queue_root):
    r = client.post("/api/projects/rank", json={"order": ["work", "general"]})
    assert r.status_code == 202
    intent = only_intent(queue_root)
    assert intent["op"] == "project.rank"
    assert intent["payload"] == {"order": ["work", "general"]}
    assert_error(client.post("/api/projects/rank", json={"order": []}), 422)
    assert_error(client.post("/api/projects/rank", json={"order": ["a", "a"]}), 422)


# --------------------------------------------------------------------------
# projects and people
# --------------------------------------------------------------------------

def test_new_project(client, queue_root):
    r = client.post("/api/projects/new", json={"name": "Data Platform", "objectives": "Ship it"})
    assert r.status_code == 202
    assert r.json()["payload"]["id"] == "data-platform"
    intent = only_intent(queue_root)
    assert intent["op"] == "project.create"
    assert intent["target"] == {"kind": "project", "id": "data-platform"}
    assert intent["payload"] == {"name": "Data Platform", "objectives": "Ship it", "description": ""}
    assert_error(client.post("/api/projects/new", json={"name": "!!!"}), 422)
    assert_error(client.post("/api/projects/new", json={"name": "Work"}), 422)


def test_project_note(client, queue_root):
    r = client.post(f"/api/projects/{PROJECT}/note", json={"text": "kickoff done"})
    assert r.status_code == 202
    intent = only_intent(queue_root)
    assert intent["op"] == "project.note"
    assert intent["target"] == {"kind": "project", "id": PROJECT}
    assert intent["note"] == "kickoff done"
    assert_error(client.post(f"/api/projects/{PROJECT}/note", json={"text": " "}), 422)
    assert_error(client.post("/api/projects/no-such/note", json={"text": "x"}), 404)


def test_new_person(client, queue_root):
    r = client.post("/api/people/new", json={"name": "Dana Lee", "role": "Designer",
                                             "text": "met at standup"})
    assert r.status_code == 202
    assert r.json()["payload"]["id"] == "dana-lee"
    intent = only_intent(queue_root)
    assert intent["op"] == "person.upsert"
    assert intent["target"] == {"kind": "person", "id": "dana-lee"}
    assert intent["payload"]["role"] == "Designer"
    assert intent["note"] == "met at standup"
    assert_error(client.post("/api/people/new", json={"name": " "}), 422)


def test_person_note(client, queue_root):
    r = client.post(f"/api/people/{PERSON}/note", json={"text": "prefers email"})
    assert r.status_code == 202
    intent = only_intent(queue_root)
    assert intent["op"] == "person.upsert"
    assert intent["target"] == {"kind": "person", "id": PERSON}
    assert intent["note"] == "prefers email"
    assert_error(client.post(f"/api/people/{PERSON}/note", json={"text": ""}), 422)
    assert_error(client.post("/api/people/nobody/note", json={"text": "x"}), 404)


# --------------------------------------------------------------------------
# ask, sync, sweep
# --------------------------------------------------------------------------

def test_ask(client, queue_root):
    r = client.post("/api/ask", json={"text": "move the release one to Friday"})
    assert r.status_code == 202
    body = r.json()
    assert body["op"] == "ask"
    # A pending ask is a plain `ask` queue request now, not a file under `asks/`
    # (that directory holds only `done/<id>.json`, written by `finish_ask`).
    asks = Q.pending("ask")
    assert len(asks) == 1
    assert asks[0].id == body["intent_id"]
    assert asks[0].payload["text"] == "move the release one to Friday"
    again = client.get(f"/api/asks/{body['intent_id']}")
    assert again.status_code == 200
    assert_error(client.post("/api/ask", json={"text": "  "}), 422)


def test_sync_and_sweep(client, queue_root):
    r = client.post("/api/sync")
    assert r.status_code == 200
    assert set(r.json()) >= {"pending", "failed", "signature"}
    # "Write now": a `drain-now` marker under state root, not the old `trigger` file.
    assert (queue_root / "drain-now").exists()
    r = client.post("/api/sweep")
    assert r.status_code == 200
    assert "pending" in r.json()
    assert len(Q.pending("sweep")) == 1


# --------------------------------------------------------------------------
# pending and review
# --------------------------------------------------------------------------

def test_cancel_pending(client, queue_root):
    queued = client.post(f"/api/tasks/{TASK}/note", json={"text": "hello"}).json()
    r = client.delete(f"/api/pending/{queued['intent_id']}")
    assert r.status_code == 200
    assert r.json() == {"pending": []}
    assert intent_files(queue_root) == []
    assert_error(client.delete(f"/api/pending/{queued['intent_id']}"), 404)
    assert_error(client.delete(f"/api/pending/{MISSING_ID}"), 404)


def _proposal(queue_root, **kw) -> str:
    return store.queue_mod.write_intent(
        op="task.update", target={"kind": "task", "id": TASK}, changes={"priority": 5},
        note="sweep thinks so", origin="sweep", bucket="proposals", **kw)


def test_review_accept(client, queue_root):
    pid = _proposal(queue_root)
    r = client.post(f"/api/review/{pid}/accept", json={"comment": "agreed"})
    assert r.status_code == 202
    body = r.json()
    assert body["op"] == "task.update"
    assert body["intent_id"] != pid
    assert intent_files(queue_root, "proposals") == []
    intent = only_intent(queue_root)
    assert intent["changes"] == {"priority": 5}
    assert intent["origin"] == "web"
    assert "agreed" in intent["note"] and "sweep thinks so" in intent["note"]
    assert_error(client.post(f"/api/review/{pid}/accept", json={}), 404)


def test_review_reject(client, queue_root):
    pid = _proposal(queue_root)
    r = client.post(f"/api/review/{pid}/reject", json={"comment": "wrong task"})
    assert r.status_code == 200
    assert r.json()["proposals"] == []
    assert intent_files(queue_root, "proposals") == []
    intent = only_intent(queue_root)
    assert intent["op"] == "task.note"
    assert "wrong task" in intent["note"]
    assert_error(client.post(f"/api/review/{pid}/reject"), 404)


def test_review_hide_failed(client, queue_root):
    # `_QueueCompat.write_intent`'s `bucket=` only shims proposals; a failed intent is
    # `alfred.state`'s own shape, written the way the applier does.
    fid = Q.new_id()
    state.write_failed({"intent_id": fid, "op": "task.note",
                        "target": {"kind": "task", "id": TASK}, "note": "x"}, "boom")
    r = client.post(f"/api/review/failed/{fid}/hide")
    assert r.status_code == 200
    assert r.json() == {"proposals": [], "failed": []}
    assert intent_files(queue_root, "failed") == []
    assert_error(client.post(f"/api/review/failed/{fid}/hide"), 404)


def test_review_reject_then_restore(client, queue_root):
    pid = _proposal(queue_root)
    assert client.post(f"/api/review/{pid}/reject").status_code == 200
    assert client.get("/api/review").json()["proposals"] == []
    r = client.post(f"/api/review/{pid}/restore")
    assert r.status_code == 200
    assert [p["intent_id"] for p in r.json()["proposals"]] == [pid]
    assert_error(client.post(f"/api/review/{pid}/restore"), 404)


def test_review_hide_then_restore(client, queue_root):
    fid = Q.new_id()
    state.write_failed({"intent_id": fid, "op": "task.note",
                        "target": {"kind": "task", "id": TASK}, "note": "x"}, "boom")
    assert client.post(f"/api/review/failed/{fid}/hide").status_code == 200
    r = client.post(f"/api/review/{fid}/restore")
    assert r.status_code == 200
    assert [f["intent_id"] for f in r.json()["failed"]] == [fid]
