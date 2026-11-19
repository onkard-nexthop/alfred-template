"""Alfred's half of `cli.py`'s shared `setup` command — the deterministic part of first run
(`probe`, `allow`, `apply`; `marker` needs nothing agent-specific).

Not yet ported. Alfred's actual first run is `routines/first-run.md`, script-driven per
agent-standard.md section 7 but, as of S10B, still doing its own thing rather than calling
`bin/alfred setup apply`. This stub exists only so `cli.py` (shared, byte-identical to
Warden's) imports cleanly: `probe`/`allow` are harmless no-ops (an empty allow-list merge,
no extra probe fields); `apply` raises rather than silently writing the wrong thing. Porting
the real logic (see `~/retinue/warden/warden/setup_agent.py` for the shape) is follow-up
work for whoever reconciles this with the S10C routines rewrite, since the two need to agree
on what `bin/alfred setup apply` writes.
"""

from __future__ import annotations

import argparse
from typing import Any

ALLOW: list[str] = []


def probe_extra() -> dict[str, Any]:
    return {}


def add_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--timezone", default=None, help="IANA zone, e.g. America/Los_Angeles")


def apply(args: argparse.Namespace, timezone: str) -> dict[str, Any]:
    raise NotImplementedError(
        "bin/alfred setup apply is not yet ported (S10B) — routines/first-run.md still does "
        "first run its own way; see this module's docstring")
