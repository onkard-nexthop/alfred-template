"""Filesystem access over the Alfred repo.

The repo is mounted read-only. Nothing here opens a file for writing, ever.

Results are cached per (path, mtime, parser), so an edit by Claude shows up on
the next request with no watcher and no restart.
"""
from __future__ import annotations

import dataclasses
import datetime as dt
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

from . import render

DATA_ROOT = Path(os.environ.get("ALFRED_DATA_ROOT", "/data"))

# The task rules and the intent format each have one implementation, shared with the
# applier, so the board and tasks/INDEX.md cannot disagree. `alfred` is importable at
# PYTHONPATH=/srv (the container) and from the repo root (host tests), no sys.path hack.
from alfred import cron as _cron
from alfred import jobs_agent as _jobs_agent
from alfred import owner as _owner
from alfred import paths as _paths
from alfred import queue as _Q
from alfred import rules as rules_mod
from alfred import state as _state


class _QueueCompat:
    """`queue_mod`'s old surface (`bin/alfred_queue.py`), kept so the many read sites below
    don't all need rewriting, now backed by `alfred/queue.py`'s request files plus
    `applier_agent`'s and `jobs_agent`'s own side files. `loop_state`/`lease` lose some
    fidelity (no more "waiting: <reason>" detail) since there is no `loop.json`/`busy.json`
    any more — a claimed job in `queue/claimed/` is the lease."""

    DEFAULT_SWEEP_CRON = _state.DEFAULT_SWEEP_CRON
    PROPOSALS = "proposals"
    next_fire = staticmethod(_cron.next_fire)
    loop_config = staticmethod(_state.loop_config)
    proposals = staticmethod(_state.proposals)
    failures = staticmethod(_state.failures)
    state = staticmethod(_state.read_state)
    recent_asks = staticmethod(_jobs_agent.recent_asks)
    ask_status = staticmethod(_jobs_agent.ask_status)
    write_ask = staticmethod(_jobs_agent.write_ask)

    @staticmethod
    def write_intent(*, op: str, target: dict | None = None, changes: dict | None = None,
                     note: str | None = None, base: dict | None = None, payload: dict | None = None,
                     origin: str = "web", bucket: str = "pending") -> str:
        """Compat for callers still using the old `write_intent(..., bucket=...)` shape
        (mainly tests). `bucket=PROPOSALS` goes to `applier_agent.propose`, anything else is a
        normal queued request."""
        if bucket == _QueueCompat.PROPOSALS:
            return _state.propose(op, target, changes, note, payload, base)
        return _Q.enqueue(op, {"target": target or {}, "changes": changes or {}, "note": note,
                               "base": base or {}, "payload": payload or {}}, origin=origin)

    @staticmethod
    def root() -> Path:
        return _paths.home()

    @staticmethod
    def pending() -> list[dict[str, Any]]:
        return [{"intent_id": r.id, "op": r.kind, "origin": r.origin, "ts": r.ts,
                "_path": str(r.path), **r.payload}
                for r in _Q.pending() if r.kind in _state.OPS]

    @staticmethod
    def loop_state() -> dict[str, Any]:
        hb = _owner.read_heartbeat()
        heartbeat = (dt.datetime.fromtimestamp(hb["ts"]).astimezone().isoformat(timespec="seconds")
                    if hb.get("ts") else None)
        return {"heartbeat": heartbeat, "waiting": None}

    @staticmethod
    def lease() -> dict[str, Any] | None:
        claimed = _Q.claimed_all(_jobs_agent.WAITER_KINDS)
        if not claimed:
            return None
        r = claimed[0]
        return {"job": r.kind, "since": dt.datetime.fromtimestamp(r.ts).astimezone().isoformat(timespec="seconds")}


queue_mod = _QueueCompat()

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_YEAR_RE = re.compile(r"^\d{4}$")
_MONTH_RE = re.compile(r"^\d{2}$")

# (path, mtime_ns, tag) -> parsed value
_cache: dict[tuple[str, int, str], Any] = {}

#: Set by the most recent parse failure, surfaced on /healthz.
last_parse_error: str | None = None


def _cached(path: Path, build, tag: str):
    """Parse `path` through `build`, memoized on the file's mtime.

    `tag` names the parser. The same file is read by more than one builder —
    a report is summarized for the listing and rendered in full for its own
    page — and they return different shapes, so the tag has to be part of the
    key. Leaving it out makes whichever caller runs second read the other
    one's value.
    """
    try:
        stat = path.stat()
    except OSError:
        return None
    key = (str(path), stat.st_mtime_ns, tag)
    if key not in _cache:
        if len(_cache) > 4096:
            _cache.clear()
        _cache[key] = build(path.read_text(errors="replace"))
    return _cache[key]


_memos: dict[str, tuple[Any, Any]] = {}


def _memo(tag: str, key: Any, build: Callable[[], Any]) -> Any:
    """`build()`, rebuilt only when `key` changes. For values read from many
    files, keyed on their mtimes."""
    hit = _memos.get(tag)
    if hit is None or hit[0] != key:
        hit = (key, build())
        _memos[tag] = hit
    return hit[1]


def _mtime(path: Path) -> int | None:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def _mtimes(root: Path, pattern: str) -> tuple:
    return tuple((p.name, _mtime(p)) for p in sorted(root.glob(pattern)))


#: The applier's frontmatter pattern, so both split a file the same way.
_FM_RE = rules_mod._FM_RE


class ParseError(Exception):
    """Raised when frontmatter is present but unreadable."""


def split_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Return (frontmatter, body). Missing frontmatter yields ({}, text).

    A malformed block raises ParseError, so the caller can flag the one broken
    item and keep rendering everything else.
    """
    match = _FM_RE.match(text)
    if not match:
        return {}, text
    try:
        data = yaml.safe_load(match.group(1))
    except yaml.YAMLError as exc:
        raise ParseError(str(exc).split("\n")[0]) from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ParseError("frontmatter is not a mapping")
    return data, text[match.end():]


# --------------------------------------------------------------------------
# config
# --------------------------------------------------------------------------

def config() -> dict[str, Any]:
    path = DATA_ROOT / "config.yaml"
    if not path.is_file():
        return {}

    def build(text: str) -> dict[str, Any]:
        try:
            return yaml.safe_load(text) or {}
        except yaml.YAMLError:
            return {}

    return _cached(path, build, "config") or {}


def _link_config() -> dict[str, Any]:
    connectors = config().get("connectors") or {}
    jira = connectors.get("jira") or {}
    github = connectors.get("github") or {}
    keys = jira.get("project_keys") or []
    return {
        "jira_base": str(jira.get("base_url") or ""),
        "jira_keys": tuple(str(k) for k in keys),
        "github_org": str(github.get("org") or ""),
        "github_repos": tuple(str(r) for r in (github.get("repos") or [])),
    }


def to_html(text: str) -> str:
    """Markdown, then autolinking. Every render goes through here."""
    return render.autolink(render.to_html(text), **_link_config())


def to_inline_html(text: str) -> str:
    """Same, for a fragment that sits inside a line of layout."""
    return render.autolink(render.to_inline_html(text), **_link_config())


def project_names() -> dict[str, str]:
    return _memo("names", _mtime(DATA_ROOT / "config.yaml"),
                 lambda: rules_mod.project_names(DATA_ROOT))


def project_order() -> dict[str, int]:
    """slug -> section position, from each project page's `order:` field."""
    return _memo("order", _mtimes(DATA_ROOT / "projects", "*.md"),
                 lambda: rules_mod.project_order(DATA_ROOT))


