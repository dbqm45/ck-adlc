"""Cykl życia harnessu w repo: `ck install`, `ck update`, `ck uninstall` (plan, sekcje 4.1–4.4 i 6).

Przeniesione z `tf` (`core/factory/install.py`, `update.py`, `uninstall.py`): bloki między znacznikami, wpisy
w `.git/info/exclude`, manifest z sumami SHA-256, pliki zmienione ręcznie nie są nadpisywane, kopia przed zmianą
(3 ostatnie) i rollback. Bez założeń o Claude Code: cel to neutralne `.agents/skills/` i `AGENTS.md`.

Każda komenda najpierw liczy plan (`Plan`), potem go wypisuje, a dopiero potem wykonuje; `--dry-run` kończy się
po wypisaniu.
"""

from __future__ import annotations

import datetime
import shutil
import time
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Callable

from ck import __version__, blocks, config, migrations, repo
from ck.blocks import EX_BEGIN, EX_END, MD_BEGIN, MD_END
from ck.fsutil import (JsonError, dump_json, file_sha, prune_empty, read_json, read_text, remove_tree, sha256,
                       text_bytes, write_bytes, write_json)
from ck.system import SystemInfo

CK_DIR = ".ck-adlc"
MANIFEST = ".ck-adlc/manifest.json"
BACKUP_DIR = ".ck-adlc/backup"
BACKUP_KEEP = 3
AGENTS = "AGENTS.md"
LOCAL_AGENTS = ".ck-adlc/AGENTS.md"
CONFIG = config.PROJECT_FILE
LOCK = "adlc.lock.json"
ADAPTERS = ("claude", "codex", "gemini", "copilot")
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
}
WRITES = ("add", "update", "force", "block", "unblock", "create", "exclude")
# Kroki, które zmieniają albo usuwają istniejący plik: ich cel trafia do kopii.
DESTRUCTIVE = ("update", "force", "remove", "block", "unblock", "delete", "exclude")
# Kroki, które w `install` wymuszają kopię (zmiana pliku człowieka albo pliku z poprzedniej instalacji).
BACKUP_TRIGGERS = ("update", "force", "remove", "block", "unblock", "delete")
KEEP_ME = "zostaje me.json (--keep-config)"


@dataclass
class Plan:
    root: Path
    steps: list[Step] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    manifest: dict | None = None

    def add(self, op: str, rel: str, note: str = "", data: bytes | None = None, path: Path | None = None) -> None:
        self.steps.append(Step(op, rel, note, data, path))

    @property
    def conflicts(self) -> list[Step]:
        return [s for s in self.steps if s.op == "conflict"]

    def lines(self) -> list[str]:
        out = [f"  {LABELS[s.op]:<20} {s.rel}" + (f"  ({s.note})" if s.note else "") for s in self.steps]
        return out or ["  bez zmian"]


def read_manifest(root: Path) -> dict | None:
    try:
        data = read_json(root / MANIFEST)
    except JsonError as e:
        raise LifecycleError(f"{e}\nUsuń albo popraw manifest i uruchom ck install ponownie.") from None
    if data is not None and not isinstance(data, dict):
        raise LifecycleError(f"{root / MANIFEST}: oczekiwany obiekt JSON")
    return data


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def _top_dir(rel: str) -> str:
    """Wpis exclude dla pliku: katalog skilla (`.agents/skills/ck-x/`) albo sam plik."""
    parts = rel.split("/")
    return "/" + "/".join(parts[:3]) + "/" if rel.startswith(".agents/skills/") and len(parts) > 3 else "/" + rel


