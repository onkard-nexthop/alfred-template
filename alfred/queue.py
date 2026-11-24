"""The file queue. Standard library only.

A request is `$STATE/queue/<kind>-<id>.json` with `{id, kind, payload, origin, ts}`. A claimer
renames it into `queue/claimed/`. A rename is atomic, so two claimers never both win. Writes go
through a temp file, fsync and rename, then an fsync of the directory.

A claimed file may carry annotations (extra keys, such as `job`) that `annotate` adds. They
belong to the claim: `recover` drops them when it puts a file back.

Old records have `created` instead of `ts` and no `origin`. They load fine.
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import paths

_STANDARD = ("id", "kind", "payload", "origin", "ts")


@dataclass
class Request:
    id: str
    kind: str
    payload: dict = field(default_factory=dict)
    path: Path | None = None
    origin: str = ""
    ts: float = 0.0
    extra: dict = field(default_factory=dict)  # annotations on a claimed file


Item = Request

_counter = 0


def new_id() -> str:
    """Sortable by creation time. The counter orders ids made in the same microsecond."""
    global _counter
    _counter = (_counter + 1) % 1000
    return f"{time.time_ns() // 1000:016d}{_counter:03d}{uuid.uuid4().hex[:4]}"


def _claimed_dir() -> Path:
    return paths.queue_dir() / "claimed"


def _ensure() -> None:
    _claimed_dir().mkdir(parents=True, exist_ok=True)


def _fsync_dir(d: Path) -> None:
    fd = os.open(d, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_tmp(tmp: Path, record: dict) -> None:
    with open(tmp, "w") as f:
        f.write(json.dumps(record))
        f.flush()
        os.fsync(f.fileno())


def _record(kind: str, rid: str, payload: dict, origin: str) -> dict:
    return {"id": rid, "kind": kind, "payload": payload, "origin": origin, "ts": time.time()}


def enqueue(kind: str, payload: dict, req_id: str | None = None, origin: str = "") -> str:
    """Write one request. Atomic: a reader sees no file or the whole file."""
    _ensure()
    rid = req_id or new_id()
    final = paths.queue_dir() / f"{kind}-{rid}.json"
    tmp = paths.queue_dir() / f".{kind}-{rid}.tmp"
    _write_tmp(tmp, _record(kind, rid, payload, origin))
    os.replace(tmp, final)
    _fsync_dir(paths.queue_dir())
    return rid


def create_excl(name: str, payload: dict, origin: str = "") -> bool:
    """Create `queue/<kind>-<id>.json` (the `name`) only when no pending or claimed file has that name.
    Exclusive and atomic, so a scheduled slot runs at most once. False when the name is taken."""
    _ensure()
    kind, _, rest = name.partition("-")
    rid = rest.removesuffix(".json")
    if not kind or not rid:
        raise ValueError(f"bad queue file name {name!r}")
    final = paths.queue_dir() / name
    if final.exists() or (_claimed_dir() / name).exists():
        return False
    tmp = paths.queue_dir() / f".{kind}-{rid}.{uuid.uuid4().hex[:6]}.tmp"
    _write_tmp(tmp, _record(kind, rid, payload, origin))
    try:
        os.link(tmp, final)
    except FileExistsError:
        return False
    finally:
        tmp.unlink(missing_ok=True)
    _fsync_dir(paths.queue_dir())
    return True


def _load(p: Path) -> Request | None:
    try:
        d = json.loads(p.read_text())
        return Request(id=d["id"], kind=d["kind"], payload=d.get("payload", {}), path=p,
                       origin=d.get("origin", ""), ts=float(d.get("ts", d.get("created", 0)) or 0),
                       extra={k: v for k, v in d.items() if k not in _STANDARD and k != "created"})
    except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError):
        return None


def _sorted(files) -> list[Path]:
    return sorted(files, key=lambda p: p.name.split("-", 1)[-1])


def pending(kind: str | None = None) -> list[Request]:
    """Pending requests, oldest first."""
    _ensure()
    out = []
    for p in _sorted(paths.queue_dir().glob(f"{kind or '*'}-*.json")):
        r = _load(p)
        if r:
            out.append(r)
    return out


def claim_item(item: Request) -> Request | None:
    """Claim one specific pending request. None when another claimer won or the file is gone."""
    if item.path is None:
        return None
    _ensure()
    target = _claimed_dir() / item.path.name
    try:
        os.rename(item.path, target)
    except FileNotFoundError:
        return None
    item.path = target
    return item


def claim(kind: str | None = None) -> Request | None:
    """Claim the oldest pending request. None when there is none."""
    for req in pending(kind):
        if claim_item(req):
            return req
    return None


def annotate(item: Request, **fields) -> None:
    """Rewrite the claimed file with extra keys. Atomic."""
    if item.path is None:
        raise ValueError("item has no claimed file")
    d = json.loads(item.path.read_text())
    d.update(fields)
    tmp = item.path.with_name(f".{item.path.stem}.ann.tmp")
    _write_tmp(tmp, d)
    os.replace(tmp, item.path)
    item.extra.update(fields)


def claimed(job) -> Request | None:
    """The claimed request whose `job` annotation, or else its id, equals `job`."""
    want = str(job)
    for p in _sorted(_claimed_dir().glob("*.json")):
        try:
            d = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if str(d.get("job", d.get("id"))) == want:
            return _load(p)
    return None


def claimed_all(kinds=None) -> list[Request]:
    """Every claimed request, oldest first. `kinds` limits it (None means all)."""
    _ensure()
    out = []
    for p in _sorted(_claimed_dir().glob("*.json")):
        r = _load(p)
        if r and (kinds is None or r.kind in kinds):
            out.append(r)
    return out


def recover(kinds=None, skip=()) -> list[Request]:
    """Move claimed files back to the queue so they run again. `kinds` limits it (None means all);
    `skip` excludes kinds. Annotations are dropped. Returns the requests put back."""
    _ensure()
    out = []
    for p in _sorted(_claimed_dir().glob("*.json")):
        r = _load(p)
        if r is None or r.kind in skip or (kinds is not None and r.kind not in kinds):
            continue
        if r.extra:
            _write_tmp(p.with_name(f".{p.stem}.rec.tmp"), _record(r.kind, r.id, r.payload, r.origin) | {"ts": r.ts})
            os.replace(p.with_name(f".{p.stem}.rec.tmp"), p)
            r.extra = {}
        try:
            os.rename(p, paths.queue_dir() / p.name)
        except FileNotFoundError:
            continue
        r.path = paths.queue_dir() / p.name
        out.append(r)
    if out:
        _fsync_dir(paths.queue_dir())
    return out


def retire(item: Request) -> None:
    """Delete the claimed file: the request is done."""
    if item.path:
        item.path.unlink(missing_ok=True)


def prune(max_age: float) -> int:
    """Delete claimed files older than `max_age` seconds. Returns how many."""
    n = 0
    cutoff = time.time() - max_age
    for p in _claimed_dir().glob("*.json"):
        try:
            if p.stat().st_mtime < cutoff:
                p.unlink()
                n += 1
        except FileNotFoundError:
            continue
    return n


def count(kinds=None) -> int:
    """Pending files, all kinds or only `kinds`."""
    return sum(1 for r in pending() if kinds is None or r.kind in kinds)


def asks() -> int:
    """Pending `ask` requests. An agent with asks elsewhere counts them itself."""
    return count(("ask",))