def _project_meta(text: str) -> dict[str, Any]:
    try:
        meta, _ = split_frontmatter(text)
    except ParseError:
        return {}
    return meta


def owner_name() -> str:
    """`owner.name`, or "the owner" when it is not set."""
    return _memo("owner", _mtime(DATA_ROOT / "config.yaml"),
                 lambda: rules_mod.owner_name(DATA_ROOT))


as_date = rules_mod.as_date


def today() -> dt.date:
    """Today in the owner's timezone. alfred_rules decides, so the website and the
    applier agree near midnight."""
    return rules_mod.today(DATA_ROOT)


# --------------------------------------------------------------------------
# tasks
# --------------------------------------------------------------------------

@dataclass
class Task:
    id: str
    path: Path
    meta: dict[str, Any] = field(default_factory=dict)
    body: str = ""
    error: str | None = None
    #: True when an intent for this task is queued and not yet applied. Never
    #: persisted — it describes the queue, not the file.
    pending: bool = False
    #: The applier's TaskFile for the same text. None when it did not parse.
    file: Any = None

    def get(self, name: str, default: Any = None) -> Any:
        """Frontmatter lookup, the interface alfred_rules expects of a task."""
        return self.meta.get(name, default)

    @property
    def title(self) -> str:
        """Readable plain text — safe in an attribute or inside a link."""
        return render.strip_markdown(render.title_of(self.body, fallback=self.id))

    @property
    def title_html(self) -> str:
        """The title with its links live. For a heading, never inside an <a>."""
        return to_inline_html(render.title_of(self.body, fallback=self.id))

    @property
    def project(self) -> str:
        return str(self.meta.get("project") or "")

    @property
    def status(self) -> str:
        return str(self.meta.get("status") or "active")

    @property
    def kind(self) -> str:
        return str(self.meta.get("kind") or "task")

    @property
    def priority(self) -> int | None:
        value = self.meta.get("priority")
        return value if isinstance(value, int) else None

    @property
    def refs(self) -> list[dict[str, str]]:
        """The `jira:` and `pr:` fields as links.

        These were rendered as a plain <span> for PRs and with a hardcoded Jira
        host for issues, so the one field on a task that says "here is the
        artifact this tracks" was not clickable — which is the opposite of what
        rules/style.md asks for.

        Four shapes appear in the data: a bare Jira key, `org/repo#123`,
        `repo#123`, and a full URL. A field can also hold several, comma
        separated — `"example-org/app#31211, example-org/app#31243,
        example-org/app#31267"` — which `rules/tracking.md` explicitly allows,
        since one task can cover the same change ported across branches. Those
        rendered as one unparseable blob in a plain span, so a task tracking
        three PRs had no working link at all.

        Parsed here rather than in a template.
        """
        out: list[dict[str, str]] = []
        for name in ("jira", "pr"):
            for part in _ref_parts(self.meta.get(name)):
                out.append(_resolve_ref(name, part))
        return out

    @property
    def project_order(self) -> int | None:
        """Soft position inside its own project group. Not a global rank."""
        value = self.meta.get("project_order")
        return value if isinstance(value, int) else None

    @property
    def deadline(self) -> dt.date | None:
        return as_date(self.meta.get("deadline"))

    @property
    def focus_today(self) -> dt.date | None:
        return as_date(self.meta.get("focus_today"))

    def is_focus(self, ref: dt.date) -> bool:
        return rules_mod.is_focus(self, ref)  # type: ignore[arg-type]  # Task duck-types TaskFile

    def is_overdue(self, ref: dt.date) -> bool:
        deadline = self.deadline
        return deadline is not None and deadline < ref

    @property
    def intro_raw(self) -> str:
        """The text above `## Log`, as written. What the description editor edits."""
        return self._split()[0].strip()

    @property
    def details_html(self) -> str:
        """The description without its first line, which is the title.

        The detail view shows the title as its heading, so rendering the whole
        intro printed it twice. The `**Learnings:** _(filled at EOD)_`
        placeholder is dropped too: it is a prompt for the end of the day,
        and on screen it read as content.
        """
        lines = self._split()[0].splitlines()
        for index, line in enumerate(lines):
            if line.strip():
                rest = lines[index + 1:]
                break
        else:
            rest = []
        text = "\n".join(l for l in rest
                         if l.strip() not in ("**Learnings:** _(filled at EOD)_",)).strip()
        return to_html(text) if text else ""

    @property
    def log_entries(self) -> list[dict[str, str]]:
        """The `## Log` as (stamp, text) pairs, newest first as written.

        Rendering the Log as prose buried the structure it already has. Entries
        written by automation carry a time; human ones keep the bare date, and
        that difference is the provenance signal rules/tasks.md describes — so
        it is worth showing rather than flattening.
        """
        out: list[dict[str, Any]] = []
        for raw in self._split()[1].split("\n"):
            line = raw.rstrip()
            if not line:
                continue
            if line.startswith("- "):
                body = line[2:]
                stamp, sep, rest = body.partition(": ")
                if sep and _STAMP_RE.match(stamp):
                    out.append({"stamp": stamp, "text": rest,
                                "auto": " " in stamp})
                else:
                    out.append({"stamp": "", "text": body, "auto": False})
            elif out:
                out[-1]["text"] += " " + line.strip()
        # Rendered last, once each entry's continuation lines are joined.
        # Returning raw text here dropped every link in the Log.
        for entry in out:
            entry["html"] = to_inline_html(entry["text"])
        return out

    def _split(self) -> tuple[str, str]:
        match = _LOG_RE.search(self.body)
        if not match:
            return self.body, ""
        return self.body[:match.start()], self.body[match.end():]


_LOG_RE = re.compile(r"^##+\s+Log\s*$", re.MULTILINE)
_STAMP_RE = re.compile(r"^\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?$")


def _ref_parts(value: Any) -> list[str]:
    """Every reference in a `jira:`/`pr:` field, whatever container it uses.

    Three containers appear in the data and all three are legitimate YAML:
    a single scalar, a comma-separated string, and a real list — one task
    carries seventeen Jira keys as a list. Stringifying a list and splitting on
    commas left brackets and quotes stuck to the labels, so every key in those
    three tasks rendered as an unclickable span.
    """
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        items = [str(v) for v in value]
    else:
        items = re.split(r"[,;]\s*|\s+and\s+", str(value))
    out = []
    for item in items:
        cleaned = item.strip().strip("[]").strip().strip("'\"").strip()
        if cleaned and cleaned.lower() not in ("null", "none"):
            out.append(cleaned)
    return out


_REPO_REF_RE = re.compile(r"^(?:([\w.-]+)/)?([\w.-]+)#(\d+)$")
_PR_URL_RE = re.compile(r"^https?://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)")


def _resolve_ref(name: str, raw: str) -> dict[str, str]:
    """(label, url, ref) for one reference value, whatever shape it is in."""
    cfg = _link_config()

    if raw.startswith("http"):
        match = _PR_URL_RE.match(raw)
        if match:
            repo, number = match.group(2), match.group(3)
            return {"label": f"{repo}#{number}", "url": raw,
                    "ref": f"{repo}#{number}", "kind": "pr"}
        return {"label": raw.split("/")[-1] or raw, "url": raw, "ref": "", "kind": name}

    match = _REPO_REF_RE.match(raw)
    if match:
        org = match.group(1) or cfg["github_org"]
        repo, number = match.group(2), match.group(3)
        url = f"https://github.com/{org}/{repo}/pull/{number}" if org else ""
        return {"label": f"{repo}#{number}", "url": url,
                "ref": f"{repo}#{number}", "kind": "pr"}

    base = cfg["jira_base"].rstrip("/")
    if base and re.match(r"^[A-Z][A-Z0-9]*-\d+$", raw):
        return {"label": raw, "url": f"{base}/browse/{raw}", "ref": raw, "kind": "jira"}

    return {"label": raw, "url": "", "ref": "", "kind": name}


