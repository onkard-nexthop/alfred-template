"""Tests for the website's store and render modules.

Each case runs in a subprocess against a throwaway data root and queue root, so
nothing here reads or writes the live repo or ~/.local/state/alfred.

    bin/alfred test            # runs these with the rest
    cd service && uv run pytest tests/test_service.py
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from support import check

REPO = Path(__file__).resolve().parent.parent
BIN = REPO / "bin"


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
