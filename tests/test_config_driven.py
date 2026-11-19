#!/usr/bin/env python3
"""Tests for the config-driven parts: the loop schedule and connector switches.

Each case points `alfred.collectors`/`alfred.state` at a throwaway data root and
queue root (via env vars plus the module-level `REPO_ROOT`/`TRANSCRIPTS` caches
those two modules take at import time) and calls them in-process. No case makes
a network call: `collectors.run` and the per-source `collect_*` functions are
stubbed to fail loudly if anything reaches them.

    bin/alfred test            # runs these with the rest
    cd service && uv run pytest ../tests/test_config_driven.py
"""

from __future__ import annotations

import datetime as dt
import json
import shutil
import tempfile
from pathlib import Path

from support import check

from alfred import collectors, commands
from alfred import rules as R
from alfred import state


class Box:
    """An empty data root with a config.yaml, plus an empty queue root."""

    def __init__(self, config: str = ""):
        self.dir = Path(tempfile.mkdtemp(prefix="alfred-cfg-test-"))
        self.data = self.dir / "data"
        self.queue = self.dir / "queue"
        self.transcripts = self.dir / "no-transcripts"
        (self.data / "tasks" / "active").mkdir(parents=True)
        self.queue.mkdir()
        if config:
            (self.data / "config.yaml").write_text(config)

    def point(self, monkeypatch) -> None:
        """Point alfred's modules at this box.

        `collectors.REPO_ROOT`/`TRANSCRIPTS` and `state.REPO_ROOT` are captured at
        import time, so env vars alone don't move them between boxes in the same
        test process. Patch both the env (for the paths.* calls that read it fresh)
        and the cached module attributes.
        """
        monkeypatch.setenv("ALFRED_DATA_ROOT", str(self.data))
        monkeypatch.setenv("ALFRED_STATE_ROOT", str(self.queue))
        monkeypatch.setenv("ALFRED_TRANSCRIPTS", str(self.transcripts))
        monkeypatch.setattr(collectors, "REPO_ROOT", self.data)
        monkeypatch.setattr(collectors, "TRANSCRIPTS", self.transcripts)
        monkeypatch.setattr(state, "REPO_ROOT", self.data)

    def queue_files(self) -> list[str]:
        return sorted(str(p.relative_to(self.queue)) for p in self.queue.rglob("*") if p.is_file())

    def close(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


def _boom(label: str):
    def f(*a, **k):
        raise SystemExit(f"{label} called: {a!r}")
    return f


def naive(iso: str) -> str:
    """The local wall-clock part of an ISO time, so tests don't depend on TZ."""
    return dt.datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M %a")


def _next_sweep(capsys, *args: str) -> tuple[str, int, str]:
    rc = commands.cmd_next_sweep(list(args))
    out = capsys.readouterr()
    return out.out.strip(), rc, out.err


# --------------------------------------------------------------------------

def test_next_sweep(monkeypatch, capsys):
    print("\n[next-sweep]")
    capsys.readouterr()  # drain the header above: _next_sweep reads stdout itself
    box = Box()
    box.point(monkeypatch)
    try:
        # 2026-10-09 is a Friday.
        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * * *", "--from", "2026-10-09T09:00:00")
        check("daily rolls to tomorrow 08:03", naive(got) == "2026-10-10 08:03 Sat", got + err)
        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * * *", "--from", "2026-10-09T08:02:59")
        check("daily fires later the same day", naive(got) == "2026-10-09 08:03 Fri", got)
        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * * *", "--from", "2026-10-09T08:03:00")
        check("a fire at exactly --from is already past", naive(got) == "2026-10-10 08:03 Sat", got)

        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * * 1-5", "--from", "2026-10-09T09:00:00")
        check("weekdays: Friday after 08:03 rolls to Monday", naive(got) == "2026-10-12 08:03 Mon", got)
        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * * 1-5", "--from", "2026-10-11T07:00:00")
        check("weekdays: Sunday rolls to Monday", naive(got) == "2026-10-12 08:03 Mon", got)
        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * * 1,3,5", "--from", "2026-10-09T09:00:00")
        check("day-of-week list", naive(got) == "2026-10-12 08:03 Mon", got)
        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * * 7", "--from", "2026-10-09T09:00:00")
        check("7 means Sunday", naive(got) == "2026-10-11 08:03 Sun", got)

        got, rc, err = _next_sweep(capsys, "--cron", "7 */4 * * *", "--from", "2026-10-09T09:00:00")
        check("every 4 hours: next slot today", naive(got) == "2026-10-09 12:07 Fri", got)
        got, rc, err = _next_sweep(capsys, "--cron", "7 */4 * * *", "--from", "2026-10-09T23:30:00")
        check("every 4 hours: wraps past midnight", naive(got) == "2026-10-10 00:07 Sat", got)

        check("output carries a UTC offset", got[-6] in "+-" and got[-3] == ":", got)

        got, rc, err = _next_sweep(capsys, "--cron", "3 8 * *")
        check("a 4-field cron is rejected", rc == 2 and not got, err)
        got, rc, err = _next_sweep(capsys, "--cron", "60 8 * * *")
        check("an out-of-range minute is rejected", rc == 2 and not got, err)

        check("next-sweep leaves the queue root untouched", box.queue_files() == [],
              str(box.queue_files()))
    finally:
        box.close()


def test_next_sweep_from_config(monkeypatch, capsys):
    print("\n[next-sweep from config.yaml]")
    capsys.readouterr()  # drain the header above: _next_sweep reads stdout itself
    box = Box('loop:\n  enabled: true\n  sweep_cron: "15 6 * * 1-5"\n')
    box.point(monkeypatch)
    try:
        got, rc, err = _next_sweep(capsys, "--from", "2026-10-09T09:00:00")
        check("reads loop.sweep_cron", naive(got) == "2026-10-12 06:15 Mon", got + err)
    finally:
        box.close()

    box = Box("owner:\n  name: Someone\n")
    box.point(monkeypatch)
    try:
        got, rc, err = _next_sweep(capsys, "--from", "2026-10-09T09:00:00")
        check("a missing loop block means daily 08:03", naive(got) == "2026-10-10 08:03 Sat", got)
    finally:
        box.close()

    box = Box('loop:\n  enabled: false\n  sweep_cron: "3 8 * * *"\n')
    box.point(monkeypatch)
    try:
        got, rc, err = _next_sweep(capsys, "--from", "2026-10-09T09:00:00")
        check("loop off prints nothing and exits 0", got == "" and rc == 0, repr(got) + err)
    finally:
        box.close()


DISABLED_ALL = """
connectors:
  github:
    enabled: false
    login: someone
    org: example-org
  jira:
    enabled: false
  claude:
    enabled: false
"""


def test_collectors_switches(monkeypatch, capsys):
    print("\n[collectors: connector switches]")
    box = Box(DISABLED_ALL)
    box.point(monkeypatch)
    try:
        monkeypatch.setattr(collectors, "run", _boom("network call attempted"))
        monkeypatch.setattr(collectors, "collect_github", _boom("collect_github"))
        monkeypatch.setattr(collectors, "collect_jira", _boom("collect_jira"))
        monkeypatch.setattr(collectors, "collect_claude", _boom("collect_claude"))

        try:
            d = collectors.collect(["github", "jira", "claude"])
            ok, detail = True, ""
        except SystemExit as exc:
            d, ok, detail = {}, False, str(exc)
        check("all-disabled run makes no attempt", ok, detail)
        check("disabled sources have no result entry", d.get("sources") == {}, str(d))
        check("disabled sources are listed", d.get("disabled") == ["github", "jira", "claude"],
              str(d))
        check("disabled sources get no window", d.get("window") == {}, str(d))
        check("no watermark and no freshness written", box.queue_files() == [],
              str(box.queue_files()))

        rc = collectors.main(["--summary"])
        out = capsys.readouterr().out
        check("CLI --summary marks them off", rc == 0
              and out.count("disabled in config.yaml") == 3, out)
        check("CLI writes no freshness", not (box.queue / "state.json").exists() or
              "freshness" not in json.loads((box.queue / "state.json").read_text()),
              str(box.queue_files()))
    finally:
        box.close()

    # Jira off, the transcripts on: the enabled source runs and records freshness.
    box = Box("connectors:\n  jira:\n    enabled: false\n  claude:\n    enabled: true\n")
    box.point(monkeypatch)
    try:
        monkeypatch.setattr(collectors, "run", _boom("network call attempted"))
        monkeypatch.setattr(collectors, "collect_jira", _boom("jira called"))
        monkeypatch.setattr(collectors, "collect_claude",
                            lambda since: {"ok": True, "errors": [], "sessions": [],
                                          "counts": {"sessions": 0}})
        try:
            d = collectors.collect(["jira", "claude"])
            ok, detail = True, ""
        except SystemExit as exc:
            d, ok, detail = {}, False, str(exc)
        check("jira disabled is skipped without an attempt", ok, detail)
        check("only claude ran", sorted(d.get("sources") or {}) == ["claude"], str(d))
        check("jira listed as disabled", d.get("disabled") == ["jira"], str(d))
        marks = sorted(state.watermarks())
        check("no watermark moved", marks == [], str(marks))
        fresh = (state.read_state() or {}).get("freshness") or {}
        check("claude's freshness recorded with counts",
              (fresh.get("claude") or {}).get("status") == "ok"
              and (fresh.get("claude") or {}).get("counts") == {"sessions": 0}, str(fresh))
        check("no freshness for jira", "jira" not in fresh, str(fresh))
    finally:
        box.close()

    # Claude off, Jira on.
    box = Box("connectors:\n  jira:\n    enabled: true\n  claude:\n    enabled: false\n")
    box.point(monkeypatch)
    try:
        monkeypatch.setattr(collectors, "run", _boom("network call attempted"))
        monkeypatch.setattr(collectors, "collect_claude", _boom("claude called"))
        monkeypatch.setattr(collectors, "collect_jira",
                            lambda: {"ok": False, "errors": ["acli failed"], "issues": [],
                                    "counts": {"issues": 0}})
        try:
            d = collectors.collect(["jira", "claude"])
            collectors.write_refs(d)
            ok, detail = True, ""
        except SystemExit as exc:
            d, ok, detail = {}, False, str(exc)
        check("claude disabled is skipped without an attempt", ok, detail)
        check("claude listed as disabled, jira ran",
              sorted(d.get("sources") or {}) == ["jira"] and d.get("disabled") == ["claude"],
              str(d))
        jira = (state.read_state().get("freshness") or {}).get("jira") or {}
        check("a failed source records its error",
              jira.get("status") == "error" and jira.get("error") == "acli failed"
              and not jira.get("last_ok"), str(jira))
        check("a failed source writes no watermark and no refs",
              "watermarks.json" not in box.queue_files() and "refs.json" not in box.queue_files(),
              str(box.queue_files()))
    finally:
        box.close()

    # No connectors block at all: claude defaults on, github and jira off.
    box = Box("owner:\n  name: Someone\n")
    box.point(monkeypatch)
    try:
        monkeypatch.setattr(collectors, "run", _boom("network call attempted"))
        result = (collectors.source_enabled("claude"), collectors.source_enabled("github"),
                  collectors.source_enabled("jira"))
        check("missing keys: claude on, github and jira off",
              result == (True, False, False), str(result))
    finally:
        box.close()


def _task(root: Path, tid: str, pr: str = "null", jira: str = "null") -> None:
    lines = ["---", f"id: {tid}", "kind: task", "project: infrastructure", "status: active",
             "priority: null", "deadline: null",
             "created: '2026-09-01'", "updated: '2026-09-01'", "completed: null",
             f"jira: {jira}", f"pr: {pr}", "tags: []", "---", "", tid, "", "## Log", ""]
    (root / "tasks" / "active" / f"{tid}.md").write_text("\n".join(lines))


def test_day_digest(monkeypatch, capsys):
    print("\n[collectors --day: the activity digest]")
    box = Box("owner:\n  timezone: UTC\nconnectors:\n  github:\n    enabled: false\n")
    box.point(monkeypatch)
    try:
        project = box.transcripts / "-home-someone-repo"
        project.mkdir(parents=True)

        def rec(kind, ts, content=None, **extra):
            row = {"type": kind, "timestamp": ts, "cwd": "/nowhere", **extra}
            if content is not None:
                row["message"] = {"content": content}
            return json.dumps(row)

        long_prompt = "word " * 200
        lines = [
            json.dumps({"type": "ai-title", "aiTitle": "Sample session"}),
            rec("user", "2026-10-06T23:00:00Z", "the day before"),
            rec("user", "2026-10-07T09:00:00Z", "fix the login bug"),
            rec("user", "2026-10-07T09:01:00Z", "fix the login bug"),
            rec("user", "2026-10-07T09:02:00Z", "<task-notification>noise</task-notification>"),
            rec("user", "2026-10-07T09:03:00Z", "Stop hook feedback: noise"),
            rec("user", "2026-10-07T09:04:00Z", long_prompt),
            rec("assistant", "2026-10-07T09:05:00Z",
                [{"type": "text", "text": "Opened https://github.com/acme/app/pull/12"},
                 {"type": "tool_use", "name": "Bash"}]),
            rec("pr-link", "2026-10-07T09:06:00Z", prRepository="acme/web", prNumber=7),
            rec("user", "2026-10-08T00:30:00Z", "the day after"),
        ]
        (project / "abcdef12-0000.jsonl").write_text("\n".join(lines) + "\n")
        out_path = box.dir / "digest.json"
        rc = collectors.main(["--day", "2026-10-07", "--out", str(out_path)])
        captured = capsys.readouterr()
        check("--day exits 0", rc == 0, captured.out + captured.err)
        digest = json.loads(out_path.read_text()) if out_path.is_file() else {}
        sessions = digest.get("claude_sessions") or []
        check("one session", len(sessions) == 1, str(digest)[:300])
        session = sessions[0] if sessions else {}
        prompts = session.get("prompts") or []
        check("keeps the title", session.get("title") == "Sample session", str(session)[:300])
        check("drops noise and other days, dedupes",
              len(prompts) == 2 and prompts[0] == "fix the login bug", str(prompts))
        check("clips a long prompt", len(prompts) == 2 and len(prompts[1]) <= 300
              and prompts[1].endswith("…"), str(prompts)[-80:])
        check("finds PRs in text and pr-link records",
              session.get("prs") == ["acme/app#12", "acme/web#7"], str(session.get("prs")))
        check("keeps narration", session.get("narration") == [
            "Opened https://github.com/acme/app/pull/12"], str(session.get("narration")))
        check("no GitHub events while GitHub is off", digest.get("github_events") == [],
              str(digest.get("github_events")))
        check("writes nothing to the queue", box.queue_files() == [], str(box.queue_files()))
    finally:
        box.close()


def test_generated_indexes():
    print("\n[generated indexes: repo and owner from the repo handed in]")
    named = Box("owner:\n  name: Pat Placeholder\n")
    blank = Box()
    try:
        for box in (named, blank):
            tasks = box.data / "tasks"
            (tasks / "OPEN-QUESTIONS.md").write_text("# Q\n\n- [ ] one\n- [ ] two\n")
            (tasks / "active" / "t1.md").write_text(
                "---\nid: t1\nstatus: active\nproject: p\ndeprioritized: true\n---\n\nT one.\n")
            (box.data / "memory" / "people").mkdir(parents=True)

        def render(repo: Path) -> str:
            index = R.build_index(R.load_active(repo), dt.date(2026, 1, 5), {}, repo=repo)
            people = R.build_people_index(repo)
            return index + "\n" + people

        out = render(named.data)
        check("open questions are counted in the repo handed in",
              "## Open questions (2)" in out, out[-400:])
        check("deprioritized heading names owner.name",
              "per Pat Placeholder" in out, out[-400:])
        check("no changelog note when the repo has no changelog",
              "INDEX-CHANGELOG" not in out, out[:200])
        out = render(blank.data)
        check("no owner.name falls back to 'the owner'",
              "per the owner" in out and "answer from the owner" in out, out[-400:])
    finally:
        named.close()
        blank.close()