def _load_task(path: Path) -> Task:
    """One task, parsed by the applier's own TaskFile."""

    def build(text: str) -> Task:
        global last_parse_error
        try:
            parsed = rules_mod.TaskFile(path, text)
        except (ValueError, yaml.YAMLError) as exc:
            error = str(exc).split("\n")[0]
            last_parse_error = f"{path.name}: {error}"
            return Task(id=path.stem, path=path, body=text, error=error)
        return Task(id=parsed.id, path=path, meta=parsed.meta, body=parsed.body, file=parsed)

    return _cached(path, build, "task") or Task(id=path.stem, path=path, error="unreadable")


def pending_task_ids() -> set[str]:
    """Task ids with a queued, unapplied intent."""
    if queue_mod is None:
        return set()
    try:
        return {
            str((i.get("target") or {}).get("id") or "")
            for i in queue_mod.pending()
        } - {""}
    except Exception:
        return set()


def active_tasks() -> list[Task]:
    tasks = [_load_task(p) for p in rules_mod.iter_task_files(DATA_ROOT / "tasks" / "active")]
    queued = pending_task_ids()
    if queued:
        # Copies, so the mtime cache never holds a Task carrying queue state.
        tasks = [dataclasses.replace(t, pending=True) if t.id in queued else t
                 for t in tasks]
    return tasks


