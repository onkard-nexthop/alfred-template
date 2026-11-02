#!/usr/bin/env python3
"""Gather activity from every source that doesn't need a model.

GitHub, Jira and the Claude transcripts are collected here in plain Python and
handed to the sweep as a finished digest. Slack, Gmail and Calendar are
MCP-only, so the sweep reads those itself.

Each run records every source it ran in state.json's freshness: its counts, or
its error. It caches PR and Jira titles in refs.json for the website. It never
moves a watermark. `alfred_queue.py advance-watermark` does that, after the
sweep's commit lands. A source whose auth has expired returns nothing, which
looks the same as a quiet one, so a window is only closed once it is known to
have been read.

    bin/collectors.py                       # digest to stdout
    bin/collectors.py --out FILE --summary  # digest to a file, one line per source
    bin/collectors.py --source github       # just one (repeatable)
    bin/collectors.py --since 48            # override the lookback, in hours
    bin/collectors.py --day 2026-10-07      # one day's activity digest, written to
                                            # journal/activity/2026-10-07.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import alfred_queue as Q  # noqa: E402
import alfred_rules as R  # noqa: E402

REPO_ROOT = Path(os.environ.get("ALFRED_DATA_ROOT", str(R.REPO_ROOT)))
TRANSCRIPTS = Path(os.environ.get("ALFRED_TRANSCRIPTS",
                                 str(Path.home() / ".claude" / "projects")))

# With no watermark, look back a day. With one, never further than a week: a
# loop that was off for a weekend still reads the whole gap.
DEFAULT_LOOKBACK_HOURS = 24
MAX_LOOKBACK_HOURS = 7 * 24

SOURCES = ("github", "jira", "claude")


def config() -> dict[str, Any]:
    return R.load_config(REPO_ROOT)


# Whether a source runs when its `connectors.<name>.enabled` key is missing.
# GitHub and Jira need a login and an org before they can work, so they stay
# off until config.yaml turns them on. The transcripts are local files.
ENABLED_BY_DEFAULT = {"github": False, "jira": False, "claude": True}


def connector(name: str, cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """`connectors.<name>` from config.yaml, or {} when it is missing."""
    block = ((cfg if cfg is not None else config()).get("connectors") or {}).get(name)
    return block if isinstance(block, dict) else {}


def source_enabled(name: str, cfg: dict[str, Any] | None = None) -> bool:
    """A disabled source is never fetched and never recorded as failed."""
    value = connector(name, cfg).get("enabled", ENABLED_BY_DEFAULT.get(name, False))
    return value is not False and value is not None


def run(cmd: list[str], timeout: int = 120) -> tuple[bool, str, str]:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, "", f"timed out after {timeout}s"
    except FileNotFoundError:
        return False, "", f"{cmd[0]} not installed"
    return result.returncode == 0, result.stdout, result.stderr.strip()


def since_for(source: str, override_hours: int | None) -> dt.datetime:
    """Window start for one source: its watermark, clamped to MAX_LOOKBACK."""
    now = dt.datetime.now().astimezone()
    if override_hours:
        return now - dt.timedelta(hours=override_hours)
    floor = now - dt.timedelta(hours=MAX_LOOKBACK_HOURS)
    mark = Q.watermarks().get(source)
    if mark:
        try:
            parsed = dt.datetime.fromisoformat(mark)
            if parsed.tzinfo is None:
                parsed = parsed.astimezone()
            return max(parsed, floor)
        except ValueError:
            pass
    return now - dt.timedelta(hours=DEFAULT_LOOKBACK_HOURS)


def _parse_ts(value: str) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


# --------------------------------------------------------------------------
# GitHub
# --------------------------------------------------------------------------

def collect_github(since: dt.datetime, login: str, org: str = "") -> dict[str, Any]:
    """Open PRs plus recent events.

    Three separate searches, because GitHub has no OR between qualifiers.
    """
    prs: dict[tuple[str, int], dict[str, Any]] = {}
    errors = []
    fields = "repository,number,title,url,updatedAt,isDraft,author"

    for qualifier in ("--author=@me", "--assignee=@me", "--review-requested=@me"):
        ok, out, err = run(["gh", "search", "prs", qualifier, "--state=open",
                            "--limit", "60", "--json", fields])
        if not ok:
            errors.append(f"{qualifier}: {err[:160]}")
            continue
        try:
            rows = json.loads(out or "[]")
        except json.JSONDecodeError as exc:
            errors.append(f"{qualifier}: unparseable ({exc})")
            continue
        for row in rows:
            repo = ((row.get("repository") or {}).get("nameWithOwner")
                    or (row.get("repository") or {}).get("name") or "?")
            key = (repo, int(row.get("number") or 0))
            record = prs.setdefault(key, {
                "repo": repo,
                "number": row.get("number"),
                "title": row.get("title"),
                "url": row.get("url"),
                "updated": row.get("updatedAt"),
                "draft": row.get("isDraft"),
                "author": (row.get("author") or {}).get("login"),
                "roles": [],
            })
            record["roles"].append(qualifier.split("=")[0].lstrip("-"))

    events: list[dict[str, Any]] = []
    if login:
        events, error = github_events(login, since)
        if error:
            errors.append(f"events: {error}")

    # An empty result is not proof of a quiet window. A token that is not
    # SSO-authorized for the org gets an empty list from `gh search` with no
    # error, while direct API calls 403 loudly. So when everything is empty,
    # prove the token can still see the org.
    if not errors and not prs and not events:
        reachable, why = _github_reachable(org)
        if not reachable:
            errors.append(why)

    # A partial result is still a failure: this window was not fully observed.
    return {
        "ok": not errors,
        "errors": errors,
        "open_prs": sorted(prs.values(), key=lambda r: (r["repo"], r["number"] or 0)),
        "events": events[:120],
        "counts": {"open_prs": len(prs), "events": len(events)},
    }


def github_events(login: str, since: dt.datetime,
                  until: dt.datetime | None = None) -> tuple[list[dict[str, Any]], str]:
    """The owner's GitHub events in [since, until). Returns (events, error)."""
    ok, out, err = run(["gh", "api", f"/users/{login}/events", "--paginate"], timeout=180)
    if not ok:
        return [], err[:160]
    try:
        raw = json.loads(out or "[]")
    except json.JSONDecodeError as exc:
        return [], f"unparseable ({exc})"
    events = []
    for event in raw:
        when = event.get("created_at") or ""
        stamp = _parse_ts(when)
        if stamp is None or stamp < since or (until is not None and stamp >= until):
            continue
        events.append({
            "type": event.get("type"),
            "repo": (event.get("repo") or {}).get("name"),
            "at": when,
            "ref": _event_ref(event),
        })
    return events, ""


