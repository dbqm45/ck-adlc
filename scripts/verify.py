#!/usr/bin/env python3
"""Weryfikatory repo ck-adlc dla module-gates (dogfooding), w każdym systemie tak samo.

    python scripts/verify.py test     # pełny zestaw testów (przy nowym commicie)
    python scripts/verify.py quick    # szybki zestaw na koniec tury: bez test_paths i test_gates (ok. 1 min)
    python scripts/verify.py lint     # kompilacja wszystkich plików Pythona (błędy składni)
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOW = {"test_paths", "test_gates", "test_orgsource", "test_modules", "test_modhooks", "test_lifecycle",
        "test_tf_edges"}


def unittest(modules: list[str] | None) -> int:
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(str(ROOT / d) for d in ("src", "tests", "scripts")),
           "PYTHONDONTWRITEBYTECODE": "1"}
    args = ["-q", *modules] if modules else ["discover", "-q", "-s", "tests"]
    return subprocess.run([sys.executable, "-m", "unittest", *args], cwd=ROOT, env=env,
                          stdin=subprocess.DEVNULL).returncode


def main(argv: list[str]) -> int:
    what = argv[0] if argv else "test"
    if what == "lint":
        bad = 0
        for d in ("src", "scripts", "tests", "modules"):          # składnia bez zapisu .pyc
            for f in sorted((ROOT / d).rglob("*.py")):
                try:
                    compile(f.read_text(encoding="utf-8"), str(f), "exec")
                except (SyntaxError, UnicodeDecodeError) as e:
                    print(f"{f.relative_to(ROOT)}: {e}")
                    bad += 1
        return 1 if bad else 0
    if what == "quick":
        mods = sorted(p.stem for p in (ROOT / "tests").glob("test_*.py") if p.stem not in SLOW)
        return unittest(mods)
    if what == "test":
        return unittest(None)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
