"""Finding the root of a git repository without depending on a shell."""

from __future__ import annotations

import subprocess
from pathlib import Path


def git_root(start: Path | None = None) -> Path | None:
    """Root of the git repo containing `start`, or None when it is not a repo."""
    start = (start or Path.cwd()).resolve()
    try:
        out = subprocess.run(
            ["git", "-C", str(start), "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
    except OSError:  # no git in PATH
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
    """A path in the git directory (also works in a worktree, where `.git` is a file)."""
    r = _git(root, "rev-parse", "--git-path", name)
    if r is not None and r.returncode == 0 and r.stdout.strip():
        p = Path(r.stdout.strip())
        return p if p.is_absolute() else (root / p)
    return root / ".git" / name


def git_works(root: Path) -> bool:
    """Whether git can be run in this repo (without git in PATH ck does not know what is tracked)."""
    r = _git(root, "rev-parse", "--git-dir")
    return r is not None and r.returncode == 0


def worktree_id(root: Path) -> str | None:
    """Name of an additional worktree (`git worktree add`), or None for the main working directory."""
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
    """The other working directories of this repo (`git worktree list`) that still exist."""
    r = _git(root, "worktree", "list", "--porcelain")
    if r is None or r.returncode != 0:
        return []
    me = root.resolve()
    paths = [Path(line[len("worktree "):]) for line in r.stdout.splitlines() if line.startswith("worktree ")]
    return [p for p in paths if p.is_dir() and p.resolve() != me]


def exclude_path(root: Path) -> Path:
    return git_path(root, "info/exclude")


def tracked(root: Path, rel: str) -> bool:
    """Whether the file is in the git index (tracked)."""
    r = _git(root, "ls-files", "--error-unmatch", "--", rel)
    return r is not None and r.returncode == 0


def uncommitted(root: Path, rels: list[str]) -> list[str]:
    """Files from the list that are waiting for a commit (new or changed relative to HEAD)."""
    if not rels:
        return []
    r = _git(root, "-c", "core.quotePath=false", "status", "--porcelain", "--untracked-files=all", "--", *rels)
    if r is None or r.returncode != 0:
        return list(rels)
    dirty = {line[3:].strip().strip('"') for line in r.stdout.splitlines() if len(line) > 3}
    return [rel for rel in rels if rel in dirty]


def head_text(root: Path, rel: str) -> str | None:
    """File content in the last commit, or None (no commit, no file)."""
    r = _git(root, "show", f"HEAD:{rel}")
    return r.stdout if r is not None and r.returncode == 0 else None


def author_count(root: Path, limit: int = 500) -> int:
    """Number of distinct authors in the last `limit` commits (0 when there is no history)."""
    r = _git(root, "log", f"-n{limit}", "--format=%ae")
    if r is None or r.returncode != 0:
        return 0
    return len({a.strip().lower() for a in r.stdout.splitlines() if a.strip()})
