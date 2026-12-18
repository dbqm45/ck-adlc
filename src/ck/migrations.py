"""Migracje między wersjami rdzenia (zmiany nazw plików, kluczy ustawień), uruchamiane przez `ck update`.

Wzór z `tf` `core/factory/migrations.py`. Każda migracja to (wersja, opis, funkcja(root, dry) -> list[str]);
działa, gdy wersja z manifestu < wersja migracji <= wersja `ck`. Funkcja musi być idempotentna i zmieniać tylko
pliki, które `ck update` kopiuje przed migracjami (pliki z manifestu, `AGENTS.md`, `adlc.config.json`,
`adlc.lock.json`, `.ck-adlc/me.json`); inaczej `ck update --rollback` ich nie cofnie.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

Migration = tuple[str, str, Callable[[Path, bool], list[str]]]

MIGRATIONS: list[Migration] = []


def vtuple(v: str) -> tuple[int, ...]:
    """Liczbowa część wersji: `0.2.0`, `0.2.0-rc.1` (SemVer) i `0.2.0rc1`, `0.2.0.dev1` (PEP 440) → (0, 2, 0).
    Wydanie wstępne porównuje się jak wydanie, więc migracje do 0.2.0 działają już w 0.2.0rc1."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", v or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else (0,)


def pending(from_version: str, to_version: str, registry: list[Migration] | None = None) -> list[Migration]:
    reg = MIGRATIONS if registry is None else registry
    lo, hi = vtuple(from_version), vtuple(to_version)
    return sorted((m for m in reg if lo < vtuple(m[0]) <= hi), key=lambda m: vtuple(m[0]))


def run(root: Path, from_version: str, to_version: str, dry: bool,
        registry: list[Migration] | None = None) -> list[str]:
    out = []
    for version, desc, fn in pending(from_version, to_version, registry):
        out.append(f"migracja {version}: {desc}")
        out += [f"  {line}" for line in fn(root, dry)]
    return out
