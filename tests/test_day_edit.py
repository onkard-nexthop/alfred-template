#!/usr/bin/env python3
"""Tests for a day as an edit target: task.describe and task.note with target kind "day".

Applier cases use the Sandbox from test_apply.py (a temp repo and a temp queue). API cases use
their own temp data root and queue. Nothing here touches live data.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
if "app.main" not in sys.modules:
    _BOX = Path(tempfile.mkdtemp(prefix="alfred-dayedit-test-"))
    shutil.copytree(REPO / "tests" / "fixture", _BOX / "data")
    (_BOX / "data" / "bin").symlink_to(REPO / "bin")
    os.environ["ALFRED_DATA_ROOT"] = str(_BOX / "data")
    os.environ["ALFRED_STATE_ROOT"] = str(_BOX / "queue")

import pytest
from fastapi.testclient import TestClient
from test_apply import Sandbox, _git

from alfred import applier_agent, state
from alfred import queue as Q

DATE = "2026-11-10"
DAY = {"kind": "day", "id": DATE}
DRAFT = f"# Daily Activity Report — {DATE}\n\n**Status:** draft\n\n## Work\n- did a thing (Slack)\n"
APPROVED = (f"# Daily Activity Report — {DATE}\n\n**Status:** approved {DATE}\n\n## Work\n"
            "- did a thing (Slack)\n")


def _box(draft: str | None = None, approved: str | None = None) -> Sandbox:
    box = Sandbox()
    (box.repo / ".gitignore").write_text("journal/reports/drafts/\n")
    reports = box.repo / "journal" / "reports"
    if draft is not None:
        (reports / "drafts").mkdir(parents=True, exist_ok=True)
        (reports / "drafts" / f"{DATE}.md").write_text(draft)
    if approved is not None:
        reports.mkdir(parents=True, exist_ok=True)
        (reports / f"{DATE}.md").write_text(approved)
    _git(box.repo, "add", "-A")
    _git(box.repo, "commit", "-qm", "reports")
    return box


def _events(box: Sandbox, kind: str) -> list[dict]:
    rows = []
    for f in (box.repo / "journal" / "events").glob("*.jsonl"):
        rows += [json.loads(line) for line in f.read_text().splitlines() if line.strip()]
    return [r for r in rows if r.get("kind") == kind and r.get("target") == DATE]


def _describe(box: Sandbox, body: str, **kw) -> str:
    return box.intent(op="task.describe", target=DAY, payload={"body": body}, **kw)


def _note(box: Sandbox, text: str, **kw) -> str:
    return box.intent(op="task.note", target=DAY, note=text, **kw)


def _tracked(box: Sandbox) -> str:
    return subprocess.run(["git", "-C", str(box.repo), "ls-files"], capture_output=True, text=True).stdout


def test_draft_describe_replaces_in_place_and_event_carries_full_body():
    box = _box(draft=DRAFT)
    try:
        before = box.commits()
        new = DRAFT + "- the owner's added line\n"
        _describe(box, new)
        box.drain()
        path = box.repo / "journal" / "reports" / "drafts" / f"{DATE}.md"
        assert path.read_text() == new
        events = _events(box, "task.describe")
        assert len(events) == 1 and events[0]["body"] == new
        assert box.commits() == before + 1 and box.dirty() == ""
        assert "drafts/" not in _tracked(box)
    finally:
        box.close()


def test_draft_describe_keeps_title_and_status():
    box = _box(draft=DRAFT)
    try:
        _describe(box, "**Status:** approved 2026-11-10\n\n## Work\n- rewritten\n")
        box.drain()
        text = (box.repo / "journal" / "reports" / "drafts" / f"{DATE}.md").read_text()
        assert text.startswith("# Daily Activity Report")
        assert "**Status:** draft" in text and "approved" not in text and "- rewritten" in text
    finally:
        box.close()


def test_approved_describe_is_committed_by_path():
    box = _box(approved=APPROVED)
    try:
        before = box.commits()
        new = APPROVED + "- a fix\n"
        _describe(box, new)
        box.drain()
        assert (box.repo / "journal" / "reports" / f"{DATE}.md").read_text() == new
        assert box.commits() == before + 1 and box.dirty() == ""
        assert "body" not in _events(box, "task.describe")[0]
        out = subprocess.run(["git", "-C", str(box.repo), "show", "--stat", "--format=%s", "HEAD"],
                             capture_output=True, text=True).stdout
        assert f"journal/reports/{DATE}.md" in out
    finally:
        box.close()


def test_approved_wins_when_both_exist():
    box = _box(draft=DRAFT, approved=APPROVED)
    try:
        _describe(box, APPROVED + "- x\n")
        box.drain()
        assert "- x" in (box.repo / "journal" / "reports" / f"{DATE}.md").read_text()
        assert (box.repo / "journal" / "reports" / "drafts" / f"{DATE}.md").read_text() == DRAFT
    finally:
        box.close()


def test_note_creates_the_day_file_and_prepends_newest_first():
    box = _box()
    try:
        path = box.repo / "journal" / "2026" / "11" / f"{DATE}.md"
        assert not path.exists()
        before = box.commits()
        for text in ("first note", "second note"):
            _note(box, text)
            box.drain()
        lines = [ln for ln in path.read_text().splitlines() if ln]
        assert lines[0] == f"# {DATE}" and lines[1] == "## Log"
        assert re.match(r"^- \d{4}-\d{2}-\d{2} \d{2}:\d{2}: second note$", lines[2])
        assert lines[3].endswith(": first note")
        assert box.commits() == before + 2 and box.dirty() == ""
        assert [e["summary"] for e in _events(box, "task.note")] == ["first note", "second note"]
    finally:
        box.close()


def test_note_goes_under_an_existing_log_heading():
    box = _box()
    try:
        path = box.repo / "journal" / "2026" / "11" / f"{DATE}.md"
        path.parent.mkdir(parents=True)
        path.write_text(f"# {DATE}\n\n## Did today\n- x\n\n## Log\n- 2026-11-10 08:00: old\n")
        _git(box.repo, "add", "-A")
        _git(box.repo, "commit", "-qm", "day")
        _note(box, "new")
        box.drain()
        out = path.read_text()
        assert out.count("## Log") == 1 and out.index(": new") < out.index(": old")
    finally:
        box.close()


def test_note_on_a_day_is_not_queued_for_review():
    box = _box()
    try:
        _note(box, "no review")
        box.drain()
        assert state.notes_for_review() == []
    finally:
        box.close()


def test_describe_on_a_missing_day_aborts():
    box = _box()
    try:
        with pytest.raises(applier_agent.Abort, match="no report for"):
            box.apply_intent("task.describe", target=DAY, payload={"body": "x"})
    finally:
        box.close()


def test_invalid_day_ids_abort():
    box = _box()
    try:
        for target in ({"kind": "day", "id": "2026-1-1"}, {"kind": "day", "id": "some-task"},
                       {"kind": "task", "id": DATE}):
            with pytest.raises(applier_agent.Abort, match="invalid"):
                box.apply_intent("task.note", target=target, note="x")
        with pytest.raises(applier_agent.Abort, match="no text"):
            box.apply_intent("task.note", target=DAY, note=" ")
    finally:
        box.close()


def test_replayed_intent_id_is_skipped():
    box = _box()
    try:
        for _ in range(2):
            Q.enqueue("task.note", {"target": DAY, "note": "once"}, req_id="day-replay")
            box.drain()
        path = box.repo / "journal" / "2026" / "11" / f"{DATE}.md"
        assert path.read_text().count("once") == 1
    finally:
        box.close()


# ---- the HTTP side -----------------------------------------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    root = tmp_path / "queue"
    root.mkdir()
    monkeypatch.setenv("ALFRED_STATE_ROOT", str(root))
    from app import store
    drafts = store.DATA_ROOT / "journal" / "reports" / "drafts"
    drafts.mkdir(parents=True, exist_ok=True)
    (drafts / "2026-11-09.md").write_text(DRAFT.replace(DATE, "2026-11-09"))
    with TestClient(__import__("app.main", fromlist=["app"]).app) as c:
        yield c
    shutil.rmtree(drafts, ignore_errors=True)


def test_api_queues_describe_and_note_with_202(client):
    r = client.post("/api/days/2026-11-09/describe", json={"body": "# T\n- x"})
    assert r.status_code == 202 and r.json()["op"] == "task.describe"
    r = client.post(f"/api/days/{DATE}/note", json={"text": "hello"})
    assert r.status_code == 202 and r.json()["op"] == "task.note"
    queued = {p.kind: p.payload["target"] for p in Q.pending()}
    assert queued == {"task.describe": {"kind": "day", "id": "2026-11-09"},
                      "task.note": {"kind": "day", "id": DATE}}


def test_api_validation(client):
    assert client.post("/api/days/2026-1-1/note", json={"text": "x"}).status_code == 422
    assert client.post(f"/api/days/{DATE}/note", json={"text": "  "}).status_code == 422
    assert client.post(f"/api/days/{DATE}/describe", json={"body": "x"}).status_code == 404
    assert client.post("/api/days/2026-11-09/describe", json={"body": " "}).status_code == 422
    assert not Q.pending()


def test_api_log_day_returns_the_source(client):
    report = client.get("/api/log/2026-11-09").json()["report"]
    assert report["draft"] and report["source"] == DRAFT.replace(DATE, "2026-11-09")
