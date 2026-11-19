#!/usr/bin/env python3
"""Tests for `bin/alfred people`. Fixture data only, never the live memory/.

    bin/alfred test            # runs these with the rest
    cd service && uv run pytest ../tests/test_people.py
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from support import check

REPO = Path(__file__).resolve().parent.parent
BIN = REPO / "bin"
FIXTURE = REPO / "tests" / "fixture"

PERSON = """---
slug: pat-example
name: 'Pat Example'
role: 'Engineer'
org: 'Example Org'
slack_id: 'U0TESTPAT01'
created: '2026-09-01'
updated_at: '2026-09-20T09:00:00+00:00'
aliases: [patty, 'P. Example']
---

Works on the sample service.

## Log

- 2026-09-01 09:00: first log line, oldest.
- 2026-09-10 09:00: a middle line that is long enough
  to wrap onto a second line.
- 2026-09-20 09:00: newest line.
"""


def digest(root: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode() + p.read_bytes())
    return h.hexdigest()


def run(root: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "ALFRED_DATA_ROOT": str(root), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([str(BIN / "alfred"), "people", *args], env=env,
                          capture_output=True, text=True, timeout=60)


def test_people_cli():
    tmp = Path(tempfile.mkdtemp(prefix="alfred-people-"))
    try:
        root = tmp / "data"
        shutil.copytree(FIXTURE, root)
        (root / "memory" / "people" / "pat-example.md").write_text(PERSON)
        (root / "memory" / "people" / "bare-file.md").write_text("- 2026-09-02 10:00: no frontmatter here.\n")
        before = digest(root)

        print("[match]")
        for query in ("pat-example", "Pat Example", "patty", "P. Example", "pat"):
            out = run(root, query)
            check(f"{query!r} finds Pat", out.returncode == 0 and out.stdout.startswith("Pat Example (pat-example)"),
                  out.stdout + out.stderr)
        out = run(root, "pat-example")
        first = out.stdout.splitlines()[0]
        check("identity line has role, org and Slack id",
              all(x in first for x in ("Engineer", "Example Org", "<@U0TESTPAT01>", "patty")), first)

        print("[log]")
        lines = out.stdout.splitlines()[1:]
        check("three log lines, newest first",
              len(lines) == 3 and "newest" in lines[0] and "oldest" in lines[2], str(lines))
        check("wrapped line is joined", "wrap onto a second line" in lines[1], lines[1] if len(lines) > 1 else "")
        out = run(root, "pat-example", "--lines", "1")
        check("--lines 1 keeps only the newest", len(out.stdout.splitlines()) == 2 and "newest" in out.stdout)

        out = run(root, "bare-file")
        check("a file with no frontmatter is found by its filename",
              out.returncode == 0 and "bare-file" in out.stdout and "no frontmatter here" in out.stdout,
              out.stdout + out.stderr)

        print("[misses and ambiguity]")
        out = run(root, "nobody-here")
        check("unknown name exits 1", out.returncode == 1 and out.stdout == "", out.stderr)
        out = run(root, "sam")  # Sam Sample from the fixture
        check("fixture person is found", out.returncode == 0 and "Sam Sample" in out.stdout, out.stderr)
        (root / "memory" / "people" / "pat-other.md").write_text(
            PERSON.replace("pat-example", "pat-other").replace("Pat Example", "Pat Other")
                  .replace("patty, 'P. Example'", ""))
        out = run(root, "pat")
        check("two matches exit 2 and list both",
              out.returncode == 2 and "pat-example" in out.stderr and "pat-other" in out.stderr, out.stderr)
        out = run(root, "pat-other")
        check("an exact slug beats the substring match", out.returncode == 0, out.stderr)

        print("[read-only]")
        (root / "memory" / "people" / "pat-other.md").unlink()
        check("nothing under the data root changed", digest(root) == before)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
