"""git_write and the index lock: wait for a live lock, remove a stale one, refuse otherwise."""

import importlib
import logging
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest
import gitenv
from conftest import sh

PKG = next(p.parent.name for p in Path(__file__).resolve().parent.parent.glob("*/gitops.py"))
gitops = importlib.import_module(f"{PKG}.gitops")
REAL_IN_USE = gitops.git_in_use


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "r"
    r.mkdir()
    sh("git", "init", "-q", "-b", "main", cwd=r)
    sh("git", "config", "user.email", "t@t", cwd=r)
    sh("git", "config", "user.name", "t", cwd=r)
    (r / "a.txt").write_text("a")
    monkeypatch.setattr(gitops, "WAIT_SECONDS", 0.4)
    monkeypatch.setattr(gitops, "POLL_SECONDS", 0.02)
    monkeypatch.setattr(gitops, "git_in_use", lambda repo: False)
    return r


def lock_of(repo):
    p = repo / ".git" / "index.lock"
    p.write_text("")
    return p


def aged(p, seconds):
    t = time.time() - seconds
    os.utime(p, (t, t))


def staged(repo):
    return sh_out(repo, "diff", "--cached", "--name-only")


def sh_out(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True, env=gitenv.clean_env()).stdout.split()


def test_a_stale_lock_is_removed(repo, caplog):
    lock = lock_of(repo)
    aged(lock, 200)
    with caplog.at_level(logging.WARNING):
        gitops.git_write(repo, "add", "a.txt")
    assert not lock.exists() and staged(repo) == ["a.txt"]
    [rec] = caplog.records
    assert rec.getMessage() in ("removed a stale git index.lock, 200s old", "removed a stale git index.lock, 201s old")


def test_a_fresh_lock_that_goes_away_is_waited_on(repo, caplog):
    lock = lock_of(repo)
    threading.Timer(0.15, lock.unlink).start()
    with caplog.at_level(logging.WARNING):
        gitops.git_write(repo, "add", "a.txt")
    assert staged(repo) == ["a.txt"] and caplog.records == []


def test_a_fresh_lock_that_stays_raises_git_busy(repo):
    lock = lock_of(repo)
    with pytest.raises(gitops.GitBusy, match=f"git is busy: {lock}") as e:
        gitops.git_write(repo, "add", "a.txt")
    assert isinstance(e.value, OSError) and lock.exists() and staged(repo) == []


def test_a_stale_lock_is_kept_while_a_git_command_uses_the_repo(repo, monkeypatch):
    lock = lock_of(repo)
    aged(lock, 200)
    monkeypatch.setattr(gitops, "git_in_use", lambda r: True)
    with pytest.raises(gitops.GitBusy):
        gitops.git_write(repo, "add", "a.txt")
    assert lock.exists()


def test_the_lock_path_inside_a_linked_worktree(repo):
    sh("git", "add", "a.txt", cwd=repo)
    sh("git", "commit", "-qm", "init", cwd=repo)
    wt = repo.parent / "wt"
    sh("git", "worktree", "add", "-q", "--detach", str(wt), cwd=repo)
    got = gitops.lock_path(wt)
    assert got is not None
    assert os.path.realpath(got) == os.path.realpath(repo / ".git" / "worktrees" / "wt" / "index.lock")
    assert gitops.lock_path(repo) == repo / ".git" / "index.lock"


def test_a_path_that_is_not_a_repo_has_no_lock(tmp_path):
    assert gitops.lock_path(tmp_path / "nowhere") is None


def test_the_process_scan_sees_a_git_command_in_the_repo(repo, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    # a real `git hash-object --stdin` that waits on its stdin, with the repo as its cwd
    p = subprocess.Popen(["git", "hash-object", "--stdin"], cwd=repo, stdin=subprocess.PIPE,
                         stdout=subprocess.DEVNULL)
    try:
        time.sleep(0.3)
        assert REAL_IN_USE(repo) and not REAL_IN_USE(other)
    finally:
        p.communicate(b"")
    assert not REAL_IN_USE(repo)


def test_finish_job_reports_a_held_lock_and_exits_one(repo, monkeypatch, capsys):
    cli = importlib.import_module(f"{PKG}.cli")
    monkeypatch.setenv(f"{PKG.upper()}_REPO", str(repo))
    lock = lock_of(repo)
    (repo / "a.txt").write_text("changed")
    rc = cli.main(["finish-job", "1", "--paths", "a.txt", "--message", "[loop] x: y"])
    assert rc == 1
    assert f"finish-job: GitBusy: git is busy: {lock}" in capsys.readouterr().err


def test_a_leaked_git_variable_cannot_reach_a_git_command(tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    sh("git", "init", "-q", cwd=other)
    target = tmp_path / "target"
    target.mkdir()
    # set after the autouse fixture has cleaned the environment: sh() must still drop them
    for k, v in (("GIT_DIR", str(other / ".git")), ("GIT_INDEX_FILE", str(other / ".git" / "index")),
                 ("GIT_WORK_TREE", str(other))):
        monkeypatch.setenv(k, v)
    sh("git", "init", "-q", cwd=target)
    assert (target / ".git").is_dir()
    (target / "f").write_text("x")
    sh("git", "add", "f", cwd=target)
    assert sh_out(target, "ls-files") == ["f"] and sh_out(other, "ls-files") == []
    assert "GIT_DIR" not in gitenv.clean_env()


def test_the_autouse_fixture_clears_the_git_variables():
    assert not [k for k in gitenv.GIT_VARS if k in os.environ]
