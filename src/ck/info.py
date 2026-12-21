"""Diagnoza `ck info` (plan, 4.3). Wzór z `tf` `core/factory/check.py`: jeden przebieg, lista problemów (kod 1)
i ostrzeżeń (kod 0), każdy z podpowiedzią, co zrobić."""

from __future__ import annotations

from pathlib import Path

from ck import (__version__, adapters as tools, blocks, budget, config, fsutil, hooks, lifecycle, migrations, modhooks,
                modules, repo, system)
from ck.fsutil import JsonError, TextError, file_sha, read_json, read_text


GATES = "module-gates"                    # wspólny koniec zadań (ADR-0009)
GATES_SOURCE = "github:dbqm45/ck-adlc/modules/module-gates"


def diagnose(root: Path | None, sysinfo: system.SystemInfo | None = None) -> dict:
    sysinfo = sysinfo or system.detect()
    data: dict = {
        "version": __version__,
        "latest": None,                     # najnowsze wydanie: wypełnia `ck info` (selfver, sieć)
        "system": sysinfo.as_dict(),
        "repo": str(root) if root else None,
        "installed": False,
        "problems": [],
        "warnings": [],
    }
    problems, warnings = data["problems"], data["warnings"]

    try:
        resolved = config.load(root)
    except JsonError as e:
        problems.append(f"ustawienia: {e}")
        resolved = None
    if resolved is not None:
        counts: dict[str, int] = {}
        for _key, entry in resolved.entries.items():
            counts[entry.source] = counts.get(entry.source, 0) + 1
        data["config"] = {
            "org": resolved.org,
            "enforced": sorted(k for k, e in resolved.entries.items() if e.enforced),
            "sources": counts,
            "locked": sorted(k for k, e in resolved.entries.items() if e.locked),
            "issues": [vars(i) for i in resolved.issues],
        }
        for i in resolved.issues:
            (problems if i.problem else warnings).append(f"ustawienia: {i.key} ({i.layer}): {i.message}")

    if root is None:
        return data
    try:
        manifest = lifecycle.read_manifest(root)
    except lifecycle.LifecycleError as e:
        problems.append(str(e))
        return data
    if manifest is None:
        return data
    data["installed"] = True
    data["installedVersion"] = manifest.get("version")
    data["mode"] = manifest.get("mode")
    data["adapters"] = manifest.get("adapters", [])
    data["os"] = manifest.get("os")

    if manifest.get("os") and manifest["os"] != sysinfo.os:
        warnings.append(f"system zmieniony: instalacja dla {manifest['os']}, teraz {sysinfo.os}; uruchom ck update")
    if migrations.vtuple(manifest.get("version", "0")) < migrations.vtuple(__version__):
        warnings.append(f"pliki w repo z wersji {manifest.get('version')}, ck ma {__version__}; uruchom ck update")

    modified, missing = [], []
    for rel, h in sorted((manifest.get("files") or {}).items()):
        cur = file_sha(root / rel)
        if cur is None:
            missing.append(rel)
        elif cur != h:
            modified.append(rel)
    data["files"] = {"total": len(manifest.get("files") or {}), "modified": modified, "missing": missing}
    drift = [f"zmieniony ręcznie: {r}" for r in modified] + [f"brak: {r}" for r in missing]
    if drift:
        hint = "; ck update przywróci brakujące, --force nadpisze zmienione"
        (problems if manifest.get("mode") == "shared" else warnings).extend(d + hint for d in drift)

    agents = manifest.get("agents") or {}
    path = agents.get("path", lifecycle.AGENTS)
    try:
        text = read_text(root / path).text
        present = blocks.span(text, blocks.MD_BEGIN, blocks.MD_END) is not None
    except (blocks.BlockError, TextError) as e:
        present = False
        problems.append(f"{path}: {e}")
    data["agentsBlock"] = {"path": path, "present": present}
    if not present and path == "AGENTS.md" and manifest.get("mode") == "private" and repo.tracked(root, path):
        problems.append("AGENTS.md jest teraz w gicie (np. po git pull) i zastąpił plik z blokiem ck; uruchom "
                        "ck update: w trybie prywatnym blok trafi do .ck-adlc/AGENTS.md, plik zespołu zostaje bez zmian")
    elif not present:
        problems.append(f"brak bloku ck-adlc w {path}; uruchom ck update")

    if manifest.get("mode") == "shared":
        for rel in (lifecycle.CONFIG, lifecycle.LOCK):
            if (root / rel).exists() and not repo.tracked(root, rel):
                warnings.append(f"tryb zespołowy: {rel} nie jest jeszcze w gicie; dodaj go commitem")

    if resolved is not None:
        enabled = resolved.value("modules.enabled")
        required = resolved.value("modules.required")
        installed = sorted(manifest.get("modules") or {})
        status = module_status(root, resolved)["modules"]
        data["modules"] = {"enabled": enabled, "required": required, "installed": installed, "status": status}
        for r in status:
            if r["state"] == "zainstalowany":
                continue
            msg = f"moduł {r['name']}: {r['state']}"
            if r["state"] == "brak źródła":
                msg += "; ck module add <źródło> (źródła: ck module available)" if r["required"] else \
                    "; ck module add <źródło> albo usuń go z modules.enabled"
            (problems if r["required"] or r["state"] == "brak źródła" else warnings).append(msg)
        lacking = [m for m in required if m not in installed and not any(r["name"] == m for r in status)]
        if lacking:
            problems.append(f"brak modułów wymaganych przez projekt: {', '.join(lacking)} (ck module add)")
    checks = tools.trust(root, data["adapters"])
    data["trust"] = {t.adapter: t.state for t in checks}
    for t in checks:
        if t.state == "untrusted":
            warnings.append(f"{t.adapter} nie ufa temu repo: {t.hint}")
    over = manifest.get("budget") or {}
    if over:
        data["budget"] = over
        for a, used in sorted(over.items()):
            warnings.append(f"{a}: lista skilli zajmuje {used} znaków, ponad budżet (context.budget); narzędzie utnie "
                            "opisy od końca alfabetu (szczegóły: ck update --dry-run)")
    try:
        rules = budget.settings(resolved.value("context.budget") if resolved is not None else None)
        agents_text = (root / ((manifest.get("agents") or {}).get("path") or "AGENTS.md")).read_text("utf-8")
        lines = budget.rules_lines(agents_text)
        data["rulesLines"] = lines
        if lines > rules["rulesLines"]:
            warnings.append(f"instrukcje zawsze ładowane mają {lines} linii, budżet {rules['rulesLines']} "
                            "(context.budget.rulesLines); przenieś wiedzę do skilli ścieżek albo skryptów")
    except (OSError, UnicodeDecodeError):
        pass
    module_hooks = [h for h in manifest.get("hooks") or [] if isinstance(h, dict)]
    if module_hooks:
        data["hooks"] = [{"module": h.get("module"), "event": h.get("event"), "tools": h.get("tools") or []}
                         for h in module_hooks]
        for h in module_hooks:
            try:
                same = fsutil.sha256((root / str(h.get("run"))).read_bytes()) == h.get("sha256")
            except OSError:
                same = False
            if not same:
                problems.append(f"hook modułu {h.get('module')} ({h.get('event')}): skrypt {h.get('run')} zmieniony "
                                "albo usunięty; ck hook blokuje do czasu naprawy (ck update)")
        kinds = {k for h in module_hooks if h.get("event") == "pre-tool" for k in h.get("tools") or []}
        for a in data["adapters"]:
            missing = modhooks.missing_kinds(a, kinds)
            if missing:
                warnings.append(f"{a}: hooki modułów przed użyciem narzędzia nie obejmą: {', '.join(missing)}")
        if "codex" in data["adapters"]:
            warnings.append("codex: hooki modułów (bramki) działają dopiero po zatwierdzeniu w Codex komendą /hooks; "
                            "ck nie widzi tej zgody, sprawdź ją po każdej zmianie modułów")
    if GATES not in {h.get("module") for h in module_hooks}:
        warnings.append(f"wspólny koniec zadań wyłączony: brak {GATES} (weryfikatory, kontrola zakresu, merge przez "
                        f"człowieka); dodaj go: ck module add {GATES_SOURCE}@v{__version__}")
    elif resolved is not None:
        from ck import facts

        own = resolved.entries.get("gates.verify.commands")
        if not (own and own.value) and not facts.detect(root)[1]:
            warnings.append(f"{GATES}: nie ma komend weryfikatorów (ck init --facts ich nie wykrył); ustaw je: "
                            "ck config set gates.verify.commands '{\"test\": \"…\"}' --project")
    if "gemini" in data["adapters"]:
        pending = tools.gemini_unacknowledged(root)
        data["geminiAgentsPending"] = pending
        if pending:
            warnings.append(f"Gemini CLI nie załaduje agentów {', '.join(pending)}, dopóki ich nie zatwierdzisz: "
                            "uruchom gemini w tym repo i potwierdź agentów w oknie, które się pojawi "
                            "(po każdej zmianie agenta, także po ck module update)")
    hp = hooks.path(root)
    label = hooks.label(root, hp)
    try:
        text = hp.read_text(encoding="utf-8", errors="replace") if hp.is_file() else ""
    except OSError:
        text = ""
    ok = hooks.present(text)
    data["preCommit"] = {"path": label, "secretScan": ok}
    if not ok:
        state = (manifest.get("hook") or {}).get("state")
        if state in ("tracked", "foreign", "global"):
            warnings.append(f"hook {label} nie wywołuje skanu sekretów; dopisz do niego: {hooks.COMMAND}")
        else:
            problems.append(f"brak skanu sekretów w hooku {label} (safety.secretScan); uruchom ck update")
    return data


