"""Odnajdywanie korzenia repozytorium git bez zależności od powłoki."""

from __future__ import annotations

import subprocess
from pathlib import Path


def git_root(start: Path | None = None) -> Path | None:
    """Korzeń repo git zawierającego `start` albo None, gdy to nie jest repo."""
    start = (start or Path.cwd()).resolve()
    try:
        out = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
    except OSError:  # brak gita w PATH
        out = None
    if out is not None and out.returncode == 0 and out.stdout.strip():
        return Path(out.stdout.strip()).resolve()
    for p in (start, *start.parents):
        if (p / ".git").exists():
            return p
    return None


def _git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", check=False, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None


def git_path(root: Path, name: str) -> Path:
    """Ścieżka w katalogu gita (działa też w worktree, gdzie `.git` jest plikiem)."""
    r = _git(root, "rev-parse", "--git-path", name)
    if r is not None and r.returncode == 0 and r.stdout.strip():
        p = Path(r.stdout.strip())
        return p if p.is_absolute() else (root / p)
    return root / ".git" / name


def git_works(root: Path) -> bool:
    """Czy da się uruchomić gita w tym repo (bez gita w PATH ck nie wie, co jest śledzone)."""
    r = _git(root, "rev-parse", "--git-dir")
    return r is not None and r.returncode == 0


def worktree_id(root: Path) -> str | None:
    """Nazwa dodatkowego worktree (`git worktree add`) albo None dla głównego katalogu roboczego."""
    r = _git(root, "rev-parse", "--absolute-git-dir", "--git-common-dir")
    if r is None or r.returncode != 0:
        return None
    lines = r.stdout.strip().splitlines()
    if len(lines) != 2:
        return None
    git_dir = Path(lines[0]).resolve()
    common = Path(lines[1]) if Path(lines[1]).is_absolute() else root / lines[1]
    return None if git_dir == common.resolve() else git_dir.name


def common_dir(root: Path) -> Path:
    r = _git(root, "rev-parse", "--git-common-dir")
    if r is not None and r.returncode == 0 and r.stdout.strip():
        p = Path(r.stdout.strip())
        return (p if p.is_absolute() else root / p).resolve()
    return (root / ".git").resolve()


def other_worktrees(root: Path) -> list[Path]:
    """Pozostałe katalogi robocze tego repo (`git worktree list`), które jeszcze istnieją."""
    r = _git(root, "worktree", "list", "--porcelain")
    if r is None or r.returncode != 0:
        return []
    me = root.resolve()
    paths = [Path(line[len("worktree "):]) for line in r.stdout.splitlines() if line.startswith("worktree ")]
    return [p for p in paths if p.is_dir() and p.resolve() != me]


def exclude_path(root: Path) -> Path:
    return git_path(root, "info/exclude")


def tracked(root: Path, rel: str) -> bool:
    """Czy plik jest w indeksie gita (śledzony)."""
    r = _git(root, "ls-files", "--error-unmatch", "--", rel)
    return r is not None and r.returncode == 0


def uncommitted(root: Path, rels: list[str]) -> list[str]:
    """Pliki z listy, które czekają na commit (nowe albo zmienione względem HEAD)."""
    if not rels:
        return []
    r = _git(root, "-c", "core.quotePath=false", "status", "--porcelain", "--untracked-files=all", "--", *rels)
    if r is None or r.returncode != 0:
        return list(rels)
    dirty = {line[3:].strip().strip('"') for line in r.stdout.splitlines() if len(line) > 3}
    return [rel for rel in rels if rel in dirty]


def head_text(root: Path, rel: str) -> str | None:
    """Treść pliku w ostatnim commicie albo None (brak commita, brak pliku)."""
    r = _git(root, "show", f"HEAD:{rel}")
    return r.stdout if r is not None and r.returncode == 0 else None


def author_count(root: Path, limit: int = 500) -> int:
    """Liczba różnych autorów w ostatnich `limit` commitach (0, gdy historii brak)."""
    r = _git(root, "log", f"-n{limit}", "--format=%ae")
    if r is None or r.returncode != 0:
        return 0
    return len({a.strip().lower() for a in r.stdout.splitlines() if a.strip()})