def plan_apply(root: Path, *, mode: str, adapters: list[str], detected: list[str], sysinfo: SystemInfo,
               old: dict | None, force: bool = False) -> Plan:
    """Plan doprowadzenia repo do stanu bieżącej wersji `ck` (wspólny dla `install` i `update`)."""
    plan = Plan(root)
    old = old or {}
    old_files: dict[str, str] = old.get("files") or {}
    prev_agents: dict = old.get("agents") or {}
    created: dict = dict(old.get("created") or {})

    agents_tracked = repo.tracked(root, AGENTS)
    target = LOCAL_AGENTS if mode == "private" and agents_tracked else AGENTS
    if target == LOCAL_AGENTS and prev_agents.get("path") != LOCAL_AGENTS:
        plan.notes.append("AGENTS.md jest w gicie, a tryb jest prywatny: blok harnessu trafia do "
                          f"{LOCAL_AGENTS} (adaptery w Fazie 3 podłączą go do narzędzi).")

    files = generated_files()
    if target == LOCAL_AGENTS:
        files[LOCAL_AGENTS] = blocks.make(MD_BEGIN, MD_END, agents_block()).encode("utf-8")

    new_files: dict[str, str] = {}
    for rel, data in sorted(files.items()):
        cur, want = file_sha(root / rel), sha256(data)
        if cur == want:
            new_files[rel] = want
        elif cur is None:
            plan.add("add", rel, data=data)
            new_files[rel] = want
        elif old_files.get(rel) == cur:
            plan.add("update", rel, data=data)
            new_files[rel] = want
        elif force:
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
    p = root / AGENTS
    try:
        text, crlf = read_text(p)
        if target == AGENTS:
            same = prev_agents.get("path") == AGENTS and blocks.span(text, MD_BEGIN, MD_END) is not None
            new_text, added = blocks.put(text, MD_BEGIN, MD_END, agents_block())
            agents_info["created"] = prev_agents.get("created", False) if same else not p.exists()
            agents_info["addedNewline"] = prev_agents.get("addedNewline", False) if same else added
            if new_text != text:
                plan.add("block" if p.exists() else "create", AGENTS, data=text_bytes(new_text, crlf))
        elif prev_agents.get("path") == AGENTS and blocks.span(text, MD_BEGIN, MD_END):
            _plan_unblock(plan, root, prev_agents)
    except blocks.BlockError as e:
        raise LifecycleError(f"{AGENTS}: {e}") from None

    # Ustawienia projektu i lock.
    if not (root / CONFIG).exists():
        plan.add("create", CONFIG, data=dump_json(DEFAULT_PROJECT))
        created["config"] = True
    if mode == "shared" and not (root / LOCK).exists():
        plan.add("create", LOCK, data=dump_json(DEFAULT_LOCK))
        created["lock"] = True
    if mode == "private":
        for key, rel in (("config", CONFIG), ("lock", LOCK)):
            if repo.tracked(root, rel):
                plan.notes.append(f"{rel} jest w gicie; tryb prywatny go nie ukryje. Żeby wycofać go z repo: "
                                  f"git rm --cached {rel} (to decyzja zespołu).")

    # Wpisy w .git/info/exclude.
    entries = ["/" + CK_DIR + "/"]
    entries += sorted({_top_dir(rel) for rel in new_files if not rel.startswith(CK_DIR + "/")})
    if mode == "private":
        if target == AGENTS and agents_info["created"]:
            entries.append("/" + AGENTS)
        for key, rel in (("config", CONFIG), ("lock", LOCK)):
            if created.get(key) and not repo.tracked(root, rel):
                entries.append("/" + rel)
    _plan_exclude(plan, root, entries)

    if old.get("os") and old["os"] != sysinfo.os:
        plan.notes.append(f"System zmieniony: {old['os']} → {sysinfo.os}; pliki lokalne przegenerowane.")
    if old.get("mode") and old["mode"] != mode:
        plan.notes.append(f"Tryb zmieniony: {MODE_TEXT[old['mode']][0]} → {MODE_TEXT[mode][0]}.")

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
        "created": created,
        "exclude": entries,
        "files": new_files,
        "installedAt": old.get("installedAt", now),
        "updatedAt": now,
    }
    return plan


def _plan_exclude(plan: Plan, root: Path, entries: list[str]) -> None:
    path = repo.exclude_path(root)
    try:
        text, crlf = read_text(path)
        new = blocks.put(text, EX_BEGIN, EX_END, "\n".join(entries))[0] if entries else \
            blocks.drop(text, EX_BEGIN, EX_END)
    except blocks.BlockError as e:
        raise LifecycleError(f"{EXCLUDE_LABEL}: {e}") from None
    if new != text:
        plan.add("exclude", EXCLUDE_LABEL, data=text_bytes(new, crlf), path=path)


def _plan_unblock(plan: Plan, root: Path, info: dict) -> None:
    p = root / AGENTS
    text, crlf = read_text(p)
    if blocks.span(text, MD_BEGIN, MD_END) is None:
        return
    committed = repo.head_text(root, AGENTS)
    if committed is not None and MD_BEGIN in committed:
        plan.add("keep", AGENTS, "blok jest w commicie zespołu; usuwa go commit, gdy zespół rezygnuje")
        return
    new = blocks.drop(text, MD_BEGIN, MD_END, info.get("addedNewline", False))
    if info.get("created") and not new.strip() and not repo.tracked(root, AGENTS):
        plan.add("delete", AGENTS, "utworzony przez ck")
    else:
        plan.add("unblock", AGENTS, data=text_bytes(new, crlf))


# ---------------------------------------------------------------- wykonanie, kopia, rollback


def _target(plan: Plan, step: Step) -> Path:
    return step.path if step.path is not None else plan.root / step.rel


