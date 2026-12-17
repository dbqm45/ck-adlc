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
