#!/usr/bin/env python3
"""Tests for first-run setup: the boot hook, setup/templates and the denylist.

Every case runs in a throwaway directory. The boot hook runs in a git clone
with ALFRED_NO_DOCKER=1 and a temp queue root, so it starts no container. It
does start a real detached applier under alfred.owner's own flock; the test
stops it again before it ends. Nothing here touches the live repo,
~/.local/state/alfred or Docker.

    bin/alfred test            # runs these with the rest
    cd service && uv run pytest ../tests/test_boot.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import yaml
from support import check

import alfred.owner as alfred_owner

REPO = Path(__file__).resolve().parent.parent
BIN = REPO / "bin"
DENYLIST = REPO / "scripts" / "check-no-personal-data.sh"
TEMPLATES = ["tasks-INDEX.md", "reading-INDEX.md", "people.md", "threads.md"]
GENERATED = {"tasks-INDEX.md", "reading-INDEX.md", "people.md"}


def stub(bindir: Path, name: str, body: str) -> None:
    path = bindir / name
    path.write_text("#!/usr/bin/env bash\n" + body + "\n")
    path.chmod(0o755)


# --------------------------------------------------------------------------

def test_boot_hook_fresh_clone():
    print("\n[alfred_boot.sh in a fresh clone]")
    tmp = Path(tempfile.mkdtemp(prefix="alfred-boot-test-"))
    try:
        clone, queue, fake = tmp / "clone", tmp / "queue", tmp / "fakebin"
        fake.mkdir()
        out = subprocess.run(["git", "clone", "-q", "--shared", str(REPO), str(clone)],
                             capture_output=True, text=True, timeout=120)
        check("clone succeeds", out.returncode == 0, out.stderr[-300:])
        if out.returncode:
            return
        # Test the working copy of the hook, committed or not.
        for name in ("alfred", "alfred_boot.sh", "alfred_service.sh"):
            shutil.copy2(REPO / "bin" / name, clone / "bin" / name)
        # Share this worktree's already-synced venv so `uv run` in the clone does not have to
        # resolve and install every dependency from scratch (slow, and a source of flakiness
        # under load) just to prove the applier starts.
        real_venv = REPO / "service" / ".venv"
        if real_venv.is_dir():
            (clone / "service" / ".venv").symlink_to(real_venv, target_is_directory=True)
        marker = clone / ".claude" / "alfred-host-initialized"
        check("a fresh clone has no marker", not marker.exists())

        # No flock binary is involved any more: the lock is alfred.owner's own
        # fcntl.flock on queue/applier.lock. A stub docker proves ALFRED_NO_DOCKER
        # is honoured.
        stub(fake, "docker", f'echo called >> {tmp}/docker.called')
        # Other test modules (service/tests/test_api_write.py, test_app.py) set
        # ALFRED_DATA_ROOT at import time and never restore it, which leaks into this
        # process's os.environ for the rest of the pytest session once they've been
        # collected. Pin it to the clone explicitly rather than inherit whatever that
        # happens to be — `paths.repo_root()` (and `apply.detach()`'s subprocess cwd) would
        # otherwise point at a since-removed temp dir and the applier would never start.
        env = {**os.environ, "ALFRED_NO_DOCKER": "1", "ALFRED_STATE_ROOT": str(queue),
               "ALFRED_DATA_ROOT": str(clone), "PATH": f"{fake}:{os.environ.get('PATH', '')}"}
        out = subprocess.run(["bash", "bin/alfred_boot.sh"], cwd=clone, env=env,
                             capture_output=True, text=True, timeout=120)
        check("exits 0", out.returncode == 0, f"rc={out.returncode} {out.stderr[-300:]}")
        check("writes no marker", not marker.exists())

        # `bin/alfred boot` starts the applier detached (its own session) and
        # returns once it is alive. Import alfred.owner against the same state
        # root to check the lock directly, rather than parsing a flock command
        # line that no longer exists.
        # `apply --detach` only waits up to 20s for the applier to take its flock (cli.py's own
        # detach(), shared and not ours to change), and a *fresh* clone's `uv run` has to
        # create a venv from scratch before that — slower than a warm one under load. Poll a
        # bit longer here rather than trusting boot.sh's single internal wait.
        os.environ["ALFRED_STATE_ROOT"] = str(queue)
        try:
            alive = alfred_owner.applier_alive()
            end = time.time() + 60
            while not alive and time.time() < end:
                time.sleep(1)
                alive = alfred_owner.applier_alive()
        finally:
            del os.environ["ALFRED_STATE_ROOT"]
        _apply_out = (queue / "runs" / "apply.out")
        check("the applier is alive under its own flock", alive,
              f"boot.stdout={out.stdout[-500:]!r} boot.stderr={out.stderr[-500:]!r} "
              f"apply.out={_apply_out.read_text()[-1000:] if _apply_out.is_file() else '<none>'!r}")
        check("never calls docker", not (tmp / "docker.called").exists())
        log = (queue / "runs" / "boot.log")
        check("logs the docker skip", log.is_file()
              and "website: skipped (ALFRED_NO_DOCKER)" in log.read_text(),
              log.read_text() if log.is_file() else "no boot.log")

        # A live applier idle-reindexes and commits within its first tick (see
        # applier_agent._idle_reindex), so the clone's tree does not stay untouched
        # the way a stubbed loop's would -- it ends up clean instead, once that
        # commit lands. Poll briefly rather than asserting on a race.
        copied = ("bin/alfred", "alfred_boot.sh", "alfred_service.sh")

        def uncommitted() -> list[str]:
            out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                                 cwd=clone, capture_output=True, text=True).stdout
            return [line for line in out.splitlines() if not line.endswith(copied)]

        changed = uncommitted()
        end = time.time() + 5
        while changed and time.time() < end:
            time.sleep(0.2)
            changed = uncommitted()
        check("settles with a clean tree (besides the copied hook files)", changed == [], "\n".join(changed))

        # Stop the applier we started, so no background process from this test
        # keeps running (and keeps holding the temp dir open) after it ends.
        os.environ["ALFRED_STATE_ROOT"] = str(queue)
        try:
            alfred_owner.stop_applier()
        finally:
            del os.environ["ALFRED_STATE_ROOT"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_setup_templates():
    print("\n[setup/templates]")
    root = REPO / "setup" / "templates"
    for name in TEMPLATES:
        check(f"{name} exists", (root / name).is_file())
    for name in GENERATED:
        text = (root / name).read_text() if (root / name).is_file() else ""
        check(f"{name} says the first tidy overwrites it",
              text.startswith("<!--") and "first tidy overwrites" in text, text[:200])

    # The denylist allowlists setup/templates/, so scanning it in place proves
    # nothing. Copy the files somewhere it does scan.
    tmp = Path(tempfile.mkdtemp(prefix="alfred-denylist-test-"))
    try:
        (tmp / "scripts").mkdir()
        shutil.copy2(DENYLIST, tmp / "scripts" / DENYLIST.name)
        (tmp / "under-test").mkdir()
        for name in TEMPLATES:
            shutil.copy2(root / name, tmp / "under-test" / name)
        out = subprocess.run(["bash", "scripts/" + DENYLIST.name], cwd=tmp,
                             capture_output=True, text=True, timeout=60)
        check("templates pass the denylist", out.returncode == 0, out.stderr[-600:])

        # The owner's own name is not a denylist pattern. Read it from config so
        # this test carries no name of its own.
        cfg_path = REPO / "config.yaml"
        if not cfg_path.is_file():  # untracked: a fresh clone has only the example
            cfg_path = REPO / "config.example.yaml"
        cfg = yaml.safe_load(cfg_path.read_text()) or {}
        owner = str((cfg.get("owner") or {}).get("name") or "").strip()
        words = [w for w in owner.split() if len(w) > 2]
        hits = [f"{name}: {w}" for name in TEMPLATES for w in words
                if w.lower() in (root / name).read_text().lower()]
        check("templates never name the owner", hits == [], str(hits))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_denylist(tree: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "scripts/" + DENYLIST.name, *args], cwd=tree,
                          capture_output=True, text=True, timeout=60)


def test_denylist_live_data_check():
    print("\n[check-no-personal-data.sh: live-data check]")
    tmp = Path(tempfile.mkdtemp(prefix="alfred-denylist-test-"))
    try:
        (tmp / "scripts").mkdir()
        shutil.copy2(DENYLIST, tmp / "scripts" / DENYLIST.name)
        for d in ("tasks/active/reading", "journal", "memory/people", ".claude"):
            (tmp / d).mkdir(parents=True)
        (tmp / "tasks" / "INDEX.md").write_text("# Task index\n")
        (tmp / "memory" / "people.md").write_text("# People\n")

        out = run_denylist(tmp)
        check("an empty tree is clean", out.returncode == 0, out.stderr[-400:])
        out = run_denylist(tmp, "--self-test")
        check("--self-test catches every probe", out.returncode == 0, out.stderr[-400:])

        person = tmp / "memory" / "people" / "someone.md"
        person.write_text("---\nslug: someone\n---\n")
        out = run_denylist(tmp)
        check("a per-person file is live data", out.returncode == 1
              and "memory/people/someone.md" in out.stderr, out.stderr[-400:])
        person.unlink()

        marker = tmp / ".claude" / "alfred-host-initialized"
        marker.write_text("initialized: 2026-01-01\n")
        out = run_denylist(tmp)
        check("the host marker fails the check", out.returncode == 1
              and "alfred-host-initialized" in out.stderr, out.stderr[-400:])
        marker.unlink()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

