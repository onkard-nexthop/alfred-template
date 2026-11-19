"""Alfred's own domain state: everything `applier_agent.py`, `jobs_agent.py` and
`collectors.py` share that isn't generic queue/host plumbing (that's `alfred/queue.py`,
`alfred/paths.py` and friends, byte-identical with Warden and Herald).

This module imports neither `applier_agent` nor `jobs_agent`, and they import this instead
of each other — see the S10B follow-up report for why (a circular import between the two).

What lives here:
- git and repo-event helpers (`git`, `working_tree_dirty`, `changed_paths`, `path_changed`,
  `commit_paths`, `append_event`);
- the tidy pipeline (`renumber_board`, `reindex`, `check_invariants`,
  `check_no_large_deletions`, `tidy`) — the "always top-ranked" rule and the generated
  indexes, run before every commit, model job or website drain alike;
- website-intent bookkeeping that isn't a queue request: `ledger.json` (applied ids, so a
  replay is a no-op), `state.json` (per-source freshness, the last drain, what's deferred or
  blocked), `watermarks.json`, `proposals/` (edits a loop job was unsure of, awaiting
  /review), `failed/` (intents that could not be applied, also awaiting /review);
- notes waiting for the `note-review` job (`queue_note_for_review`, `notes_for_review`,
  `retire_note`);
- `loop_config`, `end_sweep` (the sweep's own bookkeeping after its commit).
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from . import cron, gitops, paths
from . import queue as Q
from . import rules as R

REPO_ROOT = paths.repo_root()
EVENTS_DIR = REPO_ROOT / "journal" / "events"

OPS = ("task.update", "task.note", "task.describe", "task.create", "rank.set",
       "project.rank", "project.create", "project.note", "person.upsert")

# The job kinds the waiter claims for the model. A claimed one is the lease: the applier
# defers website drains while any of these sits in queue/claimed/, the way the old
# busy.json lease used to, so a commit never lands under [loop] mid-job.
WAITER_KINDS = ("sweep", "ask", "note-review", "reporter")

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,80}$")
MAX_NOTE = 8192
DEFAULT_SWEEP_CRON = "3 8 * * *"


_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_REPORT_BODY = 200_000


def valid_date(value: str) -> bool:
    return bool(_DATE_RE.match(value or ""))


def valid_slug(value: str) -> bool:
    return bool(_ID_RE.match(value or ""))


class Abort(Exception):
    """Raised when one intent, or a tidy pass, must not be committed."""


# ---- git -----------------------------------------------------------------------------

def git(*args: str, check: bool = True) -> str:
    result = subprocess.run(["git", "-C", str(REPO_ROOT), *args],
                            capture_output=True, text=True, timeout=120)
    if check and result.returncode != 0:
        raise Abort(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip()


def git_write(*args: str, check: bool = True) -> str:
    """Like `git`, but for a command that writes the index or refs (`add`, `mv`, `commit`).
    Goes through `gitops.git_write`, safe against an `index.lock` a killed git command left
    behind."""
    paths.check_repo_write(REPO_ROOT)
    result = gitops.git_write(REPO_ROOT, *args, check=False, timeout=120)
    if check and result.returncode != 0:
        raise Abort(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip()


def working_tree_dirty() -> str:
    return git("status", "--porcelain")


def path_changed(path: str) -> bool:
    return bool(git("status", "--porcelain", "--", path, check=False))


def changed_paths() -> list[str]:
    res = subprocess.run(["git", "-C", str(REPO_ROOT), "status", "--porcelain", "-z",
                          "--no-renames", "-uall"], capture_output=True, text=True, timeout=60)
    out = []
    for entry in res.stdout.split("\0"):
        p = entry[3:]
        if p and p.startswith(("tasks/", "memory/", "projects/", "journal/")):
            out.append(p)
    return out


# Committing a model job's paths is the shared `jobs.py`'s own `commit_paths` now (it calls
# `jobs_agent.changed_paths(job)` for the list, then commits before `after_finish` runs). This
# module no longer needs its own copy; `applier_agent.run_drain` commits website intents with
# a plain `git add -A` + commit instead, a different path from a model job's finish-job.


# ---- events ----------------------------------------------------------------------------

_EVENT_PATHS: set[Path] = set()


def append_event(**fields: Any) -> str:
    paths.check_repo_write(EVENTS_DIR)
    EVENTS_DIR.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().astimezone()
    record = {"ts": now.isoformat(timespec="seconds"), **fields}
    path = EVENTS_DIR / f"{now:%Y-%m}.jsonl"
    with open(path, "a") as f:
        f.write(json.dumps(record, default=str) + "\n")
    _EVENT_PATHS.add(path)
    return str(path.relative_to(REPO_ROOT))


# ---- ledger, state, watermarks: Alfred's own side files ----------------------------------

def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return default


def _write_json(path: Path, data: Any) -> None:
    paths.check_state_write(path)
    paths.check_repo_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, default=str)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def ledger() -> set[str]:
    data = _read_json(paths.home() / "ledger.json", {})
    return set((data.get("applied") if isinstance(data, dict) else None) or [])


def record_applied(intent_ids: list[str], keep: int = 5000) -> None:
    data = _read_json(paths.home() / "ledger.json", {})
    existing = list(data.get("applied") or []) if isinstance(data, dict) else []
    existing.extend(i for i in intent_ids if i not in existing)
    _write_json(paths.home() / "ledger.json", {"applied": existing[-keep:]})


def read_state() -> dict[str, Any]:
    data = _read_json(paths.home() / "state.json", {})
    return data if isinstance(data, dict) else {}


def _locked(name: str):
    @contextlib.contextmanager
    def _cm():
        paths.home().mkdir(parents=True, exist_ok=True)
        with open(paths.home() / f".{name}.lock", "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield
    return _cm()


def write_state(**updates: Any) -> dict[str, Any]:
    with _locked("state"):
        current = read_state()
        current.update(updates)
        current["updated"] = dt.datetime.now().astimezone().isoformat(timespec="seconds")
        _write_json(paths.home() / "state.json", current)
    return current


def set_freshness(source: str, ok: bool, error: str = "", counts: dict | None = None) -> None:
    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    with _locked("state"):
        current = read_state()
        fresh = current.setdefault("freshness", {})
        entry = fresh.get(source) or {}
        entry.update({"last_attempt": now, "status": "ok" if ok else "error", "error": error or None})
        if ok:
            entry["last_ok"] = now
        if counts is not None:
            entry["counts"] = counts
        fresh[source] = entry
        current["updated"] = now
        _write_json(paths.home() / "state.json", current)


def watermarks() -> dict[str, str]:
    data = _read_json(paths.home() / "watermarks.json", {})
    return data if isinstance(data, dict) else {}


def set_watermark(source: str, when: str) -> None:
    data = watermarks()
    data[source] = when
    _write_json(paths.home() / "watermarks.json", data)


def loop_config() -> dict[str, Any]:
    block: dict[str, Any] = {}
    cfg_path = REPO_ROOT / "config.yaml"
    if cfg_path.is_file():
        try:
            import yaml
            block = (yaml.safe_load(cfg_path.read_text()) or {}).get("loop") or {}
        except Exception:
            block = {}
    enabled = block.get("enabled", True)
    return {"enabled": enabled is not False, "sweep_cron": str(block.get("sweep_cron") or DEFAULT_SWEEP_CRON).strip()}


# ---- proposals: edits a loop job was unsure of, awaiting /review -------------------------

def _proposals_dir() -> Path:
    d = paths.home() / "proposals"
    d.mkdir(parents=True, exist_ok=True)
    return d


def propose(op: str, target: dict | None = None, changes: dict | None = None, note: str | None = None,
           payload: dict | None = None, base: dict | None = None) -> str:
    if op not in OPS:
        raise ValueError(f"unknown op: {op}")
    pid = Q.new_id()
    _write_json(_proposals_dir() / f"{pid}.json", {
        "intent_id": pid, "op": op, "target": target or {}, "changes": changes or {},
        "note": note, "payload": payload or {}, "base": base or {}, "origin": "loop",
        "ts": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    return pid


def proposals() -> list[dict[str, Any]]:
    out = []
    for p in sorted(_proposals_dir().glob("*.json")):
        d = _read_json(p, None)
        if isinstance(d, dict):
            d["_path"] = str(p)
            out.append(d)
    return out


def drop_proposal(intent_id: str) -> bool:
    for p in _proposals_dir().glob(f"{intent_id}.json"):
        p.unlink(missing_ok=True)
        return True
    return False


def reject_proposal(intent_id: str) -> bool:
    """Park a rejected proposal in `rejected/` so the website's Undo can bring it back."""
    dest = _proposals_dir() / "rejected"
    dest.mkdir(parents=True, exist_ok=True)
    for p in _proposals_dir().glob(f"{intent_id}.json"):
        os.replace(p, dest / p.name)
        return True
    return False


