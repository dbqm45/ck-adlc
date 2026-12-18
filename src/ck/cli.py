"""Komenda `ck` (plan, sekcja 4). Kody wyjścia: 0 OK, 1 problem do naprawy, 2 błąd użycia."""

from __future__ import annotations

import argparse
import json
import os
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


class Out:
    """Wyjście komendy: tekst dla człowieka albo (z `--json`) jeden obiekt JSON na końcu.
    Błędy zawsze idą na stderr, z `--json` także do pola `error`."""

    def __init__(self, json_mode: bool = False):
        self.json = json_mode
        self.data: dict = {}

    def say(self, *lines: str) -> None:
        if not self.json:
            for line in lines:
                print(line)

    def err(self, message: str) -> None:
        print(f"✗ {message}", file=sys.stderr)
        self.data.setdefault("error", message)

    def done(self, code: int) -> int:
        if self.json:
            self.data["ok"] = code == EXIT_OK
            print(json.dumps(self.data, ensure_ascii=False, indent=2))
        return code

    def plan(self, title: str, result: lifecycle.Result) -> None:
        self.say(*result.notes, title, *result.plan.lines())
        for note in result.plan.notes:
            self.say(f"  ⚠ {note}")
        root = result.plan.root
        self.data.update({
            "steps": result.plan.as_json(),
            "notes": result.notes + result.plan.notes,
            "applied": result.done,
            "backup": result.backup.relative_to(root).as_posix() if result.backup else None,
        })


def _say(*lines: str) -> None:
    for line in lines:
        print(line)


def _err(message: str) -> None:
    print(f"✗ {message}", file=sys.stderr)


def _repo(out: Out) -> Path | None:
    root = repo.git_root()
    if root is None:
        out.err("to nie jest repozytorium git; uruchom komendę w katalogu repo")
    return root


def cmd_install(args: argparse.Namespace, input_fn=input, interactive: bool | None = None) -> int:
    out = Out(args.json)
    root = _repo(out)
    if root is None:
        return out.done(EXIT_PROBLEM)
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
                interactive = sys.stdin.isatty() and sys.stdout.isatty() and not args.json
            if args.yes or not interactive:
                mode = recommended
                out.say(f"Tryb: {lifecycle.MODE_TEXT[mode][0]} ({reason}; zmiana: ck install --private|--shared).")
            else:
                mode = lifecycle.ask_mode(recommended, reason, input_fn, _say)
        out.data.update({"command": "install", "version": __version__, "mode": mode, "os": sysinfo.os,
                         "adapters": adapters, "dryRun": args.dry_run})
        result = lifecycle.run_install(root, mode=mode, adapters=adapters, detected=detected, sysinfo=sysinfo,
                                       force=args.force, dry=args.dry_run, detach_org=getattr(args, "detach_org", False))
    except lifecycle.LifecycleError as e:
        out.err(str(e))
        return out.done(e.code)
    verb = "Plan instalacji" if not old else "Plan ponownej instalacji"
    out.plan(f"{verb} ck-adlc {__version__} ({lifecycle.MODE_TEXT[mode][0]}, {sysinfo.os}, "
             f"adaptery: {', '.join(adapters)}):", result)
    if args.dry_run:
        out.say("--dry-run: nic nie zapisano.")
        return out.done(EXIT_OK)
    if result.backup:
        out.say(f"Kopia: {result.backup.relative_to(root).as_posix()}")
    out.say("✓ Zainstalowano." if not old else "✓ Instalacja odświeżona.")
    if mode == "shared" and result.plan.commit:
        out.say(f"Tryb zespołowy: dodaj do commita {', '.join(result.plan.commit)} (ck nie commituje sam).")
        out.data["commit"] = result.plan.commit
    if result.plan.conflicts:
        out.err("pliki w konflikcie zostały bez zmian (wyżej); --force nadpisze je po kopii")
        return out.done(EXIT_PROBLEM)
    return out.done(EXIT_OK)


SELF_GUARD = "CK_SELF_UPDATED"
SELF_TOOLS = (["uv", "tool", "upgrade", "ck-adlc"], ["pipx", "upgrade", "ck-adlc"])


