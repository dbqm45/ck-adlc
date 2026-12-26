"""The `ck` command (plan, section 4). Exit codes: 0 OK, 1 a problem to fix, 2 usage error."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from ck import __version__
from ck import adapters, blocks, config, facts, info, lifecycle, migrations, modules, repo, sandbox, selfver, system
from ck.fsutil import JsonError, TextError, write_bytes

EXIT_OK, EXIT_PROBLEM, EXIT_USAGE = 0, 1, 2


def _utf8_output() -> None:
    """Always UTF-8 on output, also in the Windows console (rule 9)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


class Out:
    """Command output: text for the human or (with `--json`) one JSON object at the end.
    Errors always go to stderr, with `--json` also to the `error` field."""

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
    """A command error without an `Out` object: stderr for the human, and with `--json` also an object with `error`."""
    _err(message)
    if getattr(args, "json", False):
        print(json.dumps({"ok": False, "error": message}, ensure_ascii=False, indent=2))
    return code


def _repo(out: Out) -> Path | None:
    root = repo.git_root()
    if root is None:
        out.err("this is not a git repository; run the command in the repo directory")
    return root


def _configured_adapters(root: Path) -> list[str]:
    """Adapters set in the organization, project or person layer (e.g. the team's choice in a clone of the repo)."""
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
                out.say(f"Mode: {lifecycle.MODE_TEXT[mode][0]} ({reason}; to change: ck install --private|--shared).")
            else:
                mode = lifecycle.ask_mode(recommended, reason, input_fn, _say)
        out.data.update({"command": "install", "version": __version__, "mode": mode, "os": sysinfo.os,
                         "adapters": adapters, "dryRun": args.dry_run})
        result = lifecycle.run_install(root, mode=mode, adapters=adapters, detected=detected, sysinfo=sysinfo,
                                       force=args.force, dry=args.dry_run, detach_org=getattr(args, "detach_org", False))
    except lifecycle.LifecycleError as e:
        out.err(str(e))
        return out.done(e.code)
    verb = "Installation plan for" if not old else "Reinstallation plan for"
    out.plan(f"{verb} ck-adlc {__version__} ({lifecycle.MODE_TEXT[mode][0]}, {sysinfo.os}, "
             f"adapters: {', '.join(adapters)}):", result)
    if args.dry_run:
        out.say("--dry-run: nothing was saved.")
        return out.done(EXIT_OK)
    if result.backup:
        out.say(f"Backup: {result.backup.relative_to(root).as_posix()}")
    out.say("✓ Installed." if not old else "✓ Installation refreshed.")
    if info.GATES not in (lifecycle.read_manifest(root) or {}).get("modules", {}):
        out.say(f"Gates are off (verifiers, scope check, merge by the human). To add them: ck module add "
                f"{info.GATES_SOURCE}@v{__version__}")
    pending = repo.uncommitted(root, result.plan.commit) if mode == "shared" else []
    if mode == "shared" and pending:
        out.say(f"Shared mode: add {', '.join(pending)} to a commit (ck does not commit by itself).")
        out.data["commit"] = pending
    found = sandbox.states(root, adapters, sysinfo)
    out.data["sandbox"] = [vars(s) for s in found]
    out.say(*sandbox.hints(found))
    if result.plan.conflicts:
        out.err("conflicting files were left unchanged (above); --force overwrites them after a backup")
        return out.done(EXIT_PROBLEM)
    return out.done(EXIT_OK)


SELF_GUARD = "CK_SELF_UPDATED"
SELF_TOOLS = (["uv", "tool", "upgrade", "ck-adlc"], ["pipx", "upgrade", "ck-adlc"])
UP_TO_DATE = -1


def _self_commands(src: str | None) -> list[list[str]]:
    """Package update commands, first the tool that installed it (judged by the interpreter path).
    With a source: installs the given version (`uv tool upgrade` does not move an installation pinned to a tag);
    without a source (the latest version is not known): a plain `upgrade`."""
    if src:
        cmds = [["uv", "tool", "install", "--force", "--python", ">=3.10", src], ["pipx", "install", "--force", src]]
    else:
        cmds = [list(c) for c in SELF_TOOLS]
    prefix = sys.prefix.replace("\\", "/").lower()
    cmds.sort(key=lambda c: 0 if f"/{c[0]}/" in prefix else 1)
    return [c for c in cmds if shutil.which(c[0])]


