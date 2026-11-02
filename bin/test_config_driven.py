#!/usr/bin/env python3
"""Tests for the config-driven parts: the loop schedule and connector switches.

Each case runs in a subprocess against a throwaway data root and queue root,
so nothing here reads or writes the live repo or ~/.local/state/alfred. No case
makes a network call. The fetchers and `run` are stubbed to fail loudly if
anything reaches them.

    bin/test_config_driven.py           # run them all
    bin/test_config_driven.py -v        # show each assertion
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BIN = Path(__file__).resolve().parent
REPO = BIN.parent

PASS, FAIL = [], []


def check(name: str, condition: bool, detail: str = "") -> None:
    (PASS if condition else FAIL).append(name)
    mark = "ok  " if condition else "FAIL"
    if not condition or "-v" in sys.argv:
        print(f"  {mark} {name}" + (f"  — {detail}" if detail and not condition else ""))


class Box:
    """An empty data root with a config.yaml, plus an empty queue root."""

    def __init__(self, config: str = ""):
        self.dir = Path(tempfile.mkdtemp(prefix="alfred-cfg-test-"))
        self.data = self.dir / "data"
        self.queue = self.dir / "queue"
        (self.data / "tasks" / "active").mkdir(parents=True)
        self.queue.mkdir()
        if config:
            (self.data / "config.yaml").write_text(config)

    def env(self) -> dict:
        return {**os.environ,
                "ALFRED_DATA_ROOT": str(self.data),
                "ALFRED_STATE_ROOT": str(self.queue),
                "ALFRED_TRANSCRIPTS": str(self.dir / "no-transcripts")}

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, *args], env=self.env(), cwd=str(self.dir),
                              capture_output=True, text=True, timeout=60)

    def py(self, code: str) -> subprocess.CompletedProcess:
        prelude = f"import sys;sys.path.insert(0,{str(BIN)!r});sys.path.insert(0,{str(REPO)!r})\n"
        return self.run("-c", prelude + code)

    def queue_files(self) -> list[str]:
        return sorted(str(p.relative_to(self.queue)) for p in self.queue.rglob("*") if p.is_file())

    def close(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)


# Stubs that turn any outbound attempt into a visible failure.
NO_NETWORK = r'''
import collectors as C
def _boom(*a, **k):
    raise SystemExit("network call attempted: %r" % (a,))
C.run = _boom
'''


def naive(iso: str) -> str:
    """The local wall-clock part of an ISO time, so tests don't depend on TZ."""
    return dt.datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M %a")


def next_sweep(box: Box, *args: str) -> tuple[str, subprocess.CompletedProcess]:
    out = box.run(str(BIN / "alfred_queue.py"), "next-sweep", *args)
    return out.stdout.strip(), out


# --------------------------------------------------------------------------

def test_next_sweep():
    print("\n[next-sweep]")
    box = Box()
    try:
        # 2026-10-09 is a Friday.
        got, out = next_sweep(box, "--cron", "3 8 * * *", "--from", "2026-10-09T09:00:00")
        check("daily rolls to tomorrow 08:03", naive(got) == "2026-10-10 08:03 Sat",
              got + out.stderr)
        got, _ = next_sweep(box, "--cron", "3 8 * * *", "--from", "2026-10-09T08:02:59")
        check("daily fires later the same day", naive(got) == "2026-10-09 08:03 Fri", got)
        got, _ = next_sweep(box, "--cron", "3 8 * * *", "--from", "2026-10-09T08:03:00")
        check("a fire at exactly --from is already past", naive(got) == "2026-10-10 08:03 Sat", got)

        got, _ = next_sweep(box, "--cron", "3 8 * * 1-5", "--from", "2026-10-09T09:00:00")
        check("weekdays: Friday after 08:03 rolls to Monday", naive(got) == "2026-10-12 08:03 Mon", got)
        got, _ = next_sweep(box, "--cron", "3 8 * * 1-5", "--from", "2026-10-11T07:00:00")
        check("weekdays: Sunday rolls to Monday", naive(got) == "2026-10-12 08:03 Mon", got)
        got, _ = next_sweep(box, "--cron", "3 8 * * 1,3,5", "--from", "2026-10-09T09:00:00")
        check("day-of-week list", naive(got) == "2026-10-12 08:03 Mon", got)
        got, _ = next_sweep(box, "--cron", "3 8 * * 7", "--from", "2026-10-09T09:00:00")
        check("7 means Sunday", naive(got) == "2026-10-11 08:03 Sun", got)

        got, _ = next_sweep(box, "--cron", "7 */4 * * *", "--from", "2026-10-09T09:00:00")
        check("every 4 hours: next slot today", naive(got) == "2026-10-09 12:07 Fri", got)
        got, _ = next_sweep(box, "--cron", "7 */4 * * *", "--from", "2026-10-09T23:30:00")
        check("every 4 hours: wraps past midnight", naive(got) == "2026-10-10 00:07 Sat", got)

        check("output carries a UTC offset", got[-6] in "+-" and got[-3] == ":", got)

        got, out = next_sweep(box, "--cron", "3 8 * *")
        check("a 4-field cron is rejected", out.returncode == 2 and not got, out.stderr)
        got, out = next_sweep(box, "--cron", "60 8 * * *")
        check("an out-of-range minute is rejected", out.returncode == 2 and not got, out.stderr)

        check("next-sweep leaves the queue root untouched", box.queue_files() == [],
              str(box.queue_files()))
    finally:
        box.close()


