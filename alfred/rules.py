#!/usr/bin/env python3
"""The task rules, in code, in one place.

`rules/tasks.md` describes how tasks are ordered, renumbered and indexed. This
file is the implementation the prose describes. If they drift, this one is what
actually runs.

What lives here and nowhere else:

  * `TaskFile`: surgical frontmatter editing. It replaces the value on a single
    line and leaves every other byte alone. A `yaml.safe_dump` round-trip would
    unquote every date, reorder keys and reflow lists, so a one-field edit
    would become a whole-file diff. Git history is this repo's only undo log.

  * `renumber` and the `build_*index` functions: the "always top-ranked" rule
    and the generated indexes. The renumbering is a mechanical signal, which
    is what makes it safe to do in code.

  * `load_config`, `owner_name`, `owner_tz` and `today`, so the applier and the
    website agree on the owner and on today's date.

Stdlib plus PyYAML. No imports from `service/`, because the service imports
*this*.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from . import paths

REPO_ROOT = paths.repo_root()

# Fields the website is allowed to set, and how each is written back.
SCALAR_FIELDS = {
    "status": "str",
    "priority": "int_or_null",
    "deadline": "date_or_null",
    "focus_today": "date_or_null",
    "project": "str",
    "kind": "str",
    "review": "bool",
    "deprioritized": "bool",
    # Soft, within-project position. Distinct from `priority`, which is the
    # global ranking the owner sets deliberately. This is the order the owner wants
    # to see a project's own tasks in. Recording an order the owner gave is rule 8
    # working. It is no exception to that rule.
    "project_order": "int_or_null",
    # Position of a project section, on projects/<slug>.md.
    "order": "int_or_null",
    "source": "str",
    "completed": "date_or_null",
    "updated": "date",
    "updated_at": "str_quoted",
    # One ref, or a YAML list of them.
    "jira": "refs",
    "pr": "refs",
}

VALID_STATUS = ("active", "done", "archived", "cancelled")
VALID_KIND = ("task", "reading", "review")
# Kinds that live in their own tab and stay off the board and its ranking.
SIDE_KINDS = ("reading", "review")

_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---[ \t]*\n?", re.DOTALL)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_LOG_HEADING_RE = re.compile(r"^##+\s+Log\s*$", re.MULTILINE)


# --------------------------------------------------------------------------
# value formatting
# --------------------------------------------------------------------------

def _fmt(value: Any, style: str) -> str:
    """Render a Python value the way the existing task files write it.

    Dates are single-quoted, absent values are the literal `null`, booleans are
    lowercase. Matching the existing style is what keeps a field edit to a
    one-line diff.
    """
    if value is None:
        return "null"
    if style == "refs" and isinstance(value, (list, tuple)):
        return "[" + ", ".join(_fmt(item, "str") for item in value) + "]"
    if style == "bool":
        return "true" if bool(value) else "false"
    if style in ("int", "int_or_null"):
        return str(int(value))
    if style in ("date", "date_or_null"):
        if isinstance(value, (dt.date, dt.datetime)):
            value = value.strftime("%Y-%m-%d")
        return "'%s'" % str(value).strip()
    if style == "str_quoted":
        return "'%s'" % str(value).strip().replace("'", "''")
    text = str(value)
    if text == "":
        return '""'
    # Quote anything YAML would otherwise reinterpret as a non-string.
    if _DATE_RE.match(text) or text.lower() in (
        "null", "none", "true", "false", "yes", "no", "on", "off", "~"
    ):
        return "'%s'" % text
    if re.search(r"[:#\[\]{}&*!|>'\"%@`]|^[-?]| $|^ ", text):
        return '"%s"' % text.replace("\\", "\\\\").replace('"', '\\"')
    return text


def coerce(field: str, raw: Any) -> Any:
    """Validate and normalize a value arriving from the website.

    Raises ValueError with a message meant for the owner. A rejected intent
    surfaces on the site.
    """
    style = SCALAR_FIELDS.get(field)
    if style is None:
        raise ValueError(f"field not editable: {field}")

    if style == "refs" and isinstance(raw, (list, tuple)):
        refs = [str(item).strip() for item in raw if str(item or "").strip()]
        if any(len(ref) > 300 for ref in refs) or len(refs) > 50:
            raise ValueError(f"{field} is too long")
        return refs or None
    if isinstance(raw, str):
        raw = raw.strip()
    if raw in ("", None, "null", "none"):
        if style in ("date_or_null", "int_or_null", "refs"):
            return None
        if style == "bool":
            return False
        raise ValueError(f"{field} cannot be empty")

    if style == "bool":
        if isinstance(raw, bool):
            return raw
        return str(raw).lower() in ("1", "true", "yes", "on")
    if style in ("int", "int_or_null"):
        try:
            number = int(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{field} must be a number, got {raw!r}") from None
        if not 1 <= number <= 200:
            raise ValueError(f"{field} must be between 1 and 200, got {number}")
        return number
    if style in ("date", "date_or_null"):
        if isinstance(raw, (dt.date, dt.datetime)):
            return as_date(raw)
        if not _DATE_RE.match(str(raw)):
            raise ValueError(f"{field} must be YYYY-MM-DD, got {raw!r}")
        try:
            return dt.date.fromisoformat(str(raw))
        except ValueError:
            raise ValueError(f"{field} is not a real date: {raw!r}") from None

    text = str(raw)
    if field == "status" and text not in VALID_STATUS:
        raise ValueError(f"status must be one of {', '.join(VALID_STATUS)}")
    if field == "kind" and text not in VALID_KIND:
        raise ValueError(f"kind must be one of {', '.join(VALID_KIND)}")
    if len(text) > 300:
        raise ValueError(f"{field} is too long ({len(text)} chars, max 300)")
    return text


def as_date(value: Any) -> dt.date | None:
    """Same coercion the service uses, so both agree on what a deadline is."""
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str) and _DATE_RE.match(value.strip()):
        try:
            return dt.date.fromisoformat(value.strip())
        except ValueError:
            return None
    return None


# --------------------------------------------------------------------------
# the task file
# --------------------------------------------------------------------------

class TaskFile:
    """One task's Markdown, editable a field at a time.

    `meta` is the parsed frontmatter and is read-only — mutate through
    `set_field` so the text and the parse stay in step.
    """

    def __init__(self, path: Path, text: str | None = None):
        self.path = Path(path)
        self.text = self.path.read_text() if text is None else text
        match = _FM_RE.match(self.text)
        if not match:
            raise ValueError(f"{self.path.name}: no frontmatter")
        self._fm_text = match.group(1)
        self._body_start = match.end()
        parsed = yaml.safe_load(self._fm_text)
        if not isinstance(parsed, dict):
            raise ValueError(f"{self.path.name}: frontmatter is not a mapping")
        self.meta: dict[str, Any] = parsed
        self.dirty = False

    # -- reading ----------------------------------------------------------

    @property
    def id(self) -> str:
        return str(self.meta.get("id") or self.path.stem)

    @property
    def body(self) -> str:
        return self.text[self._body_start:]

    @property
    def title(self) -> str:
        """First meaningful body line. Mirrors render.title_of, because replies
        and the INDEX must name tasks the way rules/style.md demands — titles,
        never raw slugs."""
        for line in self.body.splitlines():
            line = line.strip().lstrip("#>-* ").strip()
            if line and not line.startswith("**Learnings:**"):
                return line
        return self.id

    def get(self, field: str, default: Any = None) -> Any:
        return self.meta.get(field, default)

    # -- writing ----------------------------------------------------------

    def set_field(self, field: str, value: Any) -> bool:
        """Set one frontmatter field. Returns True if anything changed.

        Replaces the value on the existing line, or inserts a new line in a
        sensible place when the field is absent.
        """
        style = SCALAR_FIELDS.get(field, "str")
        rendered = _fmt(value, style)

        # A list already holding these refs stays as written, block or flow.
        if isinstance(value, list) and self.meta.get(field) == value:
            return False

        # A scalar is a no-op only when its line already reads exactly as it
        # would be written. So an edit also normalizes a value in another style.
        already = re.search(rf"^{re.escape(field)}:[ \t]*{re.escape(rendered)}[ \t]*$",
                            self._fm_text, re.MULTILINE)
        if already:
            return False

        if not self._replace_field(field, rendered):
            self._fm_text = self._insert_field(field, rendered)

        self.meta[field] = value
        self.dirty = True
        return True

    def _replace_field(self, field: str, rendered: str) -> bool:
        """Rewrite one field's value, block lists included.

        A value can span several lines:

            jira:
            - PROJ-5218
            - PROJ-5260

        Replacing only the `jira:` line would leave those items orphaned under
        the next key, which is invalid YAML. So the whole block is replaced.
        """
        lines = self._fm_text.split("\n")
        for i, line in enumerate(lines):
            if not re.match(rf"^{re.escape(field)}:", line):
                continue
            end = i + 1
            while end < len(lines):
                nxt = lines[end]
                # Continuation of a block value: an indented line, or a list
                # item at this level. A new key starts at column zero.
                if nxt.startswith((" ", "\t")) or re.match(r"^-\s", nxt):
                    end += 1
                    continue
                break
            lines[i:end] = [f"{field}: {rendered}"]
            self._fm_text = "\n".join(lines)
            return True
        return False

    def _insert_field(self, field: str, rendered: str) -> str:
        """Put a brand-new field next to its relatives, so the frontmatter
        block stays readable."""
        after = {
            "updated_at": "updated",
            "focus_today": "priority",
            "priority": "project",
            "review": "kind",
            "deprioritized": "priority",
            "project_order": "priority",
            "completed": "updated",
        }.get(field)
        lines = self._fm_text.split("\n")
        if after:
            for i, line in enumerate(lines):
                if line.startswith(f"{after}:"):
                    lines.insert(i + 1, f"{field}: {rendered}")
                    return "\n".join(lines)
        # `tags` and `source` conventionally close the block; stay above them.
        for i, line in enumerate(lines):
            if line.startswith(("tags:", "source:")):
                lines.insert(i, f"{field}: {rendered}")
                return "\n".join(lines)
        lines.append(f"{field}: {rendered}")
        return "\n".join(lines)

    def set_intro(self, text: str) -> bool:
        """Replace everything above `## Log` with `text`.

        That is the task's description. The Log is never touched.
        """
        body = self.body
        match = _LOG_HEADING_RE.search(body)
        tail = body[match.start():] if match else ""
        title = text.strip()
        if not title:
            return False
        new_body = "\n" + title.rstrip() + "\n\n" + (tail or "## Log\n")
        if new_body == body:
            return False
        self.text = self.text[:self._body_start] + new_body
        self.dirty = True
        return True

    def prepend_log(self, message: str, when: dt.datetime | None = None) -> None:
        """Add a dated entry at the top of `## Log`.

        Automated entries carry a time (`YYYY-MM-DD HH:MM`); entries written by
        a human session keep the bare date. Both parse with the same prefix, and
        the presence of a time is itself the provenance signal — see
        rules/tasks.md.
        """
        when = when or dt.datetime.now().astimezone()
        stamp = when.strftime("%Y-%m-%d %H:%M")
        wrapped = _wrap_log(f"- {stamp}: {message}")
        body = self.body
        match = _LOG_HEADING_RE.search(body)
        if match:
            cut = match.end()
            new_body = body[:cut] + "\n" + wrapped + "\n" + body[cut:].lstrip("\n")
        else:
            new_body = body.rstrip("\n") + "\n\n## Log\n" + wrapped + "\n"
        self.text = self.text[:self._body_start] + new_body
        self.dirty = True

    def render(self) -> str:
        return f"---\n{self._fm_text}\n---\n" + self.body

    def save(self) -> None:
        """Atomic write: temp file in the same directory, fsync, rename.

        Same directory matters. Rename is only atomic within a filesystem, and
        a partial write here is a corrupt task.
        """
        import os

        text = self.render()
        # Re-parse before touching the disk. A write that would not read back is
        # a bug in this module, and the invariant checker runs too late to stop
        # it reaching the file.
        check = _FM_RE.match(text)
        if check is None:
            raise ValueError(f"{self.path.name}: rendered text lost its frontmatter")
        probe = yaml.safe_load(check.group(1))
        if not isinstance(probe, dict) or probe.get("id") != self.meta.get("id"):
            raise ValueError(f"{self.path.name}: refusing to write unparseable frontmatter")

        paths.check_repo_write(self.path)
        tmp = self.path.with_name(f".{self.path.name}.tmp")
        with open(tmp, "w") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self.path)
        self.text = text
        self.dirty = False


def _wrap_log(line: str, width: int = 88) -> str:
    """Wrap a Log line the way the existing entries are wrapped."""
    import textwrap

    return "\n".join(textwrap.wrap(
        line, width=width, subsequent_indent="  ", break_long_words=False,
        break_on_hyphens=False,
    )) or line


# --------------------------------------------------------------------------
# loading
# --------------------------------------------------------------------------

def iter_task_files(root: Path) -> list[Path]:
    if not root.is_dir():
        return []
    return [p for p in sorted(root.rglob("*.md")) if p.name.upper() != "INDEX.MD"]


def load_active(repo: Path | None = None) -> list[TaskFile]:
    repo = repo or REPO_ROOT
    out = []
    for path in iter_task_files(repo / "tasks" / "active"):
        try:
            out.append(TaskFile(path))
        except (ValueError, yaml.YAMLError):
            continue
    return out


def find_task(task_id: str, repo: Path | None = None) -> TaskFile | None:
    """Resolve an id to its file. The filename is the id, and the applier's
    invariants keep it that way, so this only probes the places a task lives.

    Uppercase is accepted: some old done tasks keep a `-W` week id."""
    repo = repo or REPO_ROOT
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", task_id):
        return None
    tasks = repo / "tasks"
    candidates = [
        tasks / "active" / f"{task_id}.md",
        tasks / "active" / "reading" / f"{task_id}.md",
        tasks / "active" / "reviews" / f"{task_id}.md",
        tasks / "archived" / f"{task_id}.md",
    ]
    candidates += sorted((tasks / "done").glob(f"*/*/{task_id}.md"))
    for path in candidates:
        if path.is_file():
            try:
                return TaskFile(path)
            except (ValueError, yaml.YAMLError):
                continue
    return None


# --------------------------------------------------------------------------
# ordering and renumbering
# --------------------------------------------------------------------------

def is_focus(task: TaskFile, ref: dt.date) -> bool:
    """rules/tasks.md: an explicit focus_today for today, or any deadline that
    has arrived or passed. Deliberately a wide net — surfacing an overdue task
    makes no claim that it is urgent."""
    if as_date(task.get("focus_today")) == ref:
        return True
    deadline = as_date(task.get("deadline"))
    return deadline is not None and deadline <= ref


_MD_LINK_RE = re.compile(r"\[(.*?)\]\([^)]*\)")


def plain_title(title: str) -> str:
    """A title with Markdown links reduced to their text, for sorting."""
    return _MD_LINK_RE.sub(r"\1", title or "").strip()


def sort_key(task: TaskFile) -> tuple:
    """Explicit rank first, then the soft within-project order, then deadline."""
    priority = task.get("priority")
    priority = priority if isinstance(priority, int) else None
    deadline = as_date(task.get("deadline")) or dt.date.max
    title = plain_title(task.title).lower()
    if priority is not None:
        return (0, priority, 0, deadline, title)
    soft = task.get("project_order")
    soft = soft if isinstance(soft, int) else 10_000
    return (1, 0, soft, deadline, title)


def renumber(tasks: list[TaskFile], ref: dt.date) -> list[tuple[TaskFile, int, int | None]]:
    """Apply the "always top-ranked" rule from rules/tasks.md.

    Every task in the make-progress-today section takes slots 1..N; every other
    ranked task follows at N+1. Tie-break among newly-assigned items: existing
    explicit rankings keep their relative order first, then the rest by
    ascending deadline, oldest first.

    Returns (task, new_priority, old_priority) for tasks whose number changed.
    Nothing is written — the caller decides.
    """
    live = [t for t in tasks if str(t.get("status") or "active") == "active"
            and str(t.get("kind") or "task") not in SIDE_KINDS
            and not t.get("deprioritized")]

    focus = [t for t in live if is_focus(t, ref)]
    focus_ids = {t.id for t in focus}
    ranked = [t for t in live if t.id not in focus_ids and isinstance(t.get("priority"), int)]

    def newcomer_key(task: TaskFile) -> tuple:
        existing = task.get("priority")
        if isinstance(existing, int):
            return (0, existing, dt.date.max)
        return (1, 0, as_date(task.get("deadline")) or dt.date.max)

    focus.sort(key=newcomer_key)
    ranked.sort(key=sort_key)

    changes = []
    for index, task in enumerate(focus + ranked, start=1):
        old = task.get("priority")
        old = old if isinstance(old, int) else None
        if old != index:
            changes.append((task, index, old))
    return changes


# --------------------------------------------------------------------------
# the shared views
# --------------------------------------------------------------------------
# Pure functions over task records. A record is anything with `.id` and `.get(name)`
# (a TaskFile, or the website's Task). The index builders below render text from
# them, and service/app/store.py wraps their results for the website, so the two
# cannot drift. `key` is the sort key: callers whose records are not TaskFiles pass
# their own.

@dataclass
class BoardSections:
    focus: list[Any]
    ranked: list[Any]
    grouped: dict[str, list[Any]]
    deprioritized: list[Any]
    total: int


def split_kinds(tasks: list[Any]) -> tuple[list[Any], list[Any], list[Any]]:
    """Active tasks as (board, reading, reviews). The board holds every other kind."""
    live = [t for t in tasks if str(t.get("status") or "active") == "active"]
    return ([t for t in live if str(t.get("kind") or "task") not in SIDE_KINDS],
            [t for t in live if str(t.get("kind") or "task") == "reading"],
            [t for t in live if str(t.get("kind") or "task") == "review"])


def board_sections(board: list[Any], ref: dt.date, key: Callable[[Any], Any] = sort_key,
                   ) -> BoardSections:
    """Split board tasks as rules/tasks.md says. Deprioritized tasks stay visible but go
    last. Then focus, then ranked, then the rest grouped by project. Nothing appears
    twice. Each list is sorted by `key`."""
    deprioritized = sorted([t for t in board if t.get("deprioritized")], key=key)
    depri_ids = {t.id for t in deprioritized}
    board = [t for t in board if t.id not in depri_ids]

    focus = sorted([t for t in board if is_focus(t, ref)], key=key)
    focus_ids = {t.id for t in focus}
    rest = [t for t in board if t.id not in focus_ids]
    ranked = sorted([t for t in rest if isinstance(t.get("priority"), int)], key=key)
    ranked_ids = {t.id for t in ranked}

    grouped: dict[str, list[Any]] = {}
    for task in rest:
        if task.id not in ranked_ids:
            grouped.setdefault(str(task.get("project") or "unassigned"), []).append(task)
    for bucket in grouped.values():
        bucket.sort(key=key)
    return BoardSections(focus, ranked, grouped, deprioritized, len(board))


def ordered_projects(slugs: Iterable[str], names: dict[str, str],
                     order: dict[str, int]) -> list[str]:
    """Project slugs in board order: the order set on each project page, then by name."""
    return sorted(slugs, key=lambda s: (order.get(s, 10_000),
                                        names.get(s, s or "Unassigned").lower()))


def newest_first(tasks: list[Any]) -> list[Any]:
    """Reading and review tasks, newest `created` first, ties by id."""
    out = sorted(tasks, key=lambda t: t.id)
    out.sort(key=lambda t: str(as_date(t.get("created")) or ""), reverse=True)
    return out


# --------------------------------------------------------------------------
# the index
# --------------------------------------------------------------------------


def _deadline_cell(task: TaskFile, ref: dt.date) -> str:
    deadline = as_date(task.get("deadline"))
    if deadline is None:
        return "—"
    if deadline < ref:
        days = (ref - deadline).days
        return f"{deadline} (overdue {days} day{'s' if days != 1 else ''})"
    if deadline == ref:
        return f"{deadline} (today)"
    return str(deadline)


def build_index(tasks: list[TaskFile], ref: dt.date, project_names: dict[str, str],
                repo: Path | None = None) -> str:
    """Render tasks/INDEX.md.

    A pure function of `tasks/active/**` in `repo`. Project order, the open
    questions and the owner's name come from that same repo. It is regenerated
    in the same run that changes a task, so it cannot lag the files.
    """
    repo = repo or REPO_ROOT
    owner = owner_name(repo)
    board, reading, reviews = split_kinds(tasks)
    sections = board_sections(board, ref)
    focus, ranked = sections.focus, sections.ranked
    grouped, deprioritized = sections.grouped, sections.deprioritized

    out = [
        "---",
        f"generated: '{ref}'  # regenerated by bin/alfred apply"
        + ("; history in tasks/INDEX-CHANGELOG.md"
           if (repo / "tasks" / "INDEX-CHANGELOG.md").is_file() else ""),
        "---",
        "",
        "# Task index (generated)",
        "",
        "Generated from `tasks/active/**` by `bin/alfred apply` on every run that",
        "touches a task. Read this for a cheap overview; read the task file itself before",
        "treating its body or `## Log` as ground truth.",
        "",
        "Reading tasks (`kind: reading`) and review tasks (`kind: review`) are summarized at",
        "the bottom. The full lists are `tasks/active/reading/INDEX.md` and",
        "`tasks/active/reviews/INDEX.md`.",
        "",
        "Legend: P = priority (1 = highest).",
        "",
    ]

    def table(rows: list[TaskFile]) -> list[str]:
        lines = ["| P | id | project | deadline | title |",
                 "|---|----|---------|----------|-------|"]
        for task in rows:
            priority = task.get("priority")
            priority = str(priority) if isinstance(priority, int) else ""
            lines.append("| %s | %s | %s | %s | %s |" % (
                priority, task.id, task.get("project") or "—",
                _deadline_cell(task, ref), task.title.replace("|", "\\|")[:90],
            ))
        return lines

    if focus:
        out += [f"## 🎯 Make progress today ({ref})", ""] + table(focus) + [""]
    if ranked:
        out += ["## Ranked (priority set)", ""] + table(ranked) + [""]

    if grouped:
        out += ["## Unranked, by project", ""]
        order = project_order(repo)
        for slug in ordered_projects(grouped, project_names, order):
            out += [f"### {project_names.get(slug, slug)}", ""]
            out += table(grouped[slug]) + [""]

    if deprioritized:
        out += [
            f"## Deprioritized (explicitly, per {owner} — still tracked, not hidden)",
            "",
        ] + table(deprioritized) + [""]

    questions = repo / "tasks" / "OPEN-QUESTIONS.md"
    if questions.is_file():
        open_count = sum(
            1 for line in questions.read_text().split("\n")
            if line.startswith("- [ ]")
        )
        if open_count:
            out += [
                f"## Open questions ({open_count})",
                "",
                f"See `tasks/OPEN-QUESTIONS.md` — things waiting on an answer from {owner}.",
                "",
            ]

    if reading:
        out += [
            "## Reading list",
            "",
            f"{len(reading)} active reading tasks. See "
            "`tasks/active/reading/INDEX.md` for the full list and the surfacing rule.",
            "",
        ]

    if reviews:
        out += [
            "## Review list",
            "",
            f"{len(reviews)} active review tasks. See "
            "`tasks/active/reviews/INDEX.md` for the full list.",
            "",
        ]

    out += [f"Totals: {sections.total} active tasks, {len(reading)} reading, "
            f"{len(reviews)} reviews.", ""]
    return "\n".join(out)


def build_reading_index(tasks: list[TaskFile], ref: dt.date,
                        repo: Path | None = None) -> str:
    """Render tasks/active/reading/INDEX.md from the active `kind: reading` tasks.

    The review list (`review: true`) first, then the surfacing rule, then every
    reading task, newest first.
    """
    owner = owner_name(repo)
    reading = newest_first(split_kinds(tasks)[1])

    def table(rows: list[TaskFile]) -> list[str]:
        lines = ["| id | project | created | topic |",
                 "|----|---------|---------|-------|"]
        for task in rows:
            lines.append("| %s | %s | %s | %s |" % (
                task.id, task.get("project") or "—", as_date(task.get("created")) or "—",
                task.title.replace("|", "\\|")[:90]))
        return lines

    review = [t for t in reading if t.get("review")]
    out = [
        "---",
        f"generated: '{ref}'  # regenerated by bin/alfred apply",
        "---",
        "",
        "# Reading list (full index)",
        "",
        "Generated from the `kind: reading` tasks by `bin/alfred apply`. Never hand-edit it.",
        "All of them live under `tasks/active/reading/`. Don't list all of these in a normal",
        "task overview. Surface only a handful (see \"Surfacing rule\" below) and mention the",
        "rest exists. Read this file for a quick overview, and `Read` an individual file when",
        "the body or doc link is needed.",
        "",
        "## Review list",
        "",
        f"Reading tasks with `review: true`: the subset {owner} wants read first. When",
        "showing the reading list (or \"what are my tasks\"), surface every one of these",
        "first, ahead of the normal rotation pick below.",
        "",
    ]
    out += (table(review) if review else ["_(none)_"]) + [""]
    out += [
        "## Surfacing rule",
        "",
        "When showing \"what are my tasks\" or similar, pick about 5-7 items to surface,",
        "preferring, in rough order:",
        "",
        "1. Recency. Newer `created` dates first.",
        "2. Relevance. Topics tied to the owner's current work.",
        "3. A little diversity. Mix in at least one item outside the recent and relevant",
        "   bucket, so the surfaced list doesn't feel monotonous.",
        "",
        "Rotate the picks over time. Repeating a pick on the same day is fine. Over several",
        "days, prefer items that haven't been shown recently.",
        "",
        f"## All reading tasks ({len(reading)})",
        "",
    ]
    out += table(reading) + [""]
    return "\n".join(out)


def build_reviews_index(tasks: list[TaskFile], ref: dt.date,
                        repo: Path | None = None) -> str:
    """Render tasks/active/reviews/INDEX.md from the active `kind: review` tasks.

    Reviews (docs, and PR reviews asked for outside GitHub) are off the board, so this is
    their cheap overview. Newest first.
    """
    reviews = newest_first(split_kinds(tasks)[2])
    lines = ["| id | project | created | title |",
             "|----|---------|---------|-------|"]
    for task in reviews:
        lines.append("| %s | %s | %s | %s |" % (
            task.id, task.get("project") or "—",
            as_date(task.get("created")) or "—", task.title.replace("|", "\\|")[:90]))
    out = [
        "---",
        f"generated: '{ref}'  # regenerated by bin/alfred apply",
        "---",
        "",
        "# Review list (full index)",
        "",
        "Generated from the `kind: review` tasks by `bin/alfred apply`. Never hand-edit it.",
        "All of them live under `tasks/active/reviews/`. They are docs, and PR reviews asked for outside",
        "GitHub, waiting on a review. They stay off the board and out of the ranking. Show them when asked about",
        "reviews. Mention the count in a normal task overview.",
        "",
        f"## All review tasks ({len(reviews)})",
        "",
    ] + lines + [""]
    return "\n".join(out)


def build_people_index(repo: Path | None = None) -> str:
    """Render memory/people.md from memory/people/*.md.

    Same pattern as tasks/INDEX.md. The per-person files are the data, and this
    is the cheap read for an interactive session.
    """
    repo = repo or REPO_ROOT
    root = repo / "memory" / "people"
    people = []
    for path in sorted(root.glob("*.md")) if root.is_dir() else []:
        try:
            person = TaskFile(path)
        except (ValueError, yaml.YAMLError):
            continue
        people.append(person)

    out = [
        "# People",
        "",
        "**Generated** from `memory/people/*.md` by `bin/alfred apply`. Edit a",
        "person's own file, never this one.",
        "",
        f"Standing rule, per {owner_name(repo)}: maintain a note on every person who",
        "comes up, automatically, without asking. One file per person, so two edits",
        "in one run never collide and `git log --follow` shows one person's history.",
        "",
        f"## {len(people)} people",
        "",
    ]
    for person in sorted(people, key=lambda p: str(p.get("name") or p.path.stem).lower()):
        name = str(person.get("name") or person.path.stem)
        slug = str(person.get("slug") or person.path.stem)
        bits = []
        for field in ("role", "org"):
            value = str(person.get(field) or "").strip()
            if value:
                bits.append(value)
        slack = str(person.get("slack_id") or "").strip()
        if slack:
            bits.append(f"`<@{slack}>`")
        summary = ""
        for line in person.body.splitlines():
            line = line.strip()
            if line.startswith("- ") and "migrated from" not in line:
                summary = line[2:]
                if summary.startswith("note: "):
                    summary = summary[6:]
                break
        meta = (" — " + ", ".join(bits)) if bits else ""
        tail = (" — " + summary) if summary else ""
        out.append(f"- [**{name}**](people/{slug}.md){meta}{tail}")
    return "\n".join(out) + "\n"


def project_order(repo: Path | None = None) -> dict[str, int]:
    """slug -> position, from each projects/<slug>.md `order:` field.

    Kept on the project's own page. Reordering touches one file per moved
    project, and `git log --follow` shows a project's own history.
    """
    repo = repo or REPO_ROOT
    root = repo / "projects"
    out: dict[str, int] = {}
    for path in sorted(root.glob("*.md")) if root.is_dir() else []:
        try:
            meta = yaml.safe_load(_FM_RE.match(path.read_text()).group(1))  # type: ignore[union-attr]
        except Exception:
            continue
        if isinstance(meta, dict) and isinstance(meta.get("order"), int):
            out[str(meta.get("slug") or path.stem)] = int(meta["order"])
    return out


def load_config(repo: Path | None = None) -> dict[str, Any]:
    """config.yaml as a dict. {} when it is missing or does not parse."""
    path = (repo or REPO_ROOT) / "config.yaml"
    if not path.is_file():
        return {}
    try:
        cfg = yaml.safe_load(path.read_text())
    except yaml.YAMLError:
        return {}
    return cfg if isinstance(cfg, dict) else {}


def _owner(repo: Path | None) -> dict[str, Any]:
    owner = load_config(repo).get("owner")
    return owner if isinstance(owner, dict) else {}


def owner_name(repo: Path | None = None) -> str:
    """`owner.name` from config.yaml, or "the owner" when it is not set.

    The generated indexes name the owner. A copy of this repo made for someone
    else must never carry the original owner's name.
    """
    return str(_owner(repo).get("name") or "").strip() or "the owner"


def owner_tz(repo: Path | None = None) -> dt.tzinfo:
    """`owner.timezone` from config.yaml, or the host's local zone."""
    name = str(_owner(repo).get("timezone") or "").strip()
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name)
        except Exception:
            pass
    return dt.datetime.now().astimezone().tzinfo or dt.timezone.utc


def today(repo: Path | None = None) -> dt.date:
    """Today in the owner's timezone. The website and the applier both use it,
    so they agree on "today" near midnight."""
    return dt.datetime.now(owner_tz(repo)).date()


def project_names(repo: Path | None = None) -> dict[str, str]:
    cfg = load_config(repo)
    names: dict[str, str] = {}
    for key in ("projects", "archived_projects"):
        block = cfg.get(key) or {}
        if isinstance(block, dict):
            names.update({str(k): str(v) for k, v in block.items()})
    return names
