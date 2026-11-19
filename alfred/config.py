"""The one thing `cli.py`'s shared `loop_enabled()` needs: `config.yaml`'s `loop.enabled`.

Alfred already reads `config.yaml`'s `loop:` block in `alfred/state.py`'s `loop_config()`
(used for the sweep schedule). This just wraps that in the small `Config` shape `cli.py`
expects, so its stop-hook check (never idle with the waiter dead, unless the loop is off)
stays truthful instead of falling back to "always on".
"""

from __future__ import annotations

from dataclasses import dataclass

from . import state


@dataclass
class Config:
    loop_enabled: bool


def load() -> Config:
    return Config(loop_enabled=state.loop_config()["enabled"])
