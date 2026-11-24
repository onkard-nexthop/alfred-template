"""The live-state guard refuses loudly. Every test points HOME and XDG at a temp dir first,
so a broken guard still resolves into temp."""

import subprocess

import pytest
from gitenv import clean_env

from alfred import gitops, jobs, paths, state


def sh(*a, cwd):
    subprocess.run(a, cwd=cwd, check=True, capture_output=True, env=clean_env())


def make_repo(root):
    root.mkdir()
    sh("git", "init", "-q", "-b", "main", cwd=root)
    sh("git", "config", "user.email", "t@t", cwd=root)
    sh("git", "config", "user.name", "t", cwd=root)
    sh("git", "config", "commit.gpgsign", "false", cwd=root)
    (root / "a.txt").write_text("a")
    sh("git", "add", "a.txt", cwd=root)
    sh("git", "commit", "-q", "-m", "seed", cwd=root)
    return root


def count(repo):
    out = subprocess.run(["git", "-C", str(repo), "rev-list", "--count", "HEAD"], capture_output=True, text=True,
                         env=clean_env())
    return int(out.stdout)


@pytest.fixture
def temp_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    monkeypatch.delenv("ALFRED_STATE_ROOT", raising=False)
    monkeypatch.delenv("ALFRED_REPO", raising=False)
    monkeypatch.delenv("ALFRED_DATA_ROOT", raising=False)
    return tmp_path


def test_context_is_unsafe_under_pytest():
    assert paths.unsafe_context()


def test_home_refuses_the_live_default(temp_home):
    with pytest.raises(paths.LiveStateRefused):
        paths.home()
    with pytest.raises(paths.LiveStateRefused):
        paths.queue_dir()
    with pytest.raises(paths.LiveStateRefused):
        paths.runs_dir()


def test_home_accepts_a_temp_root(temp_home, monkeypatch):
    root = temp_home / "queue"
    monkeypatch.setenv("ALFRED_STATE_ROOT", str(root))
    assert paths.home() == root


def test_state_writer_refuses_the_live_default(temp_home):
    target = paths.live_state_default() / "state.json"
    with pytest.raises(paths.LiveStateRefused):
        state._write_json(target, {})
    assert not target.exists()


def test_git_write_refuses_the_live_repo(temp_home, monkeypatch):
    live = make_repo(temp_home / "live")
    monkeypatch.setattr(paths, "live_repo", lambda: live)
    (live / "b.txt").write_text("b")
    with pytest.raises(paths.LiveStateRefused):
        gitops.git_write(live, "add", "b.txt")
    monkeypatch.setattr(state, "REPO_ROOT", live)
    with pytest.raises(paths.LiveStateRefused):
        state.git_write("add", "b.txt")
    staged = subprocess.run(["git", "-C", str(live), "diff", "--cached", "--name-only"], capture_output=True,
                            text=True, env=clean_env()).stdout
    assert staged == ""


def test_commit_paths_refuses_the_live_repo_and_changes_nothing(temp_home, monkeypatch):
    live = make_repo(temp_home / "live")
    monkeypatch.setattr(paths, "live_repo", lambda: live)
    monkeypatch.setenv("ALFRED_DATA_ROOT", str(live))
    (live / "b.txt").write_text("b")
    before = count(live)
    with pytest.raises(paths.LiveStateRefused):
        jobs.commit_paths(["b.txt"], "x")
    assert count(live) == before
    staged = subprocess.run(["git", "-C", str(live), "diff", "--cached", "--name-only"], capture_output=True,
                            text=True, env=clean_env()).stdout
    assert staged == ""


def test_append_event_refuses_the_live_repo(temp_home, monkeypatch):
    live = make_repo(temp_home / "live")
    monkeypatch.setattr(paths, "live_repo", lambda: live)
    monkeypatch.setattr(state, "EVENTS_DIR", live / "journal" / "events")
    with pytest.raises(paths.LiveStateRefused):
        state.append_event(actor="t", kind="x", target="y", summary="z")
    assert not (live / "journal").exists()


def test_writes_to_another_repo_succeed(temp_home, monkeypatch):
    live = make_repo(temp_home / "live")
    other = make_repo(temp_home / "other")
    monkeypatch.setattr(paths, "live_repo", lambda: live)
    monkeypatch.setenv("ALFRED_DATA_ROOT", str(other))
    (other / "b.txt").write_text("b")
    gitops.git_write(other, "add", "b.txt")
    before = count(other)
    assert jobs.commit_paths(["b.txt"], "x") in ("committed", "none")
    assert count(other) >= before
    monkeypatch.setattr(state, "REPO_ROOT", other)
    monkeypatch.setattr(state, "EVENTS_DIR", other / "journal" / "events")
    state.append_event(actor="t", kind="x", target="y", summary="z")
    assert (other / "journal" / "events").is_dir()
