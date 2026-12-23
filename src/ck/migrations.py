"""Migrations between core versions (renamed files and settings keys), run by `ck update`.

Modelled on `tf` `core/factory/migrations.py`. Each migration is (version, description, function(root, dry) ->
list[str]); it runs when manifest version < migration version <= `ck` version. The function must be idempotent and
change only files that `ck update` backs up before migrations (files from the manifest, `AGENTS.md`,
`adlc.config.json`, `adlc.lock.json`, `.ck-adlc/me.json`); otherwise `ck update --rollback` will not undo them.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

Migration = tuple[str, str, Callable[[Path, bool], list[str]]]

MIGRATIONS: list[Migration] = []


def vtuple(v: str) -> tuple[int, ...]:
    """Numeric part of a version: `0.2.0`, `0.2.0-rc.1` (SemVer) and `0.2.0rc1`, `0.2.0.dev1` (PEP 440) → (0, 2, 0).
    A pre-release compares like the release, so migrations to 0.2.0 already run in 0.2.0rc1."""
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
        out.append(f"migration {version}: {desc}")
        out += [f"  {line}" for line in fn(root, dry)]
    return out