def module_status(root: Path, resolved: config.Resolved | None = None) -> dict:
    """Stan modułów: włączone, przypięte, zainstalowane (z manifestu) i rozjazdy między nimi."""
    resolved = resolved or config.load(root)
    lock = repo_json(root / lifecycle.LOCK)
    pins, missing = modules.wanted(root, resolved, lock)
    man = lifecycle.read_manifest(root) or {}
    installed = man.get("modules") or {}
    rows = []
    for name in sorted(set(pins) | set(installed) | set(missing)):
        pin, inst = pins.get(name), installed.get(name)
        state = ("brak źródła" if name in missing else "do instalacji (ck update)" if pin and not inst
                 else "do usunięcia (ck update)" if inst and not pin
                 else "nieaktualny (ck update)" if pin.get("sha256") != inst.get("sha256") else "zainstalowany")
        rows.append({"name": name, "version": (pin or inst or {}).get("version"),
                     "scope": (pin or inst or {}).get("scope"), "source": (pin or inst or {}).get("source"),
                     "required": name in (resolved.value("modules.required") or []), "state": state,
                     "agents": _agents(inst)})
    return {"modules": rows}


def _agents(inst: dict | None) -> list[str]:
    """Agenci zainstalowanego modułu (z treści w pamięci podręcznej; bez niej pusta lista)."""
    files = modules.cache_get(inst.get("sha256", "")) if inst else None
    if files is None:
        return []
    try:
        return list(modules.validate(files, inst.get("name", "moduł")).agents)
    except modules.ModuleError:
        return []


