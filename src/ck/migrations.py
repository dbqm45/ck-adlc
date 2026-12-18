"""Migracje między wersjami rdzenia (zmiany nazw plików, kluczy ustawień), uruchamiane przez `ck update`.

Wzór z `tf` `core/factory/migrations.py`. Każda migracja to (wersja, opis, funkcja(root, dry) -> list[str]);
działa, gdy wersja z manifestu < wersja migracji <= wersja `ck`. Funkcja musi być idempotentna.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

Migration = tuple[str, str, Callable[[Path, bool], list[str]]]

MIGRATIONS: list[Migration] = []


def vtuple(v: str) -> tuple[int, ...]:
    core = v.split("-", 1)[0].split("+", 1)[0]
    try:
        return tuple(int(x) for x in core.split("."))
    except ValueError:
        return (0,)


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
