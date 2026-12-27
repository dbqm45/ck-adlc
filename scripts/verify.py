#!/usr/bin/env python3
"""Verifiers of the ck-adlc repo for module-gates (dogfooding), the same on every system.

    python scripts/verify.py test     # full test suite (on a new commit)
    python scripts/verify.py test --part 1/2    # one half of the test classes, for two machines of CI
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
        "test_tf_edges", "test_together", "test_team", "test_extensions", "test_field"}
# started first, so the end waits for no single class
LONG = SLOW | {"test_security", "test_lessons", "test_lesson_review", "test_userhooks"}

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


def in_part(found: dict[str, int], part: tuple[int, int]) -> list[str]:
    """The classes of part K of N, the longest first. Dealt out in turn, so every class is in exactly one part."""
    order = sorted(found, key=lambda n: (n.split(".")[0] not in LONG, -found[n], n))
    return order[part[0] - 1::part[1]]


def part_of(args: list[str]) -> tuple[int, int] | None:
    """`--part K/N` as (K, N), (1, 1) without it, None when it is not understood."""
    if not args:
        return 1, 1
    m = re.fullmatch(r"(\d+)/(\d+)", args[1]) if len(args) == 2 and args[0] == "--part" else None
    k, n = (int(m.group(1)), int(m.group(2))) if m else (0, 0)
    return (k, n) if 1 <= k <= n else None


def run_tests(modules: list[str], tests_dir: Path = ROOT / "tests", part: tuple[int, int] = (1, 1)) -> int:
    """Each class in its own process, in parallel. Prints only what failed, and a summary."""
    paths = [ROOT / "src", tests_dir, ROOT / "scripts"]
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, paths)), "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONIOENCODING": "utf-8"}
    found = collect(modules, paths)
    order = in_part(found, part)
    if part != (1, 1):
        print(f"Part {part[0]} of {part[1]}: {len(order)} of {len(found)} classes")
    found = {n: found[n] for n in order}
    if not found:
        print("no tests to run")
        return 1
    jobs = min(MAX_JOBS, os.cpu_count() or 1, len(found))
    start = time.monotonic()

    def one(name: str) -> tuple[str, int, int, str, float]:
        begin = time.monotonic()
        r = subprocess.run([sys.executable, "-m", "unittest", "-q", name], cwd=ROOT, env=env,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, encoding="utf-8", errors="replace")
        ran = RAN.findall(r.stdout)
        return name, r.returncode, int(ran[-1]) if ran else 0, r.stdout, time.monotonic() - begin

    bad, total, times = [], 0, []
    with ThreadPoolExecutor(jobs) as pool:
        for name, code, ran, out, took in pool.map(one, order):
            total += ran
            times.append((took, name))
            if code or ran != found[name]:
                bad.append(name)
                print(f"--- {name}: exit {code}, ran {ran} of {found[name]}\n{out}")
    print("Slowest: " + ", ".join(f"{name} {took:.0f} s" for took, name in sorted(times, reverse=True)[:5]))
    print(f"Tests: {total} of {sum(found.values())}, classes: {len(found)}, processes: {jobs}, "
          f"{time.monotonic() - start:.0f} s. " + (f"Failed: {', '.join(bad)}" if bad else "OK"))
    return 1 if bad else 0


def main(argv: list[str]) -> int:
    what, part = argv[0] if argv else "test", part_of(argv[1:])
    if part is None:
        print(__doc__)
        return 2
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
        return run_tests([m for m in mods if what == "test" or m not in SLOW], part=part)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
