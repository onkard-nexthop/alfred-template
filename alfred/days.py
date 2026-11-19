"""A day as an edit target. The website edits a day the way it edits a task.

`task.describe` with target `{kind: "day", id: "YYYY-MM-DD"}` replaces that day's report.
`task.note` with the same target adds a line to `## Log` in the day's journal file.

The report is `journal/reports/<date>.md` once approved, else the gitignored draft in
`journal/reports/drafts/<date>.md`. The Log lives in `journal/YYYY/MM/<date>.md`.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import paths
from . import rules as R


class DayError(Exception):
    """The day cannot take this edit. The applier turns it into an Abort."""


def _status_line(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("**Status:**"):
            return line
    return ""


class DayFile:
    """Offers what the task handlers call: `set_intro`, `prepend_log`, `save`, `path`."""

    def __init__(self, date: str, repo: Path):
        self.date = date
        approved = repo / "journal" / "reports" / f"{date}.md"
        draft = repo / "journal" / "reports" / "drafts" / f"{date}.md"
        self.report = approved if approved.is_file() else draft if draft.is_file() else None
        self.draft = self.report is not None and self.report == draft
        self.journal = repo / "journal" / date[:4] / date[5:7] / f"{date}.md"
        self.new_report: str | None = None
        self.new_journal: str | None = None

    @property
    def path(self) -> Path | None:
        """The path to commit. A draft is gitignored, so it has none."""
        return None if self.draft else self.report

    def set_intro(self, text: str) -> bool:
        """Replace the report. The title and the `**Status:**` line stay as they were."""
        if self.report is None:
            raise DayError(f"no report for {self.date}; there is nothing to describe")
        lines = text.replace("\r\n", "\n").strip("\n").splitlines()
        if not any(line.strip() for line in lines):
            return False
        old = self.report.read_text()
        old_lines = old.splitlines()
        if not lines[0].startswith("# "):
            lines.insert(0, old_lines[0] if old_lines and old_lines[0].startswith("# ")
                         else f"# Daily Activity Report — {self.date}")
        kept = _status_line(old)
        status = _status_line("\n".join(lines))
        if status != kept:
            lines = [ln for ln in lines if ln != status]
            if kept:
                lines[1:1] = ["", kept]
        new = "\n".join(lines).rstrip("\n") + "\n"
        if new == old:
            return False
        self.new_report = new
        return True

    def prepend_log(self, message: str, when: dt.datetime | None = None) -> None:
        """Add a dated line at the top of `## Log`, in a task Log's format."""
        when = when or dt.datetime.now().astimezone()
        wrapped = R._wrap_log(f"- {when:%Y-%m-%d %H:%M}: {message}")
        body = self.journal.read_text() if self.journal.is_file() else f"# {self.date}\n"
        match = R._LOG_HEADING_RE.search(body)
        if match:
            self.new_journal = body[:match.end()] + "\n" + wrapped + "\n" + body[match.end():].lstrip("\n")
        else:
            self.new_journal = body.rstrip("\n") + "\n\n## Log\n" + wrapped + "\n"

    def save(self) -> list[Path]:
        """Write what changed. Returns the paths git tracks."""
        tracked: list[Path] = []
        if self.new_report is not None and self.report is not None:
            paths.check_repo_write(self.report)
            self.report.write_text(self.new_report)
            if self.path is not None:
                tracked.append(self.path)
        if self.new_journal is not None:
            paths.check_repo_write(self.journal)
            self.journal.parent.mkdir(parents=True, exist_ok=True)
            self.journal.write_text(self.new_journal)
            tracked.append(self.journal)
        return tracked