def _github_reachable(org: str) -> tuple[bool, str]:
    """Can this token see the private org at all?

    Returns (ok, reason). The reason is shown on the website, so it names the
    fix as well as the symptom.
    """
    if not org:
        return True, ""
    # A query string, never `-f per_page=1`. `-f` sets a body field, which makes
    # gh send a POST, and on this path a POST creates a repository.
    ok, _, err = run(["gh", "api", f"/orgs/{org}/repos?per_page=1",
                      "--jq", "length"], timeout=60)
    if ok:
        return True, ""
    blob = err.lower()
    if "saml" in blob or "sso" in blob or "single sign-on" in blob:
        return False, (
            f"token is not SSO-authorized for {org}, so searches return empty "
            f"instead of failing. Authorize it at "
            f"https://github.com/settings/tokens (SSO column), or run "
            f"`gh auth login --web`."
        )
    if "403" in blob or "401" in blob or "scope" in blob:
        return False, f"token cannot read {org}: {err[:180]}"
    return True, ""


def _event_ref(event: dict[str, Any]) -> str:
    payload = event.get("payload") or {}
    for key in ("pull_request", "issue"):
        item = payload.get(key)
        if isinstance(item, dict) and item.get("number"):
            return f"#{item['number']}"
    if payload.get("ref"):
        return str(payload["ref"])
    return ""


# --------------------------------------------------------------------------
# Jira
# --------------------------------------------------------------------------

def collect_jira() -> dict[str, Any]:
    """The standing 'my issues' JQL from rules/tracking.md.

    A full listing of open issues, so it takes no window. The JQL alone
    excludes Backlog.
    """
    jql = ("(assignee = currentUser() OR (reporter = currentUser() AND assignee is EMPTY)) "
           "AND statusCategory != Done AND status != Backlog "
           "ORDER BY priority DESC, updated DESC")
    ok, out, err = run([
        "acli", "jira", "workitem", "search", "--jql", jql, "--paginate",
        "--fields", "key,summary,status,priority,issuetype,assignee,labels",
        "--json",
    ], timeout=180)
    if not ok:
        return {"ok": False, "errors": [err[:300] or "acli failed"], "issues": [],
                "counts": {"issues": 0}}
    try:
        payload = json.loads(out or "[]")
    except json.JSONDecodeError as exc:
        return {"ok": False, "errors": [f"unparseable: {exc}"], "issues": [],
                "counts": {"issues": 0}}

    rows = payload if isinstance(payload, list) else (payload.get("issues") or [])
    issues = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw = row.get("fields")
        fields = raw if isinstance(raw, dict) else row
        issues.append({
            "key": row.get("key") or fields.get("key"),
            "summary": _flat(fields.get("summary")),
            "status": _flat(fields.get("status")),
            "priority": _flat(fields.get("priority")),
            "type": _flat(fields.get("issuetype")),
        })
    return {"ok": True, "errors": [], "issues": issues, "counts": {"issues": len(issues)}}