def get_task(task_id: str) -> Task | None:
    """The task with this id, active, archived or done."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", task_id or ""):
        return None
    found = rules_mod.find_task(task_id, DATA_ROOT)
    return _load_task(found.path) if found is not None else None


def _sort_key(task: Task) -> tuple:
    """alfred_rules.sort_key, the order tasks/INDEX.md uses, titles included."""
    return rules_mod.sort_key(task.file if task.file is not None else task)  # type: ignore[arg-type]  # Task duck-types TaskFile


def task_board(ref: dt.date | None = None) -> dict[str, Any]:
    """The board as rules/tasks.md describes it: focus section first, then
    ranked, then unranked grouped by project. Nothing appears twice."""
    ref = ref or today()
    # rules.board_sections is the one implementation, shared with tasks/INDEX.md, so
    # the site and the generated index cannot disagree (a deprioritized task goes last).
    board, reading, reviews = rules_mod.split_kinds(active_tasks())
    sections = rules_mod.board_sections(board, ref, key=_sort_key)
    focus, ranked, deprioritized = sections.focus, sections.ranked, sections.deprioritized

    names = project_names()
    groups = [(names.get(slug, slug or "Unassigned"), slug, sections.grouped[slug])
              for slug in rules_mod.ordered_projects(sections.grouped, names, project_order())]

    return {
        "focus": focus,
        "ranked": ranked,
        "groups": groups,
        "reading": sorted(reading, key=_sort_key),
        "reviews": sorted(reviews, key=_sort_key),
        "deprioritized": deprioritized,
        "overdue": [t for t in focus if t.is_overdue(ref)],
        "total": sections.total,
        "today": ref,
    }


# --------------------------------------------------------------------------
# journal and reports
# --------------------------------------------------------------------------

@dataclass
class Entry:
    date: str
    path: Path
    status_kind: str = "unknown"
    status_label: str = ""
    preview: str = ""
    draft: bool = False


def _entry_preview(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("**Status:**"):
            continue
        line = re.sub(r"\]\([^)]*\)", "]", line)
        line = re.sub(r"^[-*+]\s+", "", line)
        line = re.sub(r"[*_`\[\]]", "", line)
        return line[:200]
    return ""


def journal_days() -> list[Entry]:
    root = DATA_ROOT / "journal"
    entries: list[Entry] = []
    if not root.is_dir():
        return entries
    for path in root.glob("*/*/*.md"):
        if not _DATE_RE.match(path.stem):
            continue
        # The glob shape also matches journal/reports/drafts/<date>.md, which would
        # list an unapproved draft as a journal day and link it to a 404. Journal
        # days live under journal/YYYY/MM/ specifically.
        if not (_YEAR_RE.match(path.parent.parent.name) and _MONTH_RE.match(path.parent.name)):
            continue
        entries.append(
            Entry(date=path.stem, path=path, preview=_cached(path, _entry_preview, "preview") or "")
        )
    entries.sort(key=lambda e: e.date, reverse=True)
    return entries


def get_journal_day(date: str) -> tuple[str, str] | None:
    if not _DATE_RE.match(date):
        return None
    year, month = date[:4], date[5:7]
    path = DATA_ROOT / "journal" / year / month / f"{date}.md"
    if not path.is_file():
        return None
    return date, _cached(path, to_html, "html") or ""


def reports() -> list[Entry]:
    root = DATA_ROOT / "journal" / "reports"
    entries: list[Entry] = []
    for directory, is_draft in ((root, False), (root / "drafts", True)):
        if not directory.is_dir():
            continue
        for path in directory.glob("*.md"):
            if not _DATE_RE.match(path.stem):
                continue

            def build(text: str) -> tuple[str, str, str]:
                kind, label, body = render.extract_status(text)
                return kind, label, _entry_preview(body)

            kind, label, preview = _cached(path, build, "report-summary") or ("unknown", "", "")
            entries.append(
                Entry(
                    date=path.stem,
                    path=path,
                    status_kind="draft" if is_draft and kind == "unknown" else kind,
                    status_label=label,
                    preview=preview,
                    draft=is_draft,
                )
            )
    entries.sort(key=lambda e: (e.date, e.draft), reverse=True)
    return entries


def get_report(date: str) -> dict[str, Any] | None:
    if not _DATE_RE.match(date):
        return None
    root = DATA_ROOT / "journal" / "reports"
    for path, is_draft in ((root / f"{date}.md", False), (root / "drafts" / f"{date}.md", True)):
        if not path.is_file():
            continue

        def build(text: str) -> dict[str, Any]:
            kind, label, body = render.extract_status(text)
            html, references = render.split_references(to_html(body))
            return {
                "status_kind": kind,
                "status_label": label,
                "html": html,
                "references": references,
            }

        data = dict(_cached(path, build, "report-full") or {})
        data["date"] = date
        data["draft"] = is_draft
        if is_draft and data.get("status_kind") == "unknown":
            data["status_kind"] = "draft"
        return data
    return None


# --------------------------------------------------------------------------
# projects
# --------------------------------------------------------------------------

def projects() -> list[dict[str, Any]]:
    root = DATA_ROOT / "projects"
    names = project_names()
    out: list[dict[str, Any]] = []
    if not root.is_dir():
        return out
    for path in sorted(root.glob("*.md")):

        def build(text: str) -> dict[str, Any]:
            try:
                meta, body = split_frontmatter(text)
            except ParseError:
                meta, body = {}, text
            return {"meta": meta, "body": body}

        data = _cached(path, build, "project-summary") or {"meta": {}, "body": ""}
        slug = str(data["meta"].get("slug") or path.stem)
        out.append({
            "slug": slug,
            "name": str(data["meta"].get("name") or names.get(slug, slug)),
            "status": str(data["meta"].get("status") or "active"),
        })
    return out


def get_project(slug: str) -> dict[str, Any] | None:
    path = DATA_ROOT / "projects" / f"{slug}.md"
    if not path.is_file():
        return None

    def build(text: str) -> dict[str, Any]:
        try:
            meta, body = split_frontmatter(text)
        except ParseError as exc:
            return {"meta": {}, "html": to_html(text), "error": str(exc)}
        return {"meta": meta, "html": to_html(body), "error": None}

    data = dict(_cached(path, build, "project-full") or {})
    data["slug"] = slug
    data["name"] = str((data.get("meta") or {}).get("name") or project_names().get(slug, slug))
    data["tasks"] = sorted(
        [t for t in active_tasks() if t.project == slug and t.status == "active"],
        key=_sort_key,
    )
    return data


# --------------------------------------------------------------------------
# health
# --------------------------------------------------------------------------

def stats() -> dict[str, Any]:
    def count(root: Path) -> int:
        return len(rules_mod.iter_task_files(root))

    tasks_root = DATA_ROOT / "tasks"
    return {
        "data_root": str(DATA_ROOT),
        "mounted": DATA_ROOT.is_dir(),
        "configured": (DATA_ROOT / "config.yaml").is_file(),
        # Written by routines/boot.md's first run. The template's old marker was
        # .alfred-initialized at the root, which no live repo has.
        "initialized": (DATA_ROOT / ".claude" / "alfred-host-initialized").is_file(),
        "counts": {
            "tasks_active": count(tasks_root / "active"),
            "tasks_done": count(tasks_root / "done"),
            "tasks_archived": count(tasks_root / "archived"),
            "journal_days": len(journal_days()),
            "reports": len(reports()),
            "projects": len(projects()),
        },
        "last_parse_error": last_parse_error,
    }


# --------------------------------------------------------------------------
# runner state, events, review queue, history
#
# Everything below is read-only over files the runner writes. The service still
# cannot write the repo; the queue is a separate volume and the applier owns it.
# --------------------------------------------------------------------------

def recent_asks(limit: int = 3) -> list[dict[str, Any]]:
    """The last few Tell Alfred prompts, newest first."""
    if queue_mod is None:
        return []
    try:
        return queue_mod.recent_asks(limit)
    except Exception:
        return []


LOOP_OFFLINE_SECONDS = 120
LOOP_STUCK_SECONDS = 30 * 60


def _loop_status(now: dt.datetime) -> dict[str, Any]:
    """Is the loop session up? Alfred is one Claude Code session on the host,
    started by hand, so "is it running" is the first question.

    The waiter writes a heartbeat every couple of seconds while idle. While the
    session works a job, no heartbeat can be written, so "busy since" is the
    only signal: past 30 minutes that reads as stuck.
    """
    try:
        loop = queue_mod.loop_state()
        held = queue_mod.lease()
    except Exception:
        return {"state": "offline", "since": None, "job": None, "waiting": None}

    def age(value: Any) -> float | None:
        try:
            then = dt.datetime.fromisoformat(str(value))
        except (TypeError, ValueError):
            return None
        if then.tzinfo is None:
            then = then.astimezone()
        return (now - then).total_seconds()

    if held:
        busy_for = age(held.get("since")) or 0
        state = "stuck" if busy_for > LOOP_STUCK_SECONDS else "working"
        return {"state": state, "job": held.get("job"), "since": held.get("since"),
                "waiting": None}
    beat = age(loop.get("heartbeat"))
    if beat is not None and beat < LOOP_OFFLINE_SECONDS:
        return {"state": "online", "job": None, "since": loop.get("heartbeat"),
                "waiting": loop.get("waiting")}
    return {"state": "offline", "job": None, "since": loop.get("heartbeat"),
            "waiting": None}


def _stale_after(last: dt.datetime, cron: str) -> dt.datetime:
    """When the freshness bar turns amber: two scheduled sweeps missed.

    That is the second fire of `loop.sweep_cron` after the last sweep, plus 30
    minutes for a sweep in progress. A weekday schedule stays green over the
    weekend. A cron that does not parse counts as the default schedule.
    """
    next_fire = queue_mod.next_fire
    try:
        second = next_fire(cron, next_fire(cron, last))
    except ValueError:
        default = queue_mod.DEFAULT_SWEEP_CRON
        second = next_fire(default, next_fire(default, last))
    return second + dt.timedelta(minutes=30)


def runner_state() -> dict[str, Any]:
    """What the freshness bar renders.

    Freshness is per source, deliberately. One global "last synced 2h ago" while
    Slack has been auth-expired for nine days is worse than no indicator at all:
    it manufactures confidence in a system whose whole job is making sure
    nothing is forgotten. So each source carries its own age and its own error.
    """
    if queue_mod is None:
        return {"available": False, "sources": [], "pending": 0, "proposals": 0,
                "failed": 0, "stale": False, "error": None}

    try:
        raw = queue_mod.state()
        pending = len(queue_mod.pending())
        proposals = len(queue_mod.proposals())
        failed = len(queue_mod.failures())
    except Exception as exc:
        return {"available": False, "sources": [], "pending": 0, "proposals": 0,
                "failed": 0, "stale": False, "error": str(exc)}

    now = dt.datetime.now().astimezone()
    sources = []
    for name, entry in sorted((raw.get("freshness") or {}).items()):
        entry = entry or {}
        sources.append({
            "name": name,
            "ok": entry.get("status") == "ok",
            "last_ok": entry.get("last_ok"),
            "error": entry.get("error"),
            "counts": entry.get("counts") or {},
        })

    # Amber once two scheduled sweeps in a row have been missed. With the loop
    # off nothing is scheduled, so nothing is missed.
    loop_cfg = _memo("loop", _mtime(DATA_ROOT / "config.yaml"), queue_mod.loop_config)
    stale = loop_cfg["enabled"]
    last_sweep = raw.get("last_sweep")
    if last_sweep and stale:
        try:
            then = dt.datetime.fromisoformat(str(last_sweep))
            if then.tzinfo is None:
                then = then.astimezone()
            stale = now > _stale_after(then, loop_cfg["sweep_cron"])
        except ValueError:
            pass

    loop = _loop_status(now)

    return {
        "available": True,
        "loop": loop,
        "deferred": raw.get("deferred") if loop["state"] == "working" else None,
        "sources": sources,
        "pending": pending,
        "proposals": proposals,
        "failed": failed,
        "last_sweep": raw.get("last_sweep"),
        "next_sweep": raw.get("next_sweep"),
        "stale": stale,
        # Set when the applier refused because the repo had uncommitted
        # changes. Without surfacing it the header reads "saving" forever.
        "blocked": raw.get("blocked"),
        "blocked_detail": raw.get("blocked_detail"),
        # Identifies one drain, so the page can tell "finished" from "not
        # started yet" without guessing from a count that is 0 in both cases.
        "last_drain": raw.get("last_drain"),
        "last_applied": raw.get("last_applied"),
        "last_summary": raw.get("last_summary"),
        "last_commit": raw.get("last_commit"),
        "error": raw.get("last_error"),
        "any_failed": any(not s["ok"] for s in sources),
    }


def events(limit: int = 200, task_id: str | None = None) -> list[dict[str, Any]]:
    """Recent entries from journal/events/YYYY-MM.jsonl, newest first.

    Reads the tail of the newest files only. Nothing may load the whole log —
    it grows forever, and no view needs more than the recent past.
    """
    root = DATA_ROOT / "journal" / "events"
    if not root.is_dir():
        return []
    out: list[dict[str, Any]] = []
    import json as _json
    for path in sorted(root.glob("*.jsonl"), reverse=True):
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for line in reversed(lines[-4000:]):
            if not line.strip():
                continue
            try:
                record = _json.loads(line)
            except ValueError:
                continue
            if task_id and record.get("target") != task_id:
                continue
            out.append(record)
            if len(out) >= limit:
                return out
        if len(out) >= limit:
            break
    return out


LOG_ORIGIN_LABEL = {
    "you": "You",
    "alfred": "Alfred",
    "session": "Session",
}
LOG_ORIGIN_TITLE = {
    "you": "Your own words or edit, from the website",
    "alfred": "Written by Alfred: a sweep, note review or Tell Alfred job",
    "session": "Written in a terminal session. Bare-date lines carry no record of who wrote them.",
}


def log_with_origin(task: Any) -> list[dict[str, Any]]:
    """The task's Log entries, each tagged with who wrote it.

    The time on a line only says *how* it was written: the applier and loop
    jobs add one, sessions don't. So the website's own notes looked automated.
    A timed line is the owner's in two cases:
    - the applier wrote it for a website field edit, as "website: field=value"
    - its text is a website note recorded in journal/events for this task,
      within a minute. Matching on the minute alone also caught a note review
      the loop wrote seconds after the note it reviewed.
    Any other timed line is Alfred's. A bare-date line is a session's.
    """
    entries = [dict(e) for e in task.log_entries]
    web_notes: list[tuple[str, str]] = []
    for record in events(limit=1000, task_id=task.id):
        if record.get("actor") != "web" or record.get("kind") != "task.note":
            continue
        ts = str(record.get("ts") or "")
        text = _squash(str(record.get("summary") or ""))
        if len(ts) >= 16 and text:
            web_notes.append((ts[:10] + " " + ts[11:16], text))
    for entry in entries:
        stamp = entry.get("stamp") or ""
        text = _squash(entry.get("text") or "")
        if not entry.get("auto"):
            origin = "session"
        elif text.startswith("website:") or any(
                _near_minute(stamp, {minute}) and _same_note(text, note)
                for minute, note in web_notes):
            origin = "you"
        else:
            origin = "alfred"
        entry["origin"] = origin
        entry["origin_label"] = LOG_ORIGIN_LABEL[origin]
        entry["origin_title"] = LOG_ORIGIN_TITLE[origin]
    return entries


def _squash(text: str) -> str:
    return " ".join(text.split())


def _same_note(line: str, note: str) -> bool:
    """A Log line and a recorded web note say the same thing.

    The event's summary may be cut short, so a prefix match on either side counts.
    """
    if not line or not note:
        return False
    n = min(len(line), len(note), 60)
    return line[:n] == note[:n]


def _near_minute(stamp: str, minutes: set[str]) -> bool:
    """True when `stamp` ("YYYY-MM-DD HH:MM") is within a minute of one in `minutes`.

    The applier writes the Log line a few seconds after the event's timestamp,
    and that can cross a minute boundary.
    """
    if stamp in minutes:
        return True
    try:
        when = dt.datetime.strptime(stamp, "%Y-%m-%d %H:%M")
    except ValueError:
        return False
    for delta in (-1, 1):
        if (when + dt.timedelta(minutes=delta)).strftime("%Y-%m-%d %H:%M") in minutes:
            return True
    return False


def ref_cache() -> dict[str, Any]:
    """PR and Jira titles the sweep saw, for hover previews.

    Written by `bin/collectors.py` during the sweep, to the queue volume. This service holds no
    credentials and cannot fetch them itself — see write_ref_cache.
    """
    if queue_mod is None:
        return {}
    path = queue_mod.root() / "refs.json"
    try:
        import json as _json
        data = _json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data.get("refs") or {} if isinstance(data, dict) else {}


def preview(ref: str) -> dict[str, Any] | None:
    """One hover preview: an internal task, or a cached PR/Jira ref."""
    ref = (ref or "").strip()
    if not ref:
        return None

    task = get_task(ref)
    if task is not None:
        bits = [task.status]
        if task.priority:
            bits.append(f"priority {task.priority}")
        if task.deadline:
            bits.append(f"due {task.deadline}")
        return {"kind": "task", "title": task.title,
                "meta": " · ".join(bits),
                "project": project_names().get(task.project, task.project)}

    entry = ref_cache().get(ref)
    if entry:
        return dict(entry, ref=ref)
    return None


def describe_intent(intent: dict[str, Any]) -> str:
    """One readable line for a queued intent.

    The UI shows these in three places, so the wording lives here rather than
    being re-invented in each template.
    """
    op = str(intent.get("op") or "?")
    changes = intent.get("changes") or {}
    payload = intent.get("payload") or {}
    note = str(intent.get("note") or "").strip()

    if op == "task.update" and changes:
        return ", ".join(
            f"{k} → {'—' if v in (None, '') else v}" for k, v in changes.items())
    if op == "task.note":
        return f"note: {note[:140]}" if note else "note"
    if op == "task.create":
        return f"create task “{payload.get('title', '')[:80]}”"
    if op == "rank.set":
        return f"reorder {len(payload.get('order') or [])} tasks"
    if op == "project.create":
        return f"create project “{payload.get('name', '')[:60]}”"
    if op in ("project.note", "person.upsert"):
        return f"note: {note[:140]}" if note else op
    return op


def pending_intents() -> list[dict[str, Any]]:
    """Queued edits, oldest first, each with a readable description."""
    if queue_mod is None:
        return []
    try:
        items = queue_mod.pending()
    except Exception:
        return []
    known: dict[str, str] | None = None
    for item in items:
        item["_desc"] = describe_intent(item)
        item["_target"] = str((item.get("target") or {}).get("id") or "")
        if item["_target"] and str(item.get("op") or "").startswith("task."):
            known = known if known is not None else titles()
            item["_target_title"] = known.get(item["_target"], "") or item["_target"]
    return items


def waiting_count() -> int:
    """What the sidebar badge counts: the queued edits Today lists as pending (the same
    `queue_mod.pending()` that `pending_intents()` reads) plus open Tell Alfred prompts."""
    if queue_mod is None:
        return 0
    try:
        edits = len(queue_mod.pending())
    except Exception:
        edits = 0
    return edits + sum(1 for a in recent_asks(200) if a.get("state") != "done")


def pending_for(target_id: str) -> list[dict[str, Any]]:
    return [i for i in pending_intents() if i["_target"] == target_id]


def review_items() -> dict[str, list[dict[str, Any]]]:
    """Proposals awaiting a decision, and intents that could not be applied.

    A loop job has nobody to ask when it is unsure, so it proposes here. This
    is where AGENTS.md rule 9 lands when no session is watching.
    """
    if queue_mod is None:
        return {"proposals": [], "failed": []}
    try:
        out = {"proposals": queue_mod.proposals(), "failed": queue_mod.failures()}
    except Exception:
        return {"proposals": [], "failed": []}
    for group in out.values():
        for item in group:
            item["_desc"] = describe_intent(item)
    return out


def auto_commits(limit: int = 60) -> list[dict[str, Any]]:
    """Automated commits with a diffstat.

    Worth a page of its own: three days after a bad run, `git log` holds two
    dozen extra [loop] commits and nothing distinguishes the wrong one. git
    preserves the damage perfectly and gives no help finding it.
    """
    import subprocess

    try:
        raw = subprocess.run(
            ["git", "-C", str(DATA_ROOT), "log", f"-{limit}",
             "--format=%H%x1f%h%x1f%ai%x1f%an%x1f%s%x1f%(trailers:key=Alfred-Run,valueonly)",
             "--shortstat"],
            capture_output=True, text=True, timeout=20,
        )
    except Exception:
        return []
    if raw.returncode != 0:
        return []

    out: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for line in raw.stdout.split("\n"):
        if "\x1f" in line:
            full, short, when, who, subject, run_id = (line.split("\x1f") + [""] * 6)[:6]
            current = {
                "sha": short, "full": full, "at": when.strip(), "author": who,
                "subject": subject, "run": run_id.strip(),
                "auto": subject.startswith("[loop]"), "stat": "",
            }
            out.append(current)
        elif line.strip() and current is not None:
            current["stat"] = line.strip()
    return out


# --------------------------------------------------------------------------
# people
#
# One file per person, memory/people/<slug>.md. memory/people.md is an index
# the applier generates.
# --------------------------------------------------------------------------

@dataclass
class Person:
    slug: str
    path: Path
    meta: dict[str, Any] = field(default_factory=dict)
    body: str = ""
    error: str | None = None

    @property
    def name(self) -> str:
        return str(self.meta.get("name") or self.slug)

    @property
    def role(self) -> str:
        return str(self.meta.get("role") or "")

    @property
    def org(self) -> str:
        return str(self.meta.get("org") or "")

    @property
    def slack_id(self) -> str:
        return str(self.meta.get("slack_id") or "")

    @property
    def html(self) -> str:
        return to_html(self.body)

    @property
    def summary(self) -> str:
        """First substantive Log line, for the listing."""
        for line in self.body.splitlines():
            line = line.strip()
            if line.startswith("- ") and "migrated from" not in line:
                text = line[2:].removeprefix("note: ").strip()
                # Log stamps, sometimes two deep ("2026-10-08 08:39: 2026-10-07: ...").
                text = re.sub(r"^(?:\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?:\s*)+", "", text)
                text = re.sub(r"\(?`?<@[A-Z0-9]+>`?\)?\s*(?:—\s*)?", "", text)
                return render.strip_markdown(text).removeprefix("note: ").strip()
        return ""


def _load_person(path: Path) -> Person:
    def build(text: str) -> Person:
        try:
            meta, body = split_frontmatter(text)
        except ParseError as exc:
            return Person(slug=path.stem, path=path, body=text, error=str(exc))
        return Person(slug=str(meta.get("slug") or path.stem), path=path,
                      meta=meta, body=body)

    return _cached(path, build, "person") or Person(
        slug=path.stem, path=path, error="unreadable")


def people() -> list[Person]:
    root = DATA_ROOT / "memory" / "people"
    if not root.is_dir():
        return []
    return sorted((_load_person(p) for p in root.glob("*.md")),
                  key=lambda p: p.name.lower())


def get_person(slug: str) -> Person | None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*", slug or ""):
        return None
    path = DATA_ROOT / "memory" / "people" / f"{slug}.md"
    return _load_person(path) if path.is_file() else None


# --------------------------------------------------------------------------
# the unified log
#
# A journal day, that day's activity report and the events recorded that day,
# on one page. A join over journal_days(), reports() and events().
# --------------------------------------------------------------------------

@dataclass
class LogDay:
    date: str
    has_journal: bool = False
    report: Entry | None = None
    event_count: int = 0
    preview: str = ""


def log_days(limit: int = 120) -> list[LogDay]:
    """Every date that has any record at all, newest first."""
    days: dict[str, LogDay] = {}

    for entry in journal_days():
        day = days.setdefault(entry.date, LogDay(date=entry.date))
        day.has_journal = True
        day.preview = day.preview or entry.preview

    for entry in reports():
        day = days.setdefault(entry.date, LogDay(date=entry.date))
        day.report = entry
        day.preview = day.preview or entry.preview

    for record in events(limit=4000):
        stamp = str(record.get("ts", ""))[:10]
        if not _DATE_RE.match(stamp):
            continue
        day = days.setdefault(stamp, LogDay(date=stamp))
        day.event_count += 1

    ordered = sorted(days.values(), key=lambda d: d.date, reverse=True)
    return ordered[:limit]


def log_day(date: str) -> dict[str, Any] | None:
    """Everything recorded on one date. None when nothing was."""
    if not _DATE_RE.match(date or ""):
        return None
    journal = get_journal_day(date)
    report = get_report(date)
    same_day = [r for r in events(limit=4000) if str(r.get("ts", ""))[:10] == date]
    if journal is None and report is None and not same_day:
        return None
    return {
        "date": date,
        "journal_html": journal[1] if journal else "",
        "report": report,
        "events": same_day,
    }


def log_neighbours(date: str) -> tuple[str | None, str | None]:
    """(newer, older) dates that have a record, for prev/next links."""
    dates = [d.date for d in log_days()]
    if date not in dates:
        return None, None
    index = dates.index(date)
    newer = dates[index - 1] if index > 0 else None
    older = dates[index + 1] if index + 1 < len(dates) else None
    return newer, older


# --------------------------------------------------------------------------
# read models for the pages
#
# Different joins over the same files. Nothing here reads anything new.
# --------------------------------------------------------------------------

#: Project hues, picked by a hash of the slug. A `color:` on the project page
#: wins. Ten is enough to keep neighbours apart on a typical board.
PROJECT_HUES = ("indigo", "teal", "amber", "rose", "violet", "green", "sky",
                "orange", "pink", "lime")


def project_color(slug: str) -> str:
    path = DATA_ROOT / "projects" / f"{slug}.md"
    if slug and path.is_file():
        meta = _cached(path, _project_meta, "pmeta") or {}
        chosen = str(meta.get("color") or "").strip().lower()
        if chosen in PROJECT_HUES:
            return chosen
    if not slug:
        return "gray"
    # By position in config.yaml's project map, so the first ten projects
    # never share a colour. A slug the config does not list gets a hash.
    order = _colour_order()
    if slug in order:
        return PROJECT_HUES[order.index(slug) % len(PROJECT_HUES)]
    import zlib
    return PROJECT_HUES[zlib.crc32(slug.encode()) % len(PROJECT_HUES)]


_colour_memo: tuple[float, list[str]] = (0.0, [])


def _colour_order() -> list[str]:
    """Active projects first, in config order, then the rest.

    Asked once per row, so it is memoized for a second: a page render is one
    request, and the project pages rarely change.
    """
    import time
    global _colour_memo
    if time.monotonic() - _colour_memo[0] < 1.0:
        return _colour_memo[1]
    names = list(project_names())
    status = {p["slug"]: p["status"] for p in projects()}
    order = ([s for s in names if status.get(s, "active") == "active"]
             + [s for s in names if status.get(s, "active") != "active"])
    _colour_memo = (time.monotonic(), order)
    return order


def reading_list() -> dict[str, Any]:
    """The reading list, review list first, per rules/tasks.md."""
    items = rules_mod.newest_first(rules_mod.split_kinds(active_tasks())[1])
    review = [t for t in items if t.meta.get("review")]
    rest = [t for t in items if not t.meta.get("review")]
    return {"review": review, "rest": rest, "total": len(items)}


def review_list() -> dict[str, Any]:
    """The review tab: docs, and PR reviews asked for outside GitHub, waiting on the owner, newest first."""
    items = rules_mod.newest_first(rules_mod.split_kinds(active_tasks())[2])
    return {"rest": items, "total": len(items)}


def upcoming(ref: dt.date | None = None, days: int = 14,
             skip: set[str] | None = None) -> dict[str, Any]:
    """Deadlines after today, for the home page's Upcoming column.

    One entry per day that has something due, tomorrow through `days` days
    out, and a count of what falls due later. Today's deadlines are left out,
    since rules/tasks.md already puts them in Make progress today. `skip`
    holds ids already shown in that section, so nothing appears twice.
    """
    ref = ref or today()
    end = ref + dt.timedelta(days=days)
    skip = skip or set()
    by_day: dict[dt.date, list[Task]] = {}
    later = 0
    for task in active_tasks():
        if task.status != "active" or task.kind == "reading" or task.id in skip:
            continue
        due = task.deadline
        if due is None or due <= ref:
            continue
        if due <= end:
            by_day.setdefault(due, []).append(task)
        else:
            later += 1
    return {
        "days": [{"date": day, "tasks": sorted(by_day[day], key=_sort_key)}
                 for day in sorted(by_day)],
        "later": later,
        "count": sum(len(v) for v in by_day.values()),
        "horizon": days,
    }


def titles() -> dict[str, str]:
    """id -> title for every active task. Cheap: the files are cached."""
    return {t.id: t.title for t in active_tasks()}


def title_for(task_id: str, known: dict[str, str] | None = None) -> str:
    """A readable name for an id in an event or intent. Falls back to the file."""
    if not task_id:
        return ""
    if known is not None and task_id in known:
        return known[task_id]
    task = get_task(task_id)
    if task is not None:
        if known is not None:
            known[task_id] = task.title
        return task.title
    return task_id.replace("-", " ").capitalize()


def events_since(since: str, limit: int = 60) -> list[dict[str, Any]]:
    """Events newer than an ISO timestamp, newest first, with titles."""
    known = titles()
    out = []
    cutoff = _parse_ts(since)
    for record in events(limit=600):
        stamp = _parse_ts(record.get("ts"))
        if cutoff is not None and (stamp is None or stamp <= cutoff):
            break
        out.append(decorate_event(record, known))
        if len(out) >= limit:
            break
    return out


_EVENT_VERBS = {
    "task.update": "updated", "task.note": "noted on", "task.create": "created",
    "task.describe": "described", "rank.set": "reordered", "project.rank":
    "reordered projects", "project.create": "created project", "project.note":
    "noted on project", "person.upsert": "noted on",
    "intent.failed": "could not apply an edit to", "rank.renumber": "renumbered the ranking",
}


def decorate_event(record: dict[str, Any], known: dict[str, str] | None = None) -> dict[str, Any]:
    """Add a title and a kind family to one event, for the feed."""
    kind = str(record.get("kind") or "")
    target = str(record.get("target") or "")
    item = dict(record)
    item["_family"] = kind.split(".")[0] if "." in kind else kind
    item["_verb"] = _EVENT_VERBS.get(kind, kind.replace("_", " ") or "changed")
    item["_link"] = ""
    item["_title"] = target
    if kind == "intent.failed" and target and get_task(target) is not None:
        item["_title"] = title_for(target, known)
        item["_link"] = f"/tasks/{target}"
        item["_task"] = True
    elif kind.startswith("task.") and target:
        item["_title"] = title_for(target, known)
        item["_link"] = f"/tasks/{target}"
        item["_task"] = True
    elif kind == "person.upsert" and target:
        person = get_person(target)
        item["_title"] = person.name if person else target
        item["_link"] = f"/people/{target}" if person else ""
    elif kind.startswith("project.") and target and target != "board":
        item["_title"] = project_names().get(target, target)
        item["_link"] = f"/projects/{target}"
    elif target and not kind.startswith(("project.", "rank.")) and re.fullmatch(r"[a-z0-9][a-z0-9._-]*", target):
        # A loop job ("notes", "ask") names the task it worked on.
        task = get_task(target)
        if task is not None:
            item["_title"] = known.get(target, task.title) if known else task.title
            item["_link"] = f"/tasks/{target}"
            item["_task"] = True
    elif kind == "rank.set":
        item["_title"] = {"focus": "Make progress today", "ranked": "Ranked list"}.get(
            target, project_names().get(target.removeprefix("project:"), target))
    return item


def mentions(person: "Person") -> list[Task]:
    """Active tasks whose text names this person. A plain substring match on
    the full name, so it never guesses at a first name alone."""
    name = person.name.strip().lower()
    if len(name) < 4 or " " not in name:
        return []
    out = []
    for task in active_tasks():
        if task.status == "active" and name in task.body.lower():
            out.append(task)
    return sorted(out, key=_sort_key)


def palette_index() -> dict[str, Any]:
    """Everything the command palette can jump to, as plain JSON."""
    ref = today()
    names = project_names()
    tasks = []
    for task in active_tasks():
        if task.status != "active":
            continue
        tasks.append({
            "id": task.id, "title": task.title, "project": task.project,
            "projectName": names.get(task.project, task.project),
            "kind": task.kind, "priority": task.priority,
            "deadline": str(task.deadline or ""), "focus": task.is_focus(ref),
            "color": project_color(task.project),
        })
    return {
        "tasks": tasks,
        "projects": [dict(p, color=project_color(p["slug"])) for p in projects()],
        "people": [{"slug": p.slug, "name": p.name, "role": p.role} for p in people()],
    }


def _parse_ts(value: Any) -> dt.datetime | None:
    """An aware datetime from an ISO string, or None. Event stamps carry their
    own offset, so comparing them as strings would mis-order across offsets."""
    if not value:
        return None
    try:
        then = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return then if then.tzinfo else then.astimezone()


# --------------------------------------------------------------------------
# shared endpoint data
# --------------------------------------------------------------------------

def status_summary() -> dict[str, Any]:
    """`online`, `applier` and `asks` for GET /api/status. The mapping is in
    the route's docstring."""
    state = runner_state()
    loop = (state.get("loop") or {}).get("state")
    online = bool(state.get("available")) and loop in ("online", "working")
    if not state.get("available"):
        applier = "unavailable"
    elif state.get("error"):
        applier = "error"
    elif state.get("blocked"):
        applier = "blocked"
    else:
        applier = "running"
    asks = sum(1 for a in recent_asks(200) if a.get("state") != "done")
    return {"online": online, "applier": applier, "asks": asks}


