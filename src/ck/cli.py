"""Komenda `ck` (plan, sekcja 4). Kody wyjścia: 0 OK, 1 problem do naprawy, 2 błąd użycia."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

from ck import __version__
from ck import config, info, lifecycle, migrations, repo, system
from ck.fsutil import JsonError

EXIT_OK, EXIT_PROBLEM, EXIT_USAGE = 0, 1, 2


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


def _say(*lines: str) -> None:
    for line in lines:
        print(line)


def _err(message: str) -> None:
    print(f"✗ {message}", file=sys.stderr)


def _repo_or_none() -> Path | None:
    root = repo.git_root()
    if root is None:
        _err("to nie jest repozytorium git; uruchom komendę w katalogu repo")
    return root


def _print_plan(title: str, plan: lifecycle.Plan) -> None:
    _say(title, *plan.lines())
    for note in plan.notes:
        _say(f"  ⚠ {note}")


def cmd_install(args: argparse.Namespace, input_fn=input, interactive: bool | None = None) -> int:
    root = _repo_or_none()
    if root is None:
        return EXIT_PROBLEM
    try:
        old = lifecycle.read_manifest(root)
        sysinfo = system.detect()
        detected = lifecycle.detect_tools(root)
        if args.adapter:
            adapters = lifecycle.parse_adapters(args.adapter)
        else:
            adapters = (old or {}).get("adapters") or detected or ["claude"]
        if args.private or args.shared:
            mode = "shared" if args.shared else "private"
        elif old and old.get("mode"):
            mode = old["mode"]
        else:
            recommended, reason = lifecycle.recommend_mode(root)
            if interactive is None:
                interactive = sys.stdin.isatty() and sys.stdout.isatty()
            if args.yes or not interactive:
                mode = recommended
                _say(f"Tryb: {lifecycle.MODE_TEXT[mode][0]} ({reason}; zmiana: ck install --private|--shared).")
            else:
                mode = lifecycle.ask_mode(recommended, reason, input_fn, _say)
        plan = lifecycle.plan_apply(root, mode=mode, adapters=adapters, detected=detected, sysinfo=sysinfo,
                                    old=old, force=args.force)
    except lifecycle.LifecycleError as e:
        _err(str(e))
        return e.code
    verb = "Plan instalacji" if not old else "Plan ponownej instalacji"
    _print_plan(f"{verb} ck-adlc {__version__} ({lifecycle.MODE_TEXT[mode][0]}, {sysinfo.os}, "
                f"adaptery: {', '.join(adapters)}):", plan)
    if args.dry_run:
        _say("--dry-run: nic nie zapisano.")
        return EXIT_OK
    saved = lifecycle.execute(plan, backup_when=lifecycle.BACKUP_TRIGGERS,
                              backup_version=(old or {}).get("version", __version__))
    if saved:
        _say(f"Kopia: {saved.relative_to(root).as_posix()}")
    _say("✓ Zainstalowano." if not old else "✓ Instalacja odświeżona.")
    if mode == "shared":
        _say(f"Tryb zespołowy: dodaj do commita {lifecycle.CONFIG}, {lifecycle.LOCK} i {lifecycle.AGENTS} "
             "(ck nie commituje sam).")
    if plan.conflicts:
        _err("Pliki w konflikcie zostały bez zmian (wyżej); --force nadpisze je po kopii.")
        return EXIT_PROBLEM
    return EXIT_OK


def _self_update() -> int:
    for cmd in (["uv", "tool", "upgrade", "ck-adlc"], ["pipx", "upgrade", "ck-adlc"]):
        if shutil.which(cmd[0]):
            _say("$ " + " ".join(cmd))
            if subprocess.run(cmd, check=False).returncode == 0:
                return EXIT_OK
            _err(f"{' '.join(cmd)} nie powiodło się")
            return EXIT_PROBLEM
    _err("nie znalazłem uv ani pipx; zaktualizuj ck-adlc skryptem startowym (README)")
    return EXIT_PROBLEM


def cmd_update(args: argparse.Namespace) -> int:
    if args.self_update:
        code = _self_update()
        if code != EXIT_OK:
            return code
        ck = shutil.which("ck")
        rest = [a for a in (sys.argv[1:] if ck else []) if a != "--self"]
        if ck and rest:          # nowa wersja aktualizuje pliki w repo (ten proces to jeszcze stara)
            return subprocess.run([ck, *rest], check=False).returncode
    root = _repo_or_none()
    if root is None:
        return EXIT_PROBLEM
    try:
        if args.rollback:
            if args.dry_run:
                copies = lifecycle.backups(root)
                _say(f"--dry-run: rollback do {copies[-1].name}" if copies else "--dry-run: brak kopii")
                return EXIT_OK
            _say("Rollback:", *(f"  {line}" for line in lifecycle.rollback(root)))
            _say("✓ Przywrócono stan sprzed ostatniej zmiany.")
            return EXIT_OK
        old = lifecycle.read_manifest(root)
        if old is None:
            _err("ck-adlc nie jest zainstalowany w tym repo; najpierw ck install")
            return EXIT_PROBLEM
        notes = migrations.run(root, old.get("version", "0.0.0"), __version__, args.dry_run)
        plan = lifecycle.plan_apply(root, mode=old.get("mode", "private"), adapters=old.get("adapters") or ["claude"],
                                    detected=lifecycle.detect_tools(root), sysinfo=system.detect(), old=old,
                                    force=args.force)
    except lifecycle.LifecycleError as e:
        _err(str(e))
        return e.code
    _say(*notes)
    _print_plan(f"Plan aktualizacji {old.get('version')} → {__version__}:", plan)
    if args.dry_run:
        _say("--dry-run: nic nie zapisano.")
        return EXIT_OK
    saved = lifecycle.execute(plan, backup_when=lifecycle.WRITES + ("remove", "delete"),
                              backup_version=old.get("version", "0.0.0"))
    if saved:
        _say(f"Kopia: {saved.relative_to(root).as_posix()} (cofnięcie: ck update --rollback)")
    kept = [s for s in plan.steps if s.op == "keep"]
    _say("✓ Zaktualizowano." + (f" Zostawione bez zmian: {len(kept)} (zmienione ręcznie)." if kept else ""))
    return EXIT_OK


def cmd_uninstall(args: argparse.Namespace) -> int:
    root = _repo_or_none()
    if root is None:
        return EXIT_PROBLEM
    try:
        old = lifecycle.read_manifest(root)
        if old is None:
            _err("ck-adlc nie jest zainstalowany w tym repo (brak .ck-adlc/manifest.json)")
            return EXIT_PROBLEM
        plan = lifecycle.plan_uninstall(root, old, args.keep_config)
    except lifecycle.LifecycleError as e:
        _err(str(e))
        return e.code
    _print_plan("Plan odinstalowania:", plan)
    if args.dry_run:
        _say("--dry-run: nic nie zapisano.")
        return EXIT_OK
    lifecycle.execute(plan)
    kept = [s for s in plan.steps if s.op == "keep"]
    _say("✓ Odinstalowano." + (" Zostawione pliki są wyżej (=)." if kept else ""))
    return EXIT_OK


def cmd_info(args: argparse.Namespace) -> int:
    data = info.diagnose(repo.git_root())
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _say(*info.render(data))
    return EXIT_PROBLEM if data["problems"] else EXIT_OK


def _layer(args: argparse.Namespace) -> str:
    if args.project and args.me:
        raise config.ConfigError("wybierz jedną warstwę: --project albo --me")
    return config.PROJECT if args.project else config.PERSON_REPO if args.me else config.PERSON


def cmd_config(args: argparse.Namespace) -> int:
    root = repo.git_root()
    words = list(args.args)
    try:
        if words and words[0] in ("set", "unset"):
            action, rest = words[0], words[1:]
            if (action == "set" and len(rest) != 2) or (action == "unset" and len(rest) != 1):
                _err("użycie: ck config set <klucz> <wartość> | ck config unset <klucz> [--project | --me]")
                return EXIT_USAGE
            layer = _layer(args)
            if action == "set":
                path = config.set_value(root, rest[0], rest[1], layer)
                _say(f"✓ {rest[0]} zapisany w warstwie {layer} ({path})")
            else:
                path, removed = config.unset_value(root, rest[0], layer)
                _say(f"✓ {rest[0]} usunięty z warstwy {layer} ({path})" if removed
                     else f"{rest[0]}: brak w warstwie {layer} ({path})")
            return EXIT_OK
        if len(words) > 1:
            _err("użycie: ck config [<klucz>] [--json]")
            return EXIT_USAGE
        resolved = config.load(root)
    except config.ConfigError as e:
        _err(str(e))
        return EXIT_PROBLEM
    except JsonError as e:
        _err(str(e))
        return EXIT_PROBLEM
    keys = [k for k in resolved.entries if not words or k == words[0] or k.startswith(words[0] + ".")]
    if words and not keys:
        _err(f"nieznany klucz {words[0]!r}")
        return EXIT_USAGE
    if args.json:
        out = {k: {"value": resolved.entries[k].value, "source": resolved.entries[k].source,
                   "locked": resolved.entries[k].locked, "fixed": bool(resolved.entries[k].spec.get("fixed"))}
               for k in keys}
        print(json.dumps({"keys": out, "issues": [vars(i) for i in resolved.issues]}, ensure_ascii=False, indent=2))
    else:
        width = max(len(k) for k in keys)
        for k in keys:
            e = resolved.entries[k]
            flags = [f for f, on in (("locked", e.locked), ("fixed", e.spec.get("fixed")),
                                     ("narrow", e.spec.get("narrow"))) if on]
            _say(f"{k:<{width}}  {json.dumps(e.value, ensure_ascii=False):<36} {e.source}"
                 + (f"  [{', '.join(flags)}]" if flags else ""))
        for i in resolved.issues:
            _say(f"{'✗' if i.problem else '⚠'} {i.key} ({i.layer}): {i.message}")
    return EXIT_PROBLEM if any(i.problem for i in resolved.issues) else EXIT_OK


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
    s.add_argument("--force", action="store_true", help="nadpisuje pliki w konflikcie (po kopii)")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(run=cmd_install)

    s = sub.add_parser("update", help="odświeża pliki harnessu (kopia zapasowa, rollback)")
    s.add_argument("--self", action="store_true", dest="self_update")
    s.add_argument("--rollback", action="store_true")
    s.add_argument("--force", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(run=cmd_update)

    s = sub.add_parser("info", help="diagnoza: wersja, system, instalacja, dryf, ustawienia")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_info)

    s = sub.add_parser("uninstall", help="usuwa harness z bieżącego repo")
    s.add_argument("--keep-config", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(run=cmd_uninstall)

    s = sub.add_parser("config", help="ustawienia w trzech warstwach")
    s.add_argument("args", nargs="*", help="[<klucz>] | set <klucz> <wartość> | unset <klucz>")
    s.add_argument("--project", action="store_true")
    s.add_argument("--me", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_config)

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
