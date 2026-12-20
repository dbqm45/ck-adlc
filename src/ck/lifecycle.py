"""Cykl życia harnessu w repo: `ck install`, `ck update`, `ck uninstall` (plan, sekcje 4.1–4.4 i 6).

Przeniesione z `tf` (`core/factory/install.py`, `update.py`, `uninstall.py`): bloki między znacznikami, wpisy
w `.git/info/exclude`, manifest z sumami SHA-256, pliki zmienione ręcznie nie są nadpisywane, kopia przed zmianą
(3 ostatnie) i rollback. Bez założeń o Claude Code: cel to neutralne `.agents/skills/` i `AGENTS.md`.

Każda komenda najpierw liczy plan (`Plan`), potem go wypisuje, a dopiero potem wykonuje; `--dry-run` kończy się
po wypisaniu. Wykonanie jest pod blokadą (jedna komenda `ck` naraz w repo) i po sprawdzeniu, że wszystkie cele
są zapisywalne, więc błąd uprawnień nie zostawia instalacji w połowie.
"""

from __future__ import annotations

import contextlib
import json
import datetime
import os
import re
import shutil
import stat
import tempfile
import time
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Callable

from ck import (__version__, adapters as tools, blocks, budget, config, hooks, migrations, modhooks, modules,
                orgsource, repo)
from ck.blocks import EX_BEGIN, EX_END, MD_BEGIN, MD_END
from ck.fsutil import (JsonError, Text, TextError, dump_json, file_sha, inside, prune_empty, read_json, read_text,
                       remove_tree, sha256, write_bytes, write_json)
from ck.system import SystemInfo

CK_DIR = ".ck-adlc"
ORIGINALS = CK_DIR + "/originals"   # pliki człowieka nadpisane przez install --force; uninstall je przywraca
MANIFEST = ".ck-adlc/manifest.json"
BACKUP_DIR = ".ck-adlc/backup"
BACKUP_KEEP = 3
BACKUP_NAME = re.compile(r"^\d{8}-\d{6}-v")
AGENTS = "AGENTS.md"
LOCAL_AGENTS = ".ck-adlc/AGENTS.md"
CONFIG = config.PROJECT_FILE
LOCK = "adlc.lock.json"
ADAPTERS = tools.ADAPTERS
TOOL_MARKS = {
    "claude": (".claude",),
    "codex": (".codex",),
    "gemini": (".gemini",),
    "copilot": (".github/copilot", ".github/copilot-instructions.md"),
}
DEFAULT_PROJECT = {"modules": {"enabled": [], "required": []}, "locked": []}
DEFAULT_LOCK = {"lockVersion": 1, "modules": {}}
MANIFEST_SCHEMA = 1
EXCLUDE_LABEL = ".git/info/exclude"


