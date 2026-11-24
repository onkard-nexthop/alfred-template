#!/usr/bin/env python3
"""Tests for `alfred.jobs` / `alfred.jobs_agent`: finish-job and usage.

Each case builds a throwaway git repo and queue root in a temp dir and points
`ALFRED_DATA_ROOT`/`ALFRED_STATE_ROOT` at them, then calls the modules
in-process (no subprocess: `bin/alfred_job.py` is gone, replaced by
`alfred/jobs.py` + `alfred/jobs_agent.py`, reached through `bin/alfred
finish-job`/`usage` -> `alfred/cli.py`).

`jobs.finish_job(job, tokens=0, paths_=None, message="")`: when `paths_` is
given explicitly, those paths are committed as-is (gitignored/missing ones
dropped) and `jobs_agent.changed_paths` (tidy + the generic sweep) never runs.
When `paths_` is None, `jobs_agent.changed_paths(job)` runs tidy and supplies
the paths instead -- and raises `state.Abort` on an invariant failure, which
propagates straight out of `finish_job` before anything commits or any usage
is logged. `jobs_agent.after_finish(job, tokens)` runs after the commit: it
only records the per-kind usage log and the sweep-specific bookkeeping.

    uv run --project service --group host --group dev python -m pytest tests/test_job.py
"""

from __future__ import annotations

import datetime as dt
import importlib
import itertools
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from gitenv import clean_env

from alfred import jobs
from alfred import jobs_agent
from alfred import paths
import alfred.queue as Q
from alfred import state

_job_ids = itertools.count(1)


def new_job_id() -> int:
    """A fresh int job id, distinct from any timestamp a real claim would use."""
    return next(_job_ids)


def task_md(task_id: str, body: str = "body text") -> str:
    return (
        "---\n"
        f"id: {task_id}\n"
        "kind: task\n"
        "project: general\n"
        "status: active\n"
        "priority: null\n"
        "deadline: null\n"
        "created: '2026-01-01'\n"
        "updated: '2026-01-01'\n"
        "updated_at: '2026-01-01T00:00:00+00:00'\n"
        "---\n"
        "\n"
        f"{body}\n"
        "\n"
        "## Log\n"
        "- 2026-01-01: created\n"
    )


class Box:
    """A throwaway repo plus an empty queue, wired through ALFRED_DATA_ROOT/ALFRED_STATE_ROOT.

    Tidy runs once at setup so the generated indexes are already current -- a
    later tidy that changes nothing really changes nothing.
    """

    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="alfred-job-test-"))
        self.repo = self.dir / "repo"
        self.queue = self.dir / "queue"
        for rel, text in {
            "tasks/active/a.md": task_md("a"),
            "memory/people.md": "# People\n",
            "rules/x.md": "x\n",
            ".gitignore": "journal/reports/drafts/\n__pycache__/\n",
        }.items():
            path = self.repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("init", "-q")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "seed")

        self._old_env = {k: os.environ.get(k) for k in ("ALFRED_DATA_ROOT", "ALFRED_STATE_ROOT")}
        os.environ["ALFRED_DATA_ROOT"] = str(self.repo)
        os.environ["ALFRED_STATE_ROOT"] = str(self.queue)
        importlib.reload(state)  # picks up the new REPO_ROOT

        state.tidy()  # bring the generated indexes current before any test runs
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "tidy baseline")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True,
                              env=clean_env()).stdout

    def write(self, rel: str, text: str) -> None:
        path = self.repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def claim(self, kind: str, job: int | None = None) -> int:
        """Enqueue and claim one request of `kind`, annotated with an int job id."""
        job = new_job_id() if job is None else job
        Q.enqueue(kind, {})
        req = Q.claim(kind)
        assert req is not None
        Q.annotate(req, job=job)
        return job

    def usage_rows(self) -> list[dict]:
        path = self.queue / "runs" / "usage.jsonl"
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def close(self) -> None:
        for k, v in self._old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        importlib.reload(state)
        shutil.rmtree(self.dir, ignore_errors=True)


