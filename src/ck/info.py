"""Diagnoza `ck info` (plan, 4.3). Wzór z `tf` `core/factory/check.py`: jeden przebieg, lista problemów (kod 1)
i ostrzeżeń (kod 0), każdy z podpowiedzią, co zrobić."""

from __future__ import annotations

from pathlib import Path

from ck import __version__, adapters as tools, blocks, config, hooks, lifecycle, migrations, repo, system
from ck.fsutil import JsonError, TextError, file_sha, read_text


def diagnose(root: Path | None, sysinfo: system.SystemInfo | None = None) -> dict:
    sysinfo = sysinfo or system.detect()
    data: dict = {
        "version": __version__,
        "latest": None,                     # sprawdzanie wydań przyjdzie z `ck update --self` (sieć poza CI)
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
    if not present:
        problems.append(f"brak bloku ck-adlc w {path}; uruchom ck update")

    if manifest.get("mode") == "shared":
        for rel in (lifecycle.CONFIG, lifecycle.LOCK):
            if (root / rel).exists() and not repo.tracked(root, rel):
                warnings.append(f"tryb zespołowy: {rel} nie jest jeszcze w gicie; dodaj go commitem")

    if resolved is not None:
        enabled = resolved.value("modules.enabled")
        required = resolved.value("modules.required")
        installed = sorted(p.name for p in (root / lifecycle.CK_DIR / "modules").glob("*") if p.is_dir())
        data["modules"] = {"enabled": enabled, "required": required, "installed": installed}
        lacking = [m for m in required if m not in installed]
        if lacking:
            problems.append(f"brak modułów wymaganych przez projekt: {', '.join(lacking)} (ck module add, Faza 2)")
    checks = tools.trust(root, data["adapters"])
    data["trust"] = {t.adapter: t.state for t in checks}
    for t in checks:
        if t.state == "untrusted":
            warnings.append(f"{t.adapter} nie ufa temu repo: {t.hint}")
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
        if state in ("tracked", "foreign"):
            warnings.append(f"hook {label} nie wywołuje skanu sekretów; dopisz do niego: {hooks.COMMAND}")
        else:
            problems.append(f"brak skanu sekretów w hooku {label} (safety.secretScan); uruchom ck update")
    return data


def render(data: dict) -> list[str]:
    s = data["system"]
    wsl = " (WSL)" if s.get("wsl") else ""
    out = [
        f"ck-adlc {data['version']}",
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
            out.append(f"moduły:   włączone {m['enabled'] or '-'}, wymagane {m['required'] or '-'}")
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