def _relative_age(value: Any) -> str:
    """"3m ago" style age, same thresholds and wording as `alfred queue status`."""
    then = _parse_ts(value)
    if not then:
        return "never"
    seconds = (dt.datetime.now().astimezone() - then).total_seconds()
    if seconds < 90:
        return f"{int(seconds)}s ago"
    if seconds < 5400:
        return f"{int(seconds // 60)}m ago"
    if seconds < 172800:
        return f"{int(seconds // 3600)}h ago"
    return f"{int(seconds // 86400)}d ago"


def status_lines() -> list[str]:
    """Human-readable lines for the status popover: edits queued, last sweep, next sweep.

    Phrasing follows `alfred queue status` ("last sweep", "next sweep"), except the first
    line, which ui-round2.md item 6 spells out as "N edits queued". The shell's generic
    CheckNow progress counter (`shell/checkNow.ts`) reads `Status.queued` instead, now the
    shared `/api/status` skeleton's own queue-file count (`alfred.queue.count()`) — a
    `Q.pending("sweep")`-style check on the old sweep-trigger file no longer applies, since
    "Check now" writes a real `sweep` queue request (see `alfred.applier_agent.request_
    immediate_drain`/`intents.sweep`), which that count already includes.
    """
    state = runner_state()
    pending = state.get("pending") or 0
    return [
        f"{pending} edit{'' if pending == 1 else 's'} queued",
        f"last sweep {_relative_age(state.get('last_sweep'))}",
        f"next sweep {state.get('next_sweep') or 'unscheduled'}",
    ]


