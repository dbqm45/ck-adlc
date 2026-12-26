"""The `ck info` diagnosis (plan, 4.3). Modelled on `tf` `core/factory/check.py`: one run, a list of problems (code 1)
and warnings (code 0), each with a hint on what to do."""

from __future__ import annotations

from pathlib import Path

from ck import (__version__, adapters as tools, blocks, budget, config, fsutil, hooks, lifecycle, migrations, modhooks,
                modules, repo, sandbox, stats, system, userhooks)
from ck.fsutil import JsonError, TextError, file_sha, read_json, read_text


GATES = "module-gates"                    # shared finish (ADR-0009)
GATES_SOURCE = "github:dbqm45/ck-adlc/modules/module-gates"


def diagnose(root: Path | None, sysinfo: system.SystemInfo | None = None) -> dict:
    sysinfo = sysinfo or system.detect()
    data: dict = {
        "version": __version__,
        "package": str(Path(__file__).resolve().parents[1]),   # where module scripts run by the agent find `ck`
        "latest": None,                     # latest release: filled in by `ck info` (selfver, network)
        "system": sysinfo.as_dict(),
        "repo": str(root) if root else None,
        "installed": False,
        "problems": [],
        "warnings": [],
    }
    problems, warnings = data["problems"], data["warnings"]
    off = userhooks.off_here(root, Path.cwd())
    if off:
        data["hooksOff"] = off                             # read by paths.py
        warnings.append(off["message"])

    try:
        resolved = config.load(root)
    except JsonError as e:
        problems.append(f"settings: {e}")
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
            (problems if i.problem else warnings).append(f"settings: {i.key} ({i.layer}): {i.message}")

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
        warnings.append(f"system changed: installed for {manifest['os']}, now {sysinfo.os}; run ck update")
    if migrations.vtuple(manifest.get("version", "0")) < migrations.vtuple(__version__):
        warnings.append(f"repo files are from version {manifest.get('version')}, ck is {__version__}; run ck update")

    modified, missing = [], []
    for rel, h in sorted((manifest.get("files") or {}).items()):
        cur = file_sha(root / rel)
        if cur is None:
            missing.append(rel)
        elif cur != h:
            modified.append(rel)
    data["files"] = {"total": len(manifest.get("files") or {}), "modified": modified, "missing": missing}
    drift = [f"changed by hand: {r}" for r in modified] + [f"missing: {r}" for r in missing]
    if drift:
        hint = "; ck update restores the missing ones, --force overwrites the changed ones"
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
        problems.append("AGENTS.md is now in git (e.g. after git pull) and replaced the file with the ck block; run "
                        "ck update: in private mode the block goes to .ck-adlc/AGENTS.md, the team file is unchanged")
    elif not present:
        problems.append(f"no ck-adlc block in {path}; run ck update")

    if manifest.get("mode") == "shared":
        for rel in (lifecycle.CONFIG, lifecycle.LOCK):
            if (root / rel).exists() and not repo.tracked(root, rel):
                warnings.append(f"shared mode: {rel} is not in git yet; commit it")

    if resolved is not None:
        enabled = resolved.value("modules.enabled")
        required = resolved.value("modules.required")
        installed = sorted(manifest.get("modules") or {})
        status = module_status(root, resolved)["modules"]
        data["modules"] = {"enabled": enabled, "required": required, "installed": installed, "status": status}
        for r in status:
            if r["state"] == "installed":
                continue
            msg = f"module {r['name']}: {r['state']}"
            if r["state"] == "source missing":
                msg += "; ck module add <source> (sources: ck module available)" if r["required"] else \
                    "; ck module add <source> or remove it from modules.enabled"
            (problems if r["required"] or r["state"] == "source missing" else warnings).append(msg)
        lacking = [m for m in required if m not in installed and not any(r["name"] == m for r in status)]
        if lacking:
            problems.append(f"missing modules required by the project: {', '.join(lacking)} (ck module add)")
    checks = tools.trust(root, data["adapters"])
    data["trust"] = {t.adapter: t.state for t in checks}
    for t in checks:
        if t.state == "untrusted":
            warnings.append(f"{t.adapter} does not trust this repo: {t.hint}")
    data["sandbox"] = [vars(s) for s in sandbox.states(root, data["adapters"], sysinfo)]
    warnings.extend(s["warning"] for s in data["sandbox"] if s["warning"])
    over = manifest.get("budget") or {}
    if over:
        data["budget"] = over
        for a, used in sorted(over.items()):
            warnings.append(f"{a}: the skill list takes {used} characters, over context.budget; the tool will cut "
                            "descriptions from the end of the alphabet (details: ck update --dry-run)")
    try:
        rules = budget.settings(resolved.value("context.budget") if resolved is not None else None)
        agents_text = (root / ((manifest.get("agents") or {}).get("path") or "AGENTS.md")).read_text("utf-8")
        lines = budget.rules_lines(agents_text)
        data["rulesLines"] = lines
        if lines > rules["rulesLines"]:
            warnings.append(f"always-loaded instructions have {lines} lines, budget {rules['rulesLines']} "
                            "(context.budget.rulesLines); move knowledge to path skills or scripts")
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
                problems.append(f"hook of module {h.get('module')} ({h.get('event')}): script {h.get('run')} changed "
                                "or removed; " + ("ck hook blocks" if h.get("event") in modhooks.EVENTS else "it does not run")
                                + " until it is fixed (ck update)")
        kinds = {k for h in module_hooks if h.get("event") == "pre-tool" for k in h.get("tools") or []}
        for a in data["adapters"]:
            missing = modhooks.missing_kinds(a, kinds)
            if missing:
                warnings.append(f"{a}: module hooks before tool use will not cover: {', '.join(missing)}")
        if "codex" in data["adapters"] and any(h.get("event") in modhooks.EVENTS for h in module_hooks):
            warnings.append("codex: module hooks (gates) work only after approval in Codex with the /hooks command; "
                            "ck does not see this consent, check it after every change of modules")
    if GATES not in {h.get("module") for h in module_hooks}:
        warnings.append(f"shared finish is off: no {GATES} (verifiers, scope check, merge by the "
                        f"human); add it: ck module add {GATES_SOURCE}@v{__version__}")
    elif resolved is not None:
        if manifest.get("mode") == "shared" and GATES not in (resolved.value("modules.required") or []):
            warnings.append(f"{GATES} is not required, so anyone can remove it; ck config set modules.required "
                            f"'[\"{GATES}\"]' --project")
        from ck import facts

        own = resolved.entries.get("gates.verify.commands")
        if not (own and own.value) and not facts.detect(root)[1]:
            warnings.append(f"{GATES}: no verifier commands (ck init --facts did not detect any); set them: "
                            "ck config set gates.verify.commands '{\"test\": \"…\"}' --project")
    if GATES in (manifest.get("modules") or {}):
        state = stats.lesson_state(root)
        found = stats.repeats(root, state)
        due = [e for e in stats.reviews(root, state, found["new"]) if e["due"]]
        data["lessons"] = {"new": len(found["new"]), "review": len(due), "damaged": found["damaged"]}
        for rel in found["damaged"]:
            warnings.append(f"damaged lesson file {rel}: it decides nothing until it is fixed by hand")
    if "gemini" in data["adapters"]:
        pending = tools.gemini_unacknowledged(root)
        data["geminiAgentsPending"] = pending
        if pending:
            warnings.append(f"Gemini CLI will not load the agents {', '.join(pending)} until you approve them: "
                            "run gemini in this repo and confirm the agents in the window that appears "
                            "(after every agent change, also after ck module update)")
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
            warnings.append(f"hook {label} does not call the secret scan; add to it: {hooks.COMMAND}")
        else:
            problems.append(f"no secret scan in hook {label} (safety.secretScan); run ck update")
    return data