def _self_update(out: Out, dry: bool) -> int:
    """Updates the package to the latest release (`CK_SOURCE` points to another source) with the tool that
    installed it: uv or pipx. Returns UP_TO_DATE when there is no newer version."""
    src = os.environ.get("CK_SOURCE")
    if not src:
        latest = selfver.latest(refresh=True, timeout=30)
        out.data["latest"] = latest
        if latest and not selfver.newer(latest):
            out.say(f"ck-adlc {__version__} is the latest release; the package is unchanged.")
            return UP_TO_DATE
        if latest:
            src = selfver.source(latest)
            out.say(f"New release: {__version__} → {latest}")
        else:
            out.say(f"Could not check the latest release ({selfver.repo_url()}); trying a plain update.")
    tools = _self_commands(src)
    if not tools:
        out.err("neither uv nor pipx found; update ck-adlc with the bootstrap script (README)")
        return EXIT_PROBLEM
    if dry:
        out.say("--dry-run: would run " + " or ".join(" ".join(c) for c in tools))
        return EXIT_OK
    failed = []
    for cmd in tools:
        out.say("$ " + " ".join(cmd))
        if subprocess.run(cmd, check=False, stdout=sys.stderr if out.json else None).returncode == 0:
            out.data["selfUpdated"] = " ".join(cmd)
            return EXIT_OK
        failed.append(" ".join(cmd))
    out.err("package update failed: " + "; ".join(failed))
    return EXIT_PROBLEM


def cmd_update(args: argparse.Namespace) -> int:
    out = Out(args.json)
    out.data.update({"command": "update", "version": __version__, "dryRun": args.dry_run})
    if args.self_update and args.rollback:
        out.err("--self and --rollback make no sense together; run them separately")
        return out.done(EXIT_USAGE)
    if args.self_update and not os.environ.get(SELF_GUARD):
        code = _self_update(out, args.dry_run)
        if code not in (EXIT_OK, UP_TO_DATE):
            return out.done(code)
        ck = shutil.which("ck")
        if ck and code == EXIT_OK and not args.dry_run:
            # The files in the repo are refreshed by the new version (this process is still the old one). A guard in the
            # environment ensures that the child process does not update the package a second time.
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
                out.say(f"--dry-run: rollback to {copies[-1].name}" if copies else "--dry-run: no backups")
                return out.done(EXIT_OK)
            restored = lifecycle.run_rollback(root, args.force)
            out.data["restored"] = restored
            out.say("Rollback:", *(f"  {line}" for line in restored), "✓ Restored the state before the last change.")
            return out.done(EXIT_OK)
        old = lifecycle.read_manifest(root)
        result = lifecycle.run_update(root, force=args.force, dry=args.dry_run, sysinfo=system.detect(),
                                      detected=lifecycle.detect_tools(root), detach_org=getattr(args, "detach_org", False))
    except lifecycle.LifecycleError as e:
        out.err(str(e))
        return out.done(e.code)
    out.plan(f"Update plan {(old or {}).get('version')} → {__version__}:", result)
    if args.dry_run:
        out.say("--dry-run: nothing was saved.")
        return out.done(EXIT_OK)
    if result.backup:
        out.say(f"Backup: {result.backup.relative_to(root).as_posix()} (to undo: ck update --rollback)")
    kept = result.plan.kept
    out.say("✓ Updated." + (f" Left unchanged: {len(kept)} (edited by hand)." if kept else ""))
    if result.plan.conflicts:
        out.err("new harness files that conflict with existing ones were skipped (above); "
                "--force overwrites them after a backup")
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
    out.plan("Uninstall plan:", result)
    if args.dry_run:
        out.say("--dry-run: nothing was saved.")
        return out.done(EXIT_OK)
    out.say("✓ Uninstalled." + (" Files left in place are listed above (=)." if result.plan.kept else ""))
    return out.done(EXIT_OK)


def cmd_info(args: argparse.Namespace) -> int:
    root = repo.git_root()
    if args.stats:
        if root is None:
            _say("ck info --stats: this is not a git repository")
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
            data["warnings"].append(f"a newer ck-adlc release is available: {data['latest']} (ck update --self)")
    if (args.verify_org or args.require_org) and root is not None:
        from ck import orgsource
        check = orgsource.verify(root, args.require_org)
        data["problems"] += check.problems
        data["warnings"] += check.warnings
        data["orgVerified"] = not check.problems
    elif args.require_org:
        data["problems"].append("--require-org: this is not a git repository")
    if args.require_modules:
        names = [n.strip() for n in args.require_modules.split(",") if n.strip()]
        data["problems"] += (modules.verify_required(root, names) if root is not None and names
                             else ["--require-modules: needs a git repository and module names"])
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        _say(*info.render(data))
    return EXIT_PROBLEM if data["problems"] else EXIT_OK