def search_items() -> list[dict[str, str]]:
    """Tasks, projects and people as `{kind, id, title, href, hint}` rows."""
    index = palette_index()
    items = [{"kind": "task", "id": t["id"], "title": t["title"],
              "href": f"/tasks/{t['id']}", "hint": t["projectName"] or ""}
             for t in index["tasks"]]
    items += [{"kind": "project", "id": p["slug"], "title": p["name"],
               "href": f"/projects/{p['slug']}", "hint": p["status"]}
              for p in index["projects"]]
    items += [{"kind": "person", "id": p["slug"], "title": p["name"],
               "href": f"/people/{p['slug']}", "hint": p["role"]}
              for p in index["people"]]
    return items


# --------------------------------------------------------------------------
# page views shared by the Jinja routes and the JSON API
# --------------------------------------------------------------------------

def titled_review_items() -> dict[str, list[dict[str, Any]]]:
    """Proposals and failed intents, each with the title of its target."""
    items = review_items()
    known = titles()
    for item in items["proposals"] + items["failed"]:
        item["_title"] = title_for(str((item.get("target") or {}).get("id") or ""), known)
    return items


def home_view(ref: dt.date) -> dict[str, Any]:
    """What the home page shows: the board, Upcoming and the review items."""
    board = task_board(ref)
    items = titled_review_items()
    focus_ids = {t.id for t in board["focus"]}
    return {"board": board, "upcoming": upcoming(ref, 14, skip=focus_ids),
            "proposals": items["proposals"], "failed": items["failed"]}