def module_status(root: Path, resolved: config.Resolved | None = None) -> dict:
    """Module state: enabled, pinned, installed (from the manifest) and the differences between them."""
    resolved = resolved or config.load(root)
    lock = repo_json(root / lifecycle.LOCK)
    pins, missing = modules.wanted(root, resolved, lock)
    man = lifecycle.read_manifest(root) or {}
    installed = man.get("modules") or {}
    rows = []
    for name in sorted(set(pins) | set(installed) | set(missing)):
        pin, inst = pins.get(name), installed.get(name)
        state = ("source missing" if name in missing else "to install (ck update)" if pin and not inst
                 else "to remove (ck update)" if inst and not pin
                 else "outdated (ck update)" if pin.get("sha256") != inst.get("sha256") else "installed")
        mod = _content(inst)
        rows.append({"name": name, "version": (pin or inst or {}).get("version"),
                     "scope": (pin or inst or {}).get("scope"), "source": (pin or inst or {}).get("source"),
                     "required": name in (resolved.value("modules.required") or []), "state": state,
                     "agents": list(mod.agents) if mod else [], **(modules.links(mod) if mod else {})})
    return {"modules": rows}


def _content(inst: dict | None) -> modules.Module | None:
    """An installed module from the cache; None without it."""
    files = modules.cache_get(inst.get("sha256", "")) if inst else None
    if files is None:
        return None
    try:
        return modules.validate(files, inst.get("name", "module"))
    except modules.ModuleError:
        return None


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
        f"ck-adlc {data['version']}" + (f" (latest release: {data['latest']})" if data.get("latest") else ""),
        f"system:   {s['os']}{wsl}, {s['machine']}, Python {s['python']}",
        f"repo:     {data['repo'] or 'none (this is not a git repository)'}",
    ]
    if not data["installed"]:
        out.append("harness: not installed (ck install)" if data["repo"] else "harness: -")
    else:
        mode = lifecycle.MODE_TEXT.get(data.get("mode"), (data.get("mode"),))[0]
        out.append(f"harness:  {data.get('installedVersion')}, mode {mode}, system {data.get('os')}")
        words = {"trusted": "trusted", "untrusted": "NOT trusted", "unknown": "trust unknown"}
        trust = data.get("trust") or {}
        out.append("adapters: " + (", ".join(f"{a} ({words[trust[a]]})" if a in trust else a
                                             for a in data.get("adapters") or []) or "-"))
        if data.get("sandbox"):
            out.append(sandbox.line(data["sandbox"]))
        f = data.get("files") or {}
        out.append(f"files:    {f.get('total', 0)}, changed by hand {len(f.get('modified', []))}, "
                   f"missing {len(f.get('missing', []))}")
        a = data.get("agentsBlock") or {}
        out.append(f"block:    {a.get('path')} {'present' if a.get('present') else 'MISSING'}")
        pc = data.get("preCommit") or {}
        out.append(f"pre-commit: {pc.get('path')} " + ("secret scan" if pc.get("secretScan") else "NO secret scan"))
        m = data.get("modules")
        if m:
            rows = [f"{r['name']} {r['version'] or ''}".strip() + ("" if r["state"] == "installed" else f" ({r['state']})")
                    for r in m.get("status") or []]
            out.append(f"modules:  {', '.join(rows) or '-'}" + (f"; required {', '.join(m['required'])}" if m["required"] else ""))
            hk = data.get("hooks") or []
            if hk:
                out.append("hooks:    " + ", ".join(
                    f"{h['event']}" + (f" [{','.join(h['tools'])}]" if h["tools"] else "") + f" ({h['module']})"
                    for h in hk))
            agents = [a for r in m.get("status") or [] for a in r.get("agents") or []]
            if agents:
                out.append(f"agents:   {', '.join(agents)}")
    c = data.get("config")
    if c:
        src = ", ".join(f"{k} {v}" for k, v in c["sources"].items())
        out.append(f"settings: {src}" + (f"; locked: {', '.join(c['locked'])}" if c["locked"] else ""))
        if c.get("org"):
            o = c["org"]
            out.append(f"organization: {o['extends']}" + (f" ({o['name']})" if o.get("name") else "")
                       + (f" @ {o['commit'][:12]}" if o.get("commit") else "")
                       + (" [file in the repo, editable]" if o.get("source") == "repo" else "")
                       + (f"; enforced: {', '.join(c['enforced'])}" if c["enforced"] else ""))
    n, due = ((data.get("lessons") or {}).get(k) for k in ("new", "review"))
    waiting = [f"{n} repeated mistake{'s' if n > 1 else ''} without a decision"] if n else []
    waiting += [f"{due} rule{'s' if due > 1 else ''} to review"] if due else []
    if waiting:
        out.append(f"lessons:  {', '.join(waiting)} (/ck:lessons)")
    for p in data["problems"]:
        out.append(f"✗ {p}")
    for w in data["warnings"]:
        out.append(f"⚠ {w}")
    if data["installed"] and not data["problems"]:
        out.append("✓ no problems")
    return out