def _self_update(out: Out, dry: bool) -> int:
    """Aktualizuje pakiet narzędziem, które go zainstalowało: próbuje uv, potem pipx (każde dostępne)."""
    tools = [cmd for cmd in SELF_TOOLS if shutil.which(cmd[0])]
    if not tools:
        out.err("nie znalazłem uv ani pipx; zaktualizuj ck-adlc skryptem startowym (README)")
        return EXIT_PROBLEM
    if dry:
        out.say("--dry-run: uruchomiłbym " + " albo ".join(" ".join(c) for c in tools))
        return EXIT_OK
    failed = []
    for cmd in tools:
        out.say("$ " + " ".join(cmd))
        if subprocess.run(cmd, check=False, stdout=sys.stderr if out.json else None).returncode == 0:
            out.data["selfUpdated"] = " ".join(cmd)
            return EXIT_OK
        failed.append(" ".join(cmd))
    out.err("aktualizacja pakietu nie powiodła się: " + "; ".join(failed))
    return EXIT_PROBLEM


def cmd_update(args: argparse.Namespace) -> int:
    out = Out(args.json)
    out.data.update({"command": "update", "version": __version__, "dryRun": args.dry_run})
    if args.self_update and args.rollback:
        out.err("--self i --rollback razem nie mają sensu; uruchom je osobno")
        return out.done(EXIT_USAGE)
    if args.self_update and not os.environ.get(SELF_GUARD):
        code = _self_update(out, args.dry_run)
        if code != EXIT_OK:
            return out.done(code)
        ck = shutil.which("ck")
        if ck and not args.dry_run:
            # Pliki w repo odświeża już nowa wersja (ten proces to jeszcze stara). Strażnik w środowisku
            # gwarantuje, że proces potomny nie zaktualizuje pakietu drugi raz.
            child = ["update"] + (["--force"] if args.force else []) + (["--json"] if args.json else []) \
                + (["--detach-org"] if getattr(args, "detach_org", False) else [])
            return subprocess.run([ck, *child], check=False, env={**os.environ, SELF_GUARD: "1"}).returncode
    root = _repo(out)
    if root is None:
        return out.done(EXIT_PROBLEM)
    try:
        if args.rollback:
            if args.dry_run:
                copies = lifecycle.backups(root)
                out.say(f"--dry-run: rollback do {copies[-1].name}" if copies else "--dry-run: brak kopii")
                return out.done(EXIT_OK)
            restored = lifecycle.run_rollback(root)
            out.data["restored"] = restored
            out.say("Rollback:", *(f"  {line}" for line in restored), "✓ Przywrócono stan sprzed ostatniej zmiany.")
            return out.done(EXIT_OK)
        old = lifecycle.read_manifest(root)
        result = lifecycle.run_update(root, force=args.force, dry=args.dry_run, sysinfo=system.detect(),
                                      detected=lifecycle.detect_tools(root), detach_org=getattr(args, "detach_org", False))
    except lifecycle.LifecycleError as e:
        out.err(str(e))
        return out.done(e.code)
    out.plan(f"Plan aktualizacji {(old or {}).get('version')} → {__version__}:", result)
    if args.dry_run:
        out.say("--dry-run: nic nie zapisano.")
        return out.done(EXIT_OK)
    if result.backup:
        out.say(f"Kopia: {result.backup.relative_to(root).as_posix()} (cofnięcie: ck update --rollback)")
    kept = result.plan.kept
    out.say("✓ Zaktualizowano." + (f" Zostawione bez zmian: {len(kept)} (zmienione ręcznie)." if kept else ""))
    if result.plan.conflicts:
        out.err("nowe pliki harnessu w konflikcie z istniejącymi zostały pominięte (wyżej); "
                "--force nadpisze je po kopii")
        return out.done(EXIT_PROBLEM)
    return out.done(EXIT_OK)