def _flat(value: Any) -> str:
    if isinstance(value, dict):
        return str(value.get("name") or value.get("value") or value.get("displayName") or "")
    return "" if value is None else str(value)


# --------------------------------------------------------------------------
# Claude Code transcripts
# --------------------------------------------------------------------------
#
# Structural extraction over the JSONL, never a model read. A busy day is tens
# of MB of transcript. What matters is which repos were touched, what the owner
# asked for, what the session said it did, and which PRs came up.

_PR_RE = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")

# User records that are machinery: task notifications, hook feedback, agent
# hand-backs, slash-command wrappers, resumed-session summaries.
_NOISE = ("<", "Another Claude session sent a message", "Stop hook feedback",
          "This session is being continued", "[Image", "[Request interrupted",
          "Caveat:")

CLIP = 300          # characters per prompt or narration snippet
MAX_PROMPTS = 10    # per session
MAX_NARRATION = 3   # the last few things the session said, per session


def _clip(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= CLIP else text[:CLIP - 1] + "…"


def _is_prompt(text: str) -> bool:
    return bool(text) and not text.startswith(_NOISE)


def transcript_files(since: dt.datetime) -> list[Path]:
    """Top-level session files written to at or after `since`."""
    if not TRANSCRIPTS.is_dir():
        return []
    cutoff = since.timestamp()
    out = []
    for path in sorted(TRANSCRIPTS.glob("*/*.jsonl")):
        try:
            if path.stat().st_mtime >= cutoff:
                out.append(path)
        except OSError:
            continue
    return out


def read_session(path: Path, start: dt.datetime,
                 end: dt.datetime | None = None) -> dict[str, Any] | None:
    """One session's activity in [start, end). None when there was none."""
    prompts: list[str] = []
    narration: list[str] = []
    tools: dict[str, int] = {}
    prs: set[str] = set()
    title = cwd = branch = ""
    first = last = None

    with open(path, errors="replace") as handle:
        for line in handle:
            if len(line) > 400_000:  # a pasted blob; nothing structural to learn
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue
            kind = record.get("type")
            if kind == "ai-title":
                title = str(record.get("aiTitle") or title)
                continue
            when = _parse_ts(str(record.get("timestamp") or ""))
            if when is None or when < start or (end is not None and when >= end):
                continue
            if kind == "pr-link" and record.get("prRepository") and record.get("prNumber"):
                prs.add(f"{record['prRepository']}#{record['prNumber']}")
                continue
            if kind not in ("user", "assistant"):
                continue

            first = first or when
            last = when
            cwd = cwd or str(record.get("cwd") or "")
            branch = branch or str(record.get("gitBranch") or "")
            content = (record.get("message") or {}).get("content")
            if kind == "user":
                if isinstance(content, str) and _is_prompt(content.strip()):
                    clipped = _clip(content)
                    if clipped not in prompts:
                        prompts.append(clipped)
                continue
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    name = str(block.get("name") or "?")
                    tools[name] = tools.get(name, 0) + 1
                text = block.get("text")
                if block.get("type") == "text" and isinstance(text, str) and text.strip():
                    prs.update(f"{m.group(1)}#{m.group(2)}" for m in _PR_RE.finditer(text))
                    clipped = _clip(text)
                    if clipped in narration:
                        narration.remove(clipped)
                    narration.append(clipped)

    if first is None or not (prompts or narration):
        return None
    return {
        "session": path.stem[:8],
        "title": title,
        "cwd": cwd,
        "branch": branch,
        "start": first.astimezone(start.tzinfo).isoformat(timespec="seconds"),
        "end": last.astimezone(start.tzinfo).isoformat(timespec="seconds") if last else None,
        "num_prompts": len(prompts),
        "prompts": prompts[:MAX_PROMPTS],
        "narration": narration[-MAX_NARRATION:],
        "tools": dict(sorted(tools.items(), key=lambda kv: -kv[1])[:5]),
        "prs": sorted(prs)[:20],
    }


def read_sessions(start: dt.datetime, end: dt.datetime | None = None
                  ) -> tuple[list[dict[str, Any]], list[str]]:
    sessions, errors = [], []
    for path in transcript_files(start):
        try:
            session = read_session(path, start, end)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{path.name}: {type(exc).__name__}")
            continue
        if session:
            sessions.append(session)
    sessions.sort(key=lambda s: s["start"])
    return sessions, errors


def collect_claude(since: dt.datetime) -> dict[str, Any]:
    if not TRANSCRIPTS.is_dir():
        return {"ok": False, "errors": [f"no transcripts at {TRANSCRIPTS}"],
                "sessions": [], "counts": {"sessions": 0}}
    sessions, errors = read_sessions(since)
    return {"ok": True, "errors": errors, "sessions": sessions,
            "counts": {"sessions": len(sessions)}}


# --------------------------------------------------------------------------
# the sweep's digest
# --------------------------------------------------------------------------

def collect(sources: list[str], override_hours: int | None = None) -> dict[str, Any]:
    """Run each enabled source and record its freshness. Moves no watermark."""
    cfg = config()
    gh_cfg = connector("github", cfg)
    login = str(gh_cfg.get("login") or "")
    org = str(gh_cfg.get("org") or "")

    now = dt.datetime.now().astimezone()
    digest: dict[str, Any] = {
        "generated": now.isoformat(timespec="seconds"),
        "window": {},
        "sources": {},
        # Switched off in config.yaml: no fetch, no entry under "sources" and no
        # freshness.
        "disabled": [],
    }

    for source in sources:
        if source in SOURCES and not source_enabled(source, cfg):
            digest["disabled"].append(source)
            continue
        since = since_for(source, override_hours)
        digest["window"][source] = since.isoformat(timespec="seconds")
        if source == "github":
            result = collect_github(since, login, org)
        elif source == "jira":
            result = collect_jira()
        elif source == "claude":
            result = collect_claude(since)
        else:
            result = {"ok": False, "errors": [f"unknown source {source}"], "counts": {}}
        digest["sources"][source] = result
        Q.set_freshness(source, bool(result.get("ok")),
                        "; ".join(result.get("errors") or [])[:300],
                        result.get("counts") or {})

    return digest


def write_refs(digest: dict[str, Any]) -> int:
    """Cache PR and Jira titles in refs.json for the website's hover previews.

    The website holds no credentials, and a browser can't fetch these either:
    Jira sends no CORS headers, and GitHub's API ignores a session cookie. The
    sweep already fetched them, so it leaves a copy on the queue volume.

    Only a source that succeeded replaces its kind of entry. A failed fetch,
    or a run that skipped GitHub or Jira, keeps the titles already cached.
    """
    sources = digest.get("sources") or {}
    github = sources.get("github") or {}
    jira = sources.get("jira") or {}
    replace = {kind for kind, result in (("pr", github), ("jira", jira)) if result.get("ok")}
    if not replace:
        return 0

    path = Q.root() / "refs.json"
    try:
        old = json.loads(path.read_text()).get("refs") or {}
    except (OSError, ValueError, AttributeError):
        old = {}
    refs = {key: entry for key, entry in old.items()
            if isinstance(entry, dict) and entry.get("kind") not in replace}

    if "pr" in replace:
        for pr in github.get("open_prs") or []:
            repo = str(pr.get("repo") or "")
            short = repo.split("/")[-1]
            number = pr.get("number")
            if not short or not number:
                continue
            refs[f"{short}#{number}"] = {
                "kind": "pr",
                "title": str(pr.get("title") or "")[:200],
                "meta": ", ".join(x for x in (
                    "draft" if pr.get("draft") else "open",
                    f"by {pr.get('author')}" if pr.get("author") else "",
                ) if x),
                "url": pr.get("url") or f"https://github.com/{repo}/pull/{number}",
            }
    if "jira" in replace:
        for issue in jira.get("issues") or []:
            key = str(issue.get("key") or "")
            if not key:
                continue
            refs[key] = {
                "kind": "jira",
                "title": str(issue.get("summary") or "")[:200],
                "meta": ", ".join(x for x in (issue.get("status"), issue.get("priority"),
                                              issue.get("type")) if x),
                "url": "",
            }

    payload = {"generated": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               "refs": refs}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=2, default=str) + "\n")
    os.replace(tmp, path)
    return len(refs)


