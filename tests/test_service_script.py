"""The service script finds the applier from its own state dir only."""

import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
[SCRIPT] = ROOT.glob("bin/*_service.sh")                     # the agent's one service script
TEXT = SCRIPT.read_text()
PREFIX = re.search(r'STATE="\$\{([A-Z0-9]+)_STATE_ROOT', TEXT).group(1)       # the env prefix, from the script
MATCH = re.search(r'^APPLIER_MATCH="(.*)"', TEXT, re.MULTILINE).group(1).split()    # the applier command words
SLEEP = "import time; time.sleep(60)"


def fake_applier(*extra):
    """A process whose command line holds the applier match, like `python -m <agent>.cli apply --loop`."""
    p = subprocess.Popen([sys.executable, "-c", SLEEP, *extra])
    threading.Thread(target=p.wait, daemon=True).start()       # reap it at once: a zombie still answers kill -0
    return p


def state_with(tmp_path, name, pid):
    state = tmp_path / name
    state.mkdir()
    (state / "applier.lock").write_text(f"{pid}\n")
    return state


def stop_applier(state):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(state), f"{PREFIX}_STATE_ROOT": str(state), f"{PREFIX}_NO_DOCKER": "1"}
    return subprocess.run(["bash", str(SCRIPT), "stop-applier"], env=env, capture_output=True, text=True, timeout=30)


def gone(p, within=5.0):
    end = time.time() + within
    while time.time() < end:
        if p.poll() is not None:
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def procs():
    made = []

    def make(*extra):
        p = fake_applier(*extra)
        made.append(p)
        return p

    yield make
    for p in made:
        p.kill()
        p.wait()


def test_stopping_one_applier_leaves_the_other(tmp_path, procs):
    a, b = procs(*MATCH), procs(*MATCH)
    state_a, state_b = state_with(tmp_path, "a", a.pid), state_with(tmp_path, "b", b.pid)
    r = stop_applier(state_a)
    assert "apply-loop: stopped" in r.stdout and gone(a)
    assert b.poll() is None
    assert "apply-loop: stopped" in stop_applier(state_b).stdout and gone(b)


def test_a_pid_whose_command_does_not_match_is_left_alone(tmp_path, procs):
    other = procs("something", "else")
    r = stop_applier(state_with(tmp_path, "s", other.pid))
    assert "apply-loop: not running" in r.stdout and other.poll() is None


def test_a_stale_or_missing_lock_means_not_running(tmp_path):
    dead = subprocess.Popen([sys.executable, "-c", "pass", *MATCH])
    dead.wait()
    assert "not running" in stop_applier(state_with(tmp_path, "dead", dead.pid)).stdout
    empty = tmp_path / "empty"
    empty.mkdir()
    assert "not running" in stop_applier(empty).stdout


def test_a_slow_exit_after_sigterm_is_waited_for(tmp_path):
    slow = ("import signal, sys, time\n"
            "signal.signal(signal.SIGTERM, lambda *a: (time.sleep(3), sys.exit(0)))\n"
            "time.sleep(60)\n")
    p = subprocess.Popen([sys.executable, "-c", slow, *MATCH])
    threading.Thread(target=p.wait, daemon=True).start()
    try:
        time.sleep(0.5)                                  # let the handler install
        r = stop_applier(state_with(tmp_path, "slow", p.pid))
        assert "apply-loop: stopped" in r.stdout and "killed" not in r.stdout
        assert p.returncode == 0
    finally:
        p.kill()