_NO_STATS = {"open": 0, "overdue": 0, "focus": 0, "ranked": 0, "side": 0}


def split_side(tasks: list[Task]) -> tuple[list[Task], list[Task]]:
    """Tasks, then the review and reading tasks, which a project or person page lists apart."""
    return ([t for t in tasks if t.kind not in rules_mod.SIDE_KINDS],
            [t for t in tasks if t.kind in rules_mod.SIDE_KINDS])


def project_list(ref: dt.date) -> list[dict[str, Any]]:
    """Projects in display order, each with open, overdue, focus and ranked counts.

    `open` counts tasks only. `side` counts the review and reading tasks."""
    stats: dict[str, dict[str, int]] = {}
    for task in active_tasks():
        if task.status != "active":
            continue
        row = stats.setdefault(task.project, dict(_NO_STATS))
        if task.kind in rules_mod.SIDE_KINDS:
            row["side"] += 1
            continue
        row["open"] += 1
        row["overdue"] += 1 if task.is_overdue(ref) else 0
        row["focus"] += 1 if task.is_focus(ref) else 0
        row["ranked"] += 1 if task.priority else 0
    order = project_order()
    items = sorted(projects(), key=lambda p: (
        p["status"] != "active", order.get(p["slug"], 10_000), p["name"].lower()))
    for item in items:
        item["stats"] = stats.get(item["slug"], dict(_NO_STATS))
        item["color"] = project_color(item["slug"])
    return items


