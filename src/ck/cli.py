"""Komenda `ck` (plan, sekcja 4). Kody wyjścia: 0 OK, 1 problem do naprawy, 2 błąd użycia."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ck import __version__
from ck import repo, system

EXIT_OK, EXIT_PROBLEM, EXIT_USAGE = 0, 1, 2
MANIFEST = Path(".ck-adlc") / "manifest.json"


def _utf8_output() -> None:
    """Zawsze UTF-8 na wyjściu, także w konsoli Windows (zasada 9)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def _not_yet(name: str, phase: str):
    def run(args: argparse.Namespace) -> int:
        print(f"ck {name}: jeszcze niezaimplementowane ({phase}).", file=sys.stderr)
        return EXIT_USAGE
    return run


def cmd_info(args: argparse.Namespace) -> int:
    sysinfo = system.detect()
    root = repo.git_root()
    data = {
        "version": __version__,
        "system": sysinfo.as_dict(),
        "repo": str(root) if root else None,
        "installed": bool(root and (root / MANIFEST).is_file()),
    }
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        wsl = " (WSL)" if sysinfo.wsl else ""
        print(f"ck-adlc {__version__}")
        print(f"system:  {sysinfo.os}{wsl}, {sysinfo.machine}, Python {sysinfo.python}")
        print(f"repo:    {root if root else 'brak (to nie jest repozytorium git)'}")
        print(f"harness: {'zainstalowany' if data['installed'] else 'niezainstalowany (ck install)'}")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ck", description="ck-adlc: rdzeń harnessu dla narzędzi agentowych.")
    p.add_argument("--version", action="version", version=f"ck-adlc {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<komenda>")

    s = sub.add_parser("install", help="instaluje harness w bieżącym repo")
    s.add_argument("--adapter", help="lista adapterów: claude,codex,gemini,copilot")
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--private", action="store_true", help="tylko u Ciebie, nic nie trafia do gita")
    mode.add_argument("--shared", action="store_true", help="ustawienia projektu w gicie, dla całego zespołu")
    s.add_argument("--yes", action="store_true", help="bez pytań, wartości zalecane")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(run=_not_yet("install", "Faza 1"))

    s = sub.add_parser("update", help="odświeża pliki harnessu (kopia zapasowa, rollback)")
    s.add_argument("--self", action="store_true", dest="self_update")
    s.add_argument("--rollback", action="store_true")
    s.add_argument("--force", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(run=_not_yet("update", "Faza 1"))

    s = sub.add_parser("info", help="diagnoza: wersja, system, repo, instalacja")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_info)

    s = sub.add_parser("uninstall", help="usuwa harness z bieżącego repo")
    s.add_argument("--keep-config", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(run=_not_yet("uninstall", "Faza 1"))

    s = sub.add_parser("config", help="ustawienia w trzech warstwach")
    s.add_argument("args", nargs="*", help="[<klucz>] | set <klucz> <wartość> | unset <klucz>")
    s.add_argument("--project", action="store_true")
    s.add_argument("--me", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=_not_yet("config", "Faza 1"))

    s = sub.add_parser("module", help="moduły: list, add, remove, update")
    s.add_argument("args", nargs="*")
    s.add_argument("--project", action="store_true")
    s.add_argument("--me", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=_not_yet("module", "Faza 2"))

    s = sub.add_parser("guard", help="sprawdzenia wołane przez hooki: secrets, bash, paths")
    s.add_argument("kind", choices=["secrets", "bash", "paths"])
    s.add_argument("--staged", action="store_true")
    s.add_argument("--host", choices=["claude", "codex", "gemini", "copilot"])
    s.set_defaults(run=_not_yet("guard", "Faza 3"))
    return p


def main(argv: list[str] | None = None) -> int:
    _utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "run", None):
        parser.print_help()
        return EXIT_USAGE
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