class FinishJob(unittest.TestCase):
    def setUp(self) -> None:
        self.box = Box()

    def tearDown(self) -> None:
        self.box.close()

    def test_commits_changed_data_and_releases_the_lease(self):
        b = self.box
        job = b.claim("ask")
        b.write("tasks/active/a.md", task_md("a", "a2"))
        b.write("tasks/active/new.md", task_md("new", "new"))
        b.write("rules/x.md", "owner edit\n")  # outside the swept dirs: must stay dirty

        ok = jobs.finish_job(job, 0, None, "[loop] ask: moved a")
        self.assertTrue(ok)
        self.assertEqual(b.git("log", "-1", "--format=%s").strip(), "[loop] ask: moved a")
        shown = b.git("show", "--name-only", "--format=", "HEAD").split()
        self.assertIn("tasks/active/a.md", shown)
        self.assertIn("tasks/active/new.md", shown)
        self.assertIn("tasks/INDEX.md", shown)  # reindexed to include the new task
        self.assertNotIn("rules/x.md", shown)
        self.assertIn(" M rules/x.md", b.git("status", "--porcelain"))
        self.assertIsNone(Q.claimed(job))  # the lease is released

        events = sorted((b.repo / "journal" / "events").glob("*.jsonl"))
        self.assertTrue(events)
        event = json.loads(events[-1].read_text().splitlines()[-1])
        self.assertEqual((event["actor"], event["kind"], event["target"]), ("loop", "ask", str(job)))

    def test_explicit_paths_commit_only_those(self):
        b = self.box
        b.write("tasks/active/a.md", task_md("a", "a2"))
        b.write("memory/people.md", "p2\n")
        job = b.claim("notes")
        ok = jobs.finish_job(job, 0, ["tasks/active/a.md"], "[loop] notes: job moved a")
        self.assertTrue(ok)
        self.assertIn("[loop] notes: job moved a", b.git("log", "-1", "--format=%s"))
        shown = b.git("show", "--name-only", "--format=", "HEAD").split()
        self.assertIn("tasks/active/a.md", shown)
        self.assertNotIn("memory/people.md", shown)
        self.assertIn(" M memory/people.md", b.git("status", "--porcelain"))

    def test_staged_unrelated_file_stays_out_of_the_commit(self):
        b = self.box
        b.write("memory/people.md", "p2\n")
        b.git("add", "memory/people.md")
        b.write("tasks/active/a.md", task_md("a", "a2"))
        job = b.claim("ask")
        jobs.finish_job(job, 0, ["tasks/active/a.md"], "[loop] ask: job moved a")
        shown = b.git("show", "--name-only", "--format=", "HEAD").split()
        self.assertNotIn("memory/people.md", shown)

    def test_staged_rename_commits_both_paths(self):
        """`git mv` stages the deletion; the old path is gone from disk and the index."""
        b = self.box
        b.git("mv", "tasks/active/a.md", "tasks/active/b.md")
        result = jobs.commit_paths(["tasks/active/a.md", "tasks/active/b.md"], "[loop] move a")
        self.assertEqual(result, "committed")
        self.assertEqual(b.git("log", "-1", "--format=%s").strip(), "[loop] move a")
        shown = b.git("show", "--name-status", "--format=", "HEAD", "--no-renames").split()
        self.assertIn("tasks/active/a.md", shown)
        self.assertIn("tasks/active/b.md", shown)
        self.assertEqual(b.git("status", "--porcelain").strip(), "")

    def test_nothing_changed_commits_nothing_but_releases(self):
        b = self.box
        job = b.claim("ask")
        before = b.git("rev-list", "--count", "HEAD")
        ok = jobs.finish_job(job, 0)
        self.assertTrue(ok)
        self.assertEqual(b.git("rev-list", "--count", "HEAD"), before)
        self.assertIsNone(Q.claimed(job))

    def test_gitignored_paths_are_skipped(self):
        b = self.box
        b.write("journal/reports/drafts/2026-11-01.md", "draft\n")
        job = b.claim("sweep")
        ok = jobs.finish_job(job, 0, ["journal/reports/drafts/2026-11-01.md"], "[loop] sweep: draft")
        self.assertTrue(ok)
        self.assertNotIn("drafts", b.git("ls-files"))

    def test_tidy_failure_keeps_lease_and_commits_nothing(self):
        b = self.box
        job = b.claim("ask")
        b.write("tasks/active/dup.md", task_md("a"))  # same id as a.md: duplicate-id invariant
        before = b.git("rev-list", "--count", "HEAD")
        with self.assertRaises(state.Abort):
            jobs.finish_job(job, 70)
        self.assertEqual(b.git("rev-list", "--count", "HEAD"), before)
        self.assertIsNotNone(Q.claimed(job))  # the lease is kept
        # jobs_agent.changed_paths (tidy) now runs and raises *before* jobs.py commits, and
        # jobs_agent.after_finish -- the only place record_kind_usage runs -- never gets
        # called, since finish_job never reaches it. So, unlike the old CLI, no cost is
        # recorded at all for a tidy failure, in either usage log.
        self.assertEqual(jobs_agent.usage_by_kind(days=7), {})
        self.assertEqual(b.usage_rows(), [])

    def test_tokens_are_recorded_for_the_job(self):
        b = self.box
        job = b.claim("ask")
        ok = jobs.finish_job(job, 200)
        self.assertTrue(ok)
        rows = b.usage_rows()
        self.assertEqual([(r["job"], r["tokens"]) for r in rows], [(job, 200)])
        by_kind = jobs_agent.usage_by_kind(days=7)
        self.assertEqual(by_kind["ask"], {"jobs": 1, "tokens": 200})

    def test_no_tokens_adds_no_usage_cost(self):
        b = self.box
        job = b.claim("ask")
        jobs.finish_job(job, 0)
        totals = jobs.usage()
        self.assertEqual(totals["today"], 0)
        self.assertEqual(totals["week"], 0)

    def test_sweep_advances_good_sources_and_state(self):
        b = self.box
        job = b.claim("sweep")
        (b.queue / "runs").mkdir(parents=True, exist_ok=True)
        (b.queue / "runs" / "digest.json").write_text(json.dumps(
            {"sources": {"github": {"ok": True}, "jira": {"ok": False}, "claude": {"ok": True}}}))
        ok = jobs.finish_job(job, 10)
        self.assertTrue(ok)
        marks = json.loads((b.queue / "watermarks.json").read_text())
        self.assertEqual(sorted(marks), ["claude", "github"])
        st = json.loads((b.queue / "state.json").read_text())
        self.assertTrue(st["last_sweep"])
        self.assertEqual(marks["github"], st["last_sweep"])
        self.assertIn("next_sweep", st)

    def test_sweep_without_a_fresh_digest_moves_no_watermark(self):
        b = self.box
        job = b.claim("sweep")
        ok = jobs.finish_job(job, 0)
        self.assertTrue(ok)
        self.assertFalse((b.queue / "watermarks.json").exists())
        self.assertTrue(json.loads((b.queue / "state.json").read_text())["last_sweep"])