class LifecycleError(Exception):
    """Błąd, po którym nic nie zostało zmienione; `code` to kod wyjścia."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- zawartość rdzenia


def _assets() -> dict[str, bytes]:
    out: dict[str, bytes] = {}

    def walk(node, rel: str) -> None:
        for child in node.iterdir():
            r = f"{rel}/{child.name}" if rel else child.name
            if child.is_dir():
                if child.name != "__pycache__":
                    walk(child, r)
            elif not child.name.endswith((".pyc", ".py")):
                out[r] = child.read_bytes().replace(b"\r\n", b"\n")
    walk(resources.files("ck").joinpath("assets"), "")
    return out


def generated_files() -> dict[str, bytes]:
    """Pliki, które rdzeń kopiuje do repo (ścieżki względne, `/`). Adaptery (Faza 3) dołożą tu swoje."""
    return {f".agents/{rel}": data for rel, data in _assets().items() if rel.startswith("skills/")}


def agents_block() -> str:
    return _assets()["agents-block.md"].decode("utf-8")


# ---------------------------------------------------------------- wykrywanie i tryb


def detect_tools(root: Path) -> list[str]:
    """Narzędzia agentowe widoczne w repo (katalogi) albo w PATH."""
    return [name for name in ADAPTERS
            if any((root / m).exists() for m in TOOL_MARKS[name]) or shutil.which(name)]


def parse_adapters(raw: str) -> list[str]:
    names = [x.strip().lower() for x in raw.split(",") if x.strip()]
    bad = [x for x in names if x not in ADAPTERS]
    if bad or not names:
        raise LifecycleError(f"nieznany adapter: {', '.join(bad) or '(pusto)'}; dostępne: {', '.join(ADAPTERS)}", 2)
    return list(dict.fromkeys(names))


def recommend_mode(root: Path) -> tuple[str, str]:
    """Zalecany tryb według stanu repo (plan, 4.1.1)."""
    if repo.tracked(root, CONFIG):
        return "shared", "adlc.config.json jest już w gicie: dołączasz do ustawień zespołu"
    if repo.author_count(root) <= 1:
        return "private", "repo jednej osoby: nie ma zespołu do uzgadniania"
    return "private", "nic nie zmienia się dla innych"


MODE_TEXT = {
    "private": ("prywatnie", [
        "Tylko u Ciebie. Nic nie trafia do gita: wszystkie pliki harnessu są w .git/info/exclude.",
        "Dobre na start, do wypróbowania albo gdy zespół jeszcze nie używa ck-adlc.",
        "Ustawienia projektu (adlc.config.json) zostają lokalne.",
    ]),
    "shared": ("dla zespołu", [
        "Do gita trafiają adlc.config.json, adlc.lock.json i blok w AGENTS.md.",
        "Cały zespół ma te same moduły, wersje i ustawienia projektu; reszta (pliki narzędzi) zostaje lokalna.",
        "Wymaga commita i zwykle zgody zespołu.",
    ]),
}


def mode_question(recommended: str, reason: str) -> tuple[str, list[str]]:
    order = [recommended, "shared" if recommended == "private" else "private"]
    lines = ["Jak zainstalować ck-adlc w tym repo?", ""]
    for i, mode in enumerate(order, 1):
        title, desc = MODE_TEXT[mode]
        lines.append(f"  {i}) {title}{' (zalecane)' if i == 1 else ''}")
        lines += [f"     {d}" for d in desc]
        lines.append("")
    lines.append(f"Zalecenie: {reason}.")
    return "\n".join(lines), order


def ask_mode(recommended: str, reason: str, input_fn: Callable[[str], str], out: Callable[[str], None]) -> str:
    text, order = mode_question(recommended, reason)
    out(text)
    for _ in range(3):
        try:
            answer = input_fn("Wybór [1]: ").strip().lower()
        except EOFError:
            return order[0]
        if answer in ("", "1"):
            return order[0]
        if answer == "2":
            return order[1]
        for mode, (title, _d) in MODE_TEXT.items():
            if answer in (mode, title):
                return mode
        out("Wpisz 1 albo 2.")
    return order[0]


# ---------------------------------------------------------------- plan zmian


@dataclass
class Step:
    op: str                 # add, update, force, remove, keep, conflict, block, unblock, create, delete, exclude, purge
    rel: str
    note: str = ""
    data: bytes | None = None
    path: Path | None = None   # bezwzględna, gdy plik jest poza drzewem roboczym (exclude)


LABELS = {
    "add": "+ dodany", "update": "~ zaktualizowany", "force": "! nadpisany (--force)", "remove": "- usunięty",
    "keep": "= zostawiony", "conflict": "? konflikt", "block": "~ blok ck-adlc", "unblock": "- blok ck-adlc",
    "create": "+ utworzony", "delete": "- usunięty", "exclude": "~ wpisy", "purge": "- usunięty",
    "lock": "~ przypięcie", "hook": "~ hook git", "merge": "~ ustawienia narzędzia", "settings": "~ ustawienia",
}
WRITES = ("add", "update", "force", "block", "unblock", "create", "exclude", "lock", "hook", "merge", "settings")
CHANGES = WRITES + ("remove", "delete", "purge")
# Kroki, które w `install` wymuszają kopię (zmiana pliku człowieka albo pliku z poprzedniej instalacji).
BACKUP_TRIGGERS = ("update", "force", "remove", "block", "unblock", "delete", "hook", "merge", "settings", "lock")
KEEP_ME = "zostaje me.json (--keep-config)"


@dataclass
class Plan:
    root: Path
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    manifest: dict | None = None
    commit: list[str] = field(default_factory=list)      # tryb zespołowy: pliki, które człowiek dodaje do commita
    budget: list = field(default_factory=list)            # przekroczenia budżetu listy skilli (budget.Overflow)

    def add(self, op: str, rel: str, note: str = "", data: bytes | None = None, path: Path | None = None) -> None:
        self.steps.append(Step(op, rel, note, data, path))

    @property
    def conflicts(self) -> list[Step]:
        return [s for s in self.steps if s.op == "conflict"]

    @property
    def kept(self) -> list[Step]:
        return [s for s in self.steps if s.op == "keep"]

    @property
    def changes(self) -> bool:
        return any(s.op in CHANGES for s in self.steps)

    def lines(self) -> list[str]:
        out = [f"  {LABELS[s.op]:<20} {s.rel}" + (f"  ({s.note})" if s.note else "") for s in self.steps]
        return out or ["  bez zmian"]

    def as_json(self) -> list[dict]:
        return [{"op": s.op, "path": s.rel, "note": s.note} for s in self.steps]


def read_manifest(root: Path) -> dict | None:
    try:
        data = read_json(root / MANIFEST)
    except JsonError as e:
        raise LifecycleError(f"{e}\nUsuń albo popraw manifest i uruchom ck install ponownie.") from None
    if data is not None and not isinstance(data, dict):
        raise LifecycleError(f"{root / MANIFEST}: oczekiwany obiekt JSON")
    if data is not None and not (isinstance(data.get("version"), str) and isinstance(data.get("files"), dict)):
        raise LifecycleError(f"{root / MANIFEST}: manifest jest niepełny (brak wersji albo listy plików)\n"
                             "Usuń go i uruchom ck install ponownie: ck rozpozna swoje pliki po treści.")
    return data


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


SKILL_ROOTS = (".agents/skills/", ".claude/skills/", ".codex/skills/", ".github/skills/")


def _top_dir(rel: str) -> str:
    """Wpis exclude dla pliku: katalog skilla (`.agents/skills/ck-x/`) albo sam plik."""
    parts = rel.split("/")
    return "/" + "/".join(parts[:3]) + "/" if rel.startswith(SKILL_ROOTS) and len(parts) > 3 else "/" + rel


def _read(path: Path) -> Text:
    try:
        return read_text(path)
    except TextError as e:
        raise LifecycleError(str(e)) from None


def _models(root: Path) -> dict:
    """`models.tiers`, `models.allowed` i `skills.nameOnlyPrefixes` z ustawień; uszkodzone ustawienia zgłasza
    `ck info`, tu wartości domyślne."""
    try:
        r = config.load(root)
        return {"tiers": r.value("models.tiers") or {}, "allowed": r.value("models.allowed") or ["*"],
                "nameOnly": r.value("skills.nameOnlyPrefixes") or [],
                "budget": budget.settings(r.value("context.budget"))}
    except (JsonError, config.ConfigError, OSError):
        return {"tiers": {}, "allowed": ["*"], "nameOnly": [], "budget": budget.settings(None)}


def plan_apply(root: Path, *, mode: str, adapters: list[str], detected: list[str], sysinfo: SystemInfo,
               old: dict | None, force: bool = False, org_pin: dict | None = None,
               mods: list[tuple[modules.Module, dict]] | None = None, lock_modules: dict | None = None,
               me_lock: dict | None = None, settings: dict[str, bytes] | None = None,
               models: dict | None = None) -> Plan:
    """Plan doprowadzenia repo do stanu bieżącej wersji `ck` (wspólny dla `install`, `update` i `module`).
    `mods`: moduły z przypięciami; `lock_modules`/`me_lock`: nowe przypięcia projektu/osoby (None = bez zmian);
    `settings`: nowa treść plików ustawień (adlc.config.json, .ck-adlc/me.json)."""
    plan = Plan(root)
    old = old or {}
    # Bez manifestu (przerwana instalacja, usunięty uszkodzony manifest) ślady ck rozpoznajemy po treści:
    # nieśledzony plik identyczny z tym, co ck generuje, albo zawierający tylko blok ck, jest plikiem ck.
    recovering = not old
    traces = False                           # znalezione pliki ck poza gitem: instalacja była, manifest zginął
    old_files: dict[str, str] = old.get("files") or {}
    prev_agents: dict = old.get("agents") or {}
    created: dict = dict(old.get("created") or {})

    agents_tracked = repo.tracked(root, AGENTS)
    target = LOCAL_AGENTS if mode == "private" and agents_tracked else AGENTS
    if target == LOCAL_AGENTS and prev_agents.get("path") != LOCAL_AGENTS:
        plan.notes.append("AGENTS.md jest w gicie, a tryb jest prywatny: blok harnessu trafia do "
                          f"{LOCAL_AGENTS} (adaptery w Fazie 3 podłączą go do narzędzi).")

    mods = mods or []
    module_files = modules.generated([m for m, _pin in mods], CK_DIR)
    skills = {**generated_files(), **{r: d for r, d in module_files.items() if r.startswith(".agents/")}}
    if models is None:
        models = _models(root)
    skills, short = tools.name_only(skills, models.get("nameOnly") or [])
    module_files.update({r: d for r, d in skills.items() if r in module_files})
    if short:
        plan.notes.append("skille widoczne tylko z nazwy (skills.nameOnlyPrefixes): " + ", ".join(short))
    commands = {c: spec for m, _pin in mods for c, spec in m.commands.items()}
    hook_list = [{"module": m.name, "event": h["event"], "tools": h["tools"],
                  "run": f"{CK_DIR}/modules/{m.name}/{h['run']}", "sha256": sha256(m.files[h["run"]]),
                  "timeoutSec": h["timeoutSec"], "env": list(m.permissions.get("env") or [])}
                 for m, _pin in mods for h in m.hooks]
    events = tools.hook_events(hook_list)
    files = {**skills, **module_files, **tools.files(adapters, skills, mode, commands, events)}
    plan.notes += _hook_notes(adapters, events, old.get("hooks") or [], hook_list)
    listed = {(n if n == "ck" else f"ck:{n}"): str(meta.get("description") or "")
              for n, (meta, _b) in {**tools.command_templates(), **commands}.items()}
    plan.budget = budget.check(adapters, skills, listed, models.get("budget") or budget.settings(None))
    plan.notes += [o.text() for o in plan.budget]
    usage = {o.adapter: o.used for o in plan.budget}
    for m, _pin in mods:
        plan.notes += m.notes
    agents = [a for m, _pin in mods for a in m.agents.values()]
    if agents:
        agent_files, agent_notes = tools.agent_files(adapters, agents, models.get("tiers"), models.get("allowed"))
        files.update(agent_files)
        plan.notes += agent_notes
    if target == LOCAL_AGENTS:
        files[LOCAL_AGENTS] = blocks.make(MD_BEGIN, MD_END, agents_block()).encode("utf-8")

    new_files: dict[str, str] = {}
    adopted: dict[str, str] = dict(old.get("adopted") or {})   # pliki, które były przed ck: uninstall ich nie usuwa
    for rel, data in sorted(files.items()):
        cur, want = file_sha(root / rel), sha256(data)
        if cur not in (None, want) and _eol_same(root / rel, data):
            want = cur                       # ten sam tekst, inne końce linii (core.autocrlf na Windows)
        if cur == want:
            if rel not in old_files and cur is not None:
                if not recovering or repo.tracked(root, rel):
                    adopted.setdefault(rel, "same")
                else:
                    traces = True
            new_files[rel] = want
        elif cur is None:
            plan.add("add", rel, data=data)
            new_files[rel] = want
        elif old_files.get(rel) == cur:
            plan.add("update", rel, data=data)
            new_files[rel] = want
        elif force:
            if rel not in old_files:
                adopted[rel] = "forced"
                plan.add("add", f"{ORIGINALS}/{rel}", "oryginał człowieka; ck uninstall go przywróci",
                         data=(root / rel).read_bytes())
            plan.add("force", rel, "zmieniony ręcznie, kopia w backup", data=data)
            new_files[rel] = want
        elif rel in old_files:
            plan.add("keep", rel, "zmieniony ręcznie; --force nadpisze po kopii")
            new_files[rel] = old_files[rel]
        else:
            plan.add("conflict", rel, "istnieje i nie pochodzi z ck; --force nadpisze po kopii")
    for rel, h in sorted(old_files.items()):
        if rel in files:
            continue
        cur = file_sha(root / rel)
        if cur is None:
            continue
        if cur == h or force:
            plan.add("remove", rel, "już niepotrzebny")
        else:
            plan.add("keep", rel, "już niepotrzebny, ale zmieniony ręcznie; zostawiam")

    # Blok w AGENTS.md (albo jego usunięcie, gdy instrukcje przeszły do pliku lokalnego).
    agents_info = {"path": target, "created": False, "addedNewline": False}
    t = _read(root / AGENTS)
    try:
        if target == AGENTS:
            same = prev_agents.get("path") == AGENTS and blocks.span(t.text, MD_BEGIN, MD_END) is not None
            new_text, added = blocks.put(t.text, MD_BEGIN, MD_END, agents_block(), t.eol)
            agents_info["created"] = prev_agents.get("created", False) if same else \
                not t.exists or (recovering and _only_block(root, AGENTS, t.text))
            agents_info["addedNewline"] = prev_agents.get("addedNewline", False) if same else added
            if new_text != t.text:
                plan.add("block" if t.exists else "create", AGENTS, data=t.encode(new_text))
        elif prev_agents.get("path") == AGENTS and blocks.span(t.text, MD_BEGIN, MD_END):
            _plan_unblock(plan, root, prev_agents, AGENTS)
    except blocks.BlockError as e:
        raise LifecycleError(f"{AGENTS}: {e}") from None

    # Ustawienia projektu i lock: zapamiętujemy sumę z chwili utworzenia, żeby `uninstall` nie skasował zmian zespołu.
    settings = settings or {}
    if not (root / CONFIG).exists():
        # W trybie zespołowym wybór adapterów trafia do ustawień projektu: klon repo instaluje te same narzędzia.
        default = {**DEFAULT_PROJECT, "adapters": adapters} if mode == "shared" else DEFAULT_PROJECT
        data = settings.pop(CONFIG, None) or dump_json(default)
        plan.add("create", CONFIG, data=data)
        created["config"] = sha256(data)
    elif traces and _default_config(root / CONFIG) and not repo.tracked(root, CONFIG):
        created["config"] = file_sha(root / CONFIG)
    if traces and (root / LOCK).is_file() and not repo.tracked(root, LOCK):
        created["lock"] = True
    for rel, data in sorted(settings.items()):
        if file_sha(root / rel) != sha256(data):
            plan.add("settings" if (root / rel).exists() else "create", rel, data=data)
    _plan_lock(plan, root, mode, created, org_pin, lock_modules)
    if me_lock is not None:
        cur = root / modules.ME_LOCK
        if me_lock.get("modules"):
            data = dump_json(me_lock)
            if file_sha(cur) != sha256(data):
                plan.add("lock", modules.ME_LOCK, "moduły osoby", data=data)
        elif cur.exists():
            plan.add("delete", modules.ME_LOCK, "brak modułów osoby")

    hook_info = _plan_hook(plan, root, mode, old.get("hook") or {})
    merges = _plan_merges(plan, root, mode, adapters, old, recovering, events)
    pointers = _plan_pointers(plan, root, mode, adapters, target, old, recovering)

    # Wpisy w .git/info/exclude. W trybie prywatnym ukrywamy każdy nieśledzony plik ustawień projektu, także
    # zostawiony przez `uninstall --keep-config` (wtedy nie jest "nasz" i `uninstall` go nie usunie).
    shared = tools.shared_files(adapters, mode)
    entries = ["/" + CK_DIR + "/"]
    entries += sorted({_top_dir(rel) for rel in new_files if not rel.startswith(CK_DIR + "/") and rel not in shared})
    entries += sorted("/" + rel for rel, st in merges.items() if st.get("created") and not repo.tracked(root, rel))
    entries += sorted("/" + rel for rel, st in pointers.items() if st.get("created") and not repo.tracked(root, rel))
    if mode == "private":
        hp = hook_info["path"]
        if hook_info["created"] and not Path(hp).is_absolute() and not hp.startswith(".git/") \
                and not repo.tracked(root, hp):
            entries.append("/" + hp)            # katalog hooków w drzewie roboczym (core.hooksPath)
        if target == AGENTS and agents_info["created"]:
            entries.append("/" + AGENTS)
        for rel in (CONFIG, LOCK):
            exists = (root / rel).exists() or any(s.rel == rel and s.op == "create" for s in plan.steps)
            if repo.tracked(root, rel):
                plan.notes.append(f"{rel} jest w gicie; tryb prywatny go nie ukryje. Żeby wycofać go z repo: "
                                  f"git rm --cached {rel} (to decyzja zespołu).")
            elif exists:
                entries.append("/" + rel)
    exclude_newline = _plan_exclude(plan, root, entries, bool(old.get("excludeAddedNewline")))

    if old.get("os") and old["os"] != sysinfo.os:
        plan.notes.append(f"System zmieniony: {old['os']} → {sysinfo.os}; pliki lokalne przegenerowane.")
    if old.get("mode") and old["mode"] != mode:
        plan.notes.append(f"Tryb zmieniony: {MODE_TEXT[old['mode']][0]} → {MODE_TEXT[mode][0]}.")

    if mode == "shared":
        team = [CONFIG, LOCK] + ([AGENTS] if target == AGENTS else []) + sorted(shared)
        team += [rel for rel in [*merges, *pointers] if repo.tracked(root, rel)]
        if not Path(hook_info["path"]).is_absolute() and repo.tracked(root, hook_info["path"]):
            team.append(hook_info["path"])
        plan.commit = list(dict.fromkeys(team))

    now = _now()
    plan.manifest = {
        "schema": MANIFEST_SCHEMA,
        "version": __version__,
        "mode": mode,
        "os": sysinfo.os,
        "wsl": sysinfo.wsl,
        "adapters": adapters,
        "detected": detected,
        "agents": agents_info,
        "hook": hook_info,
        "merges": merges,
        "hooks": hook_list,
        "budget": usage,
        "pointers": pointers,
        "modules": {m.name: {"version": m.version, "sha256": m.digest, "source": pin.get("source"),
                             "scope": pin.get("scope", "project")} for m, pin in mods},
        "created": created,
        "exclude": entries,
        "excludeAddedNewline": exclude_newline,
        "files": new_files,
        "adopted": {rel: how for rel, how in adopted.items() if rel in new_files},
        "installedAt": old.get("installedAt", now),
        "updatedAt": now,
    }
    return plan


def _plan_lock(plan: Plan, root: Path, mode: str, created: dict, org_pin: dict | None,
               lock_modules: dict | None = None) -> None:
    """`adlc.lock.json`: w trybie zespołowym zawsze; w prywatnym, gdy trzeba przypiąć politykę z innego repo.
    Przypięcie polityki (`org`) jest aktualizowane albo usuwane, gdy `extends` nie wskazuje już źródła zdalnego."""
    path = root / LOCK
    try:
        current = read_json(path)
        project = read_json(root / CONFIG, {}) or {}
    except JsonError as e:
        raise LifecycleError(str(e)) from None
    lock = dict(current) if isinstance(current, dict) else dict(DEFAULT_LOCK)
    if org_pin is not None:
        lock["org"] = org_pin
    elif "org" in lock and not orgsource.is_remote(project.get("extends") if isinstance(project, dict) else None):
        del lock["org"]
    if lock_modules is not None:
        lock["modules"] = {k: {f: v for f, v in pin.items() if f != "scope"} for k, pin in sorted(lock_modules.items())}
    needed = mode == "shared" or "org" in lock or bool(lock.get("modules"))
    if current is None:
        if needed:
            plan.add("create", LOCK, data=dump_json(lock))
            created["lock"] = True
    elif lock != current:
        plan.add("lock", LOCK, "przypięcie polityki organizacji" if org_pin else "", data=dump_json(lock))


def _plan_hook(plan: Plan, root: Path, mode: str, prev: dict) -> dict:
    """Hook `pre-commit` ze skanem sekretów (moduł `hooks`). Zwraca opis do manifestu."""
    path = hooks.path(root)
    label = hooks.label(root, path)
    info = {"path": label, "created": False, "state": "installed"}
    rel = label if not Path(label).is_absolute() else None
    if rel and repo.tracked(root, rel) and mode != "shared":
        plan.notes.append(f"hook {label} jest w gicie, a tryb jest prywatny: nie zmieniam go. Dopisz do niego "
                          f"`{hooks.COMMAND}` (albo zainstaluj w trybie zespołowym).")
        info["state"] = "tracked"
        return info
    if _global_hooks(root, path):
        plan.notes.append(f"hooki są w katalogu wspólnym dla wielu repo ({label}, core.hooksPath): nie zmieniam go. "
                          f"Dopisz do jego pre-commit `{hooks.COMMAND}`.")
        info["state"] = "global"
        return info
    t = _read(path)
    if not t.exists:
        plan.add("hook", label, "skan sekretów (utworzony)", data=hooks.full_script().encode("utf-8"), path=path)
        info["created"] = True
        return info
    try:
        new = hooks.insert(t)
    except blocks.BlockError as e:
        raise LifecycleError(f"{label}: {e}") from None
    if new is None:
        plan.notes.append(f"hook {label} nie jest skryptem powłoki: nie zmieniam go. Dopisz do niego wywołanie "
                          f"`{hooks.COMMAND}` (kod wyjścia różny od 0 zatrzymuje commit).")
        info["state"] = "foreign"
        return info
    info["created"] = bool(prev.get("created")) and prev.get("path") == label
    if new != t.text:
        plan.add("hook", label, "skan sekretów", data=t.encode(new), path=path)
    return info


def _global_hooks(root: Path, path: Path) -> bool:
    """Katalog hooków poza repo i poza jego katalogiem gita (np. `core.hooksPath=~/.githooks`)."""
    real = path.parent.resolve()
    return not any(real == b or b in real.parents for b in (root.resolve(), repo.common_dir(root)))


def _plan_unhook(plan: Plan, root: Path, info: dict) -> None:
    if info.get("state") != "installed":
        return
    others = [p for p in repo.other_worktrees(root) if (p / MANIFEST).is_file()]
    if others:
        plan.notes.append(f"hook pre-commit zostaje: ck jest zainstalowany także w {', '.join(map(str, others))} "
                          "(worktree mają wspólne hooki)")
        return
    path = hooks.path(root)
    label = hooks.label(root, path)
    if label != info.get("path"):
        return                              # katalog hooków się zmienił; stary hook zostaje (ck info go nie widzi)
    t = _read(path)
    try:
        if blocks.span(t.text, EX_BEGIN, EX_END) is None:
            return
        new = hooks.remove(t)
    except blocks.BlockError as e:
        raise LifecycleError(f"{label}: {e}") from None
    if info.get("created") and new.strip() in ("", hooks.SHEBANG):
        plan.add("delete", label, "utworzony przez ck", path=path)
    else:
        plan.add("hook", label, "- skan sekretów", data=t.encode(new), path=path)


def exclude_markers(root: Path) -> tuple[str, str]:
    """Znaczniki bloku w `info/exclude`. Worktree dzielą ten plik, więc każdy dodatkowy worktree ma własny blok."""
    wt = repo.worktree_id(root)
    if wt is None:
        return EX_BEGIN, EX_END
    return f"# ck-adlc:begin worktree {wt} (zarządzane przez ck, nie edytuj)", f"# ck-adlc:end worktree {wt}"


def _plan_exclude(plan: Plan, root: Path, entries: list[str], added_newline: bool = False) -> bool:
    """Blok ck w `.git/info/exclude`. Zwraca, czy przy dopisaniu bloku plik dostał brakujący znak końca linii
    (manifest to pamięta, żeby `uninstall` oddał plik bajt w bajt)."""
    path = repo.exclude_path(root)
    t = _read(path)
    begin, end = exclude_markers(root)
    try:
        if entries:
            had = blocks.span(t.text, begin, end) is not None
            new, added = blocks.put(t.text, begin, end, "\n".join(entries), t.eol)
            added = added_newline if had else added
        else:
            new, added = blocks.drop(t.text, begin, end, added_newline, t.eol), False
    except blocks.BlockError as e:
        raise LifecycleError(f"{EXCLUDE_LABEL}: {e}") from None
    if new != t.text:
        plan.add("exclude", EXCLUDE_LABEL, data=t.encode(new), path=path)
    return added


def _plan_unblock(plan: Plan, root: Path, info: dict, rel: str) -> None:
    t = _read(root / rel)
    if blocks.span(t.text, MD_BEGIN, MD_END) is None:
        return
    committed = repo.head_text(root, rel)
    if committed is not None and MD_BEGIN in committed:
        plan.add("keep", rel, "blok jest w commicie zespołu; usuwa go commit, gdy zespół rezygnuje")
        return
    new = blocks.drop(t.text, MD_BEGIN, MD_END, info.get("addedNewline", False), t.eol)
    if info.get("created") and not new.strip() and not repo.tracked(root, rel):
        plan.add("delete", rel, "utworzony przez ck")
    else:
        plan.add("unblock", rel, data=t.encode(new))


def _plan_block(plan: Plan, root: Path, rel: str, body: str, prev: dict | None) -> dict:
    """Blok ck w pliku człowieka (wskaźnik do instrukcji). Zwraca opis do manifestu."""
    t = _read(root / rel)
    try:
        same = prev is not None and blocks.span(t.text, MD_BEGIN, MD_END) is not None
        new_text, added = blocks.put(t.text, MD_BEGIN, MD_END, body, t.eol)
    except blocks.BlockError as e:
        raise LifecycleError(f"{rel}: {e}") from None
    info = {"created": prev.get("created", False) if same else not t.exists,
            "addedNewline": prev.get("addedNewline", False) if same else added}
    if new_text != t.text:
        plan.add("block" if t.exists else "create", rel, data=t.encode(new_text))
    return info


def _eol_same(path: Path, data: bytes) -> bool:
    try:
        return path.read_bytes().replace(b"\r\n", b"\n") == data.replace(b"\r\n", b"\n")
    except OSError:
        return False


def _default_config(path: Path) -> bool:
    """Ustawienia projektu w postaci, w jakiej tworzy je ck (rozpoznanie bez manifestu)."""
    try:
        data = read_json(path)
    except JsonError:
        return False
    if not isinstance(data, dict):
        return False
    rest = {k: v for k, v in data.items() if k != "adapters"}
    return rest == DEFAULT_PROJECT and path.read_bytes() == dump_json(data)


def _only_block(root: Path, rel: str, text: str) -> bool:
    """Nieśledzony plik, w którym poza blokiem ck nie ma nic: utworzył go ck (rozpoznanie bez manifestu)."""
    try:
        span = blocks.span(text, MD_BEGIN, MD_END)
    except blocks.BlockError:
        return False
    return span is not None and not blocks.drop(text, MD_BEGIN, MD_END).strip() and not repo.tracked(root, rel)


def _plan_pointers(plan: Plan, root: Path, mode: str, adapters: list[str], target: str, old: dict,
                   recovering: bool = False) -> dict:
    prev: dict = old.get("pointers") or {}
    want, notes = tools.pointers(adapters, target, lambda r: repo.tracked(root, r), mode)
    plan.notes.extend(notes)
    out = {}
    for rel, body in want.items():
        if (root / rel).is_symlink():
            plan.notes.append(f"{rel} to link symboliczny ({os.readlink(root / rel)}); zostawiam go bez zmian")
            continue
        text = _read(root / rel).text
        outside = blocks.drop(text, MD_BEGIN, MD_END) if MD_BEGIN in text else text
        if f"@{target}" in outside or f"@./{target}" in outside:
            continue                         # człowiek już wskazał instrukcje; nie dublujemy
        info = _plan_block(plan, root, rel, body, prev.get(rel))
        if recovering and rel not in prev and _only_block(root, rel, text):
            info["created"] = True
        out[rel] = info
    for rel, info in prev.items():
        if rel not in out and (root / rel).is_file():
            try:
                _plan_unblock(plan, root, info, rel)
            except blocks.BlockError as e:
                raise LifecycleError(f"{rel}: {e}") from None
    return out


def _hook_notes(adapters: list[str], events: dict, old_hooks: list, new_hooks: list) -> list[str]:
    """Czego hooki modułów nie obejmą w danym narzędziu i kiedy narzędzie trzeba poprosić o ponowną zgodę."""
    notes = []
    pre = events.get("pre-tool")
    for a in adapters:
        missing = modhooks.missing_kinds(a, pre["kinds"]) if pre else []
        if missing:
            notes.append(f"{a}: hooki modułów przed użyciem narzędzia nie obejmą: {', '.join(missing)} "
                         "(narzędzie nie ma takiego zdarzenia; np. Codex czyta pliki przez powłokę)")
    sig = lambda hs: sorted((h.get("module"), h.get("event"), h.get("sha256")) for h in hs)  # noqa: E731
    if "codex" in adapters and events and sig(old_hooks) != sig(new_hooks):
        notes.append("codex: hooki modułów się zmieniły; zatwierdź je w Codex komendą /hooks, inaczej Codex ich "
                     "nie uruchomi")
    return notes


def _plan_merges(plan: Plan, root: Path, mode: str, adapters: list[str], old: dict, recovering: bool = False,
                 events: dict | None = None) -> dict:
    """Wpisy ck w plikach ustawień narzędzi (hooki guardów, kontekst Gemini): tylko nasze, reszta pliku zostaje."""
    prev: dict = old.get("merges") or {}
    out = {}
    for m in tools.merges(events):
        enabled = m.adapter in adapters
        state = dict(prev.get(m.rel) or {})
        if not enabled and not state:
            continue
        path = root / m.rel
        tracked = repo.tracked(root, m.rel)
        if enabled and tracked and mode != "shared" and not state:
            plan.notes.append(f"{m.rel} jest w gicie, a tryb jest prywatny: nie zmieniam go, więc guardy w {m.adapter} "
                              "nie są podpięte. Tryb zespołowy dopisze je do tego pliku (zmiana do commita).")
            continue
        try:
            current = read_json(path)
        except JsonError as e:
            plan.notes.append(f"{m.rel}: {e}; nie łączę ustawień {m.adapter} (popraw plik i uruchom ck update)")
            if state:
                out[m.rel] = state
            continue
        if current is not None and not isinstance(current, dict):
            plan.notes.append(f"{m.rel}: oczekiwany obiekt JSON; pomijam")
            continue
        base = m.strip(current or {}, state)
        before = state.get("before")              # bajty pliku sprzed pierwszego łączenia (latin-1)
        if enabled:
            if current is not None and not state and recovering and base != current:
                state["created"] = not base and not tracked     # wpisy ck bez zapisu stanu: plik po ck
                if base:
                    state["before"] = dump_json(base).decode("latin-1")
            elif current is not None and not state:
                state["before"] = path.read_bytes().decode("latin-1")
            state["created"] = bool(state.get("created")) or current is None
            new = m.apply(base, state)
            out[m.rel] = state
            data = dump_json(new)
        else:
            new = base
            data = dump_json(new)
            if isinstance(before, str):
                try:
                    if json.loads(before.encode("latin-1").decode("utf-8-sig")) == new:
                        data = before.encode("latin-1")   # format człowieka wraca bajt w bajt
                except ValueError:
                    pass
        if current is None:
            plan.add("create", m.rel, f"guardy {m.adapter}", data=data)
        elif new != current or (not enabled and path.read_bytes() != data):
            if not enabled and state.get("created") and not new and not tracked:
                plan.add("delete", m.rel, "utworzony przez ck")
            else:
                plan.add("merge", m.rel, m.adapter if enabled else f"- {m.adapter}", data=data)
    return out


# ---------------------------------------------------------------- blokada i sprawdzenie zapisu

LOCK_NAME = "ck-adlc.lock"
LOCK_STALE_S = 600


def _acquire(path: Path) -> bool:
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"{os.getpid()} {int(time.time())}\n")
    return True


@contextlib.contextmanager
def exclusive(root: Path):
    """Jedna komenda `ck` zmieniająca repo naraz. Blokada leży w katalogu gita (nie w drzewie roboczym), więc
    nie pojawia się w `git status`; blokada starsza niż 10 minut to ślad po przerwanym procesie. Leży we wspólnym
    katalogu gita, bo worktree dzielą `info/exclude` i hooki."""
    if not repo.git_works(root):
        raise LifecycleError("nie mogę uruchomić gita w tym repo (brak git w PATH?); bez niego ck nie wie, które pliki "
                             "są śledzone, więc nic nie zmieniam. Dodaj git do PATH i uruchom ponownie.")
    path = repo.common_dir(root) / LOCK_NAME
    held = False
    if path.parent.is_dir():
        held = _acquire(path)
        if not held:
            try:
                age = time.time() - path.stat().st_mtime
            except FileNotFoundError:
                age = LOCK_STALE_S + 1
            if age > LOCK_STALE_S:
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
                held = _acquire(path)
            if not held:
                raise LifecycleError(f"inna komenda ck zmienia to repo (blokada {path}, od {int(age)} s). "
                                     "Poczekaj na nią; jeśli żadna nie działa, usuń ten plik.")
    try:
        yield
    finally:
        if held:
            with contextlib.suppress(FileNotFoundError):
                path.unlink()


def _target(plan: Plan, step: Step) -> Path:
    return step.path if step.path is not None else plan.root / step.rel


def unwritable(plan: Plan) -> list[str]:
    """Cele planu, których nie da się zapisać (bez zmiany treści: plik otwierany do dopisania, w katalogu
    próbny plik tymczasowy). Wzór z `tf` `update.py` (`preflight`)."""
    targets = [(s.rel, _target(plan, s)) for s in plan.steps if s.op in CHANGES]
    if plan.manifest is not None:
        targets.append((MANIFEST, plan.root / MANIFEST))
    bad, probed = [], {}
    outside = {s.rel for s in plan.steps if s.op in CHANGES and s.path is None and not inside(plan.root, _target(plan, s))}
    for label, t in targets:
        if label in outside:
            bad.append(f"{label} (wychodzi poza repo przez link symboliczny)")
            continue
        if t.is_file():
            try:
                open(t, "ab").close()
            except OSError:
                if not _own_read_only(t):    # własny plik tylko do odczytu: write_bytes zdejmie atrybut
                    bad.append(label)
                    continue
        d = t if t.is_dir() else t.parent
        while not d.exists() and d != d.parent:
            d = d.parent
        if d not in probed:
            try:
                fd, tmp = tempfile.mkstemp(prefix=".ck-probe-", dir=d)
                os.close(fd)
                os.unlink(tmp)
                probed[d] = True
            except OSError:
                probed[d] = False
        if not probed[d] and label not in bad:
            bad.append(label)
    return bad


def _own_read_only(path: Path) -> bool:
    """Własny plik bez prawa zapisu (chmod 444, atrybut tylko do odczytu na Windows): ck może je przywrócić."""
    try:
        st = path.stat()
    except OSError:
        return False
    owner = os.name == "nt" or st.st_uid == os.getuid()
    return owner and not st.st_mode & stat.S_IWUSR


def preflight(plan: Plan, command: str) -> None:
    bad = unwritable(plan)
    if bad:
        raise LifecycleError(
            f"nie mogę zapisać: {', '.join(bad)}; nic nie zmieniłem.\n"
            "Jeśli komendę uruchomił agent, jego piaskownica blokuje te katalogi celowo. "
            f"Uruchom ją sam w terminalu: {command}")


# ---------------------------------------------------------------- wykonanie, kopia, rollback


def snapshot(root: Path, rels: list[str], label_version: str) -> Path:
    """Kopia podanych plików, manifestu i `.git/info/exclude` w `.ck-adlc/backup/<czas>-v<wersja>/`.
    Pliki dodane później przez plan dopisuje `record_added`, żeby rollback mógł je usunąć. Zostają 3 ostatnie."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = root / BACKUP_DIR
    dest, n = base / f"{stamp}-v{label_version}", 1
    while dest.exists():
        n += 1
        dest = base / f"{stamp}-v{label_version}-{n}"
    copied = []
    for rel in dict.fromkeys([*rels, MANIFEST]):
        if (root / rel).is_file():
            (dest / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, dest / "files" / rel)
            copied.append(rel)
    ex = repo.exclude_path(root)
    dest.mkdir(parents=True, exist_ok=True)
    write_json(dest / "backup.json", {
        "version": label_version, "createdNs": time.time_ns(), "files": copied, "added": {},
        # latin-1 odwzorowuje każdy bajt na znak i z powrotem: exclude wraca bajt w bajt
        "exclude": ex.read_bytes().decode("latin-1") if ex.is_file() else "",
        "manifestExisted": (root / MANIFEST).is_file(),
        "hook": _hook_copy(root),
    })
    for old in backups(root)[:-BACKUP_KEEP]:
        remove_tree(old)
    return dest


