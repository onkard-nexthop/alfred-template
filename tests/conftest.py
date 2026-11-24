import subprocess

import pytest
from gitenv import GIT_VARS, clean_env
from support import FAILURES


@pytest.fixture(autouse=True)
def _state_root(tmp_path, monkeypatch):
    """Point the queue at a temp dir, so no test can reach the live one."""
    monkeypatch.setenv("ALFRED_STATE_ROOT", str(tmp_path / "queue"))


@pytest.fixture(autouse=True)
def no_git_env(monkeypatch):
    """A git variable leaked into the test process would point every git command at the wrong repo."""
    for k in GIT_VARS:
        monkeypatch.delenv(k, raising=False)


def sh(*a, cwd):
    subprocess.run(a, cwd=cwd, check=True, capture_output=True, env=clean_env())


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    FAILURES.clear()
    result = yield
    if FAILURES:
        raise AssertionError("failed checks:\n  " + "\n  ".join(FAILURES))
    return result


@pytest.fixture(autouse=True)
def _never_live_state(request, _state_root, no_git_env):
    """Fail loudly when a test starts with the state root at the live default.

    The check runs after every other autouse fixture, so it sees what the test sees."""
    from alfred import paths

    try:
        paths.home()
    except paths.LiveStateRefused as exc:
        pytest.fail(f"{request.node.nodeid} starts on live state: {exc}", pytrace=False)
    yield
