"""Shared check helper for the bin/ tests.

`check` records a failure and keeps going, so one test function reports every
failed assertion in its section. conftest.py raises at the end of the test.
"""

from __future__ import annotations

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if not condition:
        FAILURES.append(name + (f"  -- {detail}" if detail else ""))
