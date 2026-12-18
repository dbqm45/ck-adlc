"""Hook gita `pre-commit` ze skanem sekretów (plan, sekcja 11; `safety.secretScan` jest stałe).

Hook leży tam, gdzie uruchomi go git (`git rev-parse --git-path hooks`, więc z `core.hooksPath` dla husky
i lefthook). Istniejący hook nie jest nadpisywany: blok ck trafia zaraz po linii `#!` (przed ewentualnym `exec`
na końcu cudzego skryptu), a `ck uninstall` zdejmuje go bajt w bajt. Hook w innym języku niż powłoka zostaje
bez zmian, a `ck info` mówi, co dopisać. Hook śledzony w gicie (np. `.husky/pre-commit`) jest zmieniany tylko
w trybie zespołowym, jak blok w `AGENTS.md`.

Brak komendy `ck` w PATH nie blokuje commita (ktoś z zespołu bez ck-adlc), tylko ostrzega.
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
  echo "ck-adlc: brak komendy ck w PATH; skan sekretów pominięty" >&2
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
        return True                     # bez #! git uruchamia hook przez sh (husky 9 pisze takie pliki)
    parts = first[2:].strip().split()
    if not parts:
        return True
    prog = os.path.basename(parts[0])
    if prog == "env":
        args = [a for a in parts[1:] if not a.startswith("-")]
        prog = os.path.basename(args[0]) if args else ""
    return prog in SHELLS


def insert(t: Text) -> str | None:
    """Tekst hooka z blokiem albo None, gdy hook nie jest skryptem powłoki."""
    text, eol = t.text, t.eol
    if blocks.span(text, EX_BEGIN, EX_END):
        return blocks.put(text, EX_BEGIN, EX_END, BODY, eol)[0]
    first, sep, rest = text.partition("\n")
    if not is_shell(first.rstrip("\r")):
        return None
    block = blocks.make(EX_BEGIN, EX_END, BODY, eol)
    if first.startswith("#!"):
        if not sep:                     # tylko linia #! bez końca linii
            return first + eol + block
        return first + sep + block + rest
    return block + text


def remove(t: Text) -> str:
    return blocks.drop(t.text, EX_BEGIN, EX_END, eol=t.eol)


def present(text: str) -> bool:
    return COMMAND in text
