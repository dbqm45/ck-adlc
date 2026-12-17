#!/usr/bin/env python3
"""Prints the CHANGELOG.md entry of one version (GitHub Release notes); exit code 1 when there is no entry.

  python scripts/release_notes.py 0.1.0 > notes.md
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conventional as cc  # noqa: E402

CHANGELOG = Path("CHANGELOG.md")


def main(argv: list[str]) -> int:
    if len(argv) != 1 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 2
    notes = cc.release_notes(CHANGELOG.read_text(encoding="utf-8"), argv[0])
    if notes is None:
        print(f"✗ CHANGELOG.md has no entry “## [{argv[0]}]”", file=sys.stderr)
        return 1
    print(notes)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