def restore_proposal(intent_id: str) -> bool:
    src = _proposals_dir() / "rejected" / f"{intent_id}.json"
    if not src.is_file():
        return False
    os.replace(src, _proposals_dir() / src.name)
    return True


# ---- failed intents: also awaiting /review -----------------------------------------------

def _failed_dir() -> Path:
    d = paths.home() / "failed"
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_failed(intent: dict[str, Any], error: str) -> None:
    name = f"{intent.get('op')}-{intent.get('intent_id')}"
    _write_json(_failed_dir() / f"{name}.json", intent)
    (_failed_dir() / f"{name}.error.txt").write_text(error.strip() + "\n")


def failures() -> list[dict[str, Any]]:
    out = []
    for p in sorted(_failed_dir().glob("*.json")):
        d = _read_json(p, None)
        if isinstance(d, dict):
            d["_path"] = str(p)
            err = p.with_suffix(".error.txt")
            d["_error"] = err.read_text().strip() if err.is_file() else ""
            out.append(d)
    return out


def dismiss_failure(intent_id: str) -> bool:
    dest = _failed_dir() / "resolved"
    dest.mkdir(parents=True, exist_ok=True)
    found = False
    for p in _failed_dir().glob(f"*-{intent_id}.json"):
        err = p.with_suffix(".error.txt")
        os.replace(p, dest / p.name)
        if err.is_file():
            os.replace(err, dest / err.name)
        found = True
    return found


