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
from ck import adapters, blocks, config, facts, info, lifecycle, migrations, modules, repo, selfver, system
from ck.fsutil import JsonError, TextError

EXIT_OK, EXIT_PROBLEM, EXIT_USAGE = 0, 1, 2


def _utf8_output() -> None:
    """Zawsze UTF-8 na wyjściu, także w konsoli Windows (zasada 9)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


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


def _fail(args: argparse.Namespace, message: str, code: int) -> int:
    """Błąd komendy bez obiektu `Out`: stderr dla człowieka, a z `--json` także obiekt z polem `error`."""
    _err(message)
    if getattr(args, "json", False):
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False, indent=2))
    return code


def _repo(out: Out) -> Path | None:
    root = repo.git_root()
    if root is None:
        out.err("to nie jest repozytorium git; uruchom komendę w katalogu repo")
    return root


def _configured_adapters(root: Path) -> list[str]:
    """Adaptery ustawione w warstwie organizacji, projektu albo osoby (np. wybór zespołu w klonie repo)."""
    try:
        entry = config.load(root).entries["adapters"]
    except (config.ConfigError, OSError, KeyError):
        return []
    return list(entry.value) if entry.source != config.CORE and entry.value else []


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
            adapters = (old or {}).get("adapters") or _configured_adapters(root) or detected or ["claude"]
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
    pending = repo.uncommitted(root, result.plan.commit) if mode == "shared" else []
    if mode == "shared" and pending:
        out.say(f"Tryb zespołowy: dodaj do commita {', '.join(pending)} (ck nie commituje sam).")
        out.data["commit"] = pending
    if result.plan.conflicts:
        out.err("pliki w konflikcie zostały bez zmian (wyżej); --force nadpisze je po kopii")
        return out.done(EXIT_PROBLEM)
    return out.done(EXIT_OK)


SELF_GUARD = "CK_SELF_UPDATED"
SELF_TOOLS = (["uv", "tool", "upgrade", "ck-adlc"], ["pipx", "upgrade", "ck-adlc"])
UP_TO_DATE = -1


def _self_commands(src: str | None) -> list[list[str]]:
    """Polecenia aktualizacji pakietu, najpierw narzędzie, które go zainstalowało (po ścieżce interpretera).
    Ze źródłem: instalacja wskazanej wersji (`uv tool upgrade` nie przesuwa instalacji przypiętej do tagu);
    bez źródła (nie wiadomo, co najnowsze): zwykłe `upgrade`."""
    if src:
        cmds = [["uv", "tool", "install", "--force", "--python", ">=3.10", src], ["pipx", "install", "--force", src]]
    else:
        cmds = [list(c) for c in SELF_TOOLS]
    prefix = sys.prefix.replace("\\", "/").lower()
    cmds.sort(key=lambda c: 0 if f"/{c[0]}/" in prefix else 1)
    return [c for c in cmds if shutil.which(c[0])]


def _self_update(out: Out, dry: bool) -> int:
    """Aktualizuje pakiet do najnowszego wydania (`CK_SOURCE` wskazuje inne źródło) narzędziem, które go
    zainstalowało: uv albo pipx. Zwraca UP_TO_DATE, gdy nie ma nowszej wersji."""
    src = os.environ.get("CK_SOURCE")
    if not src:
        latest = selfver.latest(refresh=True, timeout=30)
        out.data["latest"] = latest
        if latest and not selfver.newer(latest):
            out.say(f"ck-adlc {__version__} to najnowsze wydanie; pakiet bez zmian.")
            return UP_TO_DATE
        if latest:
            src = selfver.source(latest)
            out.say(f"Nowe wydanie: {__version__} → {latest}")
        else:
            out.say(f"Nie sprawdziłem najnowszego wydania ({selfver.repo_url()}); próbuję zwykłej aktualizacji.")
    tools = _self_commands(src)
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
        if code not in (EXIT_OK, UP_TO_DATE):
            return out.done(code)
        ck = shutil.which("ck")
        if ck and code == EXIT_OK and not args.dry_run:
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
            restored = lifecycle.run_rollback(root, args.force)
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
    if args.stats:
        if root is None:
            _say("ck info --stats: to nie jest repozytorium git")
            return EXIT_PROBLEM
        from ck import stats
        data = stats.collect(root, args.days)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            _say(*stats.render(data))
        return EXIT_OK
    data = info.diagnose(root)
    if not args.offline and not selfver.disabled():
        data["latest"] = selfver.latest()
        if selfver.newer(data["latest"]):
            data["warnings"].append(f"jest nowsze wydanie ck-adlc: {data['latest']} (ck update --self)")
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


def cmd_init(args: argparse.Namespace) -> int:
    """Fakty o repo dla `/ck:init` (tylko odczyt) albo zapis sekcji projektu w AGENTS.md (`--section`)."""
    root = repo.git_root()
    if root is None:
        return _fail(args, "to nie jest repozytorium git", EXIT_USAGE)
    if args.section is None:
        data = facts.collect(root)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            _say(*facts.render(data), "",
                 "Sekcję projektu w AGENTS.md proponuje agent w /ck:init ($ck:init w Codex, /ck-init w Copilocie).")
        return EXIT_OK
    try:
        raw = sys.stdin.buffer.read() if args.section == "-" else Path(args.section).read_bytes()
        text = raw.decode("utf-8-sig")       # UTF-8 niezależnie od strony kodowej konsoli (Windows)
        old, new, diff = facts.section_change(root, text)
    except OSError as e:
        return _fail(args, f"nie da się przeczytać {args.section}: {e}", EXIT_USAGE)
    except UnicodeDecodeError:
        return _fail(args, f"{args.section}: treść sekcji nie jest w UTF-8; zapisz ją w UTF-8 (w PowerShell: "
                     "Out-File -Encoding utf8) i uruchom ponownie", EXIT_USAGE)
    except (facts.SectionError, blocks.BlockError, TextError) as e:
        return _fail(args, str(e), EXIT_PROBLEM)
    target = root / facts.SECTION_FILE
    result = {"file": facts.SECTION_FILE, "changed": new != old, "diff": diff,
              "tracked": repo.tracked(root, facts.SECTION_FILE), "dryRun": args.dry_run}
    if new != old and not args.dry_run:
        from ck.fsutil import write_bytes
        write_bytes(target, new.encode("utf-8"))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return EXIT_OK
    if not result["changed"]:
        _say(f"Sekcja projektu w {facts.SECTION_FILE} bez zmian.")
        return EXIT_OK
    _say(diff.rstrip("\n"), "",
         ("(--dry-run: nic nie zapisano)" if args.dry_run else f"✓ zapisano sekcję projektu w {facts.SECTION_FILE}")
         + ("" if args.dry_run or not result["tracked"] else "; plik jest w gicie, więc zmiana trafi do commita zespołu"))
    return EXIT_OK


def cmd_hook(args: argparse.Namespace) -> int:
    from ck import modhooks
    return modhooks.main(args.event, args.host)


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
                return _fail(args, "użycie: ck config set <klucz> <wartość> | ck config unset <klucz> "
                                   "[--project | --me]", EXIT_USAGE)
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
            return _fail(args, "użycie: ck config [<klucz>] [--json]", EXIT_USAGE)
        resolved = config.load(root)
    except config.ConfigError as e:
        return _fail(args, str(e), EXIT_PROBLEM)
    except JsonError as e:
        return _fail(args, str(e), EXIT_PROBLEM)
    keys = [k for k in resolved.entries if not words or k == words[0] or k.startswith(words[0] + ".")]
    if words and not keys:
        return _fail(args, f"nieznany klucz {words[0]!r}", EXIT_USAGE)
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


MODULE_USAGE = ("użycie: ck module list | available | add <źródło> | remove <nazwa> | update [<nazwa>] | check <katalog> "
                "[--project | --me] [--yes] [--dry-run] [--json]")


def _confirm(out: Out, args: argparse.Namespace, question: str, input_fn=input) -> bool:
    """Zgoda człowieka: `--yes` albo odpowiedź w terminalu; bez terminala i bez `--yes` odmowa."""
    if args.yes:
        return True
    if args.json or not (sys.stdin.isatty() and sys.stdout.isatty()):
        out.err(f"{question} Potwierdź flagą --yes po przeczytaniu powyższego.")
        return False
    answer = input_fn(f"{question} [t/N] ").strip().lower()
    return answer in ("t", "tak", "y", "yes")


def _review(out: Out, args: argparse.Namespace, mod: modules.Module, old_pin: dict | None = None,
            input_fn=input) -> bool:
    """Audyt i uprawnienia przed włączeniem: `high` to odmowa, reszta wymaga zgody."""
    findings = modules.audit(mod)
    out.data.setdefault("audit", {})[mod.name] = [vars(f) for f in findings]
    high = [f for f in findings if f.severity == "high"]
    if findings:
        out.say(f"Audyt {mod.name}:", *(f"  {f}" for f in findings))
    if high:
        out.err(f"{mod.name}: audyt znalazł zagrożenia (high); moduł nie zostanie włączony")
        return False
    perms = mod.permissions
    asks = []
    if perms.get("network"):
        asks.append("łączy się z siecią (permissions.network)")
    if perms.get("env"):
        asks.append(f"czyta zmienne środowiskowe: {', '.join(perms['env'])}")
    if old_pin is not None and not asks and not findings:
        return True
    if asks:
        out.say(f"Uprawnienia {mod.name}:", *(f"  - {a}" for a in asks))
    if asks or any(f.severity == "medium" for f in findings):
        return _confirm(out, args, f"Włączyć {mod.name} {mod.version}?", input_fn)
    return True


def _module_summary(out: Out, root: Path, names: list[str]) -> None:
    man = lifecycle.read_manifest(root) or {}
    tools = man.get("adapters") or []
    for n in names:
        state = (man.get("modules") or {}).get(n)
        if not state:
            continue
        mod = modules.cache_get(state["sha256"])
        if mod is None:
            continue
        m = modules.validate(mod, n)
        cmds = [", ".join(dict.fromkeys(adapters.invocation(t, c) for t in tools)) for c in m.commands]
        out.say(f"  {n} {m.version}: skille {', '.join(m.skills) or '-'}"
                + (f"; komendy {'; '.join(cmds)}" if cmds else "")
                + (f"; agenci {', '.join(m.agents)}" if m.agents else ""))


def _module_available(out: Out, root: Path) -> int:
    """Katalog: moduły z repo w `modules.catalog`, z wersją zainstalowaną i zgodą `modules.sources`."""
    resolved = config.load(root)
    entries = resolved.value("modules.catalog") or []
    if not entries:
        out.data.update({"modules": [], "errors": []})
        out.say("Brak katalogu modułów (modules.catalog). Organizacja albo projekt ustawia repo z modułami, np.:",
                "  ck config set modules.catalog '[\"github:<org>/ck-adlc-modules\"]' --project")
        return out.done(EXIT_OK)
    rows, errors = modules.catalog(entries)
    installed = {r["name"]: r for r in info.module_status(root, resolved)["modules"]}
    sources = resolved.entries.get("modules.sources")
    for row in rows:
        have = installed.get(row["name"])
        row["installed"] = have["version"] if have else None
        row["allowed"] = modules.allowed(modules.parse_source(row["source"], root), sources)
    out.data.update({"modules": rows, "errors": errors})
    for row in rows:
        state = ("zainstalowany" if row["installed"] == row["version"] else
                 f"zainstalowany {row['installed']}, jest nowszy" if row["installed"] else "dostępny")
        flags = ("" if row["allowed"] else "  [poza modules.sources]") + (f"  ✗ {row['error']}" if "error" in row else "")
        out.say(f"{row['name']:<24} {row['version']:<10} {state}{flags}",
                *([f"{'':<24} {row['description']}"] if row.get("description") else []),
                f"{'':<24} ck module add {row['source']}")
    for e in errors:
        out.err(e)
    if not rows and not errors:
        out.say("Katalog nie ma modułów (brak tagów module-*/vX.Y.Z).")
    return out.done(EXIT_PROBLEM if errors and not rows else EXIT_OK)


def cmd_module(args: argparse.Namespace, input_fn=input) -> int:
    out = Out(args.json)
    words = list(args.args)
    action = words[0] if words else "list"
    rest = words[1:]
    out.data.update({"command": f"module {action}", "dryRun": args.dry_run})
    if action not in ("list", "available", "add", "remove", "update", "check") \
            or (action in ("add", "remove", "check") and len(rest) != 1) \
            or (action in ("list", "available") and rest) or (action == "update" and len(rest) > 1):
        out.err(MODULE_USAGE)
        return out.done(EXIT_USAGE)
    if args.project and args.me:
        out.err("--project i --me razem nie mają sensu")
        return out.done(EXIT_USAGE)
    scope = "me" if args.me else "project"
    try:
        if action == "check":
            return _module_check(out, Path(rest[0]))
        root = _repo(out)
        if root is None:
            return out.done(EXIT_PROBLEM)
        if action == "available":
            return _module_available(out, root)
        if action == "list":
            data = info.module_status(root)
            out.data.update(data)
            if not data["modules"]:
                out.say("Brak modułów. Dodanie: ck module add github:<właściciel>/<repo>/<katalog>@<wersja>")
            for r in data["modules"]:
                out.say(f"{r['name']:<24} {r['version'] or '-':<10} {r['scope'] or '-':<8} {r['state']}"
                        + ("  [wymagany]" if r["required"] else "") + f"\n{'':<24} {r['source'] or ''}")
            bad = [r for r in data["modules"] if r["state"] != "zainstalowany"]
            return out.done(EXIT_PROBLEM if bad else EXIT_OK)
        if lifecycle.read_manifest(root) is None:
            out.err("ck-adlc nie jest zainstalowany w tym repo; najpierw ck install")
            return out.done(EXIT_PROBLEM)
        if action == "add":
            return _module_add(out, args, root, rest[0], scope, input_fn)
        if action == "remove":
            return _module_apply(out, args, root, [(scope, rest[0], None)], f"Plan usunięcia {rest[0]}:",
                                 f"✓ Usunięto {rest[0]}.")
        return _module_update(out, args, root, rest[0] if rest else None, input_fn)
    except modules.ModuleError as e:
        out.err(str(e))
        return out.done(EXIT_PROBLEM)
    except lifecycle.LifecycleError as e:
        out.err(str(e))
        return out.done(e.code)
    except (config.ConfigError, JsonError) as e:
        out.err(str(e))
        return out.done(EXIT_PROBLEM)


def _module_check(out: Out, path: Path) -> int:
    """Sprawdzenie katalogu modułu bez instalacji (CI repo modułów): manifest, struktura, audyt."""
    mod = modules.validate(modules.read_dir(path), str(path))
    findings = modules.audit(mod)
    errors = modules.collisions([mod], {"ck-harness"})
    out.data.update({"module": mod.name, "version": mod.version, "skills": list(mod.skills),
                     "commands": list(mod.commands), "agents": list(mod.agents),
                     "audit": [vars(f) for f in findings], "errors": errors,
                     "digest": mod.digest})
    out.say(f"{mod.name} {mod.version} ({mod.type}): skille {', '.join(mod.skills) or '-'}; "
            f"komendy {', '.join('/ck:' + c for c in mod.commands) or '-'}"
            + (f"; agenci {', '.join(mod.agents)}" if mod.agents else ""), *(f"  {f}" for f in findings),
            *(f"  ✗ {e}" for e in errors), *(f"  ⚠ {n}" for n in mod.notes))
    bad = errors or any(f.severity == "high" for f in findings)
    out.say("✗ moduł nie przejdzie ck module add" if bad else "✓ moduł poprawny")
    return out.done(EXIT_PROBLEM if bad else EXIT_OK)


def _module_add(out: Out, args: argparse.Namespace, root: Path, spec: str, scope: str, input_fn) -> int:
    src = modules.parse_source(spec, root)
    if scope == "project" and src.local and not modules.inside_repo(src):
        out.err(f"{src.spec} jest poza repo: zespół go nie zobaczy. Projekt przyjmuje moduł z repo albo z github:…; "
                "do pracy nad modułem u siebie użyj --me")
        return out.done(EXIT_PROBLEM)
    resolved = config.load(root)
    entry = resolved.entries.get("modules.sources")
    if not modules.allowed(src, entry):
        out.err(f"źródło {src.pattern_key()} jest poza modules.sources ({', '.join(entry.value)})")
        return out.done(EXIT_PROBLEM)
    rev, mod = modules.fetch_source(src)
    out.data.update({"module": mod.name, "version": mod.version, "scope": scope})
    if not _review(out, args, mod, input_fn=input_fn):
        return out.done(EXIT_PROBLEM)
    pin = modules.pin_for(src, mod, rev)
    return _module_apply(out, args, root, [(scope, mod.name, pin)], f"Plan dodania {mod.name} {mod.version}:",
                         f"✓ Dodano {mod.name} {mod.version} ({'projekt' if scope == 'project' else 'tylko Ty'}).")


def _module_update(out: Out, args: argparse.Namespace, root: Path, name: str | None, input_fn) -> int:
    resolved = config.load(root)
    pins, _missing = modules.wanted(root, resolved, info.repo_json(root / lifecycle.LOCK))
    if name and name not in pins:
        out.err(f"{name}: moduł nie jest włączony albo nie ma przypięcia (ck module list)")
        return out.done(EXIT_PROBLEM)
    changes, lines = [], []
    for n, pin in sorted(pins.items()):
        if name and n != name:
            continue
        src = modules.source_of_pin(pin, root)
        if src.remote:
            ref = modules.newer_ref(src)
            spec = pin["source"].rpartition("@")[0] + f"@{ref}" if ref and "@" in pin["source"] else pin["source"]
            src = modules.parse_source(spec, root)
        rev, mod = modules.fetch_source(src)
        if mod.digest == pin.get("sha256"):
            lines.append(f"  {n} {pin.get('version')}: bez zmian")
            continue
        lines.append(f"  {n} {pin.get('version')} → {mod.version}")
        if not _review(out, args, mod, old_pin=pin, input_fn=input_fn):
            return out.done(EXIT_PROBLEM)
        changes.append((pin.get("scope", "project"), n, modules.pin_for(src, mod, rev)))
    out.say("Moduły:", *(lines or ["  brak przypiętych modułów"]))
    if not changes:
        return out.done(EXIT_OK)
    return _module_apply(out, args, root, changes, "Plan aktualizacji modułów:", "✓ Zaktualizowano moduły.")


def _module_apply(out: Out, args: argparse.Namespace, root: Path, changes: list, title: str, done: str) -> int:
    result = lifecycle.run_modules(root, changes, dry=args.dry_run, sysinfo=system.detect())
    out.plan(title, result)
    if args.dry_run:
        out.say("--dry-run: nic nie zapisano.")
        return out.done(EXIT_OK)
    out.say(done)
    _module_summary(out, root, [n for _s, n, p in changes if p is not None])
    man = lifecycle.read_manifest(root) or {}
    if man.get("mode") == "shared" and any(s == "project" for s, _n, _p in changes):
        out.say(f"Tryb zespołowy: dodaj do commita {lifecycle.CONFIG} i {lifecycle.LOCK} (ck nie commituje sam).")
    if result.plan.conflicts:
        out.err("pliki w konflikcie z istniejącymi zostały pominięte (wyżej); ck update --force nadpisze je po kopii")
        return out.done(EXIT_PROBLEM)
    return out.done(EXIT_OK)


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
    s.add_argument("--stats", action="store_true",
                   help="metryki z lokalnego dziennika hooków per ścieżka zadania (rundy, eskalacje, bramki, "
                        "czas do merge'a, reverty i poprawki)")
    s.add_argument("--days", type=int, metavar="N", help="z --stats: tylko ostatnie N dni")
    s.add_argument("--offline", action="store_true",
                   help="bez sprawdzania najnowszego wydania (domyślnie raz na dobę; w CI nigdy)")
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

    s = sub.add_parser("module", allow_abbrev=False, help="moduły: list, available, add, remove, update, check",
                       description="available: moduły z modules.catalog (sieć); "
                                   "add <źródło>: github:<właściciel>/<repo>/<katalog>@<wersja> albo ścieżka; "
                                   "remove <nazwa>; update [<nazwa>]: najnowszy tag z tym samym prefiksem; "
                                   "check <katalog>: sprawdzenie modułu bez instalacji (CI repo modułów).")
    s.add_argument("args", nargs="*",
                   help="list | available | add <źródło> | remove <nazwa> | update [<nazwa>] | check <katalog>")
    s.add_argument("--project", action="store_true", help="w ustawieniach projektu (domyślnie)")
    s.add_argument("--me", action="store_true", help="tylko dla Ciebie w tym repo (.ck-adlc/me.json)")
    s.add_argument("--yes", action="store_true", help="zgoda na uprawnienia i ostrzeżenia audytu")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_module)

    s = sub.add_parser("init", allow_abbrev=False, help="fakty o repo dla /ck:init; zapis sekcji projektu",
                       description="Bez opcji: fakty o repo (stos, komendy, CI, styl commitów, struktura), tylko "
                                   "odczyt. --section PLIK: zapisuje treść jako sekcję projektu w AGENTS.md (między "
                                   "znacznikami ck-project) i pokazuje różnice; - czyta ze stdin.")
    s.add_argument("--facts", action="store_true", help="fakty o repo (domyślnie)")
    s.add_argument("--section", metavar="PLIK", help="zapis sekcji projektu z pliku (- = stdin)")
    s.add_argument("--dry-run", action="store_true", help="--section: tylko różnice, bez zapisu")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_init)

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

    s = sub.add_parser("hook", allow_abbrev=False, help="hooki modułów wołane przez narzędzia (ADR-0011)",
                       description="Uruchamia hooki włączonych modułów dla zdarzenia; wejście JSON narzędzia na stdin.")
    s.add_argument("event", choices=["pre-tool", "stop"])
    s.add_argument("--host", choices=["claude", "codex", "gemini", "copilot"], required=True)
    s.set_defaults(run=cmd_hook)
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
