#!/usr/bin/env python3
"""Tests for first-run setup: the boot hook, setup/templates and the denylist.

Every case runs in a throwaway directory. The boot hook runs in a git clone
with ALFRED_NO_DOCKER=1, a temp queue root and a stub `flock`, so it starts no
container and leaves no apply-loop running. Nothing here touches the live
repo, ~/.local/state/alfred or Docker.

    bin/test_boot.py           # run them all
    bin/test_boot.py -v        # show each assertion
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

BIN = Path(__file__).resolve().parent
REPO = BIN.parent
DENYLIST = REPO / "scripts" / "check-no-personal-data.sh"
TEMPLATES = ["tasks-INDEX.md", "reading-INDEX.md", "people.md", "threads.md"]
GENERATED = {"tasks-INDEX.md", "reading-INDEX.md", "people.md"}

PASS, FAIL = [], []


def check(name: str, condition: bool, detail: str = "") -> None:
    (PASS if condition else FAIL).append(name)
    mark = "ok  " if condition else "FAIL"
    if not condition or "-v" in sys.argv:
        print(f"  {mark} {name}" + (f"  — {detail}" if detail and not condition else ""))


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
        marker = clone / ".claude" / "alfred-host-initialized"
        check("a fresh clone has no marker", not marker.exists())

        # A stub flock records its arguments and exits, so no apply-loop is
        # left running. A stub docker proves ALFRED_NO_DOCKER is honoured.
        stub(fake, "flock", f'printf "%s\\n" "$*" >> {tmp}/flock.args')
        stub(fake, "docker", f'echo called >> {tmp}/docker.called')
        env = {**os.environ, "ALFRED_NO_DOCKER": "1", "ALFRED_STATE_ROOT": str(queue),
               "PATH": f"{fake}:{os.environ.get('PATH', '')}"}
        out = subprocess.run(["bash", "bin/alfred_boot.sh"], cwd=clone, env=env,
                             capture_output=True, text=True, timeout=60)
        check("exits 0", out.returncode == 0, f"rc={out.returncode} {out.stderr[-300:]}")
        check("writes no marker", not marker.exists())

        args_file = tmp / "flock.args"
        for _ in range(50):  # flock is started in the background
            if args_file.exists():
                break
            time.sleep(0.1)
        args = args_file.read_text() if args_file.exists() else ""
        check("starts the apply-loop under flock",
              "bin/alfred_apply.py --loop" in args
              and str(queue / ".apply-loop.lock") in args, args)
        check("never calls docker", not (tmp / "docker.called").exists())
        log = (queue / "runs" / "boot.log")
        check("logs the docker skip", log.is_file()
              and "website: skipped (ALFRED_NO_DOCKER)" in log.read_text(),
              log.read_text() if log.is_file() else "no boot.log")

        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"],
                                cwd=clone, capture_output=True, text=True).stdout
        changed = [line for line in status.splitlines() if not line.endswith(("bin/alfred", "alfred_boot.sh", "alfred_service.sh"))]
        check("leaves the clone's tree untouched", changed == [], "\n".join(changed))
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
        cfg = yaml.safe_load((REPO / "config.yaml").read_text()) or {}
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

        (tmp / ".alfred-initialized").write_text("template_version: 1\n")
        out = run_denylist(tmp)
        check("the old root marker no longer matters", out.returncode == 0, out.stderr[-400:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    for test in (test_boot_hook_fresh_clone, test_setup_templates,
                 test_denylist_live_data_check):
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