def restore_failure(intent_id: str) -> bool:
    """Undo `dismiss_failure`: move the hidden files back into the failed list."""
    src = _failed_dir() / "resolved"
    found = False
    for p in src.glob(f"*-{intent_id}.json"):
        err = p.with_suffix(".error.txt")
        os.replace(p, _failed_dir() / p.name)
        if err.is_file():
            os.replace(err, _failed_dir() / err.name)
        found = True
    return found


def cancel_pending(intent_id: str) -> bool:
    """Drop a not-yet-claimed website intent. A miss means a run already claimed it, or it
    never existed."""
    for r in Q.pending():
        if r.kind in OPS and r.id == intent_id and r.path is not None:
            r.path.unlink(missing_ok=True)
            return True
    return False


def prune(days: int = 14) -> int:
    cutoff = time.time() - days * 86400
    n = 0
    for d in (_failed_dir() / "resolved", _proposals_dir() / "rejected", paths.home() / "asks" / "done"):
        if not d.is_dir():
            continue
        for p in d.iterdir():
            try:
                if p.is_file() and p.stat().st_mtime < cutoff:
                    p.unlink()
                    n += 1
            except OSError:
                pass
    return n


# ---- notes: reviewed as one batch by the `note-review` job --------------------------------

def _notes_dir() -> Path:
    d = paths.home() / "notes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def queue_note_for_review(task_id: str, note: str, intent_id: str) -> None:
    _write_json(_notes_dir() / f"{intent_id}.json", {
        "intent_id": intent_id, "task_id": task_id, "note": note,
        "ts": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    })


def notes_for_review() -> list[dict[str, Any]]:
    out = []
    for p in sorted(_notes_dir().glob("*.json")):
        d = _read_json(p, None)
        if isinstance(d, dict):
            d["_path"] = str(p)
            out.append(d)
    return out


def retire_note(record: dict[str, Any]) -> None:
    Path(str(record.get("_path") or "")).unlink(missing_ok=True)


# ---- index + invariants: the tidy pipeline, run before every commit -----------------------

def renumber_board(ref: dt.date, touched: set[Path]) -> list[str]:
    moves = []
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
    changed = False
    active = R.load_active(REPO_ROOT)
    for path, text in (
        (REPO_ROOT / "tasks" / "INDEX.md", R.build_index(active, ref, R.project_names(REPO_ROOT), repo=REPO_ROOT)),
        (REPO_ROOT / "tasks" / "active" / "reading" / "INDEX.md", R.build_reading_index(active, ref, repo=REPO_ROOT)),
        (REPO_ROOT / "tasks" / "active" / "reviews" / "INDEX.md", R.build_reviews_index(active, ref, repo=REPO_ROOT)),
        (REPO_ROOT / "memory" / "people.md", R.build_people_index(REPO_ROOT)),
    ):
        if not path.parent.is_dir():
            continue
        if path.is_file() and path.read_text() == text:
            continue
        paths.check_repo_write(path)
        path.write_text(text)
        touched.add(path)
        changed = True
    return changed


