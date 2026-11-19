"""Read endpoints for the log: the day index and one day."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import models, store

router = APIRouter(prefix="/api")


@router.get("/log", response_model=models.LogIndex)
def log_index() -> models.LogIndex:
    """Journal days, activity reports and recorded events, merged by date."""
    view = store.log_index_view()
    days = []
    for d in view["days"]:
        report = d.report
        days.append(models.LogDaySummary(
            date=d.date, has_journal=d.has_journal, event_count=d.event_count, preview=d.preview,
            report=None if report is None else models.ReportSummary(
                status_kind=report.status_kind, status_label=report.status_label,
                draft=report.draft, preview=report.preview)))
    return models.LogIndex(days=days, feed=models.events_out(view["feed"]))


def _source(date: str, draft: bool) -> str:
    """The report's Markdown, read from the file. store.py keeps no raw text."""
    root = store.DATA_ROOT / "journal" / "reports"
    path = root / "drafts" / f"{date}.md" if draft else root / f"{date}.md"
    return path.read_text() if path.is_file() else ""


@router.get("/log/{date}", response_model=models.LogDayDetail, responses=models.NOT_FOUND)
def log_day(date: str) -> models.LogDayDetail:
    view = store.log_day_view(date)
    if view is None:
        raise HTTPException(404, f"Nothing is recorded on {date}.")
    day = view["day"]
    report = day["report"]
    return models.LogDayDetail(
        date=day["date"], journal_html=day["journal_html"],
        report=None if report is None else models.ReportFull(
            status_kind=report.get("status_kind", ""), status_label=report.get("status_label", ""),
            draft=bool(report.get("draft")), html=report.get("html", ""),
            references=report.get("references", ""),
            source=_source(day["date"], bool(report.get("draft")))),
        events=models.events_out(day["events"]), newer=view["newer"], older=view["older"])