def test_next_sweep_from_config():
    print("\n[next-sweep from config.yaml]")
    box = Box('loop:\n  enabled: true\n  sweep_cron: "15 6 * * 1-5"\n')
    try:
        got, out = next_sweep(box, "--from", "2026-10-09T09:00:00")
        check("reads loop.sweep_cron", naive(got) == "2026-10-12 06:15 Mon", got + out.stderr)
    finally:
        box.close()

    box = Box("owner:\n  name: Someone\n")
    try:
        got, _ = next_sweep(box, "--from", "2026-10-09T09:00:00")
        check("a missing loop block means daily 08:03", naive(got) == "2026-10-10 08:03 Sat", got)
    finally:
        box.close()

    box = Box('loop:\n  enabled: false\n  sweep_cron: "3 8 * * *"\n')
    try:
        got, out = next_sweep(box, "--from", "2026-10-09T09:00:00")
        check("loop off prints nothing and exits 0", got == "" and out.returncode == 0,
              repr(got) + out.stderr)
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


def test_collectors_switches():
    print("\n[collectors: connector switches]")
    box = Box(DISABLED_ALL)
    try:
        code = NO_NETWORK + r'''
import json
for name in ("collect_github", "collect_jira", "collect_claude"):
    setattr(C, name, lambda *a, _n=name, **k: (_ for _ in ()).throw(SystemExit(_n + " called")))
d = C.collect(["github", "jira", "claude"])
print(json.dumps({"sources": d["sources"], "disabled": d["disabled"], "window": d["window"]}))
'''
        out = box.py(code)
        got = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
        check("all-disabled run makes no attempt", out.returncode == 0, out.stderr[-300:])
        check("disabled sources have no result entry", got.get("sources") == {}, str(got))
        check("disabled sources are listed", got.get("disabled") == ["github", "jira", "claude"],
              str(got))
        check("disabled sources get no window", got.get("window") == {}, str(got))
        check("no watermark and no freshness written", box.queue_files() == [],
              str(box.queue_files()))

        out = box.run(str(BIN / "collectors.py"), "--summary")
        check("CLI --summary marks them off", out.returncode == 0
              and out.stdout.count("disabled in config.yaml") == 3, out.stdout + out.stderr[-300:])
        check("CLI writes no freshness", not (box.queue / "state.json").exists() or
              "freshness" not in json.loads((box.queue / "state.json").read_text()),
              str(box.queue_files()))
    finally:
        box.close()

    # Jira off, the transcripts on: the enabled source runs and records freshness.
    box = Box("connectors:\n  jira:\n    enabled: false\n  claude:\n    enabled: true\n")
    try:
        code = NO_NETWORK + r'''
import json
C.collect_jira = lambda *a, **k: (_ for _ in ()).throw(SystemExit("jira called"))
C.collect_claude = lambda since: {"ok": True, "errors": [], "sessions": [], "counts": {"sessions": 0}}
d = C.collect(["jira", "claude"])
import alfred_queue as Q
print(json.dumps({"sources": sorted(d["sources"]), "disabled": d["disabled"],
                  "marks": sorted(Q.watermarks()), "state": Q.state()}))
'''
        out = box.py(code)
        got = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
        check("jira disabled is skipped without an attempt", out.returncode == 0, out.stderr[-300:])
        check("only claude ran", got.get("sources") == ["claude"], str(got))
        check("jira listed as disabled", got.get("disabled") == ["jira"], str(got))
        check("no watermark moved", got.get("marks") == [], str(got))
        fresh = (got.get("state") or {}).get("freshness") or {}
        check("claude's freshness recorded with counts",
              (fresh.get("claude") or {}).get("status") == "ok"
              and (fresh.get("claude") or {}).get("counts") == {"sessions": 0}, str(got))
        check("no freshness for jira", "jira" not in fresh, str(got))
    finally:
        box.close()

    # Claude off, Jira on.
    box = Box("connectors:\n  jira:\n    enabled: true\n  claude:\n    enabled: false\n")
    try:
        code = NO_NETWORK + r'''
import json
C.collect_claude = lambda *a, **k: (_ for _ in ()).throw(SystemExit("claude called"))
C.collect_jira = lambda: {"ok": False, "errors": ["acli failed"], "issues": [], "counts": {"issues": 0}}
d = C.collect(["jira", "claude"])
C.write_refs(d)
import alfred_queue as Q
print(json.dumps({"sources": sorted(d["sources"]), "disabled": d["disabled"],
                  "jira": (Q.state().get("freshness") or {}).get("jira")}))
'''
        out = box.py(code)
        got = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
        check("claude disabled is skipped without an attempt", out.returncode == 0,
              out.stderr[-300:])
        check("claude listed as disabled, jira ran",
              got.get("sources") == ["jira"] and got.get("disabled") == ["claude"], str(got))
        jira = got.get("jira") or {}
        check("a failed source records its error",
              jira.get("status") == "error" and jira.get("error") == "acli failed"
              and not jira.get("last_ok"), str(got))
        check("a failed source writes no watermark and no refs",
              "watermarks.json" not in box.queue_files() and "refs.json" not in box.queue_files(),
              str(box.queue_files()))
    finally:
        box.close()

    # No connectors block at all: claude defaults on, github and jira off.
    box = Box("owner:\n  name: Someone\n")
    try:
        out = box.py(NO_NETWORK + r'''
print(C.source_enabled("claude"), C.source_enabled("github"), C.source_enabled("jira"))
''')
        check("missing keys: claude on, github and jira off",
              out.stdout.strip() == "True False False", out.stdout + out.stderr[-300:])
    finally:
        box.close()


