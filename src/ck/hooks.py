"""Git `pre-commit` hook with a secret scan (plan, section 11; `safety.secretScan` is fixed).

The hook lies where git will run it (`git rev-parse --git-path hooks`, so with `core.hooksPath` for husky
and lefthook). An existing hook is not overwritten: the ck block goes right after the `#!` line (before any `exec`
at the end of someone else's script), and `ck uninstall` removes it byte for byte. A hook in a language other than shell
stays unchanged, and `ck info` says what to add. A hook tracked in git (e.g. `.husky/pre-commit`) is changed only
in shared mode, like the block in `AGENTS.md`.

A missing `ck` command in PATH does not block the commit (someone on the team without ck-adlc), it only warns.
"""

from __future__ import annotations

import os
from pathlib import Path

from ck import blocks, repo
from ck.blocks import EX_BEGIN, EX_END
from ck.fsutil import Text

NAME = "pre-commit"
COMMAND = "ck guard secrets --staged"
BODY = f"""if command -v ck >/dev/null 2>&1; then
  {COMMAND} || exit 1
else
  echo "ck-adlc: no ck command in PATH; secret scan skipped" >&2
fi"""
SHEBANG = "#!/bin/sh"
SHELLS = ("sh", "bash", "dash", "zsh", "ksh", "ash")


def path(root: Path) -> Path:
    return repo.git_path(root, f"hooks/{NAME}")


def label(root: Path, p: Path) -> str:
    try:
        return p.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return p.as_posix()


def full_script() -> str:
    return SHEBANG + "\n" + blocks.make(EX_BEGIN, EX_END, BODY)


def is_shell(first: str) -> bool:
    if not first.startswith("#!"):
        return True                     # without #! git runs the hook through sh (husky 9 writes such files)
    parts = first[2:].strip().split()
    if not parts:
        return True
    prog = os.path.basename(parts[0])
    if prog == "env":
        args = [a for a in parts[1:] if not a.startswith("-")]
        prog = os.path.basename(args[0]) if args else ""
    return prog in SHELLS


def insert(t: Text) -> str | None:
    """Hook text with the block, or None when the hook is not a shell script."""
    text, eol = t.text, t.eol
    if blocks.span(text, EX_BEGIN, EX_END):
        return blocks.put(text, EX_BEGIN, EX_END, BODY, eol)[0]
    first, sep, rest = text.partition("\n")
    if not is_shell(first.rstrip("\r")):
        return None
    block = blocks.make(EX_BEGIN, EX_END, BODY, eol)
    if first.startswith("#!"):
        if not sep:                     # only the #! line without a line ending
            return first + eol + block
        return first + sep + block + rest
    return block + text


def remove(t: Text) -> str:
    return blocks.drop(t.text, EX_BEGIN, EX_END, eol=t.eol)


def present(text: str) -> bool:
    return COMMAND in text
