#!/usr/bin/env python3
"""Verifiers of the ck-adlc repo for module-gates (dogfooding), the same on every system.

    python scripts/verify.py test     # full test suite (on a new commit)
    python scripts/verify.py quick    # end-of-turn suite: without the slow modules (SLOW)
    python scripts/verify.py lint     # compile every Python file (syntax errors)
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SLOW = {"test_paths", "test_proof", "test_gates", "test_orgsource", "test_modules", "test_modhooks", "test_lifecycle",
        "test_tf_edges"}


MAX_JOBS = 8
RAN = re.compile(r"^Ran (\d+) tests? in", re.M)


def collect(modules: list[str], paths: list[Path]) -> dict[str, int]:
    """Test classes (`module.Class`) with their test counts. A module that fails to import is returned under its
    own name: running it shows the import error."""
    sys.path[:0] = [str(p) for p in paths]
    sys.dont_write_bytecode = True
    found: Counter[str] = Counter()

    def walk(suite, module: str) -> None:
        for t in suite:
            if isinstance(t, unittest.TestSuite):
                walk(t, module)
            elif type(t).__name__ == "_FailedTest":
                found[module] += 1
            else:
                found[f"{module}.{type(t).__name__}"] += 1

    for m in modules:
        walk(unittest.TestLoader().loadTestsFromName(m), m)
    return dict(found)


def run_tests(modules: list[str], tests_dir: Path = ROOT / "tests") -> int:
    """Each class in its own process, in parallel. Prints only what failed, and a summary."""
    paths = [ROOT / "src", tests_dir, ROOT / "scripts"]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, paths)), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONIOENCODING": "utf-8"}
    found = collect(modules, paths)
    if not found:
        print("no tests to run")
        return 1
    jobs = min(MAX_JOBS, os.cpu_count() or 1, len(found))
    start = time.monotonic()

    def one(name: str) -> tuple[str, int, int, str]:
        r = subprocess.run([sys.executable, "-m", "unittest", "-q", name], cwd=ROOT, env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace")
        ran = RAN.findall(r.stdout)
        return name, r.returncode, int(ran[-1]) if ran else 0, r.stdout

    # longest first, so the end does not wait for a single process
    order = sorted(found, key=lambda n: (n.split(".")[0] not in SLOW, -found[n], n))
    bad, total = [], 0
    with ThreadPoolExecutor(jobs) as pool:
        for name, code, ran, out in pool.map(one, order):
            total += ran
            if code or ran != found[name]:
                bad.append(name)
                print(f"--- {name}: exit {code}, ran {ran} of {found[name]}\n{out}")
    print(f"Tests: {total} of {sum(found.values())}, classes: {len(found)}, processes: {jobs}, "
          f"{time.monotonic() - start:.0f} s. " + (f"Failed: {', '.join(bad)}" if bad else "OK"))
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    what = argv[0] if argv else "test"
    if what == "lint":
        bad = 0
        for d in ("src", "scripts", "tests", "modules"):          # syntax only, no .pyc written
            for f in sorted((ROOT / d).rglob("*.py")):
                try:
                    compile(f.read_text(encoding="utf-8"), str(f), "exec")
                except (SyntaxError, UnicodeDecodeError) as e:
                    print(f"{f.relative_to(ROOT)}: {e}")
                    bad += 1
        return 1 if bad else 0
    if what in ("quick", "test"):
        for stream in (sys.stdout, sys.stderr):                    # Windows: console and pipe use cp1252
            stream.reconfigure(encoding="utf-8", errors="replace")
        mods = sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))
        return run_tests([m for m in mods if what == "test" or m not in SLOW])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
