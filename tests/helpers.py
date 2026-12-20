"""Wspólne narzędzia testów: tymczasowe repo git i uruchamianie `ck` jako osobnego procesu."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def git(root, *args, check=True):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                          check=check)


def make_repo(base: Path, name: str, files: dict | None = None, author: str = "a@example.com") -> Path:
    root = base / name
    root.mkdir(parents=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", author)
    git(root, "config", "user.name", "Test")
    git(root, "config", "core.autocrlf", "false")
    for rel, text in (files or {"README.md": "# repo\n"}).items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "init")
    return root


def commit_as(root: Path, author: str, rel: str, text: str) -> None:
    (root / rel).write_text(text, encoding="utf-8")
    git(root, "add", rel)
    git(root, "-c", f"user.email={author}", "commit", "-qm", f"change {rel}")


def status(root: Path) -> str:
    """To, co człowiek widzi w `git status` (pliki w exclude są pominięte)."""
    return git(root, "status", "--porcelain", "--untracked-files=all").stdout


def leftovers(root: Path) -> str:
    """Wszystko poza commitem, także pliki ignorowane przez exclude: po `uninstall` ma być puste."""
    return git(root, "status", "--porcelain", "--ignored", "--untracked-files=all").stdout


def run_ck(*args, cwd, home):
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=str(home),
               CK_TOOLS_HOME=str(Path(home) / "user"), CK_NO_UPDATE_CHECK="1")
    return subprocess.run([sys.executable, "-m", "ck", *args], cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", stdin=subprocess.DEVNULL)


class TempDirMixin:
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.home = self.base / "home"
        self._old_home = os.environ.get("CK_HOME")
        os.environ["CK_HOME"] = str(self.home)

    def tearDown(self):
        if self._old_home is None:
            os.environ.pop("CK_HOME", None)
        else:
            os.environ["CK_HOME"] = self._old_home
        self._tmp.cleanup()

    def ck(self, root, *args):
        return run_ck(*args, cwd=root, home=self.home)


def symlink_or_skip(test, target, link) -> None:
    """Link symboliczny albo pominięcie testu: zwykłe konto Windows bez trybu dewelopera nie może tworzyć linków
    (WinError 1314). Przypadek z `tf` (test_windows_paths)."""
    import os
    try:
        os.symlink(target, link)
    except OSError as e:
        test.skipTest(f"brak prawa do linków symbolicznych: {e}")