def repo_json(path: Path) -> dict:
    try:
        data = read_json(path, {}) or {}
    except JsonError:
        return {}
    return data if isinstance(data, dict) else {}




def render(data: dict) -> list[str]:
    s = data["system"]
    wsl = " (WSL)" if s.get("wsl") else ""
    out = [
        f"ck-adlc {data['version']}" + (f" (najnowsze wydanie: {data['latest']})" if data.get("latest") else ""),
        f"system:   {s['os']}{wsl}, {s['machine']}, Python {s['python']}",
        f"repo:     {data['repo'] or 'brak (to nie jest repozytorium git)'}",
    ]
    if not data["installed"]:
        out.append("harness: niezainstalowany (ck install)" if data["repo"] else "harness: -")
    else:
        mode = lifecycle.MODE_TEXT.get(data.get("mode"), (data.get("mode"),))[0]
        out.append(f"harness:  {data.get('installedVersion')}, tryb {mode}, system {data.get('os')}")
        words = {"trusted": "zaufane", "untrusted": "BEZ zaufania", "unknown": "zaufanie nieznane"}
        trust = data.get("trust") or {}
        out.append("adaptery: " + (", ".join(f"{a} ({words[trust[a]]})" if a in trust else a
                                             for a in data.get("adapters") or []) or "-"))
        f = data.get("files") or {}
        out.append(f"pliki:    {f.get('total', 0)}, zmienione ręcznie {len(f.get('modified', []))}, "
                   f"brakujące {len(f.get('missing', []))}")
        a = data.get("agentsBlock") or {}
        out.append(f"blok:     {a.get('path')} {'jest' if a.get('present') else 'BRAK'}")
        pc = data.get("preCommit") or {}
        out.append(f"pre-commit: {pc.get('path')} " + ("skan sekretów" if pc.get("secretScan") else "BRAK skanu sekretów"))
        m = data.get("modules")
        if m:
            rows = [f"{r['name']} {r['version'] or ''}".strip() + ("" if r["state"] == "zainstalowany" else f" ({r['state']})")
                    for r in m.get("status") or []]
            out.append(f"moduły:   {', '.join(rows) or '-'}" + (f"; wymagane {', '.join(m['required'])}" if m["required"] else ""))
            hk = data.get("hooks") or []
            if hk:
                out.append("hooki:    " + ", ".join(
                    f"{h['event']}" + (f" [{','.join(h['tools'])}]" if h["tools"] else "") + f" ({h['module']})"
                    for h in hk))
            agents = [a for r in m.get("status") or [] for a in r.get("agents") or []]
            if agents:
                out.append(f"agenci:   {', '.join(agents)}")
    c = data.get("config")
    if c:
        src = ", ".join(f"{k} {v}" for k, v in c["sources"].items())
        out.append(f"ustawienia: {src}" + (f"; locked: {', '.join(c['locked'])}" if c["locked"] else ""))
        if c.get("org"):
            o = c["org"]
            out.append(f"organizacja: {o['extends']}" + (f" ({o['name']})" if o.get("name") else "")
                       + (f" @ {o['commit'][:12]}" if o.get("commit") else "")
                       + (" [plik w repo, edytowalny]" if o.get("source") == "repo" else "")
                       + (f"; wymuszone: {', '.join(c['enforced'])}" if c["enforced"] else ""))
    for p in data["problems"]:
        out.append(f"✗ {p}")
    for w in data["warnings"]:
        out.append(f"⚠ {w}")
    if data["installed"] and not data["problems"]:
        out.append("✓ bez problemów")
    return out
