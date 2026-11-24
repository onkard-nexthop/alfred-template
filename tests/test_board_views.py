"""The shared board views in alfred/rules.py: split by kind, the focus section, ranking,
project groups and the deprioritized tail. Fixture records only."""

import datetime as dt
from pathlib import Path

from alfred import rules

REF = dt.date(2026, 11, 13)


def task(slug: str, **meta) -> rules.TaskFile:
    front = "\n".join(f"{k}: {v!r}" for k, v in {"id": slug, **meta}.items())
    return rules.TaskFile(Path(f"{slug}.md"), f"---\n{front}\n---\n\n# Title {slug}\n")


def ids(tasks) -> list[str]:
    return [t.id for t in tasks]


def test_split_kinds_keeps_active_only():
    tasks = [task("a"), task("b", kind="reading"), task("c", kind="review"),
             task("d", status="done"), task("e", kind="reading", status="done")]
    board, reading, reviews = rules.split_kinds(tasks)
    assert (ids(board), ids(reading), ids(reviews)) == (["a"], ["b"], ["c"])


def test_board_sections_order_and_no_duplicates():
    tasks = [
        task("focus-explicit", focus_today="2026-11-13", project="p1"),
        task("overdue", deadline="2026-11-01", project="p1"),
        task("ranked-2", priority=2, project="p2"),
        task("ranked-1", priority=1, project="p1"),
        task("free-b", project="p2"),
        task("free-a", project="p1"),
        task("no-project"),
        task("later", deadline="2027-01-01", project="p2"),
        task("depri", deprioritized=True, priority=1, focus_today="2026-11-13", project="p1"),
    ]
    s = rules.board_sections(tasks, REF)
    assert set(ids(s.focus)) == {"focus-explicit", "overdue"}
    assert ids(s.ranked) == ["ranked-1", "ranked-2"]
    assert ids(s.grouped["p1"]) == ["free-a"]
    assert ids(s.grouped["p2"]) == ["later", "free-b"] or ids(s.grouped["p2"]) == ["free-b", "later"]
    assert ids(s.grouped["unassigned"]) == ["no-project"]
    assert ids(s.deprioritized) == ["depri"]
    assert s.total == len(tasks) - 1
    shown = ids(s.focus) + ids(s.ranked) + [i for g in s.grouped.values() for i in ids(g)]
    assert len(shown) == len(set(shown)) == s.total


def test_board_sections_custom_key():
    tasks = [task("a"), task("b"), task("c")]
    s = rules.board_sections(tasks, REF, key=lambda t: t.id)
    assert ids(s.grouped["unassigned"]) == ["a", "b", "c"]
    s = rules.board_sections(tasks, REF, key=lambda t: -ord(t.id))
    assert ids(s.grouped["unassigned"]) == ["c", "b", "a"]


def test_ordered_projects():
    names = {"zeta": "Zeta", "alpha": "Alpha", "beta": "Beta"}
    assert rules.ordered_projects(["zeta", "alpha", "beta"], names, {}) == ["alpha", "beta", "zeta"]
    assert rules.ordered_projects(["zeta", "alpha", "beta"], names, {"zeta": 1}) == [
        "zeta", "alpha", "beta"]
    assert rules.ordered_projects(["unassigned", "alpha"], names, {}) == ["alpha", "unassigned"]


def test_newest_first_ties_by_id():
    tasks = [task("b", created="2026-10-01"), task("a", created="2026-10-01"),
             task("c", created="2026-11-01"), task("old")]
    assert ids(rules.newest_first(tasks)) == ["c", "a", "b", "old"]


def test_index_builders_use_the_views(tmp_path):
    tasks = [task("x", project="p1", priority=1), task("r", kind="reading", created="2026-10-01"),
             task("v", kind="review", created="2026-10-02"), task("d", deprioritized=True)]
    text = rules.build_index(tasks, REF, {"p1": "Proj One"}, tmp_path)
    assert text.index("## Ranked") < text.index("## Deprioritized")
    assert "Totals: 1 active tasks, 1 reading, 1 reviews." in text
    assert "| r | — | 2026-10-01 |" in rules.build_reading_index(tasks, REF, tmp_path)
    assert "| v | — | 2026-10-02 |" in rules.build_reviews_index(tasks, REF, tmp_path)
