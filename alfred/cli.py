"""The host CLI, the same in every agent. Run it as `python -m <package>.cli`; `bin/<agent>` does.

  owner                      owner | none | other <pid>
  boot                       SessionStart: claim ownership, recover, start the applier and the service
  shutdown                   SessionEnd: stop the waiter, the applier and the service (owner only)
  stop-hook                  the Stop hook: the owner may not idle while the waiter is dead
  wait                       the waiter: exits with one JSON line when there is model work
  apply [--loop] [--detach]  the applier (--detach starts it in its own session)
  status [--json]            owner, applier, waiter, sweep times, queued files
  queue                      the pending and claimed queue files
  finish-job <job> [--tokens T]   end a job: retire its claimed file, record tokens
  usage                      token totals, today and the last seven days
  sweep-now [--origin O]     queue a sweep job now (the applier queues the scheduled ones)
  setup probe|apply|allow|marker  the deterministic half of first run
  plus the agent's own commands from `commands.COMMANDS`

Restart overlap. `boot` writes `<state>/start-pending` (its pid, then the session pid) before it
takes the service lock and removes it when the site answers. `shutdown` takes the same lock and
stops nothing when a start was pending before or during its wait. Then it hands ownership to the
booting session. `boot` always ends with `service start`, which runs `up -d` and a health check.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import select
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

from . import jobs, owner, paths, proc
from . import queue as Q

PKG = (__package__ or "agent").split(".")[0]
LOCK_HELD_ENV = "SERVICE_LOCK_HELD"      # tells the service script that the caller holds its lock
LOCK_STALE_SECONDS = 120
LOCK_WAIT_SECONDS = 130


# ---- the service script and its lock ---------------------------------------------------

def start_pending_file() -> Path:
    return paths.home() / "start-pending"


def start_pending() -> tuple[int, int]:
    """(boot pid, the session it boots for) of a start in progress. (0, 0) when none runs.
    The file holds two lines. A boot pid that no longer lives makes the file stale."""
    try:
        lines = start_pending_file().read_text().split()
        pid, session = int(lines[0]), int(lines[1]) if len(lines) > 1 else 0
    except (OSError, ValueError, IndexError):
        return 0, 0
    return (pid, session) if proc.alive(pid) else (0, 0)


@contextlib.contextmanager
def service_lock(wait: float = LOCK_WAIT_SECONDS) -> Iterator[None]:
    """The mkdir lock of bin/<agent>_service.sh (`<state>/.service.lock`). Stale after 120 s."""
    if os.environ.get(LOCK_HELD_ENV):
        yield
        return
    paths.home().mkdir(parents=True, exist_ok=True)
    lock = paths.home() / ".service.lock"
    end = time.time() + wait
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            pass
        try:
            age = time.time() - lock.stat().st_mtime
        except OSError:
            continue
        if age > LOCK_STALE_SECONDS:
            with contextlib.suppress(OSError):
                lock.rmdir()
            continue
        if time.time() > end:
            raise TimeoutError(f"another start or stop is running (lock {lock})")
        time.sleep(0.2)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            lock.rmdir()


def run_service(*args: str, lock_held: bool = False) -> int:
    """Run `bin/<agent> service <args>`. Its output goes to ours."""
    env = {**os.environ, LOCK_HELD_ENV: "1"} if lock_held else dict(os.environ)
    r = subprocess.run([str(paths.repo_root() / "bin" / PKG), "service", *args], cwd=paths.repo_root(),
                       stdin=subprocess.DEVNULL, env=env)
    return r.returncode


# ---- owner, boot, shutdown, stop-hook --------------------------------------------------

def cmd_owner(args: list[str]) -> int:
    print(owner.owner_state())
    return 0


def hook_session_id() -> str:
    """`session_id` from the SessionStart hook JSON on stdin. Empty on a terminal or without JSON."""
    try:
        if sys.stdin.isatty() or not select.select([sys.stdin], [], [], 1.0)[0]:
            return ""
        return str(json.loads(sys.stdin.read() or "{}").get("session_id") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def takeover() -> None:
    """A new owner. Jobs of the old session are gone: requeue what it claimed."""
    from . import jobs_agent

    paths.ensure_dirs()
    try:
        got = jobs_agent.recover()
        print(f"takeover: {got['requeued']} requeued, {got['interrupted']} interrupted")
    except Exception as e:  # boot must still start the applier
        print(f"takeover recovery failed: {type(e).__name__}: {e}", file=sys.stderr)


def claim(me: int, session: str) -> None:
    """Take ownership for the session `me`, then recover what the old session left."""
    owner.write_owner(me, session)
    takeover()


def cmd_boot(args: list[str]) -> int:
    """SessionStart: claim ownership when nobody owns, start the applier, then the service.

    A session that finds a live owner is plain. It still runs `service start` (idempotent): the
    owner may be ending right now. `start-pending` tells that owner's `shutdown` not to stop
    anything and to hand ownership to this session. A plain session looks again after the
    start: if the owner is gone by then, it claims ownership."""
    from . import applier

    me = proc.claude_ancestor()
    state = owner.owner_state(me)
    session = hook_session_id()
    paths.ensure_dirs()
    start_pending_file().write_text(f"{os.getpid()}\n{me}\n")
    try:
        if state == "none" and me:
            claim(me, session)
        if not state.startswith("other"):
            rc = applier.detach()
            print("owner: applier " + ("running" if rc == 0 else "failed to start"))
        run_service("start")
        if state.startswith("other"):
            late = owner.owner_state(me)
            if late == "none" and me:
                claim(me, session)
            if late.startswith("other"):
                print("plain session: another session owns the loop")
            else:
                applier.detach()
    finally:
        if start_pending_file().exists() and start_pending_file().read_text().split()[:1] == [str(os.getpid())]:
            start_pending_file().unlink(missing_ok=True)
    return 0


def cmd_shutdown(args: list[str]) -> int:
    """SessionEnd: stop the waiter, the applier and the service when this session owns the loop.

    A start that was pending when this runs, or that began while it waited for the lock, wins:
    nothing is stopped, and ownership passes to the session that boots."""
    me = proc.claude_ancestor()
    if owner.owner_state(me) != "owner":
        print("not the owner: leaving everything alone")
        return 0
    early = start_pending()
    try:
        with service_lock():
            starter = start_pending()
            if early[0] or starter[0]:
                session = (starter if starter[0] else early)[1]
                if session and session != me and proc.is_claude(session):
                    owner.write_owner(session)
                elif session != me:
                    owner.clear_owner()
                print(f"shutdown skipped: a start is pending (pid {starter[0] or early[0]})")
                return 0
            owner.stop_waiter()
            owner.stop_applier()
            owner.clear_owner()
            run_service("stop", lock_held=True)
    except TimeoutError as e:
        print(f"shutdown failed: {e}")
        return 1
    print("waiter, applier and service stopped")
    return 0


def marker_path() -> Path:
    return paths.repo_root() / ".claude" / f"{PKG}-host-initialized"


def loop_enabled() -> bool:
    try:
        from . import config as cfgmod
        return cfgmod.load().loop_enabled
    except (ImportError, OSError, ValueError):
        return True


def cmd_stop_hook(args: list[str]) -> int:
    """Stop hook: the owner session may not go idle while the waiter is dead."""
    try:
        event = json.load(sys.stdin)
    except (json.JSONDecodeError, OSError):
        event = {}
    if event.get("stop_hook_active"):
        return 0  # already continued once because of this hook
    if not marker_path().exists() or not loop_enabled():
        return 0
    if owner.owner_state() != "owner" or owner.waiter_alive():
        return 0
    fix = f"Start `bin/{PKG} wait` with run_in_background."
    if not owner.applier_alive():
        fix = (f"Run `bin/{PKG} apply --detach` (see {paths.runs_dir() / 'apply.log'} if it fails). ") + fix
    print(json.dumps({"decision": "block", "reason": (
        "This session owns the loop and the waiter is not running, so prep and chat requests from the "
        "web UI would go unanswered. Finish the after-job steps in routines/loop.md. " + fix)}))
    return 0


# ---- wait, apply -----------------------------------------------------------------------

def cmd_wait(args: list[str]) -> int:
    from . import waiter

    return waiter.main()


def cmd_apply(args: list[str]) -> int:
    from . import applier

    ap = argparse.ArgumentParser(prog=f"{PKG} apply")
    ap.add_argument("--loop", action="store_true", help="run in the foreground (the default)")
    ap.add_argument("--detach", action="store_true", help="start the loop in its own session and return")
    a = ap.parse_args(args)
    return applier.detach() if a.detach else applier.main()


# ---- status, queue, sweep-now ----------------------------------------------------------

PORTAL_PORT = 8080


def portal_serves() -> bool:
    """True when retinue's portal lists this agent. Reads `$RETINUE_DIR/portal/agents.json`
    (default `~/retinue`). A missing or unreadable file means no."""
    root = Path(os.environ.get("RETINUE_DIR") or Path.home() / "retinue")
    try:
        data = json.loads((root / "portal" / "agents.json").read_text())
    except (OSError, ValueError):
        return False
    return isinstance(data, list) and any(isinstance(a, dict) and a.get("name") == PKG for a in data)


def site_url() -> str:
    """The portal subdomain when the portal serves this agent, else the direct local port."""
    if portal_serves():
        return f"http://{PKG}.localhost:{os.environ.get('RETINUE_PORTAL_PORT') or PORTAL_PORT}"
    port = os.environ.get(f"{PKG.upper()}_PORT", "")
    if not port:
        try:
            for ln in (paths.repo_root() / "service" / "agent.env").read_text().splitlines():
                if ln.startswith("PORT="):
                    port = ln.split("=", 1)[1].strip()
        except OSError:
            pass
    return f"http://127.0.0.1:{port}" if port else ""


def status_data() -> dict:
    from . import applier
    sweep = applier.read_sweep()
    return {
        "owner": owner.owner_state(),
        "owner_pid": owner.read_owner().get("pid"),
        "applier_alive": owner.applier_alive(),
        "applier": owner.applier_alive(),
        "applier_pid": owner.applier_pid(),
        "heartbeat_age": owner.heartbeat_age(),
        "online": owner.is_online(),
        "waiter_alive": owner.waiter_alive(),
        "waiter": owner.waiter_alive(),
        "waiter_pid": owner.waiter_pid(),
        "last_sweep": sweep.get("last"),
        "next_sweep": sweep.get("next"),
        "queued": Q.count(),
        "url": site_url(),
    }


def cmd_status(args: list[str]) -> int:
    d = status_data()
    if "--json" in args:
        print(json.dumps(d, indent=2))
        return 0
    for k, v in d.items():
        if k not in ("applier", "waiter"):      # the booleans repeat applier_alive and waiter_alive
            print(f"{k}: {json.dumps(v)}")
    return 0


def cmd_queue(args: list[str]) -> int:
    pend, claimed = Q.pending(), Q.claimed_all()
    print(f"pending: {len(pend)}, claimed: {len(claimed)}")
    for label, items in (("pending", pend), ("claimed", claimed)):
        for r in items:
            job = r.extra.get("job")
            print(f"  {label}  {r.kind}-{r.id}  origin={r.origin or '-'}" + (f"  job={job}" if job is not None else ""))
    return 0


def cmd_sweep_now(args: list[str]) -> int:
    """Queue a sweep job, as the Check now button does. Nothing happens when one waits already."""
    ap = argparse.ArgumentParser(prog=f"{PKG} sweep-now")
    ap.add_argument("--origin", default="cli", choices=["cli", "web"])
    a = ap.parse_args(args)
    if Q.pending("sweep"):
        print("a sweep is already queued")
        return 0
    print(f"queued sweep-{Q.enqueue('sweep', {}, origin=a.origin)}")
    return 0


# ---- finish-job, usage -----------------------------------------------------------------

def cmd_finish_job(args: list[str]) -> int:
    ap = argparse.ArgumentParser(prog=f"{PKG} finish-job")
    ap.add_argument("job", type=int)
    ap.add_argument("--tokens", type=int, action="append", default=[], help="one per subagent; summed")
    ap.add_argument("--paths", nargs="+", default=None, help="repo paths to commit")
    ap.add_argument("--message", default="", help='the result line, "[loop] <kind>: <summary>"')
    a = ap.parse_args(args)
    if a.message.strip().lower() in ("", "placeholder"):
        print("finish-job: the result line is missing; resume the subagent for it", file=sys.stderr)
        return 1
    try:
        known = jobs.finish_job(a.job, sum(a.tokens), a.paths, a.message)
    except (OSError, subprocess.SubprocessError) as e:     # a git failure leaves the job open to run again
        print(f"finish-job: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if known:
        print(f"finished job {a.job}")
        return 0
    print(f"job {a.job} not found")
    return 1


def cmd_usage(args: list[str]) -> int:
    u = jobs.usage()
    print(f"tokens today: {u['today']}, last 7 days: {u['week']}")
    return 0


# ---- setup -----------------------------------------------------------------------------

def probe() -> dict:
    from . import setup_agent

    def run(cmd: list[str]) -> str:
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            return (r.stdout + r.stderr).strip()
        except (OSError, subprocess.SubprocessError) as e:
            return f"error: {e}"

    tz = run(["timedatectl", "show", "-p", "Timezone", "--value"])
    if not tz or tz.startswith("error"):
        try:
            tz = Path("/etc/timezone").read_text().strip()
        except OSError:
            tz = "UTC"
    return {
        **setup_agent.probe_extra(),
        "docker_compose": run(["docker", "compose", "version"]) if shutil.which("docker") else "docker not found",
        "timezone": tz,
        "free_gb": round(shutil.disk_usage(Path.home()).free / 2**30, 1),
        "state_dir": str(paths.home()),
    }


def allow() -> dict:
    from . import setup_agent

    p = paths.repo_root() / ".claude" / "settings.local.json"
    data = json.loads(p.read_text()) if p.exists() else {}
    cur = data.setdefault("permissions", {}).setdefault("allow", [])
    added = [x for x in setup_agent.ALLOW if x not in cur]
    cur.extend(added)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n")
    return {"file": str(p), "added": added}


def marker() -> dict:
    p = marker_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"version: 1\ninitialized: {time.strftime('%Y-%m-%d')}\n")
    return {"marker": str(p)}


def cmd_setup(args: list[str]) -> int:
    from . import setup_agent

    ap = argparse.ArgumentParser(prog=f"{PKG} setup", description="The deterministic half of first run.")
    sub = ap.add_subparsers(dest="what", required=True)
    sub.add_parser("probe", help="print what the host offers, as JSON")
    sub.add_parser("allow", help="merge the allow list into .claude/settings.local.json")
    sub.add_parser("marker", help=f"write .claude/{PKG}-host-initialized")
    setup_agent.add_flags(sub.add_parser("apply", help="write the config and the service env, queue the bootstrap"))
    a = ap.parse_args(args)
    if a.what == "probe":
        out = probe()
    elif a.what == "allow":
        out = allow()
    elif a.what == "marker":
        out = marker()
    else:
        out = setup_agent.apply(a, a.timezone or probe()["timezone"])
    print(json.dumps(out, indent=2))
    return 0


# ---- dispatch --------------------------------------------------------------------------

CORE: dict[str, Callable[[list[str]], int]] = {
    "owner": cmd_owner, "boot": cmd_boot, "shutdown": cmd_shutdown, "stop-hook": cmd_stop_hook,
    "wait": cmd_wait, "apply": cmd_apply, "status": cmd_status, "queue": cmd_queue,
    "finish-job": cmd_finish_job, "usage": cmd_usage, "sweep-now": cmd_sweep_now, "setup": cmd_setup,
}


def commands() -> dict[str, Callable[[list[str]], int]]:
    from .commands import COMMANDS

    return {**CORE, **COMMANDS}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    table = commands()
    name = args[0] if args else "status"
    if name not in table:
        print(__doc__)
        print("commands: " + ", ".join(sorted(table)))
        return 2
    return table[name](args[1:])


if __name__ == "__main__":
    sys.exit(main())