_ID_LINE = re.compile(r"^id:[ \t]*(['\"]?)(.*?)\1[ \t]*$", re.MULTILINE)


def _frontmatter_id(path: Path) -> str:
    try:
        text = path.read_text()
    except OSError:
        return ""
    end = text.find("\n---", 3)
    m = _ID_LINE.search(text[:end] if text.startswith("---") and end > 0 else "")
    return m.group(2) if m else ""


def check_invariants() -> list[str]:
    problems = []
    tasks = []
    seen: dict[str, str] = {}
    for sub in ("active", "done", "archived"):
        for path in R.iter_task_files(REPO_ROOT / "tasks" / sub):
            rel = str(path.relative_to(REPO_ROOT))
            if sub == "active":
                try:
                    task = R.TaskFile(path)
                except Exception as exc:
                    problems.append(f"unparseable: {rel}: {exc}")
                    continue
                tasks.append(task)
                task_id = str(task.meta.get("id") or "")
                if str(task.get("status") or "active") != "active":
                    problems.append(f"{rel}: status {task.get('status')!r} but still in tasks/active")
            else:
                task_id = _frontmatter_id(path)
            if task_id != path.stem:
                problems.append(f"id/filename mismatch: {rel} carries id {task_id!r}")
            if path.stem in seen:
                problems.append(f"duplicate id {path.stem!r} in {rel} and {seen[path.stem]}")
            seen[path.stem] = rel
    board = [t for t in tasks if str(t.get("kind") or "task") not in R.SIDE_KINDS]
    ranked = sorted(t.get("priority") for t in board if isinstance(t.get("priority"), int))
    if ranked and ranked != list(range(1, len(ranked) + 1)):
        problems.append(f"priorities not contiguous 1..N: {ranked[:12]}{' …' if len(ranked) > 12 else ''}")
    index = REPO_ROOT / "tasks" / "INDEX.md"
    if index.is_file():
        cells = set()
        for line in index.read_text().split("\n"):
            if line.startswith("|"):
                cells.update(part.strip() for part in line.split("|"))
        missing = [t.id for t in board if t.id not in cells]
        if missing:
            problems.append(f"INDEX.md missing {len(missing)} task(s): {missing[:5]}")
    return problems


GENERATED = {"tasks/INDEX.md", "tasks/active/reading/INDEX.md", "tasks/active/reviews/INDEX.md",
            "memory/people.md"}


def check_no_large_deletions() -> list[str]:
    problems = []
    diff = git("diff", "--numstat", "HEAD", check=False)
    for line in diff.split("\n"):
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added, removed, path = parts
        if not added.isdigit() or not removed.isdigit():
            continue
        if path in GENERATED or not path.startswith(("tasks/", "projects/", "memory/")):
            continue
        if int(removed) > 20 and int(removed) > 2 * int(added):
            problems.append(f"{path}: -{removed}/+{added} lines, refusing")
    return problems


def tidy() -> list[str]:
    """Renumber, rebuild the indexes, check invariants, no commit. Returns the repo-relative
    paths touched. Raises `Abort` on an invariant failure — the caller must not commit."""
    ref = R.today(REPO_ROOT)
    touched: set[Path] = set()
    renumber_board(ref, touched)
    reindex(ref, touched)
    touched |= _EVENT_PATHS
    problems = check_invariants()
    if problems:
        raise Abort("tidy: invariant check failed: " + "; ".join(problems[:5]))
    return sorted(str(p.relative_to(REPO_ROOT)) for p in touched)


def end_sweep(start: str) -> list[str]:
    """After the sweep's commit: advance each good source's watermark, set last/next sweep."""
    moved: list[str] = []
    digest = paths.runs_dir() / "digest.json"
    try:
        fresh = dt.datetime.fromtimestamp(digest.stat().st_mtime).astimezone() >= dt.datetime.fromisoformat(start)
        sources = json.loads(digest.read_text()).get("sources") or {}
    except (OSError, ValueError):
        fresh, sources = False, {}
    if fresh:
        for name, result in sources.items():
            if isinstance(result, dict) and result.get("ok"):
                set_watermark(name, start)
                moved.append(name)
    cfg = loop_config()
    nxt = cron.next_fire(cfg["sweep_cron"], dt.datetime.now().astimezone()).isoformat(timespec="seconds") \
        if cfg["enabled"] else ""
    write_state(last_sweep=start, next_sweep=nxt)
    return moved