def cmd_uninstall(args: argparse.Namespace) -> int:
    out = Out(args.json)
    out.data.update({"command": "uninstall", "version": __version__, "dryRun": args.dry_run})
    root = _repo(out)
    if root is None:
        return out.done(EXIT_PROBLEM)
    try:
        result = lifecycle.run_uninstall(root, keep_config=args.keep_config, dry=args.dry_run)
    except lifecycle.LifecycleError as e:
        out.err(str(e))
        return out.done(e.code)
    out.plan("Plan odinstalowania:", result)
    if args.dry_run:
        out.say("--dry-run: nic nie zapisano.")
        return out.done(EXIT_OK)
    out.say("✓ Odinstalowano." + (" Zostawione pliki są wyżej (=)." if result.plan.kept else ""))
    return out.done(EXIT_OK)


def cmd_info(args: argparse.Namespace) -> int:
    root = repo.git_root()
    data = info.diagnose(root)
    if (args.verify_org or args.require_org) and root is not None:
        from ck import orgsource
        check = orgsource.verify(root, args.require_org)
        data["problems"] += check.problems
        data["warnings"] += check.warnings
        data["orgVerified"] = not check.problems
    elif args.require_org:
        data["problems"].append("--require-org: to nie jest repozytorium git")
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _say(*info.render(data))
    return EXIT_PROBLEM if data["problems"] else EXIT_OK