def cmd_init(args: argparse.Namespace) -> int:
    """Facts about the repo for `/ck:init` (read-only) or saving the project section in AGENTS.md (`--section`)."""
    root = repo.git_root()
    if root is None:
        return _fail(args, "this is not a git repository", EXIT_USAGE)
    if args.section is None:
        data = facts.collect(root)
        if args.json:
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            _say(*facts.render(data), "",
                 "The agent proposes the AGENTS.md section in /ck:init ($ck:init in Codex, /ck-init in Copilot).")
        return EXIT_OK
    try:
        raw = sys.stdin.buffer.read() if args.section == "-" else Path(args.section).read_bytes()
        text = raw.decode("utf-8-sig")       # UTF-8 regardless of the console code page (Windows)
        old, new, diff = facts.section_change(root, text)
    except OSError as e:
        return _fail(args, f"cannot read {args.section}: {e}", EXIT_USAGE)
    except UnicodeDecodeError:
        return _fail(args, f"{args.section}: the section content is not UTF-8; save it as UTF-8 (in PowerShell: "
                     "Out-File -Encoding utf8) and run again", EXIT_USAGE)
    except (facts.SectionError, blocks.BlockError, TextError) as e:
        return _fail(args, str(e), EXIT_PROBLEM)
    target = root / facts.SECTION_FILE
    result = {"file": facts.SECTION_FILE, "changed": new != old, "diff": diff,
              "tracked": repo.tracked(root, facts.SECTION_FILE), "dryRun": args.dry_run}
    if new != old and not args.dry_run:
        write_bytes(target, new.encode("utf-8"))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return EXIT_OK
    if not result["changed"]:
        _say(f"Project section in {facts.SECTION_FILE} unchanged.")
        return EXIT_OK
    _say(diff.rstrip("\n"), "",
         ("(--dry-run: nothing was saved)" if args.dry_run else f"✓ project section saved in {facts.SECTION_FILE}")
         + ("" if args.dry_run or not result["tracked"] else "; the file is in git, so commit it with the team"))
    return EXIT_OK


def cmd_hook(args: argparse.Namespace) -> int:
    from ck import modhooks
    return modhooks.main(args.event, args.host, args.user)


def cmd_hooks(args: argparse.Namespace, input_fn=input) -> int:
    """`ck hooks on|off|status`: the hooks at the user level, for sessions with several repos (ADR-0020)."""
    from ck import userhooks
    out = Out(False)
    try:
        if args.action == "status":
            path, entries = userhooks.settings_file(), userhooks.present(userhooks._load(userhooks.settings_file())[1])
            if not entries:
                out.say(f"User-level ck hooks: off ({path}). To turn them on: ck hooks on")
                return EXIT_OK
            total = sum(map(len, userhooks.groups("ck").values()))
            missing = sorted({ck for _c, ck in entries if not Path(ck).is_file()})
            out.say(f"User-level ck hooks: on ({path})", *(f"  {c}" for c, _ck in entries))
            for ck in missing:
                out.err(f"{ck} does not exist, so these hooks do not run; ck hooks on writes the current path")
            if len(entries) != total:
                out.err(f"{len(entries)} of {total} entries are there; ck hooks on restores them")
            return EXIT_PROBLEM if missing or len(entries) != total else EXIT_OK
        if args.action == "off":
            path, done = userhooks.turn_off()
            out.say(f"✓ User-level ck hooks removed from {path}." if done else f"No user-level ck hooks in {path}.")
            return EXIT_OK
        path, raw, text, undo, added = userhooks.plan_on()
        if text is None:
            out.say(f"User-level ck hooks are already in {path}.")
            return EXIT_OK
        out.say(f"Hooks to add to {path} (for Claude Code sessions with several repos; ck hooks off removes them):",
                *(f"  {event} [{g.get('matcher', '')}]: {h['command']}" for event, groups in added.items()
                  for g in groups for h in g["hooks"]))
        if not _confirm(out, args, "Add these hooks?", input_fn):
            return EXIT_PROBLEM
        userhooks.turn_on(path, raw, text, undo)
        out.say("✓ Added. They work in every Claude Code session of this user that starts above the repos.")
        return EXIT_OK
    except userhooks.HooksError as e:
        out.err(str(e))
        return EXIT_PROBLEM