def backup(plan: Plan, label_version: str) -> Path:
    """Kopia wszystkiego, co plan zmienia albo usuwa, oraz manifestu; `backup.json` opisuje, jak ją cofnąć."""
    root = plan.root
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = root / BACKUP_DIR
    dest, n = base / f"{stamp}-v{label_version}", 1
    while dest.exists():
        n += 1
        dest = base / f"{stamp}-v{label_version}-{n}"
    copied, exclude_text, added = [], None, {}
    for s in plan.steps:
        target = _target(plan, s)
        if s.op == "exclude":
            exclude_text = target.read_bytes().decode("utf-8") if target.exists() else ""
        elif s.op in DESTRUCTIVE and target.is_file():
            copied.append(s.rel)
        elif s.op in ("add", "create") and s.data is not None:
            added[s.rel] = sha256(s.data)
    if (root / MANIFEST).is_file():
        copied.append(MANIFEST)
    for rel in dict.fromkeys(copied):
        (dest / "files" / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, dest / "files" / rel)
    dest.mkdir(parents=True, exist_ok=True)
    write_json(dest / "backup.json", {
        "version": label_version, "createdNs": time.time_ns(), "files": list(dict.fromkeys(copied)),
        "added": added, "exclude": exclude_text, "manifestExisted": (root / MANIFEST).is_file(),
    })
    for old in backups(root)[:-BACKUP_KEEP]:
        remove_tree(old)
    return dest


def backups(root: Path) -> list[Path]:
    base = root / BACKUP_DIR
    if not base.is_dir():
        return []
    found = []
    for d in base.iterdir():
        try:
            meta = read_json(d / "backup.json")
        except JsonError:
            continue
        if isinstance(meta, dict):
            found.append((meta.get("createdNs", 0), d.name, d))
    return [d for _ns, _name, d in sorted(found)]


def execute(plan: Plan, *, backup_when: tuple[str, ...] = (), backup_version: str | None = None) -> Path | None:
    """Wykonuje plan. Kopia powstaje, gdy któryś krok ma operację z `backup_when`."""
    root = plan.root
    saved = None
    if any(s.op in backup_when for s in plan.steps):
        saved = backup(plan, backup_version or (plan.manifest or {}).get("version", __version__))
    for s in plan.steps:
        target = _target(plan, s)
        if s.op in WRITES and s.data is not None:
            write_bytes(target, s.data)
        elif s.op in ("remove", "delete"):
            if target.is_file():
                target.unlink()
                prune_empty(root, target.parent)
        elif s.op == "purge":
            _purge(target, keep=s.note == KEEP_ME)
    if plan.manifest is not None:
        write_json(root / MANIFEST, plan.manifest)
    return saved


def _purge(ck_dir: Path, keep: bool) -> None:
    if not ck_dir.is_dir():
        return
    for child in ck_dir.iterdir():
        if keep and child.name == "me.json":
            continue
        if child.is_dir():
            remove_tree(child)
        else:
            child.unlink()
    if not keep:
        try:
            ck_dir.rmdir()
        except OSError:
            pass


def rollback(root: Path) -> list[str]:
    """Przywraca stan z ostatniej kopii i ją zużywa (kolejny rollback sięga do wcześniejszej)."""
    copies = backups(root)
    if not copies:
        raise LifecycleError(f"brak kopii w {BACKUP_DIR}; nie ma do czego wrócić")
    src = copies[-1]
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
    for rel in meta.get("files", []):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "files" / rel, root / rel)
        done.append(f"~ {rel}")
    if meta.get("exclude") is not None:
        write_bytes(repo.exclude_path(root), meta["exclude"].encode("utf-8"))
        done.append(f"~ {EXCLUDE_LABEL}")
    if not meta.get("manifestExisted") and (root / MANIFEST).is_file():
        (root / MANIFEST).unlink()
    remove_tree(src)
    if left:
        done.append("zostawione (zmienione po aktualizacji): " + ", ".join(left))
    return done


# ---------------------------------------------------------------- odinstalowanie


def plan_uninstall(root: Path, old: dict, keep_config: bool) -> Plan:
    plan = Plan(root)
    for rel, h in sorted((old.get("files") or {}).items()):
        if rel.startswith(CK_DIR + "/"):
            continue                       # znika razem z katalogiem .ck-adlc
        cur = file_sha(root / rel)
        if cur is None:
            continue
        if cur == h:
            plan.add("remove", rel)
        else:
            plan.add("keep", rel, "zmieniony ręcznie; usuń sam, jeśli niepotrzebny")
    agents = old.get("agents") or {}
    if agents.get("path") == AGENTS and (root / AGENTS).is_file():
        try:
            _plan_unblock(plan, root, agents)
        except blocks.BlockError as e:
            raise LifecycleError(f"{AGENTS}: {e}") from None
    created = old.get("created") or {}
    kept_entries = []
    for key, rel in (("config", CONFIG), ("lock", LOCK)):
        if not created.get(key) or not (root / rel).exists():
            continue
        if repo.tracked(root, rel):
            plan.add("keep", rel, "jest w gicie (ustawienia zespołu)")
        elif keep_config:
            plan.add("keep", rel, "--keep-config")
            kept_entries.append("/" + rel)
        else:
            plan.add("delete", rel, "utworzony przez ck")
    if keep_config and (root / config.ME_FILE).is_file():
        kept_entries.insert(0, "/" + config.ME_FILE)
    _plan_exclude(plan, root, kept_entries)
    if (root / CK_DIR).exists():
        plan.add("purge", CK_DIR + "/", KEEP_ME if keep_config else "")
    return plan