def board_everything(board: dict[str, Any]) -> list[Task]:
    """Every task a board view lists, in board order."""
    return (board["focus"] + board["ranked"]
            + [t for _n, _s, items in board["groups"] for t in items]
            + board["deprioritized"])


def board_columns(everything: list[Task]) -> list[tuple[str, str, list[Task]]]:
    """The Projects view: tasks by project as (name, slug, tasks)."""
    by_slug: dict[str, list[Task]] = {}
    for task in everything:
        by_slug.setdefault(task.project or "unassigned", []).append(task)
    names = project_names()
    order = project_order()
    columns = []
    for slug, items in by_slug.items():
        items.sort(key=lambda t: (bool(t.meta.get("deprioritized")), _sort_key(t)))
        columns.append((names.get(slug, slug or "Unassigned"), slug, items))
    columns.sort(key=lambda c: (order.get(c[1], 10_000), c[0].lower()))
    return columns


def board_timeline(tasks: list[Task], ref: dt.date) -> list[tuple[str, str, list[Task]]]:
    """Active tasks bucketed by deadline, for the Timeline view."""
    monday_next = ref + dt.timedelta(days=7 - ref.weekday())
    buckets: dict[str, list[Task]] = {k: [] for k in (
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
        items.sort(key=lambda t: (t.deadline or dt.date.max, _sort_key(t)))
        if items:
            out.append((key, labels[key], items))
    return out


def home_merged(board: dict[str, Any], ref: dt.date) -> tuple[
        list[tuple[str, str, list[Task]]], list[tuple[str, str, list[Task]]]]:
    """The tasks Today shows below the ranked list, each once.

    Tasks outside focus and ranked split in two. Those with a deadline go to the
    board's timeline buckets. The rest go to the board's project columns.
    """
    rest = [t for _n, _s, items in board["groups"] for t in items] + board["deprioritized"]
    dated = [t for t in rest if t.deadline is not None]
    undated = [t for t in rest if t.deadline is None]
    return board_timeline(dated, ref), board_columns(undated)


def task_view(task: Task) -> dict[str, Any]:
    """What the task page and the slide-over panel show beyond the task."""
    known = titles()
    return {
        "task": task,
        "names": project_names(),
        "queued": pending_for(task.id),
        "history": [decorate_event(e, known) for e in events(limit=30, task_id=task.id)],
    }


def log_index_view() -> dict[str, Any]:
    """The log page: every dated record, plus the newest events."""
    known = titles()
    return {"days": log_days(),
            "feed": [decorate_event(e, known) for e in events(limit=40)]}


def log_day_view(date: str) -> dict[str, Any] | None:
    """One log day with decorated events and its neighbours. None when empty."""
    day = log_day(date)
    if day is None:
        return None
    known = titles()
    day["events"] = [decorate_event(e, known) for e in day["events"]]
    newer, older = log_neighbours(date)
    return {"day": day, "newer": newer, "older": older}


# --------------------------------------------------------------------------
# feed data shared by the JSON API
# --------------------------------------------------------------------------

def ask_status(ask_id: str) -> dict[str, Any] | None:
    """One Tell Alfred prompt and its state. None when unknown."""
    return queue_mod.ask_status(ask_id) if queue_mod is not None else None


def sync_state() -> dict[str, Any]:
    """What the optimistic UI watches: which intents still wait, which failed,
    and whether a drain has landed since the page loaded."""
    state = runner_state()
    pending = [{"intent_id": i.get("intent_id"), "target": i.get("_target"),
                "desc": i.get("_desc")} for i in pending_intents()]
    failed = []
    if queue_mod is not None:
        try:
            failed = [{"intent_id": f.get("intent_id"),
                       "target": str((f.get("target") or {}).get("id") or ""),
                       "error": f.get("_error") or ""}
                      for f in queue_mod.failures()]
        except Exception:
            failed = []
    loop = state.get("loop") or {}
    return {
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
    }