def cmd_guard(args: argparse.Namespace) -> int:
    from ck import guard, secrets
    if args.kind in ("bash", "paths"):
        return guard.main_hook(args.kind, args.host, args.headless, args.user)
    out = Out(args.json)
    root = _repo(out)
    if root is None:
        return out.done(EXIT_PROBLEM)
    if sum(bool(x) for x in (args.staged, args.since, args.files)) != 1:
        out.err("give one of: --staged, --since REF or files")
        return out.done(EXIT_USAGE)
    try:
        allow = list(config.load(root).value("safety.secretAllow") or [])
    except JsonError as e:
        out.err(f"settings: {e}; scanning without exceptions")
        allow = []
    try:
        if args.staged:
            found = secrets.scan_staged(root, allow)
        elif args.since:
            found = secrets.scan_since(root, args.since, allow)
        else:
            found = secrets.scan_files(root, args.files, allow)
    except RuntimeError as e:
        out.err(f"secret scan: {e}")
        return out.done(EXIT_PROBLEM)
    out.data["findings"] = [vars(f) for f in found]
    if not found:
        return out.done(EXIT_OK)
    out.err("probable secrets" + (" in the commit (commit stopped)" if args.staged else "") + ":")
    lines = ["  " + f.text() for f in found[:20]]
    if len(found) > 20:
        lines.append(f"  … and {len(found) - 20} more")
    print("\n".join(lines + secrets.advice(found)), file=sys.stderr)
    return out.done(EXIT_PROBLEM)


def _layer(args: argparse.Namespace) -> str:
    if args.project and args.me:
        raise config.ConfigError("choose one layer: --project or --me")
    return config.PROJECT if args.project else config.PERSON_REPO if args.me else config.PERSON