def _task(root: Path, tid: str, pr: str = "null", jira: str = "null") -> None:
    lines = ["---", f"id: {tid}", "kind: task", "project: infrastructure", "status: active",
             "priority: null", "deadline: null",
             "created: '2026-09-01'", "updated: '2026-09-01'", "completed: null",
             f"jira: {jira}", f"pr: {pr}", "tags: []", "---", "", tid, "", "## Log", ""]
    (root / "tasks" / "active" / f"{tid}.md").write_text("\n".join(lines))


def test_day_digest():
    print("\n[collectors --day: the activity digest]")
    box = Box("owner:\n  timezone: UTC\nconnectors:\n  github:\n    enabled: false\n")
    try:
        project = box.dir / "no-transcripts" / "-home-someone-repo"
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
        out = box.run(str(BIN / "collectors.py"), "--day", "2026-10-07", "--out", str(out_path))
        check("--day exits 0", out.returncode == 0, out.stdout + out.stderr[-300:])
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


def test_track_without_org():
    print("\n[track.py: org from config]")
    box = Box("connectors:\n  github:\n    enabled: true\n  jira:\n    enabled: true\n")
    try:
        out = box.py(NO_NETWORK + r'''
import json, track
print(json.dumps(sorted(track.pr_keys("see app#5 and https://github.com/acme/web/pull/7 and acme/api#9"))))
''')
        keys = json.loads(out.stdout.strip() or "null")
        check("no org: bare repo#N is skipped, full refs kept",
              keys == ["acme/api#9", "acme/web#7"], str(keys) + out.stderr[-300:])
    finally:
        box.close()

    box = Box("connectors:\n  github:\n    enabled: true\n    org: example-org\n")
    try:
        out = box.py(NO_NETWORK + r'''
import json, track
print(json.dumps(sorted(track.pr_keys("see app#5"))))
''')
        check("org set: bare repo#N gets it", out.stdout.strip() == '["example-org/app#5"]',
              out.stdout + out.stderr[-300:])
    finally:
        box.close()

    # Both connectors off: refs on tasks are not checked and nothing is searched.
    box = Box("connectors:\n  github:\n    enabled: false\n    org: example-org\n"
              "  jira:\n    enabled: false\n")
    try:
        _task(box.data, "t-pr", pr='"example-org/app#1"')
        _task(box.data, "t-jira", jira="PROJ-1")
        out = box.py(NO_NETWORK + r'''
import json, track
track.pr_state = lambda k: (_ for _ in ()).throw(SystemExit("pr_state called"))
track.jira_state = lambda k: (_ for _ in ()).throw(SystemExit("jira_state called"))
d = track.report()
print(json.dumps({k: d[k] for k in ("closable", "partly_done", "backlogged", "untracked_prs",
                                     "untracked_jira", "errors", "sources")}))
''')
        got = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
        check("disabled connectors: no lookups at all", out.returncode == 0, out.stderr[-300:])
        check("disabled connectors: no errors, nothing reported",
              got and not any(got[k] for k in got), str(got))
    finally:
        box.close()


