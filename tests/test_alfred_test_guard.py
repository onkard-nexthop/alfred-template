"""bin/alfred_test.sh refuses a symlinked node_modules before npm ci can empty its target."""
import shutil
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "bin" / "alfred_test.sh"


def _run(tmp_path: Path, link: bool) -> subprocess.CompletedProcess:
    (tmp_path / "bin").mkdir()
    shutil.copy(SCRIPT, tmp_path / "bin" / "alfred_test.sh")
    web = tmp_path / "service" / "web"
    web.mkdir(parents=True)
    target = tmp_path / "elsewhere"
    target.mkdir()
    (target / "keep").write_text("x")
    if link:
        (web / "node_modules").symlink_to(target)
    return subprocess.run(["bash", str(tmp_path / "bin" / "alfred_test.sh")], capture_output=True, text=True, timeout=60)


def test_symlinked_node_modules_is_refused(tmp_path):
    r = _run(tmp_path, link=True)
    assert r.returncode != 0
    assert "service/web/node_modules is a symlink" in r.stderr
    assert (tmp_path / "elsewhere" / "keep").exists()
