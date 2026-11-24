"""The end of a job and the token log. Shared by every agent; the agent's own part is `jobs_agent`.

`finish_job` runs once a job's subagent has stopped. It commits the job's paths, lets the agent
record tokens and close a run that never finished (`jobs_agent.after_finish`), deletes the claimed
queue file and releases the job lease (`busy.json`) when the agent keeps one. Every call appends a
line to `runs/usage.jsonl`. `usage` sums that log.
"""

from __future__ import annotations

import contextlib
import subprocess

from . import gitops, jobs_agent, paths
from . import queue as Q
from . import usage_log as U

PKG = __package__ or ""


def record_usage(job: int, tokens: int, now: float | None = None) -> None:
    U.record(job, tokens, now)


def _git(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(paths.repo_root()), *args],
                          check=check, capture_output=True, text=True, timeout=60)


def commit_paths(files: list[str], message: str) -> str:
    """Commit only these paths. Paths git ignores or that do not exist are skipped, since `git add`
    refuses an ignored path. Returns `committed` or `none`. Raises on a git failure."""
    root = paths.repo_root()
    paths.check_repo_write(root)
    rel = sorted({str(p) for p in files})
    # A path counts when it exists, is in the index, or is in HEAD. The HEAD case keeps a
    # deletion that `git mv` or `git rm` already staged: the index no longer lists the path
    # and the file is gone, so without it the old copy stays staged and blocks the web drain.
    rel = [r for r in rel if _git("check-ignore", "-q", "--", r).returncode != 0
           and ((root / r).exists() or _git("ls-files", "--", r).stdout.strip()
                or _git("ls-tree", "--name-only", "HEAD", "--", r).stdout.strip())]
    if not rel:
        return "none"
    # `git add` errors on a path that is gone from disk and the index, so add only the others.
    # A staged deletion is already in the index and the commit below picks it up by path.
    addable = [r for r in rel if (root / r).exists() or _git("ls-files", "--", r).stdout.strip()]
    if addable:
        gitops.git_write(root, "add", "--", *addable)
    if _git("diff", "--cached", "--quiet", "--", *rel).returncode == 0:
        return "none"
    ident = []
    if not _git("config", "user.email").stdout.strip():
        ident = ["-c", f"user.name={PKG.title()}", "-c", f"user.email={PKG}@localhost"]
    gitops.git_write(root, *ident, "commit", "-q", "-m", message, "--", *rel)
    return "committed"


def finish_job(job: int, tokens: int = 0, paths_: list[str] | None = None, message: str = "") -> bool:
    """End job `job`. False when nothing knew the job.

    `jobs_agent.before_commit()` runs first when the agent has it: a rebuild that must come before
    the commit. It may raise, which leaves the job open. The paths come from `paths_`, else from
    `jobs_agent.changed_paths(job)` when the agent has it (the paths the job changed), else none.
    The commit goes first: a git failure raises and leaves
    the job open, so `finish-job` can run again. Then `jobs_agent.after_finish` runs. It may end the
    run itself, which also removes the claimed file. The claim is the file whose `job` stamp equals
    `job`, or else whose id does. The lease file is removed last, when there is one."""
    before_commit = getattr(jobs_agent, "before_commit", None)
    if before_commit:
        before_commit()
    changed = getattr(jobs_agent, "changed_paths", None)
    named = paths_ if paths_ is not None else (changed(job) if changed else [])
    if named:
        commit_paths(named, message or f"[loop] job {job}")
    known = jobs_agent.after_finish(job, tokens)
    req = Q.claimed(job)
    if req:
        Q.retire(req)
    if known or req:
        record_usage(job, tokens)
        with contextlib.suppress(OSError):
            (paths.home() / "busy.json").unlink()
    return bool(known or req)


def usage(now: float | None = None) -> dict[str, int]:
    """Token totals from the log: since local midnight, and over the last seven days."""
    return U.totals(now)
