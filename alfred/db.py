"""Alfred keeps no database: every record is a Markdown file under the repo.

`cli.py` (shared, byte-identical to Warden's) calls `db.open_db()` and passes the
handle to `jobs_agent.recover(c)` on takeover, the same shape Warden uses for its
sqlite connection. Alfred's `jobs_agent.recover` ignores the handle: there is nothing
to pass. This stub exists only so that call keeps working unchanged.
"""

from __future__ import annotations


class _NullConn:
    def close(self) -> None:
        pass


def open_db() -> _NullConn:
    return _NullConn()