def test_service_fallbacks():
    print("\n[service: fallbacks with no org]")
    box = Box("owner:\n  name: Someone\n")
    try:
        out = box.py(r'''
import json
from service.app import store, render
cfg = store._link_config()
print(json.dumps({
    "cfg": cfg,
    "bare": store._resolve_ref("pr", "app#12"),
    "full": store._resolve_ref("pr", "acme/app#12"),
    "jira": store._resolve_ref("jira", "PROJ-7"),
    "html": store.to_html("see app#12 and PROJ-7"),
}))
''')
        got = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
        check("store imports with no org configured", out.returncode == 0, out.stderr[-400:])
        cfg = got.get("cfg") or {}
        check("link config falls back to empty", cfg.get("github_org") == ""
              and cfg.get("jira_base") == "" and not cfg.get("github_repos"), str(cfg))
        check("bare repo#N gets no link without an org",
              (got.get("bare") or {}).get("url") == "", str(got.get("bare")))
        check("owner/repo#N still links",
              (got.get("full") or {}).get("url") == "https://github.com/acme/app/pull/12",
              str(got.get("full")))
        check("Jira key gets no link without a base_url",
              (got.get("jira") or {}).get("url") == "", str(got.get("jira")))
        check("autolink leaves plain text alone", "<a" not in (got.get("html") or "<a"),
              str(got.get("html")))
    finally:
        box.close()

    box = Box("connectors:\n  github:\n    org: example-org\n    repos: [app]\n"
              "  jira:\n    base_url: https://your-org.atlassian.net\n    project_keys: [PROJ]\n")
    try:
        out = box.py(r'''
import json
from service.app import store
print(json.dumps({"bare": store._resolve_ref("pr", "app#12"),
                  "html": store.to_html("see app#12 and PROJ-7")}))
''')
        got = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
        check("org set: bare repo#N links into it",
              (got.get("bare") or {}).get("url") == "https://github.com/example-org/app/pull/12",
              str(got) + out.stderr[-300:])
        html = got.get("html") or ""
        check("org set: autolink links both refs",
              "example-org/app/pull/12" in html and "your-org.atlassian.net/browse/PROJ-7" in html,
              html)
    finally:
        box.close()


def test_service_staleness():
    print("\n[service: freshness bar follows loop.sweep_cron]")
    box = Box()
    try:
        out = box.py(r'''
import datetime as dt
from service.app import store
fri = dt.datetime.fromisoformat("2026-10-09T08:03:00").astimezone()
print(store._stale_after(fri, "3 8 * * 1-5").strftime("%Y-%m-%d %H:%M"))
print(store._stale_after(fri, "3 8 * * *").strftime("%Y-%m-%d %H:%M"))
''')
        lines = out.stdout.split()
        got = [" ".join(lines[i:i + 2]) for i in range(0, len(lines), 2)]
        check("weekdays: stays green over the weekend",
              got[:1] == ["2026-10-13 08:33"], str(got) + out.stderr[-300:])
        check("daily: amber after two missed fires", got[1:2] == ["2026-10-11 08:33"], str(got))
    finally:
        box.close()


def test_service_initialized():
    print("\n[service: initialized flag follows the host marker]")
    box = Box("owner:\n  name: Someone\n")
    code = r'''
from service.app import store
print(store.stats()["initialized"])
'''
    try:
        out = box.py(code)
        check("no marker: not initialized", out.stdout.strip() == "False",
              out.stdout + out.stderr[-300:])
        (box.data / ".alfred-initialized").write_text("template_version: 1\n")
        out = box.py(code)
        check("the template's old root marker does not count", out.stdout.strip() == "False",
              out.stdout + out.stderr[-300:])
        (box.data / ".claude").mkdir()
        (box.data / ".claude" / "alfred-host-initialized").write_text(
            "template_version: 2\ninitialized: 2026-10-09\n")
        out = box.py(code)
        check("host marker: initialized", out.stdout.strip() == "True",
              out.stdout + out.stderr[-300:])
    finally:
        box.close()