# --------------------------------------------------------------------------
# one day's activity digest (journal/activity/YYYY-MM-DD.json)
# --------------------------------------------------------------------------

MAX_COMMITS = 20  # per repo; "count" keeps the full number


def _repo_root(cwd: str) -> Path | None:
    if not cwd:
        return None
    path = Path(cwd)
    for candidate in (path, *path.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def commits_by_owner(cwds: list[str], start: dt.datetime, end: dt.datetime
                     ) -> list[dict[str, Any]]:
    """The owner's commits in each repo the day's sessions touched.

    The owner is that repo's own `user.email`. Others' commits are left out,
    and so are Alfred's own `[auto]` and `[loop]` commits, which
    journal/events/ already records. A rebased copy of the same subject counts
    once.
    """
    out = []
    seen: set[Path] = set()
    for cwd in cwds:
        root = _repo_root(cwd)
        if root is None or root in seen:
            continue
        seen.add(root)
        ok, email, _ = run(["git", "-C", str(root), "config", "user.email"], timeout=10)
        if not ok or not email.strip():
            continue
        ok, log, _ = run(["git", "-C", str(root), "log", "--all", "--no-decorate",
                          f"--author={email.strip()}",
                          f"--since={start.isoformat()}", f"--until={end.isoformat()}",
                          "--format=%h %s"], timeout=30)
        commits: list[str] = []
        subjects: set[str] = set()
        for line in log.splitlines() if ok else []:
            subject = line.partition(" ")[2]
            if subject.startswith(("[auto]", "[loop]")):
                continue
            if line.strip() and subject not in subjects:
                subjects.add(subject)
                commits.append(_clip(line))
        if commits:
            out.append({"repo": str(root), "commits": commits[:MAX_COMMITS],
                        "count": len(commits)})
    return out


def day_digest(day: dt.date) -> dict[str, Any]:
    start = dt.datetime.combine(day, dt.time(), tzinfo=R.owner_tz(REPO_ROOT))
    end = start + dt.timedelta(days=1)
    sessions, _ = read_sessions(start, end)
    digest: dict[str, Any] = {
        "date": day.isoformat(),
        "claude_sessions": sessions,
        "git": commits_by_owner([s["cwd"] for s in sessions], start, end),
        "github_events": [],
    }
    cfg = config()
    login = str(connector("github", cfg).get("login") or "")
    if source_enabled("github", cfg) and login:
        events, _ = github_events(login, start, end)
        seen: set[tuple] = set()
        for event in events:
            key = (event["type"], event["repo"], event["ref"])
            if key not in seen:
                seen.add(key)
                digest["github_events"].append(event)
    return digest


# --------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", help="also write the digest here")
    parser.add_argument("--source", action="append", choices=SOURCES,
                        help="limit to one source (repeatable)")
    parser.add_argument("--since", type=int, metavar="HOURS",
                        help="override the lookback window")
    parser.add_argument("--summary", action="store_true",
                        help="print one line per source, and no JSON")
    parser.add_argument("--day", nargs="?", const="today", metavar="YYYY-MM-DD",
                        help="write one day's activity digest (default today) to "
                             "journal/activity/, or to --out")
    args = parser.parse_args()

    if args.day:
        day = R.today(REPO_ROOT) if args.day == "today" else dt.date.fromisoformat(args.day)
        digest = day_digest(day)
        path = Path(args.out) if args.out else (
            REPO_ROOT / "journal" / "activity" / f"{day}.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(digest, indent=1) + "\n")
        commits = sum(g["count"] for g in digest["git"])
        print(f"{len(digest['claude_sessions'])} Claude sessions, {commits} commits, "
              f"{len(digest['github_events'])} GitHub events. Wrote {path} "
              f"({path.stat().st_size // 1024} KB).")
        return 0

    Q.ensure()
    digest = collect(args.source or list(SOURCES), args.since)
    write_refs(digest)

    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(digest, indent=2, default=str) + "\n")
        print(f"wrote {path}", file=sys.stderr)

    if args.summary:
        for name, result in digest["sources"].items():
            state = "ok " if result.get("ok") else "FAIL"
            counts = ", ".join(f"{k}={v}" for k, v in (result.get("counts") or {}).items())
            errs = "; ".join(result.get("errors") or [])
            print(f"{state} {name:8} {counts}" + (f"  [{errs[:120]}]" if errs else ""))
        for name in digest["disabled"]:
            print(f"off  {name:8} disabled in config.yaml")
    else:
        json.dump(digest, sys.stdout, indent=2, default=str)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
