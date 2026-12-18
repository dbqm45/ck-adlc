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


def exclude_path(root: Path) -> Path:
    return git_path(root, "info/exclude")


def tracked(root: Path, rel: str) -> bool:
    """Czy plik jest w indeksie gita (śledzony)."""
    r = _git(root, "ls-files", "--error-unmatch", "--", rel)
    return r is not None and r.returncode == 0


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