def cmd_config(args: argparse.Namespace) -> int:
    root = repo.git_root()
    words = list(args.args)
    try:
        if words and words[0] in ("set", "unset"):
            action, rest = words[0], words[1:]
            if (action == "set" and len(rest) != 2) or (action == "unset" and len(rest) != 1):
                return _fail(args, "usage: ck config set <key> <value> | ck config unset <key> "
                                   "[--project | --me]", EXIT_USAGE)
            layer = _layer(args)
            if action == "set":
                path = config.set_value(root, rest[0], rest[1], layer)
                _say(f"✓ {rest[0]} saved in layer {layer} ({path})")
            else:
                path, removed = config.unset_value(root, rest[0], layer)
                _say(f"✓ {rest[0]} removed from layer {layer} ({path})" if removed
                     else f"{rest[0]}: not set in layer {layer} ({path})")
            return EXIT_OK
        if len(words) > 1:
            return _fail(args, "usage: ck config [<key>] [--json]", EXIT_USAGE)
        resolved = config.load(root)
    except config.ConfigError as e:
        return _fail(args, str(e), EXIT_PROBLEM)
    except JsonError as e:
        return _fail(args, str(e), EXIT_PROBLEM)
    keys = [k for k in resolved.entries if not words or k == words[0] or k.startswith(words[0] + ".")]
    if words and not keys:
        return _fail(args, f"unknown key {words[0]!r}", EXIT_USAGE)
    if args.json:
        out = {k: {"value": resolved.entries[k].value, "source": resolved.entries[k].source,
                   "locked": resolved.entries[k].locked, "fixed": bool(resolved.entries[k].spec.get("fixed")),
                   "enforced": resolved.entries[k].enforced}
               for k in keys}
        print(json.dumps({"keys": out, "org": resolved.org, "issues": [vars(i) for i in resolved.issues]},
                         ensure_ascii=False, indent=2))
    else:
        if resolved.org:
            _say(f"# organization: {resolved.org['extends']}"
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


MODULE_USAGE = ("usage: ck module list | available | add <source> | remove <name> | update [<name>] | check <dir> "
                "| new <dir> [--for <module>] [--project | --me] [--yes] [--dry-run] [--json]")


def _confirm(out: Out, args: argparse.Namespace, question: str, input_fn=input) -> bool:
    """Human consent: `--yes` or an answer in the terminal; without a terminal and without `--yes` a refusal."""
    if args.yes:
        return True
    if args.json or not (sys.stdin.isatty() and sys.stdout.isatty()):
        out.err(f"{question} Confirm with --yes after reading the above.")
        return False
    answer = input_fn(f"{question} [y/N] ").strip().lower()
    return answer in ("t", "tak", "y", "yes")


def _review(out: Out, args: argparse.Namespace, mod: modules.Module, old_pin: dict | None = None,
            input_fn=input) -> bool:
    """Audit and permissions before enabling: `high` is a refusal, the rest needs consent."""
    findings = modules.audit(mod)
    out.data.setdefault("audit", {})[mod.name] = [vars(f) for f in findings]
    high = [f for f in findings if f.severity == "high"]
    if findings:
        out.say(f"Audit of {mod.name}:", *(f"  {f}" for f in findings))
    if high:
        out.err(f"{mod.name}: the audit found threats (high); the module will not be enabled")
        return False
    perms = mod.permissions
    asks = []
    if perms.get("network"):
        asks.append("connects to the network (permissions.network)")
    if perms.get("env"):
        asks.append(f"reads environment variables: {', '.join(perms['env'])}")
    if old_pin is not None and not asks and not findings:
        return True
    if asks:
        out.say(f"Permissions of {mod.name}:", *(f"  - {a}" for a in asks))
    if asks or any(f.severity == "medium" for f in findings):
        return _confirm(out, args, f"Enable {mod.name} {mod.version}?", input_fn)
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
        out.say(f"  {n} {m.version}: skills {', '.join(m.skills) or '-'}"
                + (f"; commands {'; '.join(cmds)}" if cmds else "")
                + (f"; agents {', '.join(m.agents)}" if m.agents else ""))


def _module_available(out: Out, root: Path) -> int:
    """Catalog: modules from the repos in `modules.catalog`, with installed version and `modules.sources` consent."""
    resolved = config.load(root)
    entries = resolved.value("modules.catalog") or []
    if not entries:
        out.data.update({"modules": [], "errors": []})
        out.say("No module catalog (modules.catalog). The organization or project sets a repo with modules, e.g.:",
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
        state = ("installed" if row["installed"] == row["version"] else
                 f"installed {row['installed']}, newer available" if row["installed"] else "available")
        flags = (("" if row["allowed"] else "  [outside modules.sources]")
                 + (f"  ✗ {row['error']}" if "error" in row else ""))
        out.say(f"{row['name']:<24} {row['version']:<10} {state}{flags}",
                *([f"{'':<24} {row['description']}"] if row.get("description") else []),
                f"{'':<24} ck module add {row['source']}")
    for e in errors:
        out.err(e)
    if not rows and not errors:
        out.say("The catalog has no modules (no module-*/vX.Y.Z tags).")
    return out.done(EXIT_PROBLEM if errors and not rows else EXIT_OK)


def cmd_module(args: argparse.Namespace, input_fn=input) -> int:
    out = Out(args.json)
    words = list(args.args)
    action = words[0] if words else "list"
    rest = words[1:]
    out.data.update({"command": f"module {action}", "dryRun": args.dry_run})
    if action not in ("list", "available", "add", "remove", "update", "check", "new") \
            or (action in ("add", "remove", "check", "new") and len(rest) != 1) or (args.owner is not None and action != "new") \
            or (action in ("list", "available") and rest) or (action == "update" and len(rest) > 1):
        out.err(MODULE_USAGE)
        return out.done(EXIT_USAGE)
    if args.project and args.me:
        out.err("--project and --me make no sense together")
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
        if action == "new":
            return _module_new(out, root, rest[0], args.owner, args.dry_run)
        if action == "list":
            data = info.module_status(root)
            out.data.update(data)
            if not data["modules"]:
                out.say("No modules. To add one: ck module add github:<owner>/<repo>/<directory>@<version>")
            for r in data["modules"]:
                out.say(f"{r['name']:<24} {r['version'] or '-':<10} {r['scope'] or '-':<8} {r['state']}"
                        + ("  [required]" if r["required"] else "") + f"\n{'':<24} {r['source'] or ''}",
                        *(f"{'':<24} {line}" for line in modules.link_lines(r)))
            bad = [r for r in data["modules"] if r["state"] != "installed"]
            return out.done(EXIT_PROBLEM if bad else EXIT_OK)
        if lifecycle.read_manifest(root) is None:
            out.err("ck-adlc is not installed in this repo; run ck install first")
            return out.done(EXIT_PROBLEM)
        if action == "add":
            return _module_add(out, args, root, rest[0], scope, input_fn)
        if action == "remove":
            return _module_apply(out, args, root, [(scope, rest[0], None)], f"Removal plan for {rest[0]}:",
                                 f"✓ Removed {rest[0]}.")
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
    """Checks a module directory without installing it (CI of a module repo): manifest, structure, audit. In a repo with ck
    also next to the installed modules that it requires; what is not installed there is a note."""
    mod = modules.validate(modules.read_dir(path), str(path))
    findings = modules.audit(mod)
    root = repo.git_root()
    errors, notes = modules.check_with(mod, _installed_modules(root, mod.requires, known=mod.name) if root else [], {"ck-harness"})
    found = modules.links(mod)
    out.data.update({"module": mod.name, "version": mod.version, "skills": list(mod.skills),
                     "commands": list(mod.commands), "agents": list(mod.agents),
                     "audit": [vars(f) for f in findings], "errors": errors,
                     "digest": mod.digest, "notes": [*mod.notes, *notes], **found})
    out.say(f"{mod.name} {mod.version} ({mod.type}): skills {', '.join(mod.skills) or '-'}; "
            f"commands {', '.join('/ck:' + c for c in mod.commands) or '-'}"
            + (f"; agents {', '.join(mod.agents)}" if mod.agents else ""), *(f"  {x}" for x in modules.link_lines(found)),
            *(f"  {f}" for f in findings), *(f"  ✗ {e}" for e in errors), *(f"  ⚠ {n}" for n in [*mod.notes, *notes]))
    bad = errors or any(f.severity == "high" for f in findings)
    out.say("✗ the module will not pass ck module add" if bad else "✓ module valid")
    return out.done(EXIT_PROBLEM if bad else EXIT_OK)


def _installed_modules(root: Path, names: list[str], known: str = "") -> list[modules.Module]:
    """Those of the named modules that are installed here, with their content, without the network. `known`: the module that
    is checked, which is not compared with another copy of itself."""
    have = (lifecycle.read_manifest(root) or {}).get("modules") or {}
    return [modules.load(root, n, have[n], fetch=False) for n in names if n in have and n != known]


def _module_new(out: Out, root: Path, raw: str, owner: str | None, dry: bool) -> int:
    """Writes a new module; enabling it is another step, which belongs to the human."""
    place, mods = modules.new_place(raw, root), []
    if owner is not None:
        mods = _installed_modules(root, [owner])
        if not mods:
            out.err(f"{owner} is not installed here (ck module list), so its slots are not known")
            return out.done(EXIT_PROBLEM)
    files = modules.new_files(place.name, *mods)
    try:
        shown = "./" + Path(os.path.relpath(place, os.path.realpath(Path.cwd()))).as_posix()
    except ValueError:                                                       # another drive on Windows
        shown = place.as_posix()
    shown = shown.replace("./../", "../")
    if not dry:
        for rel, data in files.items():
            write_bytes(place / rel, data)
    word = f'"{shown}"' if " " in shown else shown
    out.data.update({"module": place.name, "directory": shown, "files": sorted(files), "next": [f"ck module check {word}", f"ck module add {word}"]})
    out.say(f"{'Would create' if dry else '✓ Created'} {place.name} in {shown}:", *(f"  {rel}" for rel in sorted(files)),
            "It is not enabled. Fill the files in, then:", *(f"  {line}" for line in out.data["next"]))
    return out.done(EXIT_OK)


def _module_add(out: Out, args: argparse.Namespace, root: Path, spec: str, scope: str, input_fn) -> int:
    src = modules.parse_source(spec, root)
    if scope == "project" and src.local and not modules.inside_repo(src):
        out.err(f"{src.spec} is outside the repo: the team will not see it. A project accepts a module from the repo "
                "or from github:…; to work on a module locally use --me")
        return out.done(EXIT_PROBLEM)
    resolved = config.load(root)
    entry = resolved.entries.get("modules.sources")
    if not modules.allowed(src, entry):
        out.err(f"source {src.pattern_key()} is outside modules.sources ({', '.join(entry.value)})")
        return out.done(EXIT_PROBLEM)
    rev, mod = modules.fetch_source(src)
    out.data.update({"module": mod.name, "version": mod.version, "scope": scope})
    if not _review(out, args, mod, input_fn=input_fn):
        return out.done(EXIT_PROBLEM)
    pin = modules.pin_for(src, mod, rev)
    return _module_apply(out, args, root, [(scope, mod.name, pin)], f"Plan for adding {mod.name} {mod.version}:",
                         f"✓ Added {mod.name} {mod.version} ({'project' if scope == 'project' else 'only you'}).")


def _module_update(out: Out, args: argparse.Namespace, root: Path, name: str | None, input_fn) -> int:
    resolved = config.load(root)
    pins, _missing = modules.wanted(root, resolved, info.repo_json(root / lifecycle.LOCK))
    if name and name not in pins:
        out.err(f"{name}: the module is not enabled or has no pin (ck module list)")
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
            lines.append(f"  {n} {pin.get('version')}: unchanged")
            continue
        lines.append(f"  {n} {pin.get('version')} → {mod.version}")
        if not _review(out, args, mod, old_pin=pin, input_fn=input_fn):
            return out.done(EXIT_PROBLEM)
        changes.append((pin.get("scope", "project"), n, modules.pin_for(src, mod, rev)))
    out.say("Modules:", *(lines or ["  no pinned modules"]))
    if not changes:
        return out.done(EXIT_OK)
    return _module_apply(out, args, root, changes, "Module update plan:", "✓ Modules updated.")


def _module_apply(out: Out, args: argparse.Namespace, root: Path, changes: list, title: str, done: str) -> int:
    result = lifecycle.run_modules(root, changes, dry=args.dry_run, sysinfo=system.detect())
    out.plan(title, result)
    if args.dry_run:
        out.say("--dry-run: nothing was saved.")
        return out.done(EXIT_OK)
    out.say(done)
    _module_summary(out, root, [n for _s, n, p in changes if p is not None])
    man = lifecycle.read_manifest(root) or {}
    if man.get("mode") == "shared" and any(s == "project" for s, _n, _p in changes):
        out.say(f"Shared mode: add {lifecycle.CONFIG} and {lifecycle.LOCK} to a commit (ck does not commit by itself).")
    if result.plan.conflicts:
        out.err("conflicting files were skipped (above); ck update --force overwrites them after a backup")
        return out.done(EXIT_PROBLEM)
    return out.done(EXIT_OK)


def build_parser() -> argparse.ArgumentParser:
    # allow_abbrev=False: abbreviated flags (`--s` instead of `--self`) are ambiguous and make it harder to pass
    # arguments on safely.
    p = argparse.ArgumentParser(prog="ck", description="ck-adlc: harness core for agent tools.",
                                allow_abbrev=False)
    p.add_argument("--version", action="version", version=f"ck-adlc {__version__}")
    sub = p.add_subparsers(dest="command", metavar="<command>")

    s = sub.add_parser("install", allow_abbrev=False, help="installs the harness in the current repo")
    s.add_argument("--adapter", help="list of adapters: claude,codex,gemini,copilot")
    mode = s.add_mutually_exclusive_group()
    mode.add_argument("--private", action="store_true", help="only for you, nothing goes into git")
    mode.add_argument("--shared", action="store_true", help="project settings in git, for the whole team")
    s.add_argument("--yes", action="store_true", help="no questions, recommended values")
    s.add_argument("--force", action="store_true", help="overwrites conflicting files (after a backup)")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true", help="result as JSON, no questions")
    s.add_argument("--detach-org", action="store_true",
                   help="allows detaching or moving the policy from the organization repo (a change to be approved)")
    s.set_defaults(run=cmd_install)

    s = sub.add_parser("update", allow_abbrev=False, help="refreshes the harness files (backup, rollback)")
    s.add_argument("--self", action="store_true", dest="self_update")
    s.add_argument("--rollback", action="store_true")
    s.add_argument("--force", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true")
    s.add_argument("--detach-org", action="store_true",
                   help="allows detaching or moving the policy from the organization repo (a change to be approved)")
    s.set_defaults(run=cmd_update)

    s = sub.add_parser("info", allow_abbrev=False, help="diagnosis: version, system, installation, drift, settings")
    s.add_argument("--json", action="store_true")
    s.add_argument("--verify-org", action="store_true",
                   help="(CI, network) checks the organization policy pin against its repo")
    s.add_argument("--require-org", metavar="github:OWNER/REPO/FILE[@VERSION]",
                   help="(organization CI, network) the project must inherit this policy; includes --verify-org")
    s.add_argument("--require-modules", metavar="NAME[,NAME]",
                   help="(CI) the project must require these modules, and their content must match the lock")
    s.add_argument("--stats", action="store_true",
                   help="metrics from the local hook log per task path (rounds, escalations, gates, "
                        "time to merge, reverts and fixes)")
    s.add_argument("--days", type=int, metavar="N", help="with --stats: only the last N days")
    s.add_argument("--offline", action="store_true",
                   help="does not check the latest release (by default once a day; never in CI)")
    s.set_defaults(run=cmd_info)

    s = sub.add_parser("uninstall", allow_abbrev=False, help="removes the harness from the current repo")
    s.add_argument("--keep-config", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_uninstall)

    s = sub.add_parser("config", allow_abbrev=False, help="settings in three layers")
    s.add_argument("args", nargs="*", help="[<key>] | set <key> <value> | unset <key>")
    s.add_argument("--project", action="store_true")
    s.add_argument("--me", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_config)

    s = sub.add_parser("module", allow_abbrev=False, help="modules: list, available, add, remove, update, check, new",
                       description="available: modules from modules.catalog (network); "
                                   "add <source>: github:<owner>/<repo>/<directory>@<version> or a path; "
                                   "remove <name>; update [<name>]: the latest tag with the same prefix; "
                                   "check <directory>: checks a module without installing it (CI of a module repo); "
                                   "new <directory>: writes a new module, with --for one that adds files to an installed module.")
    s.add_argument("args", nargs="*",
                   help="list | available | add <source> | remove <name> | update [<name>] | check <directory> | "
                        "new <directory>")
    s.add_argument("--for", dest="owner", metavar="MODULE", help="new: the installed module whose slots the new one fills")
    s.add_argument("--project", action="store_true", help="in the project settings (default)")
    s.add_argument("--me", action="store_true", help="only for you in this repo (.ck-adlc/me.json)")
    s.add_argument("--yes", action="store_true", help="consent to permissions and audit warnings")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_module)

    s = sub.add_parser("init", allow_abbrev=False, help="facts about the repo for /ck:init; saves the project section",
                       description="Without options: facts about the repo (stack, commands, CI, commit style, "
                                   "structure), read-only. --section FILE: saves the content as the project "
                                   "section in AGENTS.md (between the ck-project markers) and shows the "
                                   "differences; - reads from stdin.")
    s.add_argument("--facts", action="store_true", help="facts about the repo (default)")
    s.add_argument("--section", metavar="FILE", help="saves the project section from a file (- = stdin)")
    s.add_argument("--dry-run", action="store_true", help="--section: only the differences, nothing saved")
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_init)

    s = sub.add_parser("guard", allow_abbrev=False, help="checks called by hooks: secrets, bash, paths",
                       description="secrets: secret scan (--staged in pre-commit, --since REF in CI, or files). "
                                   "bash, paths: agent tool hook, JSON input on stdin.")
    s.add_argument("kind", choices=["secrets", "bash", "paths"])
    s.add_argument("files", nargs="*", help="secrets: files to check in full")
    src = s.add_mutually_exclusive_group()
    src.add_argument("--staged", action="store_true", help="secrets: lines added in the commit (pre-commit hook)")
    src.add_argument("--since", metavar="REF", help="secrets: lines added from REF to HEAD (CI, e.g. origin/main)")
    s.add_argument("--host", choices=["claude", "codex", "gemini", "copilot"],
                   help="bash, paths: tool format (by default detected from the input)")
    s.add_argument("--headless", action="store_true",
                   help="bash, paths: no human to approve (ask becomes a refusal)")
    s.add_argument("--user", action="store_true", help="bash, paths: called by a user-level hook (ck hooks on)")
    s.add_argument("--json", action="store_true", help="secrets: result as JSON")
    s.set_defaults(run=cmd_guard)

    s = sub.add_parser("hook", allow_abbrev=False, help="module hooks called by the tools (ADR-0011)",
                       description="Runs the hooks of enabled modules for an event; the tool's JSON input on stdin.")
    s.add_argument("event", choices=["pre-tool", "stop"])
    s.add_argument("--host", choices=["claude", "codex", "gemini", "copilot"], required=True)
    s.add_argument("--user", action="store_true", help="called by a user-level hook (ck hooks on)")
    s.set_defaults(run=cmd_hook)

    s = sub.add_parser("hooks", allow_abbrev=False, help="user-level hooks for Claude Code sessions with several repos",
                       description="on: adds the ck hooks to the Claude Code settings of the person, for sessions that "
                                   "start above the repos (cloud sessions with several repos); off: removes them; "
                                   "status: whether they are there.")
    s.add_argument("action", choices=["on", "off", "status"])
    s.add_argument("--yes", action="store_true", help="on: no question")
    s.set_defaults(run=cmd_hooks, json=False)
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