class WaiterLine(unittest.TestCase):
    """The waiter's line is {kind, job, routine}: `_claim_with_job` (via `claimer()`) must
    stamp every kind with the routine that owns it, matching Herald's jobs_agent.py shape."""

    def setUp(self) -> None:
        self.box = Box()

    def tearDown(self) -> None:
        self.box.close()

    def test_every_waiter_kind_names_its_routine(self):
        for kind, routine in jobs_agent.ROUTINE.items():
            with self.subTest(kind=kind):
                Q.enqueue(kind, {})
                with jobs_agent.claimer() as next_job:
                    line = next_job()
                assert line is not None
                self.assertEqual(line["kind"], kind)
                self.assertEqual(line["routine"], routine)
                self.assertIn("job", line)

    def test_routine_covers_every_waiter_kind(self):
        self.assertEqual(set(jobs_agent.ROUTINE), set(jobs_agent.WAITER_KINDS))


class Usage(unittest.TestCase):
    def setUp(self) -> None:
        self.box = Box()

    def tearDown(self) -> None:
        self.box.close()

    def test_empty(self):
        self.assertEqual(jobs_agent.usage_by_kind(days=7), {})

    def test_last_seven_days_per_kind(self):
        old = (dt.datetime.now().astimezone() - dt.timedelta(days=10)).isoformat(timespec="seconds")
        path = paths.runs_dir() / "usage_by_kind.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"job": 0, "kind": "sweep", "tokens": 999, "ts": old}) + "\nnot json\n")
        jobs_agent.record_kind_usage(1, "sweep", 100)
        jobs_agent.record_kind_usage(2, "sweep", 300)
        jobs_agent.record_kind_usage(3, "ask", 50)
        out = jobs_agent.usage_by_kind(days=7)
        self.assertEqual(out, {"sweep": {"jobs": 2, "tokens": 400}, "ask": {"jobs": 1, "tokens": 50}})


if __name__ == "__main__":
    unittest.main()
