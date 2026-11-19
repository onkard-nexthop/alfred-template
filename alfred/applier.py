"""The applier: one asyncio process for all model-free host work. The same in every agent.

It holds `applier.lock`, writes the heartbeat, prunes old claimed files and runs the agent's
`applier_agent.tick` on every pass. It also schedules sweeps (`schedule_tick`).

The schedule. `loop.sweep_cron` names the fire times. A slot is one fire time (`cron.slot_id`).
On the first run the applier writes `sweep.json` with the current time as the baseline and fires
nothing. After that, a slot due since `last` asks `jobs_agent.due(slot)`. When that is true the
applier creates `queue/sweep-<slot>.json` with O_EXCL, so a slot runs at most once, and sets `last`.
When it is false the slot stays open: evidence that arrives later still fires the latest missed slot.

`sweep.json` is `{"last", "next", "slot"}`, rewritten on every scheduler tick:
  last  the last slot handled: the baseline of the first run, then the latest slot that queued a
        sweep. This is `last_sweep` in `status --json`. A "Check now" sweep does not change it.
  next  the next fire time, an ISO string. None while the loop is off or the cron is invalid.
  slot  the latest due slot the scheduler looked at, handled or still open.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable

from . import applier_agent, cron, jobs_agent, owner, paths
from . import queue as Q

PKG = (__package__ or "agent").split(".")[0]
log = logging.getLogger(f"{PKG}.applier")
HEARTBEAT_SECONDS = 10
SCHEDULE_SECONDS = 10
PRUNE_SECONDS = 3600
CLAIMED_MAX_AGE = 7 * 86400
TICK_SECONDS = 0.3
STOP_WAIT_SECONDS = 60


# ---- the sweep schedule ------------------------------------------------------------------

def sweep_path():
    return paths.home() / "sweep.json"


def read_sweep() -> dict:
    try:
        d = json.loads(sweep_path().read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return d if isinstance(d, dict) else {}


def _write_sweep(state: dict) -> None:
    p = sweep_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, p)


def _valid_slot(slot) -> bool:
    try:
        cron.slot_time(slot)
    except (ValueError, TypeError):
        return False
    return True


def schedule_tick(now: dt.datetime, enabled: bool, expr: str, due: Callable[[str], bool]) -> dict:
    """Run the schedule once at `now` and write `sweep.json`. Returns the state it wrote.
    `due(slot)` is the agent's evidence gate."""
    old = read_sweep()
    last, slot = old.get("last"), old.get("slot")
    try:
        cron.parse(expr)
        ok = True
    except ValueError:
        log.warning("loop.sweep_cron %r is not a valid cron expression", expr)
        ok = False
    if not _valid_slot(last):
        last = slot = cron.slot_id(now)          # the baseline: nothing fires for the past
        log.info("sweep schedule starts at %s", last)
    elif enabled and ok:
        got = cron.due_slot(expr, last, now)
        if got:
            slot = got
            if due(got):
                made = Q.create_excl(f"sweep-{got}.json", {"slot": got}, origin="applier")
                log.info("sweep slot %s %s", got, "queued" if made else "was queued before")
                last = got
    nxt = cron.next_fire(expr, now).isoformat(timespec="seconds") if enabled and ok else None
    state = {"last": last, "next": nxt, "slot": slot}
    _write_sweep(state)
    return state


# ---- the loop ----------------------------------------------------------------------------

async def run(**agent_kwargs) -> None:
    """Run until SIGTERM or SIGINT. `agent_kwargs` go to `applier_agent.start`.

    A signal only sets the stop flag. The loop ends after the current tick, then waits for the
    in-flight operations (up to `STOP_WAIT_SECONDS`). Nothing is cancelled mid-operation."""
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    tasks: set[asyncio.Task] = set()

    def spawn(fn, *args) -> asyncio.Task:
        t = asyncio.create_task(asyncio.to_thread(fn, *args))
        tasks.add(t)
        t.add_done_callback(tasks.discard)
        return t

    x = applier_agent.start(spawn, loop.call_soon_threadsafe, **agent_kwargs)
    log.info("applier started pid=%s", os.getpid())
    next_heartbeat = next_prune = next_schedule = 0.0
    while not stop.is_set():
        now = time.time()
        if now >= next_heartbeat:
            next_heartbeat = now + HEARTBEAT_SECONDS
            try:
                owner.write_heartbeat(applier_agent.heartbeat_extra(x))
            except OSError:
                log.exception("heartbeat write failed")
        if now >= next_prune:
            next_prune = now + PRUNE_SECONDS
            n = Q.prune(CLAIMED_MAX_AGE)
            if n:
                log.info("pruned %d old claimed files", n)
        if now >= next_schedule:
            next_schedule = now + SCHEDULE_SECONDS
            try:
                enabled, expr = applier_agent.loop_settings(x)
                schedule_tick(dt.datetime.now().astimezone(), enabled, expr, jobs_agent.due)
            except Exception:
                log.exception("sweep scheduler failed")
        try:
            applier_agent.tick(x, now, spawn)
        except Exception:
            log.exception("applier tick failed")
        try:
            await asyncio.wait_for(stop.wait(), TICK_SECONDS)
        except TimeoutError:
            pass
    log.info("applier stopping")
    if tasks:
        log.info("waiting for %d in-flight operations", len(tasks))
        _, pending = await asyncio.wait(set(tasks), timeout=STOP_WAIT_SECONDS)
        if pending:
            log.warning("%d operations still running after %ds; exiting anyway", len(pending), STOP_WAIT_SECONDS)
    try:
        paths.heartbeat_file().unlink()
    except FileNotFoundError:
        pass


def setup_logging() -> None:
    paths.runs_dir().mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.FileHandler(paths.runs_dir() / "apply.log")]
    if sys.stderr.isatty():
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def detach() -> int:
    """Start `python -m <package>.cli apply --loop` in its own session and return at once."""
    if owner.applier_alive():
        print("applier already running")
        return 0
    paths.ensure_dirs()
    log_out = open(paths.runs_dir() / "apply.out", "ab")
    subprocess.Popen([sys.executable, "-m", f"{PKG}.cli", "apply", "--loop"], cwd=paths.repo_root(),
                     stdin=subprocess.DEVNULL, stdout=log_out, stderr=log_out, start_new_session=True)
    end = time.time() + 20
    while time.time() < end:
        if owner.applier_alive():
            print("applier started")
            return 0
        time.sleep(0.3)
    print("applier failed to start")
    return 1


def main() -> int:
    """Run the applier in the foreground. Holds the applier flock."""
    paths.ensure_dirs()
    lock = owner.acquire_applier_lock()
    if lock is None:
        print("applier already running")
        return 0
    setup_logging()
    try:
        asyncio.run(run())
    finally:
        lock.close()
    sys.stdout.flush()
    os._exit(0)  # do not wait on threads still inside a blocking call
