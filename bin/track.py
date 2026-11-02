#!/usr/bin/env python3
"""The mechanical half of rules/tracking.md. No model, no writes.

    python3 bin/track.py --digest FILE            # JSON report on stdout
    python3 bin/track.py --digest FILE --summary  # one line per finding

FILE is the digest `collectors.py --out` wrote. The open PRs and issues come
from it, so a sweep asks GitHub and Jira for them once. This file only looks
up the state of the refs on active tasks. Matching refs to tasks is exact work,
so it lives in code, and the loop session acts on what this reports.

It reports five lists:

    closable        every pr:/jira: ref on the task is merged, closed or Done
    partly_done     some refs are finished and some are not
    backlogged      a jira: ref moved to Backlog (archive vs close is the owner's call)
    untracked_prs   the owner's open PRs (author / assignee / review requested)
                    that no task mentions, active, done or archived
    untracked_jira  the owner's open, non-Backlog issues that no task mentions

A task "mentions" a ref when its pr:/jira: field or its body names it, so a
task tracking several PRs in its description still counts.
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import alfred_rules as R  # noqa: E402
import collectors as C  # noqa: E402

REPO_ROOT = C.REPO_ROOT

_PR_REF = re.compile(r"(?:(?P<owner>[\w.-]+)/)?(?P<repo>[\w.-]+)#(?P<num>\d+)")
_PR_URL = re.compile(r"github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/pull/(?P<num>\d+)")
_JIRA = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")

PR_DONE = {"MERGED", "CLOSED"}


@functools.lru_cache(maxsize=1)
def default_owner() -> str:
    """The GitHub org a bare `repo#123` belongs to: `connectors.github.org`.

    Empty when config.yaml has no org. A bare ref then can't be resolved, so
    pr_keys() leaves it out. Only `owner/repo#123` refs and URLs count.
    """
    return str(C.connector("github").get("org") or "").strip()


def as_list(value: Any) -> list[str]:
    if value in (None, "", []):
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if v]
    return [part.strip() for part in re.split(r"[,\s]+", str(value)) if part.strip()]


def pr_keys(text: str) -> set[str]:
    """Every PR a piece of text names, as 'owner/repo#123'."""
    found = set()
    default = default_owner()
    for match in _PR_URL.finditer(text):
        found.add(f"{match['owner']}/{match['repo']}#{match['num']}")
    for match in _PR_REF.finditer(text):
        owner = match["owner"] or default
        if owner:
            found.add(f"{owner}/{match['repo']}#{match['num']}")
    return found


def jira_keys(text: str) -> set[str]:
    return set(_JIRA.findall(text))


def all_task_files() -> list[Path]:
    paths = []
    for sub in ("active", "done", "archived"):
        paths += R.iter_task_files(REPO_ROOT / "tasks" / sub)
    return paths


def pr_state(key: str) -> dict[str, Any]:
    owner_repo, _, number = key.partition("#")
    ok, out, err = C.run(["gh", "pr", "view", number, "--repo", owner_repo,
                          "--json", "state,mergedAt,closedAt,title,url"], timeout=60)
    if not ok:
        return {"ref": key, "state": "UNKNOWN", "error": err[:200]}
    data = json.loads(out or "{}")
    return {"ref": key, "state": data.get("state"), "title": data.get("title"),
            "url": data.get("url"), "when": data.get("mergedAt") or data.get("closedAt")}


def jira_state(key: str) -> dict[str, Any]:
    ok, out, err = C.run(["acli", "jira", "workitem", "view", key, "--json"], timeout=60)
    if not ok:
        return {"ref": key, "state": "UNKNOWN", "error": err[:200]}
    try:
        data = json.loads(out or "{}")
    except json.JSONDecodeError as exc:
        return {"ref": key, "state": "UNKNOWN", "error": str(exc)}
    fields = data.get("fields") if isinstance(data.get("fields"), dict) else data
    status = fields.get("status") or {}
    name = C._flat(status)
    category = ""
    if isinstance(status, dict):
        category = C._flat(status.get("statusCategory"))
    state = "DONE" if category.lower() == "done" else (
        "BACKLOG" if name.lower() == "backlog" else "OPEN")
    return {"ref": key, "state": state, "status": name,
            "title": C._flat(fields.get("summary"))}


def report(digest: dict[str, Any] | None = None) -> dict[str, Any]:
    """Classify active tasks by their refs, and find untracked PRs and issues.

    The untracked lists come from `digest`, the output of collectors.py. A
    source missing from it, or one that failed there, is an error.
    """
    now = dt.datetime.now().astimezone()
    cfg = C.config()
    digest = digest or {}
    # A switched-off connector is skipped. Its refs are not checked, and it
    # reports no error.
    github_on = C.source_enabled("github", cfg)
    jira_on = C.source_enabled("jira", cfg)
    out: dict[str, Any] = {"generated": now.isoformat(timespec="seconds"),
                           "digest": digest.get("generated"),
                           "closable": [], "partly_done": [], "backlogged": [],
                           "untracked_prs": [], "untracked_jira": [], "errors": [],
                           "sources": {}}

    mentioned_prs: set[str] = set()
    mentioned_jira: set[str] = set()
    for path in all_task_files():
        try:
            text = path.read_text()
        except OSError:
            continue
        mentioned_prs |= pr_keys(text)
        mentioned_jira |= jira_keys(text)

    pr_cache: dict[str, dict] = {}
    jira_cache: dict[str, dict] = {}
    for task in R.load_active(REPO_ROOT):
        if str(task.get("status") or "active") != "active":
            continue
        prs = sorted({k for ref in as_list(task.get("pr")) for k in pr_keys(ref)}
                     if github_on else ())
        jiras = sorted({k for ref in as_list(task.get("jira")) for k in jira_keys(ref)}
                       if jira_on else ())
        if not prs and not jiras:
            continue
        states = []
        for key in prs:
            pr_cache.setdefault(key, pr_state(key))
            states.append(pr_cache[key])
        for key in jiras:
            jira_cache.setdefault(key, jira_state(key))
            states.append(jira_cache[key])
        unknown = [s for s in states if s["state"] == "UNKNOWN"]
        for s in unknown:
            out["errors"].append(f"{task.id}: {s['ref']}: {s.get('error')}")
        if unknown:
            continue
        finished = [s for s in states if s["state"] in PR_DONE | {"DONE"}]
        backlog = [s for s in states if s["state"] == "BACKLOG"]
        entry = {"task": task.id, "title": task.title[:120], "refs": states}
        if backlog:
            out["backlogged"].append(entry)
        elif len(finished) == len(states):
            out["closable"].append(entry)
        elif finished:
            out["partly_done"].append(entry)

    sources = digest.get("sources") or {}
    for name, enabled in (("github", github_on), ("jira", jira_on)):
        if not enabled:
            continue
        result = sources.get(name)
        if result is None:
            out["errors"].append(f"{name}: not in the digest, so untracked items were not checked")
            out["sources"][name] = False
            continue
        if not result.get("ok"):
            out["errors"].append(f"{name}: {result.get('errors')}")
        out["sources"][name] = bool(result.get("ok"))
        if name == "github":
            out["untracked_prs"] = [pr for pr in result.get("open_prs") or []
                                    if f"{pr['repo']}#{pr['number']}" not in mentioned_prs]
        else:
            out["untracked_jira"] = [issue for issue in result.get("issues") or []
                                     if issue.get("key") and issue["key"] not in mentioned_jira]

    return out


def summary(data: dict[str, Any]) -> str:
    lines = []
    for entry in data["closable"]:
        refs = ", ".join(f"{s['ref']} {s['state'].lower()}" for s in entry["refs"])
        lines.append(f"close      {entry['task']}  ({refs})")
    for entry in data["backlogged"]:
        lines.append(f"backlogged {entry['task']}")
    for entry in data["partly_done"]:
        done = sum(1 for s in entry["refs"] if s["state"] in PR_DONE | {"DONE"})
        lines.append(f"partly     {entry['task']}  ({done}/{len(entry['refs'])} refs finished)")
    for pr in data["untracked_prs"]:
        lines.append(f"new PR     {pr['repo']}#{pr['number']}  {pr.get('author')}  "
                     f"{','.join(pr.get('roles') or [])}  {str(pr.get('title'))[:70]}")
    for issue in data["untracked_jira"]:
        lines.append(f"new issue  {issue['key']}  {issue.get('status')}  {str(issue.get('summary'))[:70]}")
    for error in data["errors"]:
        lines.append(f"ERROR      {error}")
    return "\n".join(lines) or "nothing to do"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--digest", required=True, metavar="FILE",
                        help="the digest collectors.py --out wrote")
    parser.add_argument("--summary", action="store_true", help="human-readable lines")
    args = parser.parse_args()
    data = report(json.loads(Path(args.digest).read_text()))
    print(summary(data) if args.summary else json.dumps(data, indent=1, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
