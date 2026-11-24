"""Shared tests for proc.py and owner.py. Names come from the package, so the file is the same in every agent."""

import importlib
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

PKG = next(p.parent.name for p in Path(__file__).resolve().parent.parent.glob("*/owner.py"))
paths = importlib.import_module(f"{PKG}.paths")
owner = importlib.import_module(f"{PKG}.owner")
proc = importlib.import_module(f"{PKG}.proc")
PREFIX = PKG.upper()


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv(f"{PREFIX}_STATE_ROOT", str(tmp_path))
    monkeypatch.delenv(f"{PREFIX}_OWNER_PID", raising=False)
    paths.ensure_dirs()
    return tmp_path


def _fake_claude():
    p = subprocess.Popen(["bash", "-c", "exec -a claude sleep 60"])
    time.sleep(0.2)
    return p


@pytest.fixture
def fake_claude():
    """A process whose argv0 is `claude`."""
    p = _fake_claude()
    yield p
    p.kill()
    p.wait()


@pytest.fixture
def lock_holder(tmp_path):
    """A child process that holds an flock on a file, then waits."""
    lock = tmp_path / "held.lock"
    code = ("import sys, time; from importlib import import_module as i; o = i(sys.argv[1] + '.owner');"
            " from pathlib import Path; f = o.acquire(Path(sys.argv[2])); print('ready', flush=True); time.sleep(60)")
    p = subprocess.Popen([sys.executable, "-c", code, PKG, str(lock)], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "ready"
    yield p, lock
    p.kill()
    p.wait()


# ---- proc ------------------------------------------------------------------

def test_alive(fake_claude):
    assert proc.alive(fake_claude.pid)
    assert proc.alive(os.getpid())
    assert not proc.alive(0) and not proc.alive(-5)
    assert not proc.alive(999999)
    fake_claude.kill()
    fake_claude.wait()
    assert not proc.alive(fake_claude.pid)


def test_zombie_is_not_alive():
    p = subprocess.Popen(["true"])
    time.sleep(0.3)  # exited, not yet waited for
    assert not proc.alive(p.pid)
    p.wait()


def test_is_claude(fake_claude):
    assert proc.is_claude(fake_claude.pid)
    assert not proc.is_claude(os.getpid())
    assert not proc.is_claude(999999)
    assert not proc.is_claude(1)


def test_claude_ancestor_walks_up(fake_claude):
    assert proc.claude_ancestor(start=fake_claude.pid) == fake_claude.pid
    child = subprocess.Popen(["bash", "-c", "exec -a claude bash -c 'sleep 30 & wait'"])
    try:
        time.sleep(0.4)
        kids = subprocess.run(["pgrep", "-P", str(child.pid)], capture_output=True, text=True).stdout.split()
        assert kids and proc.claude_ancestor(start=int(kids[0])) == child.pid
    finally:
        subprocess.run(["pkill", "-P", str(child.pid)])
        child.kill()
        child.wait()


def test_claude_ancestor_none_and_env_override(monkeypatch):
    assert proc.claude_ancestor(start=1) == 0
    monkeypatch.setenv(f"{PREFIX}_OWNER_PID", "4242")
    assert proc.claude_ancestor() == 4242


def test_stop_terminates_and_reports():
    p = subprocess.Popen(["sleep", "60"])
    try:
        assert proc.stop(p.pid, timeout=5)
        p.wait(timeout=5)
        assert proc.stop(p.pid)  # already gone
    finally:
        p.kill()


def test_stop_kills_a_process_that_ignores_term():
    p = subprocess.Popen(["bash", "-c", "trap '' TERM; echo ready; while :; do sleep 0.1; done"], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "ready"
        assert proc.stop(p.pid, timeout=0.5)
        p.wait(timeout=5)
    finally:
        p.kill()


# ---- owner -----------------------------------------------------------------

def test_owner_file_shape(fake_claude):
    assert owner.read_owner() == {}
    owner.write_owner(fake_claude.pid, "sess-1")
    data = owner.read_owner()
    assert set(data) == {"pid", "session", "started"}
    assert data["pid"] == fake_claude.pid and data["session"] == "sess-1" and data["started"] > 0
    owner.write_owner(fake_claude.pid)
    assert owner.read_owner()["session"] == ""
    owner.clear_owner()
    assert owner.read_owner() == {}
    owner.clear_owner()  # idempotent


def test_owner_file_garbage_reads_as_empty():
    paths.owner_file().write_text("{not json")
    assert owner.read_owner() == {}
    paths.owner_file().write_text("[1]")
    assert owner.read_owner() == {}


def test_owner_states(fake_claude):
    assert owner.owner_state(me=111) == "none"
    owner.write_owner(fake_claude.pid)
    assert owner.owner_state(me=fake_claude.pid) == "owner"
    assert owner.owner_state(me=111) == f"other {fake_claude.pid}"
    fake_claude.kill()
    fake_claude.wait()
    assert owner.owner_state(me=111) == "none"  # dead owner is stale


def test_owner_state_uses_the_env_override(fake_claude, monkeypatch):
    owner.write_owner(fake_claude.pid)
    monkeypatch.setenv(f"{PREFIX}_OWNER_PID", str(fake_claude.pid))
    assert owner.owner_state() == "owner"
    monkeypatch.setenv(f"{PREFIX}_OWNER_PID", "111")
    assert owner.owner_state() == f"other {fake_claude.pid}"


def test_owner_pid_that_is_not_claude_is_stale():
    owner.write_owner(os.getpid())  # alive, but not a claude process
    assert owner.owner_state(me=111) == "none"


# ---- locks -----------------------------------------------------------------

def test_lock_single_instance_and_pid_inside():
    f = owner.acquire_applier_lock()
    assert f is not None
    assert owner.acquire_applier_lock() is None
    assert owner.applier_alive()
    assert owner.applier_pid() == os.getpid()
    assert paths.lock_file().read_text() == str(os.getpid())
    f.close()
    assert not owner.applier_alive()


def test_waiter_lock_is_separate_from_the_applier_lock():
    w = owner.acquire_waiter_lock()
    assert w is not None
    assert owner.waiter_alive() and not owner.applier_alive()
    assert owner.waiter_pid() == os.getpid()
    a = owner.acquire_applier_lock()
    assert a is not None and owner.applier_alive()
    assert owner.acquire_waiter_lock() is None
    w.close()
    a.close()
    assert not owner.waiter_alive() and not owner.applier_alive()


def test_held_never_creates_the_file(tmp_path):
    missing = tmp_path / "none.lock"
    assert not owner.held(missing)
    assert not missing.exists()
    assert owner.holder_pid(missing) == 0


def test_lock_dies_with_its_process(lock_holder):
    p, lock = lock_holder
    assert owner.held(lock)
    assert owner.holder_pid(lock) == p.pid
    assert owner.acquire(lock) is None
    p.kill()
    p.wait()
    assert not owner.held(lock)
    f = owner.acquire(lock)  # stale pid inside, free flock
    assert f is not None and owner.holder_pid(lock) == os.getpid()
    f.close()


def test_stop_holder_ends_the_holding_process(lock_holder):
    p, lock = lock_holder
    assert owner.stop_holder(lock, timeout=5)
    p.wait(timeout=5)
    assert not owner.held(lock)
    assert owner.stop_holder(lock)  # nothing left to stop


def test_stop_holder_leaves_a_stale_pid_alone(tmp_path):
    lock = tmp_path / "stale.lock"
    lock.write_text(str(os.getpid()))  # our pid, but nobody holds the flock
    assert owner.stop_holder(lock)  # must not signal this process


# ---- heartbeat -------------------------------------------------------------

def test_heartbeat_staleness():
    assert not owner.is_online()
    assert owner.heartbeat_age() is None
    owner.write_heartbeat({"x": 1})
    assert owner.is_online()
    assert owner.heartbeat_age() < 5
    assert not owner.is_online(now=time.time() + 120)
    assert owner.read_heartbeat()["x"] == 1
    assert owner.read_heartbeat()["pid"] == os.getpid()


def test_heartbeat_garbage_reads_as_offline():
    paths.heartbeat_file().write_text("nope")
    assert owner.read_heartbeat() == {} and not owner.is_online()