def test_service_markdown():
    print("\n[service: titles and lists render the way they are written]")
    box = Box()
    try:
        out = box.py(r'''
import json
from service.app import render
print(json.dumps({
    "title": render.strip_markdown("[PROJ-1: [area] Fix it](https://example.com/PROJ-1) now"),
    "list": render.to_html("Summary:\n- one\n- two"),
    "code": render.to_html("```\ntext\n- not a list\n```"),
}))
''')
        got = json.loads(out.stdout.strip().splitlines()[-1]) if out.returncode == 0 else {}
        check("a link title with brackets inside shows its text",
              got.get("title") == "PROJ-1: [area] Fix it now", str(got) + out.stderr[-300:])
        check("a list right under a paragraph is a list",
              "<ul>" in (got.get("list") or "") and "<li>one</li>" in (got.get("list") or ""),
              str(got.get("list")))
        check("fenced code keeps its dashes", "<ul>" not in (got.get("code") or "<ul>"),
              str(got.get("code")))
    finally:
        box.close()


def test_log_origin():
    print("\n[service: each Log line says who wrote it]")
    box = Box("owner:\n  name: Someone\n")
    task = box.data / "tasks" / "active" / "t1.md"
    task.write_text(
        "---\nid: t1\nstatus: active\nproject: p\n---\n\nT one.\n\n## Log\n"
        "- 2026-10-09 12:01: website: deadline=2026-10-20\n"
        "- 2026-10-09 11:58: from the owner's note: priority 1 and focus today\n"
        "- 2026-10-09 11:58: This is the priority right now. I need a plan\n"
        "  for this today.\n"
        "- 2026-10-09 08:40: a sweep added this\n"
        "- 2026-10-01: written in a session\n")
    events = box.data / "journal" / "events"
    events.mkdir(parents=True)
    (events / "2026-10.jsonl").write_text(
        '{"ts": "2026-10-09T11:58:14-07:00", "actor": "web", "kind": "task.note", "target": "t1", '
        '"summary": "This is the priority right now. I need a plan for this today."}\n'
        '{"ts": "2026-10-09T11:58:38-07:00", "actor": "loop", "kind": "notes", "target": "t1", '
        '"summary": "priority 1 per the owner note"}\n'
        '{"ts": "2026-10-09T08:40:30-07:00", "actor": "web", "kind": "task.note", "target": "other", '
        '"summary": "a sweep added this"}\n')
    code = r'''
import json
from service.app import store
t = store.get_task("t1")
print(json.dumps([e["origin"] for e in store.log_with_origin(t)]))
'''
    try:
        out = box.py(code)
        got = out.stdout.strip().splitlines()[-1] if out.stdout.strip() else ""
        want = '["you", "alfred", "you", "alfred", "session"]'
        check("a website field edit is the owner's", got.startswith('["you"'), got + out.stderr[-300:])
        check("a note review in the same minute as the note is Alfred's",
              got[:len('["you", "alfred"')] == '["you", "alfred"', got)
        check("the website note itself is the owner's, across a wrapped line",
              got == want or got.split(", ")[2:3] == ['"you"'], got)
        check("a matching note on another task does not count", got == want, got)
        check("a bare-date line is a session's", got.endswith('"session"]'), got)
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
        code = r'''
import datetime as dt, os
from pathlib import Path
import alfred_rules as R
repo = Path(os.environ["ALFRED_DATA_ROOT"])
print(R.build_index(R.load_active(repo), dt.date(2026, 1, 5), {}, repo=repo))
print(R.build_people_index(repo))
'''
        out = named.py(code).stdout
        check("open questions are counted in the repo handed in",
              "## Open questions (2)" in out, out[-400:])
        check("deprioritized heading names owner.name",
              "per Pat Placeholder" in out, out[-400:])
        check("no changelog note when the repo has no changelog",
              "INDEX-CHANGELOG" not in out, out[:200])
        out = blank.py(code).stdout
        check("no owner.name falls back to 'the owner'",
              "per the owner" in out and "answer from the owner" in out, out[-400:])
    finally:
        named.close()
        blank.close()


def main() -> int:
    for test in (test_next_sweep, test_next_sweep_from_config, test_collectors_switches,
                 test_day_digest, test_track_without_org, test_service_fallbacks,
                 test_service_staleness,
                 test_service_initialized, test_service_markdown, test_generated_indexes,
                 test_log_origin):
        try:
            test()
        except Exception as exc:  # noqa: BLE001
            check(f"{test.__name__} raised", False, f"{type(exc).__name__}: {exc}")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    for name in FAIL:
        print(f"  FAIL {name}")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
