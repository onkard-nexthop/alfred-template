#!/usr/bin/env python3
"""Mirror this repo to a second location, so local git stops being the only copy.

There is no git remote, so local history is the only copy until this runs. The
owner runs it by hand. Nothing in Alfred calls it.

It is a `git clone --mirror`, so it carries every ref and tag.

    bin/backup_mirror.py                 # mirror to the configured destination
    bin/backup_mirror.py --dest PATH     # override it
    bin/backup_mirror.py --check         # report freshness, write nothing

Destination comes from config.yaml's `backup.mirror_path`, defaulting to
~/alfred-backups/alfred.git. It needs git, PyYAML and a filesystem.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DEST = Path.home() / "alfred-backups" / "alfred.git"


def load_config() -> dict:
    path = REPO_ROOT / "config.yaml"
    if not path.is_file():
        return {}
    return yaml.safe_load(path.read_text()) or {}


def resolve_dest(override: str | None) -> Path:
    if override:
        return Path(override).expanduser()
    configured = (load_config().get("backup") or {}).get("mirror_path")
    return Path(configured).expanduser() if configured else DEFAULT_DEST


def git(*args: str, cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, capture_output=True, text=True, timeout=300
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip()


def head_of(path: Path) -> str | None:
    try:
        return git("rev-parse", "HEAD", cwd=path)
    except Exception:
        return None


def check(dest: Path) -> int:
    source_head = head_of(REPO_ROOT)
    if not dest.is_dir():
        print(f"no mirror at {dest}")
        return 1
    mirror_head = head_of(dest)
    same = source_head == mirror_head
    stamp = dest / "alfred-last-mirror"
    when = stamp.read_text().strip() if stamp.is_file() else "unknown"
    print(json.dumps({
        "dest": str(dest),
        "source_head": source_head,
        "mirror_head": mirror_head,
        "in_sync": same,
        "last_mirror": when,
    }, indent=2))
    return 0 if same else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", help="mirror destination (a bare repo path)")
    parser.add_argument("--check", action="store_true", help="report status only")
    args = parser.parse_args()

    dest = resolve_dest(args.dest)
    if args.check:
        return check(dest)

    if dest.resolve() == REPO_ROOT.resolve():
        print("refusing to mirror a repo onto itself", file=sys.stderr)
        return 2

    dest.parent.mkdir(parents=True, exist_ok=True)
    if (dest / "HEAD").is_file():
        # --prune keeps deleted refs from lingering; the mirror tracks, not accumulates.
        git("remote", "update", "--prune", cwd=dest)
        action = "updated"
    else:
        git("clone", "--mirror", str(REPO_ROOT), str(dest), cwd=REPO_ROOT.parent)
        action = "created"

    now = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    (dest / "alfred-last-mirror").write_text(now + "\n")

    source_head, mirror_head = head_of(REPO_ROOT), head_of(dest)
    if source_head is None or source_head != mirror_head:
        print(
            f"mirror {action} but HEAD differs: {source_head} != {mirror_head}",
            file=sys.stderr,
        )
        return 1
    print(f"{action} {dest} at {source_head[:8]} ({now})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
