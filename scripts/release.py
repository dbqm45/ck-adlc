#!/usr/bin/env python3
"""Prepares a ck-adlc release on the current branch: computes the next SemVer version from Conventional Commits since the
last tag vX.Y.Z, writes it to `__version__` in src/ck/__init__.py and adds an entry at the top of CHANGELOG.md. It does not
commit, tag or push: after the release commit reaches main, the Release workflow tags vX.Y.Z (docs/RELEASING.md).
Run from the repository root. Transferred from tf 25.48.0 scripts/release.py (transfer register T13).

  python scripts/release.py                  # version from commits
  python scripts/release.py minor            # force: major | minor | patch | X.Y.Z (1.0.0 always explicitly)
  python scripts/release.py --dry-run        # only show what would happen
  python scripts/release.py --ci             # having no changes to release is not an error

No vX.Y.Z tag yet: the first release is the current `__version__`, and its entry covers all commits.
"""
from __future__ import annotations

import datetime as dt
import re
import subprocess
import sys
from functools import cmp_to_key
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventional as cc  # noqa: E402

VERSION_FILE = Path("src/ck/__init__.py")
CHANGELOG = Path("CHANGELOG.md")
TASKS_DIR = "docs/ck/zadania"
VERSION_RE = re.compile(r'^__version__ = "([^"]+)"$', re.M)
CHANGELOG_HEADER = "# Changelog\n\nAll notable changes to ck-adlc. Format: Keep a Changelog; versions: SemVer.\n"


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", check=True,
                          timeout=30).stdout.strip()


def fail(msg: str) -> int:
    print(f"✗ {msg}", file=sys.stderr)
    return 1


def read_version() -> str:
    m = VERSION_RE.search(VERSION_FILE.read_text(encoding="utf-8"))
    if not m:
        raise SystemExit(f"✗ {VERSION_FILE} has no line __version__ = \"X.Y.Z\"")
    return m.group(1)


def write_version(version: str) -> None:
    text = VERSION_FILE.read_text(encoding="utf-8")
    VERSION_FILE.write_text(VERSION_RE.sub(f'__version__ = "{version}"', text, count=1), encoding="utf-8")


def main(argv: list[str]) -> int:
    if any(a in ("-h", "--help") for a in argv):
        print(__doc__)
        return 0
    dry_run, ci = "--dry-run" in argv, "--ci" in argv
    wanted = next((a for a in argv if not a.startswith("--")), None)

    # ck task files (the quick path creates one before the release) are not release content: they do not block it.
    if not dry_run and git("status", "--porcelain", "--untracked-files=all", "--", ":/", f":(top,exclude){TASKS_DIR}"):
        return fail("the working tree has uncommitted changes — commit them or set them aside (git stash)")
    current = read_version()
    tags = sorted((t[1:] for t in git("tag", "--list", "v*").split() if cc.is_release(t[1:])),
                  key=cmp_to_key(cc.compare))
    last = tags[-1] if tags else None
    if last is not None and last != current:
        return fail(f"{VERSION_FILE} has {current}, the last tag is v{last} — release v{current} first (merge its commit to main)")

    rng = [f"v{last}..HEAD"] if last else ["HEAD"]
    messages = [m.strip() for m in git("log", "--format=%B%x00", *rng).split("\0") if m.strip()]
    kind = cc.bump_kind(messages)
    if last is None and wanted is None:
        version = current
        print(f"No vX.Y.Z tag yet: the first release is v{current}.")
    elif wanted is None:
        if not kind:
            msg = f"since v{last} there is no feat/fix/perf or breaking change — nothing to release"
            if ci:
                print(msg)
                return 0
            return fail(f"{msg} (give a version to force a release)")
        version = cc.next_version(current, kind)
    elif wanted in ("major", "minor", "patch"):
        version = cc.bump(current, wanted)
    elif cc.is_release(wanted):
        version = wanted
    else:
        return fail(f"“{wanted}” is neither major/minor/patch nor X.Y.Z")
    if last is not None and cc.compare(version, current) <= 0:
        return fail(f"{version} is not newer than {current}")

    changelog = CHANGELOG.read_text(encoding="utf-8") if CHANGELOG.exists() else CHANGELOG_HEADER
    if f"## [{version}]" in changelog:
        return fail(f"CHANGELOG.md already has an entry for {version}")
    entry = cc.changelog_entry(version, dt.date.today().isoformat(), messages)
    since = f"since v{last}" if last else "in total"
    print(f"{len(messages)} commit(s) {since}{f' require a {kind} bump' if kind and last else ''} → {version}\n\n{entry}")
    if dry_run:
        return 0
    write_version(version)
    CHANGELOG.write_text(cc.insert_entry(changelog, entry), encoding="utf-8")
    if ci:
        print(f"✓ Version {version} saved")
        return 0
    print(f"""✓ Version {version} saved. Next:
  1. Review CHANGELOG.md (reword the entries for users if needed).
  2. Run the tests: PYTHONPATH=src python -m unittest discover -s tests
  3. git commit -am "chore(release): {version}" and get it to main (PR or merge).
  4. On main the Release workflow tags v{version} and publishes the release notes.""")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