def cmd_guard(args: argparse.Namespace) -> int:
    from ck import guard, secrets
    if args.kind in ("bash", "paths"):
        return guard.main_hook(args.kind, args.host, args.headless)
    out = Out(args.json)
    root = _repo(out)
    if root is None:
        return out.done(EXIT_PROBLEM)
    if sum(bool(x) for x in (args.staged, args.since, args.files)) != 1:
        out.err("podaj jedno: --staged, --since REF albo pliki")
        return out.done(EXIT_USAGE)
    try:
        allow = list(config.load(root).value("safety.secretAllow") or [])
    except JsonError as e:
        out.err(f"ustawienia: {e}; skan bez wyjątków")
        allow = []
    try:
        if args.staged:
            found = secrets.scan_staged(root, allow)
        elif args.since:
            found = secrets.scan_since(root, args.since, allow)
        else:
            found = secrets.scan_files(root, args.files, allow)
    except RuntimeError as e:
        out.err(f"skan sekretów: {e}")
        return out.done(EXIT_PROBLEM)
    out.data["findings"] = [vars(f) for f in found]
    if not found:
        return out.done(EXIT_OK)
    out.err("prawdopodobne sekrety" + (" w commicie (commit zatrzymany)" if args.staged else "") + ":")
    lines = ["  " + f.text() for f in found[:20]]
    if len(found) > 20:
        lines.append(f"  … i {len(found) - 20} więcej")
    print("\n".join(lines + secrets.advice(found)), file=sys.stderr)
    return out.done(EXIT_PROBLEM)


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
                   "locked": resolved.entries[k].locked, "fixed": bool(resolved.entries[k].spec.get("fixed")),
                   "enforced": resolved.entries[k].enforced}
               for k in keys}
        print(json.dumps({"keys": out, "org": resolved.org, "issues": [vars(i) for i in resolved.issues]},
                         ensure_ascii=False, indent=2))
    else:
        if resolved.org:
            _say(f"# organizacja: {resolved.org['extends']}"
                 + (f" ({resolved.org['name']})" if resolved.org.get("name") else ""))
        width = max(len(k) for k in keys)
        for k in keys:
            e = resolved.entries[k]
            flags = [f for f, on in (("enforced", e.enforced), ("locked", e.locked), ("fixed", e.spec.get("fixed")),
                                     ("narrow", e.spec.get("narrow"))) if on]
            _say(f"{k:<{width}}  {json.dumps(e.value, ensure_ascii=False):<36} {e.source}"
                 + (f"  [{', '.join(flags)}]" if flags else ""))
        for i in resolved.issues:
            _say(f"{'✗' if i.problem else '⚠'} {i.key} ({i.layer}): {i.message}")
    return EXIT_PROBLEM if any(i.problem for i in resolved.issues) else EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    # allow_abbrev=False: skróty flag (`--s` zamiast `--self`) są wieloznaczne i utrudniają bezpieczne
    # przekazywanie argumentów dalej.
    p = argparse.ArgumentParser(prog="ck", description="ck-adlc: rdzeń harnessu dla narzędzi agentowych.",
                                allow_abbrev=False)
    p.add_argument("--version", action="version", version=f"ck-adlc {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<komenda>")

    s = sub.add_parser("install", allow_abbrev=False, help="instaluje harness w bieżącym repo")
    s.add_argument("--adapter", help="lista adapterów: claude,codex,gemini,copilot")
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--private", action="store_true", help="tylko u Ciebie, nic nie trafia do gita")
    mode.add_argument("--shared", action="store_true", help="ustawienia projektu w gicie, dla całego zespołu")
    s.add_argument("--yes", action="store_true", help="bez pytań, wartości zalecane")
    s.add_argument("--force", action="store_true", help="nadpisuje pliki w konflikcie (po kopii)")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true", help="wynik jako JSON, bez pytań")
    s.add_argument("--detach-org", action="store_true",
                   help="pozwala odłączyć albo przenieść politykę z repo organizacji (zmiana do zatwierdzenia)")
    s.set_defaults(run=cmd_install)

    s = sub.add_parser("update", allow_abbrev=False, help="odświeża pliki harnessu (kopia zapasowa, rollback)")
    s.add_argument("--self", action="store_true", dest="self_update")
    s.add_argument("--rollback", action="store_true")
    s.add_argument("--force", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true")
    s.add_argument("--detach-org", action="store_true",
                   help="pozwala odłączyć albo przenieść politykę z repo organizacji (zmiana do zatwierdzenia)")
    s.set_defaults(run=cmd_update)

    s = sub.add_parser("info", allow_abbrev=False, help="diagnoza: wersja, system, instalacja, dryf, ustawienia")
    s.add_argument("--json", action="store_true")
    s.add_argument("--verify-org", action="store_true",
                   help="(CI, sieć) sprawdza przypięcie polityki organizacji z jej repo")
    s.add_argument("--require-org", metavar="github:WŁAŚCICIEL/REPO/PLIK[@WERSJA]",
                   help="(CI organizacji, sieć) projekt musi dziedziczyć tę politykę; zawiera --verify-org")
    s.set_defaults(run=cmd_info)

    s = sub.add_parser("uninstall", allow_abbrev=False, help="usuwa harness z bieżącego repo")
    s.add_argument("--keep-config", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_uninstall)

    s = sub.add_parser("config", allow_abbrev=False, help="ustawienia w trzech warstwach")
    s.add_argument("args", nargs="*", help="[<klucz>] | set <klucz> <wartość> | unset <klucz>")
    s.add_argument("--project", action="store_true")
    s.add_argument("--me", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_config)

    s = sub.add_parser("module", allow_abbrev=False, help="moduły: list, add, remove, update")
    s.add_argument("args", nargs="*")
    s.add_argument("--project", action="store_true")
    s.add_argument("--me", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=_not_yet("module", "Faza 2"))

    s = sub.add_parser("guard", allow_abbrev=False, help="sprawdzenia wołane przez hooki: secrets, bash, paths",
                       description="secrets: skan sekretów (--staged w pre-commit, --since REF w CI, albo pliki). "
                                   "bash, paths: hook narzędzia agentowego, wejście JSON na stdin.")
    s.add_argument("kind", choices=["secrets", "bash", "paths"])
    s.add_argument("files", nargs="*", help="secrets: pliki do sprawdzenia w całości")
    src = s.add_mutually_exclusive_group()
    src.add_argument("--staged", action="store_true", help="secrets: linie dodane w commicie (hook pre-commit)")
    src.add_argument("--since", metavar="REF", help="secrets: linie dodane od REF do HEAD (CI, np. origin/main)")
    s.add_argument("--host", choices=["claude", "codex", "gemini", "copilot"],
                   help="bash, paths: format narzędzia (domyślnie rozpoznawany z wejścia)")
    s.add_argument("--headless", action="store_true",
                   help="bash, paths: brak człowieka do zatwierdzenia (ask staje się odmową)")
    s.add_argument("--json", action="store_true", help="secrets: wynik jako JSON")
    s.set_defaults(run=cmd_guard)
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
