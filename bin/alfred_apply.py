#!/usr/bin/env python3
"""The single writer for website edits. Turns queued intents into one commit.

The web service can't write the repo (it is mounted `:ro`). This applies what
it queues, with no model, no network and no credentials. So the process that
changes the record from a browser click cannot be talked into anything.

Every website edit is a scalar assignment into YAML: set a status, set a
deadline, renumber a list, append a Log line. A model adds nothing to that.
Judgment calls arrive as *proposals* and wait for the owner on /review.

Order of operations, and each line is load-bearing:

  1. flock, so two runs can't interleave.
  2. Defer while the loop session holds the lease.
  3. Refuse on a dirty tree. A human session is mid-edit, and `git add -A`
     would sweep their work into an automated commit.
  4. Claim pending/ into inflight/ by rename.
  5. Apply each intent: ledger check, field-level conflict check, then write.
  6. Renumber, and regenerate the generated indexes.
  7. Check invariants. Any failure aborts the whole batch before committing.
  8. Commit with [auto] and trailers. Never commit a no-op.

    bin/alfred_apply.py              # drain the queue once, and reindex
    bin/alfred_apply.py --dry-run    # say what would change, write nothing
                                     # (runs in a throwaway clone; see preview())
    bin/alfred_apply.py --loop       # drain as edits arrive (the apply-loop)
    bin/alfred_apply.py --tidy       # renumber and reindex in place, no commit
    bin/alfred_apply.py --event JSON # append one journal/events line
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import alfred_queue as Q  # noqa: E402
import alfred_rules as R  # noqa: E402

REPO_ROOT = Path(os.environ.get("ALFRED_DATA_ROOT", str(R.REPO_ROOT)))
EVENTS_DIR = REPO_ROOT / "journal" / "events"

class Abort(Exception):
    """Raised when the batch must not be committed."""


# --------------------------------------------------------------------------
# git
# --------------------------------------------------------------------------

def git(*args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", "-C", str(REPO_ROOT), *args],
        capture_output=True, text=True, timeout=120,
    )
    if check and result.returncode != 0:
        raise Abort(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip()


def working_tree_dirty() -> str:
    return git("status", "--porcelain")


# --------------------------------------------------------------------------
# events
# --------------------------------------------------------------------------

# Event files written this run. append_event is called from deep inside the op
# handlers, which have no access to `touched`, so they register here and
# _finish merges it in. Without this a failure-only run leaves the repo dirty
# and wedges every later run on the dirty-tree check.
_EVENT_PATHS: set[Path] = set()


def append_event(**fields: Any) -> None:
    """One line in journal/events/YYYY-MM.jsonl.

    This is where real timestamps live. Task frontmatter keeps a date-only
    `updated:` with `updated_at:` beside it, and this log is the full-fidelity
    record. Monthly files stay small and never merge badly.
    """
    EVENTS_DIR.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().astimezone()
    record = {"ts": now.isoformat(timespec="seconds"), **fields}
    path = EVENTS_DIR / f"{now:%Y-%m}.jsonl"
    with open(path, "a") as handle:
        handle.write(json.dumps(record, default=str) + "\n")
    _EVENT_PATHS.add(path)


# --------------------------------------------------------------------------
# conflict detection
# --------------------------------------------------------------------------

def conflicts(task: R.TaskFile, intent: dict[str, Any]) -> list[str]:
    """Field-granularity merge check.

    What matters is whether a field *this intent changes* has moved since the
    client read it. An appended Log line, or a change to another field, is no
    conflict.
    """
    base = intent.get("base") or {}
    out = []
    for field, expected in base.items():
        if field not in (intent.get("changes") or {}):
            continue
        current = task.get(field)
        if _canon(field, current) != _canon(field, expected):
            out.append(f"{field}: expected {expected!r}, found {current!r}")
    return out


def _canon(field: str, value: Any) -> Any:
    """Comparison form for the conflict check.

    YAML gives `True` where a form gives "1", and a date where a form gives a
    string. alfred_rules.coerce reads both the same way.
    """
    try:
        return R.coerce(field, value)
    except ValueError:
        return None if value in (None, "") else str(value)


# --------------------------------------------------------------------------
# the ops
# --------------------------------------------------------------------------

def apply_intent(intent: dict[str, Any], ref: dt.date, touched: set[Path]) -> str:
    op = str(intent.get("op") or "")
    if op not in Q.OPS:
        raise Abort(f"unknown op {op!r}")
    handler = {
        "task.update": _op_task_update,
        "task.note": _op_task_note,
        "task.describe": _op_task_describe,
        "task.create": _op_task_create,
        "rank.set": _op_rank_set,
        "project.rank": _op_project_rank,
        "project.create": _op_project_create,
        "project.note": _op_project_note,
        "person.upsert": _op_person_upsert,
    }[op]
    return handler(intent, ref, touched)


def _target_id(intent: dict[str, Any]) -> str:
    value = str((intent.get("target") or {}).get("id") or "").strip()
    if not Q.valid_slug(value):
        raise Abort(f"invalid target id {value!r}")
    return value


def _stamp(task: R.TaskFile, ref: dt.date) -> None:
    now = dt.datetime.now().astimezone()
    task.set_field("updated", ref)
    task.set_field("updated_at", now.isoformat(timespec="seconds"))


def _op_task_update(intent, ref, touched) -> str:
    task_id = _target_id(intent)
    task = R.find_task(task_id, REPO_ROOT)
    if task is None:
        raise Abort(f"no such task: {task_id}")

    changes = intent.get("changes") or {}
    if not changes:
        raise Abort("task.update with no changes")

    bad = conflicts(task, intent)
    if bad:
        raise Abort("changed underneath this edit — " + "; ".join(bad))

    applied = []
    for field, raw in changes.items():
        value = R.coerce(field, raw)
        if task.set_field(field, value):
            applied.append(f"{field}={value}")

    if not applied:
        return f"{task_id}: already current"

    if changes.get("status") == "done" and not task.get("completed"):
        task.set_field("completed", ref)

    _stamp(task, ref)
    note = (intent.get("note") or "").strip()
    fields = ", ".join(applied)
    task.prepend_log(f"{note} [{fields}]" if note else f"website: {fields}")
    task.save()
    touched.add(task.path)

    new_path = _relocate(task, ref, touched)
    append_event(actor=intent.get("origin", "web"), kind="task.update",
                 target=task_id, summary=", ".join(applied),
                 intent=intent.get("intent_id"))
    return f"{task_id}: {', '.join(applied)}" + (f" -> {new_path}" if new_path else "")


def _relocate(task: R.TaskFile, ref: dt.date, touched: set[Path]) -> str:
    """Put the file where its status says it belongs, in either direction.

    active -> tasks/active/ (or active/reading/ or active/reviews/ by kind);
    done -> tasks/done/YYYY/MM/ by completion month;
    archived and cancelled -> tasks/archived/. All of it per `rules/tasks.md`,
    and all a pure function of the status field. So setting an archived task
    back to `active` brings it back onto the board.
    """
    status = str(task.get("status") or "active")
    if status == "active":
        kind = str(task.get("kind") or "task")
        dest_dir = REPO_ROOT / "tasks" / "active"
        if kind in ("reading", "review"):
            dest_dir = dest_dir / ("reading" if kind == "reading" else "reviews")
    elif status == "done":
        completed = R.as_date(task.get("completed")) or ref
        dest_dir = REPO_ROOT / "tasks" / "done" / f"{completed:%Y}" / f"{completed:%m}"
    else:
        dest_dir = REPO_ROOT / "tasks" / "archived"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / task.path.name
    if dest.resolve() == task.path.resolve():
        return ""
    git("mv", str(task.path.relative_to(REPO_ROOT)), str(dest.relative_to(REPO_ROOT)))
    touched.add(dest)
    touched.discard(task.path)
    task.path = dest
    return str(dest.relative_to(REPO_ROOT))


def _op_task_note(intent, ref, touched) -> str:
    task_id = _target_id(intent)
    task = R.find_task(task_id, REPO_ROOT)
    if task is None:
        raise Abort(f"no such task: {task_id}")
    note = (intent.get("note") or "").strip()
    if not note:
        raise Abort("task.note with no text")
    if len(note) > Q.MAX_NOTE:
        raise Abort(f"note too long ({len(note)} bytes)")
    task.prepend_log(note)
    _stamp(task, ref)
    task.save()
    touched.add(task.path)
    append_event(actor=intent.get("origin", "web"), kind="task.note",
                 target=task_id, summary=note[:200], intent=intent.get("intent_id"))

    # The loop session reviews every note the owner writes.
    Q.queue_note_for_review(task_id, note, str(intent.get("intent_id") or ""))

    return f"{task_id}: note added"


def _op_task_describe(intent, ref, touched) -> str:
    """Set a task's description — the text above its `## Log`.

    Separate from task.note because it replaces. The Log is the append-only
    record. The description is a statement of what the task is.
    """
    task_id = _target_id(intent)
    task = R.find_task(task_id, REPO_ROOT)
    if task is None:
        raise Abort(f"no such task: {task_id}")
    text = str((intent.get("payload") or {}).get("body") or "").strip()
    if not text:
        raise Abort("task.describe with no text")
    if len(text) > 8000:
        raise Abort(f"description too long ({len(text)} bytes)")

    before = task.title
    if not task.set_intro(text):
        return f"{task_id}: description unchanged"
    _stamp(task, ref)
    # Worth a Log line. This rewrites existing content, so the Log keeps the
    # previous first line.
    task.prepend_log(f"description set from the website (was: {before[:120]})")
    task.save()
    touched.add(task.path)
    append_event(actor=intent.get("origin", "web"), kind="task.describe",
                 target=task_id, summary=text[:200], intent=intent.get("intent_id"))
    return f"{task_id}: description set"


def _op_task_create(intent, ref, touched) -> str:
    payload = intent.get("payload") or {}
    slug = str((intent.get("target") or {}).get("id") or "").strip()
    if not Q.valid_slug(slug):
        raise Abort(f"invalid task id {slug!r}")
    if R.find_task(slug, REPO_ROOT) is not None:
        raise Abort(f"task already exists: {slug}")

    title = str(payload.get("title") or "").strip()
    if not title:
        raise Abort("task.create needs a title")
    project = str(payload.get("project") or "").strip()
    names = R.project_names(REPO_ROOT)
    if project and project not in names:
        raise Abort(f"unknown project {project!r} — create the project first")

    kind = R.coerce("kind", payload.get("kind") or "task")
    dest_dir = REPO_ROOT / "tasks" / "active" / {"reading": "reading", "review": "reviews"}.get(kind, "")
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"{slug}.md"

    lines = [
        "---",
        f"id: {slug}",
        f"kind: {kind}",
        f"project: {project}" if project else "project: ''",
        "status: active",
        "priority: null",
        "deadline: null",
        f"created: '{ref}'",
        f"updated: '{ref}'",
        "completed: null",
        "jira: null",
        "pr: null",
        "tags: []",
        "source: website",
        "---",
        "",
        title,
        "",
        "## Log",
        "",
    ]
    path.write_text("\n".join(lines))

    task = R.TaskFile(path)
    # jira/pr make this task the tracker for that artifact. Without them the
    # sweep cannot tell it is covered, and opens a duplicate.
    for field in ("deadline", "priority", "focus_today", "jira", "pr"):
        if payload.get(field) not in (None, ""):
            task.set_field(field, R.coerce(field, payload[field]))

    detail = str(payload.get("body") or intent.get("note") or "").strip()
    task.prepend_log("created from the website" + (f" — {detail[:600]}" if detail else ""))
    _stamp(task, ref)
    task.save()
    touched.add(path)
    append_event(actor=intent.get("origin", "web"), kind="task.create",
                 target=slug, summary=title[:200], intent=intent.get("intent_id"))
    return f"{slug}: created"


def _op_rank_set(intent, ref, touched) -> str:
    """Drag-and-drop. One intent carries the whole resulting order.

    N separate priority writes would each be stale by the time the next applied,
    because `rules/tasks.md` renumbers the entire list whenever the set changes.
    One intent means one renumbering pass.

    `scope` decides which field it writes. The focus and ranked lists set
    `priority`, the global ranking the owner sets deliberately. A project group sets
    `project_order`, a soft position that only orders that project's own tasks
    and never promotes one into the ranked list.
    """
    payload = intent.get("payload") or {}
    scope = str(payload.get("scope") or "board")
    field = "project_order" if scope.startswith("project:") else "priority"
    order = payload.get("order") or []
    if not isinstance(order, list) or not order:
        raise Abort("rank.set needs an order list")
    if len(order) > 300:
        raise Abort(f"rank.set order too long ({len(order)})")

    seen: set[str] = set()
    tasks = []
    for task_id in order:
        task_id = str(task_id)
        if task_id in seen:
            raise Abort(f"duplicate id in order: {task_id}")
        seen.add(task_id)
        task = R.find_task(task_id, REPO_ROOT)
        if task is None:
            raise Abort(f"no such task in order: {task_id}")
        tasks.append(task)

    changed = []
    for index, task in enumerate(tasks, start=1):
        if task.set_field(field, index):
            _stamp(task, ref)
            task.save()
            touched.add(task.path)
            changed.append(f"{task.id}->{index}")

    if not changed:
        return f"{scope}: already in that order"
    append_event(actor=intent.get("origin", "web"), kind="rank.set",
                 target=scope, summary=f"{len(changed)} moved ({field})",
                 intent=intent.get("intent_id"))
    return f"{scope}: " + ", ".join(changed[:8]) + (" …" if len(changed) > 8 else "")


def _op_project_rank(intent, ref, touched) -> str:
    """Order the project sections themselves.

    The position lives on each projects/<slug>.md as `order:`, so moving one
    project touches one file and `git log --follow` still shows that project's
    own history. config.yaml stays a slug-to-name map.
    """
    order = (intent.get("payload") or {}).get("order") or []
    if not isinstance(order, list) or not order:
        raise Abort("project.rank needs an order list")
    if len(order) > 200:
        raise Abort(f"project.rank order too long ({len(order)})")

    seen: set[str] = set()
    pages = []
    for slug in order:
        slug = str(slug)
        if slug in seen:
            raise Abort(f"duplicate slug in order: {slug}")
        seen.add(slug)
        if not Q.valid_slug(slug):
            raise Abort(f"invalid project slug: {slug}")
        path = REPO_ROOT / "projects" / f"{slug}.md"
        if not path.is_file():
            raise Abort(f"no such project: {slug}")
        pages.append(R.TaskFile(path))

    changed = []
    for index, page in enumerate(pages, start=1):
        if page.set_field("order", index):
            page.save()
            touched.add(page.path)
            changed.append(f"{page.path.stem}->{index}")

    if not changed:
        return "projects: already in that order"
    append_event(actor=intent.get("origin", "web"), kind="project.rank",
                 target="projects", summary=f"{len(changed)} moved",
                 intent=intent.get("intent_id"))
    return "projects: " + ", ".join(changed[:8]) + (" …" if len(changed) > 8 else "")


def _op_project_create(intent, ref, touched) -> str:
    slug = _target_id(intent)
    payload = intent.get("payload") or {}
    name = str(payload.get("name") or slug).strip()
    path = REPO_ROOT / "projects" / f"{slug}.md"
    if path.exists():
        raise Abort(f"project already exists: {slug}")

    objectives = str(payload.get("objectives") or "").strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([
        "---", f"slug: {slug}", f"name: {name}", "status: active", "---", "",
        f"# {name}", "", "## Description", "",
        str(payload.get("description") or "_(to fill in)_"), "",
        "## Objectives", "", objectives or "- _(to fill in)_", "",
        "## Timeline", "", f"- {ref}: created from the website", "",
        "## Notes", "",
    ]))
    touched.add(path)

    # rules/tasks.md: every project slug belongs in config.yaml's map.
    _add_project_to_config(slug, name, touched)
    append_event(actor=intent.get("origin", "web"), kind="project.create",
                 target=slug, summary=name, intent=intent.get("intent_id"))
    return f"{slug}: project created"


def _add_project_to_config(slug: str, name: str, touched: set[Path]) -> None:
    path = REPO_ROOT / "config.yaml"
    text = path.read_text()
    if f"\n  {slug}:" in text:
        return
    lines = text.split("\n")
    try:
        start = next(i for i, line in enumerate(lines) if line.startswith("projects:"))
    except StopIteration:
        return
    # Walk to the last indented entry of the block, so the new slug lands
    # inside `projects:` and not in whatever follows it.
    end = start + 1
    last = start
    while end < len(lines):
        line = lines[end]
        if line.strip() and not line.startswith(" "):
            break
        if line.startswith("  ") and line.strip() and not line.strip().startswith("#"):
            last = end
        end += 1
    lines.insert(last + 1, f"  {slug}: {name}")
    path.write_text("\n".join(lines))
    touched.add(path)


def _op_project_note(intent, ref, touched) -> str:
    slug = _target_id(intent)
    note = (intent.get("note") or "").strip()
    if not note:
        raise Abort("project.note with no text")
    path = REPO_ROOT / "projects" / f"{slug}.md"
    if not path.is_file():
        raise Abort(f"no such project: {slug}")
    text = path.read_text().rstrip("\n")
    if "## Notes" in text:
        head, _, tail = text.partition("## Notes")
        text = head + "## Notes\n\n- " + f"{ref}: {note}" + "\n" + tail.lstrip("\n")
    else:
        text += f"\n\n## Notes\n\n- {ref}: {note}\n"
    path.write_text(text.rstrip("\n") + "\n")
    touched.add(path)
    append_event(actor=intent.get("origin", "web"), kind="project.note",
                 target=slug, summary=note[:200], intent=intent.get("intent_id"))
    return f"{slug}: note added"


def _op_person_upsert(intent, ref, touched) -> str:
    """One file per person.

    A person edit touches exactly one path, so two edits in one run never
    collide, and `git log --follow` works per person.
    """
    slug = _target_id(intent)
    payload = intent.get("payload") or {}
    note = (intent.get("note") or "").strip()
    path = REPO_ROOT / "memory" / "people" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")

    if path.is_file():
        person = R.TaskFile(path)
        for field in ("slack_id", "org", "role", "name"):
            if payload.get(field):
                person.set_field(field, str(payload[field]))
        person.set_field("updated_at", now)
        if note:
            person.prepend_log(note)
        person.save()
        action = "updated"
    else:
        name = str(payload.get("name") or slug).strip()
        lines = ["---", f"slug: {slug}", f"name: {name}"]
        for field in ("role", "org", "slack_id"):
            # Quoted even when empty: a bare `org:` parses as None, and the
            # next set_field on it would then have nothing to match.
            value = str(payload.get(field) or "").replace("'", "''")
            lines.append(f"{field}: '{value}'")
        lines += [f"created: '{ref}'", f"updated_at: '{now}'", "aliases: []", "---", "",
                  name, "", "## Log", ""]
        path.write_text("\n".join(lines))
        if note:
            person = R.TaskFile(path)
            person.prepend_log(note)
            person.save()
        action = "created"

    touched.add(path)
    append_event(actor=intent.get("origin", "web"), kind="person.upsert",
                 target=slug, summary=note[:200] or action,
                 intent=intent.get("intent_id"))
    return f"{slug}: person {action}"


# --------------------------------------------------------------------------
# index + invariants
# --------------------------------------------------------------------------

def renumber_board(ref: dt.date, touched: set[Path]) -> list[str]:
    """Re-apply the "always top-ranked" rule after the set of tasks changes.

    Closing the priority-1 task leaves the rest at 2..N, which `rules/tasks.md`
    forbids: every make-progress-today item takes slots 1..N and the rest follow.
    So this runs on every mutating run.

    No `## Log` line per task, and `updated:` stays as it is. A number that
    shifts because something else closed is no change to this task. The index
    and one event line carry the reshuffle.
    """
    moves = []
    # Only `priority` is renumbered. `project_order` is a soft order the owner set
    # inside one project and nothing else may reshuffle it.
    for task, new, old in R.renumber(R.load_active(REPO_ROOT), ref):
        if task.set_field("priority", new):
            task.save()
            touched.add(task.path)
            moves.append(f"{task.id} {old}->{new}")
    if moves:
        append_event(actor="apply", kind="rank.renumber", target="board",
                     summary=f"{len(moves)} shifted: " + ", ".join(moves[:10]))
    return moves


def reindex(ref: dt.date, touched: set[Path]) -> bool:
    """Regenerate the generated indexes. Returns True if any changed."""
    changed = False
    active = R.load_active(REPO_ROOT)
    for path, text in (
        (REPO_ROOT / "tasks" / "INDEX.md",
         R.build_index(active, ref, R.project_names(REPO_ROOT), repo=REPO_ROOT)),
        (REPO_ROOT / "tasks" / "active" / "reading" / "INDEX.md",
         R.build_reading_index(active, ref, repo=REPO_ROOT)),
        (REPO_ROOT / "tasks" / "active" / "reviews" / "INDEX.md",
         R.build_reviews_index(active, ref, repo=REPO_ROOT)),
        (REPO_ROOT / "memory" / "people.md", R.build_people_index(REPO_ROOT)),
    ):
        if not path.parent.is_dir():
            continue
        if path.is_file() and path.read_text() == text:
            continue
        path.write_text(text)
        touched.add(path)
        changed = True
    return changed


_ID_LINE = re.compile(r"^id:[ \t]*(['\"]?)(.*?)\1[ \t]*$", re.MULTILINE)


def _frontmatter_id(path: Path) -> str:
    """The `id:` value from a task's frontmatter, without a YAML parse.

    Done and archived tasks number over a thousand, and this is all the
    invariants need from them.
    """
    try:
        text = path.read_text()
    except OSError:
        return ""
    end = text.find("\n---", 3)
    match = _ID_LINE.search(text[:end] if text.startswith("---") and end > 0 else "")
    return match.group(2) if match else ""


def check_invariants() -> list[str]:
    """Run before every commit. Any failure aborts the batch.

    These are the properties a corrupted run would break: every task's id is
    its filename and is unique, active tasks are active, ranked priorities are
    contiguous, and the index lists every board task.
    """
    problems = []
    tasks = []
    seen: dict[str, str] = {}
    for sub in ("active", "done", "archived"):
        for path in R.iter_task_files(REPO_ROOT / "tasks" / sub):
            rel = str(path.relative_to(REPO_ROOT))
            if sub == "active":
                # Active tasks are parsed in full: the checks below need them.
                try:
                    task = R.TaskFile(path)
                except Exception as exc:
                    problems.append(f"unparseable: {rel}: {exc}")
                    continue
                tasks.append(task)
                task_id = str(task.meta.get("id") or "")
                if str(task.get("status") or "active") != "active":
                    problems.append(
                        f"{rel}: status {task.get('status')!r} but still in tasks/active")
            else:
                task_id = _frontmatter_id(path)
            if task_id != path.stem:
                problems.append(f"id/filename mismatch: {rel} carries id {task_id!r}")
            if path.stem in seen:
                problems.append(f"duplicate id {path.stem!r} in {rel} and {seen[path.stem]}")
            seen[path.stem] = rel

    board = [t for t in tasks if str(t.get("kind") or "task") not in R.SIDE_KINDS]
    ranked = sorted(
        [t.get("priority") for t in board if isinstance(t.get("priority"), int)]
    )
    if ranked and ranked != list(range(1, len(ranked) + 1)):
        problems.append(
            f"priorities not contiguous 1..N: {ranked[:12]}{' …' if len(ranked) > 12 else ''}"
        )

    index = REPO_ROOT / "tasks" / "INDEX.md"
    if index.is_file():
        # Match the id as a whole table cell, so this cannot pass on an id that
        # merely appears inside a sentence, and cannot fail on letter case.
        cells = set()
        for line in index.read_text().split("\n"):
            if line.startswith("|"):
                cells.update(part.strip() for part in line.split("|"))
        missing = [t.id for t in board if t.id not in cells]
        if missing:
            problems.append(f"INDEX.md missing {len(missing)} task(s): {missing[:5]}")

    return problems


# Generated files are expected to change wholesale, so the truncation guard
# below must not police them. Everything else under tasks/, projects/ and
# memory/ is hand-written prose that should only ever grow or change in place.
GENERATED = {"tasks/INDEX.md", "tasks/active/reading/INDEX.md",
             "tasks/active/reviews/INDEX.md", "memory/people.md"}


def check_no_large_deletions() -> list[str]:
    """Refuse a run that gutted a hand-written file.

    Cheap guard against a truncating write. Scoped to hand-written content
    files. A generated index may legitimately shrink.
    """
    problems = []
    diff = git("diff", "--numstat", "HEAD", check=False)
    for line in diff.split("\n"):
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, removed, path = parts
        if not added.isdigit() or not removed.isdigit():
            continue
        if path in GENERATED:
            continue
        if not path.startswith(("tasks/", "projects/", "memory/")):
            continue
        if int(removed) > 20 and int(removed) > 2 * int(added):
            problems.append(f"{path}: -{removed}/+{added} lines, refusing")
    return problems


# --------------------------------------------------------------------------
# the run
# --------------------------------------------------------------------------

def run() -> int:
    Q.ensure()
    ref = R.today(REPO_ROOT)
    lock_path = Q.root() / ".lock"
    lock = open(lock_path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("already running", file=sys.stderr)
        return 0

    try:
        # The loop session is mid-job, and `git add -A` below would commit its
        # half-done edits under [auto]. Wait for it. The website shows this as
        # "Alfred is working", which needs nothing from the owner.
        held = Q.lease()
        if held:
            Q.write_state(deferred=f"Alfred is working: {held.get('job') or 'a job'}",
                          blocked=None)
            print(f"deferred: the loop session holds the lease ({held.get('job')})",
                  file=sys.stderr)
            return 0
        Q.write_state(deferred=None)

        dirty = working_tree_dirty()
        if dirty:
            # Shown on the website as `blocked`, so the owner knows why nothing
            # saves. `git()` strips its output, so the first porcelain line has
            # lost its leading space. Strip each name after slicing.
            names = [line[2:].strip() for line in dirty.split("\n")[:4] if len(line) > 2]
            Q.write_state(blocked="uncommitted changes in the repo",
                          blocked_detail=", ".join(names))
            print("working tree dirty — an interactive session is mid-edit; skipping",
                  file=sys.stderr)
            print(dirty[:400], file=sys.stderr)
            return 0

        Q.write_state(blocked=None, blocked_detail=None)

        recovered = Q.recover()
        if recovered:
            print(f"recovered {recovered} orphaned intent(s) from a previous run")

        touched: set[Path] = set()
        results: list[str] = []
        applied_ids: list[str] = []

        intents = Q.claim()
        if not intents:
            if reindex(ref, touched):
                return _finish(ref, touched, ["indexes refreshed"], [])
            Q.prune()
            Q.write_state(last_drain=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                          last_error=None)
            print("nothing to do")
            return 0

        done = Q.ledger()
        for intent in intents:
            intent_id = str(intent.get("intent_id") or "")
            if intent_id in done:
                Q.retire(intent, Q.APPLIED)
                results.append(f"{intent_id[:8]}: already applied, skipped")
                continue
            try:
                message = apply_intent(intent, ref, touched)
            except Abort as exc:
                Q.retire(intent, Q.FAILED, error=str(exc))
                results.append(f"FAILED {intent.get('op')} {intent_id[:8]}: {exc}")
                append_event(actor="apply", kind="intent.failed",
                             target=str((intent.get("target") or {}).get("id") or ""),
                             summary=str(exc)[:300], intent=intent_id)
                continue
            except Exception as exc:  # noqa: BLE001 - never let one intent kill the run
                Q.retire(intent, Q.FAILED, error=f"{type(exc).__name__}: {exc}")
                results.append(f"ERROR {intent.get('op')} {intent_id[:8]}: {exc}")
                continue
            results.append(message)
            applied_ids.append(intent_id)
            Q.retire(intent, Q.APPLIED)

        return _finish(ref, touched, results, applied_ids)
    finally:
        try:
            fcntl.flock(lock, fcntl.LOCK_UN)
            lock.close()
        except Exception:
            pass


def _finish(ref, touched, results, applied_ids) -> int:
    for line in results:
        print(" ", line)

    # Event lines count as changes. A run that only recorded failures still has
    # something to commit, and committing it is what keeps the tree clean for
    # the next run.
    touched = set(touched) | _EVENT_PATHS

    # Renumber, then regenerate the indexes, once, for any run that will
    # commit. A failure-only run gets fresh indexes too, so its invariant
    # check reads current ones.
    if touched:
        moves = renumber_board(ref, touched)
        if moves:
            results.append("renumbered: " + ", ".join(moves[:6])
                           + (" …" if len(moves) > 6 else ""))
        reindex(ref, touched)

    if not touched:
        Q.write_state(last_drain=dt.datetime.now().astimezone().isoformat(timespec="seconds"))
        print("no files changed; nothing committed")
        return 0

    problems = check_invariants() + check_no_large_deletions()
    if problems:
        print("\nINVARIANT CHECK FAILED — nothing committed:", file=sys.stderr)
        for problem in problems:
            print("  ✗", problem, file=sys.stderr)
        Q.write_state(last_error="invariant check failed: " + problems[0])
        print("\nrepo left dirty on purpose — inspect, then `git checkout -- .` or fix",
              file=sys.stderr)
        return 1

    run_id = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    summary = results[0] if len(results) == 1 else f"{len(applied_ids)} edits"
    body = "\n".join(f"- {line}" for line in results[:40])
    message = (
        f"[auto] web: {summary}\n\n{body}\n\n"
        f"Alfred-Run: {run_id}\n"
        f"Alfred-Intents: {' '.join(i[:8] for i in applied_ids) or 'none'}\n"
    )
    git("add", "-A")
    if not git("diff", "--cached", "--name-only"):
        print("nothing staged; nothing committed")
        return 0
    subprocess.run(["git", "-C", str(REPO_ROOT), "commit", "-q", "-F", "-"],
                   input=message, text=True, check=True, timeout=120)

    if applied_ids:
        Q.record_applied(applied_ids)
    Q.prune()
    Q.write_state(
        last_drain=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        last_error=None,
        last_commit=git("rev-parse", "--short", "HEAD", check=False),
        # The website says "saved 3 edits" from this. It counts intents, since
        # one edit also rewrites the index and the event log.
        last_applied=len(applied_ids),
        last_summary=summary,
    )
    print(f"\ncommitted {len(touched)} file(s) as {git('rev-parse','--short','HEAD',check=False)}")
    return 0


def preview() -> int:
    """--dry-run: a real run, against copies, then thrown away.

    It never writes the repo or the queue. It clones HEAD and copies the
    queue's pending, inflight and ledger into a temp dir. It runs the ordinary
    applier there, with the same code, guards and commit. Then it prints what
    that commit holds and deletes the temp dir. Uncommitted edits are not in
    the clone, so the preview is of HEAD. A real run also starts from HEAD once
    the tree is clean.
    """
    held = Q.lease()
    if held:
        print(f"note: the loop session holds the lease ({held.get('job')}); "
              "a real run would defer until it is released")
    dirty = working_tree_dirty()
    if dirty:
        print("note: working tree dirty; a real run would skip until it is clean. "
              "Previewing against HEAD, uncommitted edits left alone.")

    tmp = Path(tempfile.mkdtemp(prefix="alfred-dryrun-"))
    try:
        clone, queue = tmp / "repo", tmp / "queue"
        subprocess.run(["git", "clone", "-q", str(REPO_ROOT), str(clone)],
                       check=True, capture_output=True, timeout=300)
        for key, fallback in (("user.name", "alfred dry-run"),
                              ("user.email", "dry-run@localhost")):
            value = git("config", key, check=False) or fallback
            subprocess.run(["git", "-C", str(clone), "config", key, value],
                           check=True, capture_output=True)
        queue.mkdir()
        for name in (Q.PENDING, Q.INFLIGHT):
            source = Q.root() / name
            if source.is_dir():
                shutil.copytree(source, queue / name)
        if (Q.root() / "ledger.json").is_file():
            shutil.copy2(Q.root() / "ledger.json", queue / "ledger.json")

        head = lambda: subprocess.run(  # noqa: E731
            ["git", "-C", str(clone), "rev-parse", "HEAD"],
            capture_output=True, text=True).stdout.strip()
        before = head()
        child = subprocess.run(
            [sys.executable, str(Path(__file__).resolve())],
            env={**os.environ, "ALFRED_DATA_ROOT": str(clone),
                 "ALFRED_STATE_ROOT": str(queue)},
            capture_output=True, text=True, timeout=600)
        print("--dry-run: in a throwaway clone of HEAD, with a copy of the queue:")
        for line in (child.stdout + child.stderr).rstrip().split("\n"):
            print("  " + line)
        if head() != before:
            shown = subprocess.run(
                ["git", "-C", str(clone), "show", "--stat", "--format=%B", "HEAD"],
                capture_output=True, text=True).stdout.rstrip()
            print("\n--dry-run: a real run would commit:\n")
            print(shown)
        else:
            print("\n--dry-run: a real run would commit nothing")
        print("\n--dry-run: nothing written to the repo or the queue")
        return child.returncode
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# Wait this long after seeing work, and start over if more arrives, so a burst
# of clicks lands as one commit. The cap keeps a steady stream moving.
POLL_SECONDS = 10
SETTLE_SECONDS = 10
MAX_SETTLE_SECONDS = 60


def _log(message: str) -> None:
    stamp = dt.datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
    print(f"{stamp}  {message}", flush=True)


def loop() -> int:
    """Drain whenever intents are pending. bin/alfred_boot.sh starts this.

    Each drain is a fresh process, so an edit to this file takes effect on the
    next drain. Its output goes to the same stdout as these lines.
    """
    Q.ensure()
    _log(f"apply-loop: polling {Q.root() / Q.PENDING} every {POLL_SECONDS}s")
    while True:
        time.sleep(POLL_SECONDS)
        try:
            depth = len(Q.pending())
            if not depth:
                continue
            if Q.trigger_is_immediate():
                # The owner pressed "Write now". Batching is for edits that
                # arrive on their own.
                _log("apply-loop: explicit request, skipping the settle window")
            else:
                waited = 0
                while waited < MAX_SETTLE_SECONDS:
                    time.sleep(SETTLE_SECONDS)
                    waited += SETTLE_SECONDS
                    grown = len(Q.pending())
                    if grown == depth:
                        break
                    depth = grown
            _log(f"apply-loop: draining {depth} intent(s)")
            code = subprocess.run([sys.executable, str(Path(__file__).resolve())],
                                  cwd=str(REPO_ROOT), timeout=600).returncode
            if code:
                _log(f"apply-loop: applier exited {code}")
        except Exception as exc:  # noqa: BLE001 - the loop must outlive one bad drain
            _log(f"apply-loop: {type(exc).__name__}: {exc}")
            time.sleep(30)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loop", action="store_true",
                        help="poll the queue and drain it as edits arrive; "
                             "bin/alfred_boot.sh starts this")
    parser.add_argument("--dry-run", action="store_true",
                        help="run the batch in a throwaway clone against a copy of "
                             "the queue, and report what it would commit")
    parser.add_argument("--tidy", action="store_true",
                        help="renumber, rebuild both indexes and check invariants in "
                             "place. No lock, no commit: for the loop session mid-job, "
                             "which commits these files with its own change")
    parser.add_argument("--event", metavar="JSON",
                        help='append one journal/events line, e.g. '
                             '\'{"actor":"loop","kind":"task.update","target":"x","summary":"y"}\'')
    args = parser.parse_args()
    if args.loop:
        return loop()
    if args.event:
        append_event(**json.loads(args.event))
        print(sorted(str(p.relative_to(REPO_ROOT)) for p in _EVENT_PATHS)[0])
        return 0
    if args.tidy:
        ref = R.today(REPO_ROOT)
        touched: set[Path] = set()
        renumber_board(ref, touched)
        reindex(ref, touched)
        touched |= _EVENT_PATHS
        for path in sorted(touched):
            print(path.relative_to(REPO_ROOT))
        problems = check_invariants()
        for problem in problems:
            print(f"INVARIANT: {problem}", file=sys.stderr)
        return 1 if problems else 0
    try:
        if args.dry_run:
            return preview()
        return run()
    except Abort as exc:
        print(f"aborted: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