def _hook_copy(root: Path) -> dict:
    p = hooks.path(root)
    return {"path": str(p), "text": p.read_bytes().decode("latin-1") if p.is_file() else None}


def record_added(dest: Path, plan: Plan) -> None:
    meta = read_json(dest / "backup.json")
    meta["added"] = {s.rel: sha256(s.data) for s in plan.steps
                     if s.op in ("add", "create") and s.path is None and s.data is not None
                     and s.rel not in meta["files"]}
    # Stan po zmianie: rollback nie nadpisze pliku, który ktoś zmienił już po aktualizacji (bez --force).
    meta["written"] = {rel: file_sha(plan.root / rel) for rel in meta["files"] if rel != MANIFEST}
    write_json(dest / "backup.json", meta)


def backups(root: Path) -> list[Path]:
    base = root / BACKUP_DIR
    if not base.is_dir():
        return []
    found = []
    for d in base.iterdir():
        if not d.is_dir():
            continue                       # zabłąkany plik w katalogu kopii
        try:
            meta = read_json(d / "backup.json")
        except (JsonError, OSError):
            continue
        if isinstance(meta, dict):
            found.append((meta.get("createdNs", 0), d.name, d))
    return [d for _ns, _name, d in sorted(found)]


def execute(plan: Plan) -> None:
    root = plan.root
    for s in plan.steps:
        target = _target(plan, s)
        if s.op in WRITES and s.data is not None:
            write_bytes(target, s.data)
            if s.op == "hook":
                mode = target.stat().st_mode
                os.chmod(target, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        elif s.op in ("remove", "delete"):
            if target.is_file():
                if _own_read_only(target):
                    os.chmod(target, target.stat().st_mode | stat.S_IWUSR)   # Windows nie usuwa plików tylko do odczytu
                target.unlink()
                if s.path is None:              # katalogi poza drzewem (np. .git/hooks) zostają
                    prune_empty(root, target.parent)
        elif s.op == "purge":
            _purge(target, keep=s.note == KEEP_ME)
    if plan.manifest is not None:
        write_json(root / MANIFEST, plan.manifest)


def _purge(ck_dir: Path, keep: bool) -> None:
    if not ck_dir.is_dir():
        return
    for child in ck_dir.iterdir():
        if keep and child.name in ("me.json", "me.lock.json"):
            continue
        if child.is_dir():
            remove_tree(child)
        else:
            child.unlink()
    if not keep:
        with contextlib.suppress(OSError):
            ck_dir.rmdir()


def rollback(root: Path, force: bool = False) -> list[str]:
    """Przywraca stan z ostatniej kopii i ją zużywa (kolejny rollback sięga do wcześniejszej). Pliki zmienione po
    aktualizacji zostają (z --force wracają do kopii)."""
    copies = backups(root)
    if not copies:
        raise LifecycleError(f"brak kopii w {BACKUP_DIR}; nie ma do czego wrócić")
    src = copies[-1]
    damaged = sorted(d.name for d in (root / BACKUP_DIR).iterdir()
                     if d.is_dir() and BACKUP_NAME.match(d.name) and d.name > src.name and d not in copies)
    if damaged:
        raise LifecycleError(f"ostatnia kopia {damaged[-1]} jest uszkodzona (brak albo zły backup.json); nic nie "
                             f"zmieniłem. Przenieś ją poza {BACKUP_DIR}, żeby wrócić do wcześniejszej ({src.name}).")
    meta = read_json(src / "backup.json")
    missing = [rel for rel in meta.get("files", []) if not (src / "files" / rel).is_file()]
    if missing:
        raise LifecycleError(f"kopia {src.name} jest niepełna (brak np. {missing[0]}); nic nie zmieniłem. "
                             f"Przenieś ją poza {BACKUP_DIR}, żeby wrócić do wcześniejszej.")
    done, left = [], []
    for rel, h in (meta.get("added") or {}).items():
        p = root / rel
        if p.is_file() and file_sha(p) == h:
            p.unlink()
            prune_empty(root, p.parent)
            done.append(f"- {rel}")
        elif p.is_file():
            left.append(rel)
    written = meta.get("written") or {}
    for rel in meta.get("files", []):
        cur = file_sha(root / rel)
        if not force and rel in written and cur is not None and cur != written[rel]:
            left.append(rel)
            continue
        write_bytes(root / rel, (src / "files" / rel).read_bytes())
        done.append(f"~ {rel}")
    if meta.get("exclude") is not None:
        write_bytes(repo.exclude_path(root), meta["exclude"].encode("latin-1"))
        done.append(f"~ {EXCLUDE_LABEL}")
    hook = meta.get("hook")
    if isinstance(hook, dict) and hook.get("path"):
        hp = Path(hook["path"])
        if hook.get("text") is None:
            if hp.is_file():
                hp.unlink()
                done.append(f"- {hooks.label(root, hp)}")
        elif hp.parent.is_dir():
            write_bytes(hp, hook["text"].encode("latin-1"))
            done.append(f"~ {hooks.label(root, hp)}")
    if not meta.get("manifestExisted") and (root / MANIFEST).is_file():
        (root / MANIFEST).unlink()
    remove_tree(src)
    restored = [rel for rel in meta.get("files", []) if rel not in left]
    earlier = backups(root)
    if earlier and restored:            # zapis rollbacku to zapis ck: kolejny rollback może go cofnąć
        prev = read_json(earlier[-1] / "backup.json")
        if isinstance(prev.get("written"), dict):
            prev["written"].update({rel: file_sha(root / rel) for rel in restored if rel in prev["written"]})
            write_json(earlier[-1] / "backup.json", prev)
    if left:
        done.append("zostawione (zmienione po aktualizacji; --force przywróci kopię): " + ", ".join(left))
    return done


# ---------------------------------------------------------------- komendy


@dataclass
class Result:
    plan: Plan
    backup: Path | None = None
    notes: list[str] = field(default_factory=list)
    done: bool = False


def load_modules(root: Path, resolved: config.Resolved | None = None, lock: dict | None = None,
                 me_lock: dict | None = None, fetch: bool = True) -> tuple[list[tuple[modules.Module, dict]], list[str]]:
    """Moduły włączone w ustawieniach, z treścią według przypięć. Błąd modułu zatrzymuje całą operację
    (LifecycleError), żeby `update` nie usunął plików modułu, którego akurat nie da się pobrać."""
    try:
        resolved = resolved or config.load(root)
        if lock is None:
            lock = read_json(root / LOCK, {}) or {}
    except JsonError as e:
        raise LifecycleError(str(e)) from None
    pins, missing = modules.wanted(root, resolved, lock if isinstance(lock, dict) else {}, me_lock)
    required = resolved.value("modules.required") or []
    notes = [f"moduł {n} jest wymagany (modules.required), ale nie ma przypięcia źródła; dodaj go: ck module add "
             f"<źródło> (źródła: ck module available)" if n in required else
             f"moduł {n} jest włączony w ustawieniach, ale nie ma przypięcia źródła; "
             f"ck module add <źródło> albo usuń go z modules.enabled" for n in missing]
    out: list[tuple[modules.Module, dict]] = []
    entry = resolved.entries.get("modules.sources")
    for name, pin in sorted(pins.items()):
        try:
            src = modules.source_of_pin(pin, root)
            if not modules.allowed(src, entry):
                raise modules.ModuleError(f"{name}: źródło {pin.get('source')} jest poza modules.sources "
                                          f"({', '.join(entry.value)}); usuń moduł albo zmień źródło")
            out.append((modules.load(root, name, pin, fetch=fetch), pin))
        except modules.ModuleError as e:
            raise LifecycleError(str(e)) from None
    core = {rel.split("/")[2] for rel in generated_files()}
    errors = modules.collisions([m for m, _ in out], core)
    if errors:
        raise LifecycleError("moduły w konflikcie:\n" + "\n".join(f"  - {e}" for e in errors))
    return out, notes


def _guard_org(root: Path, detach: bool) -> None:
    """Odłączenie polityki z repo organizacji tylko jawnie (`--detach-org`); zmiana i tak idzie do review."""
    try:
        project = read_json(root / CONFIG, {}) or {}
        lock = read_json(root / LOCK, {}) or {}
    except JsonError:
        return                               # uszkodzony plik zgłosi plan
    why = orgsource.detached(project.get("extends") if isinstance(project, dict) else None,
                             lock if isinstance(lock, dict) else {})
    if why and not detach:
        raise LifecycleError(why)


def run_install(root: Path, *, mode: str, adapters: list[str], detected: list[str], sysinfo: SystemInfo,
                force: bool, dry: bool, command: str = "ck install", detach_org: bool = False) -> Result:
    with exclusive(root):
        old = read_manifest(root)
        _guard_org(root, detach_org)
        org = orgsource.resolve_for(root, refresh=False)
        mods, mod_notes = load_modules(root)
        plan = plan_apply(root, mode=mode, adapters=adapters, detected=detected, sysinfo=sysinfo, old=old,
                          force=force, org_pin=org.pin, mods=mods)
        plan.notes += mod_notes
        if dry:
            return Result(plan, notes=org.notes)
        preflight(plan, command)
        saved = None
        rels = [s.rel for s in plan.steps if s.op in BACKUP_TRIGGERS and s.path is None]
        if rels or any(s.op == "hook" and s.path is not None and s.path.exists() for s in plan.steps):
            saved = snapshot(root, rels, (old or {}).get("version", __version__))
        execute(plan)
        if saved:
            record_added(saved, plan)
        return Result(plan, saved, org.notes, done=True)


def run_update(root: Path, *, force: bool, dry: bool, sysinfo: SystemInfo, detected: list[str],
               command: str = "ck update", detach_org: bool = False) -> Result:
    """Kolejność: plan (sprawdza repo, nic nie zmienia) → sprawdzenie zapisu → kopia → migracje → plan po
    migracjach → wykonanie. Dzięki temu błąd w repo zatrzymuje wszystko, a rollback cofa też migracje."""
    with exclusive(root):
        old = read_manifest(root)
        if old is None:
            raise LifecycleError("ck-adlc nie jest zainstalowany w tym repo; najpierw ck install")
        _guard_org(root, detach_org)
        org = orgsource.resolve_for(root, refresh=True)
        mods, mod_notes = load_modules(root)
        kw = dict(mode=old.get("mode", "private"), adapters=old.get("adapters") or ["claude"],
                  detected=detected, sysinfo=sysinfo, force=force, org_pin=org.pin, mods=mods)
        plan = plan_apply(root, old=old, **kw)
        plan.notes += mod_notes
        from_v = old.get("version", "0.0.0")
        if dry:
            notes = [f"migracja {v}: {d} (--dry-run: nie uruchomiona)"
                     for v, d, _fn in migrations.pending(from_v, __version__)]
            return Result(plan, notes=org.notes + notes)
        preflight(plan, command)
        rels = sorted(set(old.get("files") or {}) | {AGENTS, CONFIG, LOCK, config.ME_FILE, modules.ME_LOCK}
                      | {m.rel for m in tools.merges()} | set(tools.POINTER_FILES))
        saved = snapshot(root, rels, from_v)
        notes = migrations.run(root, from_v, __version__, False)
        mig = bool(notes)
        notes = org.notes + notes
        if mig:
            plan = plan_apply(root, old=read_manifest(root) or old, **kw)
            preflight(plan, command)
        execute(plan)
        if not plan.changes and not mig and from_v == __version__:
            remove_tree(saved)              # nic się nie zmieniło: pusta kopia wypchnęłaby starsze, użyteczne
            saved = None
        else:
            record_added(saved, plan)
        return Result(plan, saved, notes, True)


SCOPES = {"project": config.PROJECT, "me": config.PERSON_REPO}


def run_modules(root: Path, changes: list[tuple[str, str, dict | None]], *, dry: bool, sysinfo: SystemInfo,
                command: str = "ck module") -> Result:
    """Włączenie, zmiana przypięcia albo wyłączenie modułów: `changes` to (zakres `project`|`me`, nazwa,
    przypięcie albo None = usuń). Ustawienia, przypięcia i pliki zmieniają się jednym planem z kopią."""
    with exclusive(root):
        old = read_manifest(root)
        if old is None:
            raise LifecycleError("ck-adlc nie jest zainstalowany w tym repo; najpierw ck install")
        _guard_org(root, False)
        try:
            project = read_json(root / CONFIG, {}) or {}
            lock = read_json(root / LOCK, {}) or {}
            me = read_json(root / config.ME_FILE, {}) or {}
        except JsonError as e:
            raise LifecycleError(str(e)) from None
        me_lock = modules.read_me_lock(root)
        lock = dict(lock) if isinstance(lock, dict) else dict(DEFAULT_LOCK)
        lock_mods = dict(lock.get("modules") or {})
        me_mods = dict(me_lock.get("modules") or {})
        data = {"project": project, "me": me}
        pins = {"project": lock_mods, "me": me_mods}
        touched: set[str] = set()
        for scope, name, pin in changes:
            enabled = config.get_path(data[scope], "modules.enabled")
            enabled = list(enabled) if isinstance(enabled, list) else []
            if pin is None:
                enabled = [x for x in enabled if x != name]
                pins[scope].pop(name, None)
            else:
                if name not in enabled:
                    enabled.append(name)
                pins[scope][name] = {k: v for k, v in pin.items() if k != "scope"}
            config.set_path(data[scope], "modules.enabled", enabled)
            touched.add(scope)
        resolved = None
        try:
            for scope in sorted(touched):
                resolved = config.trial(root, SCOPES[scope], "modules.enabled",
                                        config.get_path(data[scope], "modules.enabled"))
            if len(touched) > 1:
                resolved = None          # dwie warstwy naraz: końcowy stan liczymy po zapisie obu (niżej)
        except config.ConfigError as e:
            raise LifecycleError(f"ustawienia nie przyjmą tej zmiany: {e}") from None
        if resolved is None:
            layers, issues, org_info = config.load_layers(root)
            for lay in layers:
                if lay.name == config.PROJECT and "project" in touched:
                    lay.data = data["project"]
                if lay.name == config.PERSON_REPO and "me" in touched:
                    lay.data = data["me"]
            resolved = config.resolve(layers, issues=issues, org=org_info)
        removed = [n for _s, n, p in changes if p is None]
        still, _missing = modules.wanted(root, resolved, {"modules": lock_mods}, {"modules": me_mods})
        for n in removed:
            if n in (resolved.value("modules.required") or []):
                raise LifecycleError(f"{n} jest wymagany (modules.required w ustawieniach projektu albo organizacji); "
                                     "nie da się go wyłączyć")
            layer = next((lay for lay, names in modules.enabled_by_layer(resolved).items() if n in names), None)
            if layer:
                raise LifecycleError(f"{n} jest nadal włączony w warstwie {layer}; usuń go tam "
                                     f"(ck module remove {n} {'--me' if layer != config.PROJECT else '--project'})")
            if n in still:
                raise LifecycleError(f"{n} nadal ma przypięcie i jest włączony")
        mods, mod_notes = load_modules(root, resolved, {"modules": lock_mods}, {"modules": me_mods})
        org = orgsource.resolve_for(root, refresh=False)
        settings = {}
        if "project" in touched:
            settings[CONFIG] = dump_json(data["project"])
        if "me" in touched:
            settings[config.ME_FILE] = dump_json(data["me"])
        plan = plan_apply(root, mode=old.get("mode", "private"), adapters=old.get("adapters") or ["claude"],
                          detected=old.get("detected") or [], sysinfo=sysinfo, old=old, org_pin=org.pin,
                          mods=mods, lock_modules=lock_mods if "project" in touched else None,
                          me_lock={**me_lock, "modules": me_mods} if "me" in touched else None, settings=settings)
        plan.notes += mod_notes
        grew = [o for o in plan.budget if o.used > int((old.get("budget") or {}).get(o.adapter) or 0)]
        if grew and any(p is not None for _s, _n, p in changes):
            raise LifecycleError("zmiana przekracza budżet listy skilli:\n" + "\n".join(f"  - {o.text()}" for o in grew))
        if dry:
            return Result(plan, notes=org.notes)
        preflight(plan, command)
        rels = sorted({s.rel for s in plan.steps if s.op in BACKUP_TRIGGERS and s.path is None}
                      | {CONFIG, LOCK, config.ME_FILE, modules.ME_LOCK})
        saved = snapshot(root, rels, old.get("version", __version__))
        execute(plan)
        record_added(saved, plan)
        return Result(plan, saved, org.notes, True)


def run_rollback(root: Path, force: bool = False) -> list[str]:
    with exclusive(root):
        return rollback(root, force)


def run_uninstall(root: Path, *, keep_config: bool, dry: bool, command: str = "ck uninstall") -> Result:
    with exclusive(root):
        old = read_manifest(root)
        if old is None:
            raise LifecycleError("ck-adlc nie jest zainstalowany w tym repo (brak .ck-adlc/manifest.json)")
        plan = plan_uninstall(root, old, keep_config)
        if dry:
            return Result(plan)
        preflight(plan, command)
        execute(plan)
        return Result(plan, done=True)


# ---------------------------------------------------------------- odinstalowanie


def plan_uninstall(root: Path, old: dict, keep_config: bool) -> Plan:
    plan = Plan(root)
    adopted: dict = old.get("adopted") or {}
    for rel, h in sorted((old.get("files") or {}).items()):
        if rel.startswith(CK_DIR + "/"):
            continue                       # znika razem z katalogiem .ck-adlc
        cur = file_sha(root / rel)
        if cur is None:
            continue
        how = adopted.get(rel)
        original = root / ORIGINALS / rel
        if cur != h:
            plan.add("keep", rel, "zmieniony ręcznie; usuń sam, jeśli niepotrzebny")
        elif how == "forced" and original.is_file():
            plan.add("update", rel, "przywrócony oryginał sprzed --force", data=original.read_bytes())
        elif how:
            plan.add("keep", rel, "był w repo przed instalacją")
        else:
            plan.add("remove", rel)
    _plan_unhook(plan, root, old.get("hook") or {})
    _plan_merges(plan, root, old.get("mode", "private"), [], old)
    _plan_pointers(plan, root, old.get("mode", "private"), [], AGENTS, old)
    agents = old.get("agents") or {}
    if agents.get("path") == AGENTS and (root / AGENTS).is_file():
        try:
            _plan_unblock(plan, root, agents, AGENTS)
        except blocks.BlockError as e:
            raise LifecycleError(f"{AGENTS}: {e}") from None
    created = old.get("created") or {}
    kept_entries = []
    for key, rel in (("config", CONFIG), ("lock", LOCK)):
        mine = created.get(key)
        if not mine or not (root / rel).exists():
            continue                       # nie nasz plik: zostaje, a po zdjęciu exclude jest widoczny jak przedtem
        if repo.tracked(root, rel):
            plan.add("keep", rel, "jest w gicie (ustawienia zespołu)")
        elif keep_config:
            plan.add("keep", rel, "--keep-config")
            kept_entries.append("/" + rel)
        elif key == "lock" or file_sha(root / rel) == mine:
            plan.add("delete", rel, "utworzony przez ck" + (", bez zmian" if key == "config" else ""))
        else:
            plan.add("keep", rel, "zmieniony od instalacji (ustawienia projektu); usuń sam, jeśli niepotrzebny")
    if keep_config:
        for rel in (modules.ME_LOCK, config.ME_FILE):
            if (root / rel).is_file():
                kept_entries.insert(0, "/" + rel)
    _plan_exclude(plan, root, kept_entries, bool(old.get("excludeAddedNewline")))
    if (root / CK_DIR).exists():
        plan.add("purge", CK_DIR + "/", KEEP_ME if keep_config else "")
    return plan
