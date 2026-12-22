"""Moduły (plan, sekcje 4.6, 8, 9; ADR-0003, ADR-0008): źródło, pobranie, sprawdzenie i przypięcie.

Moduł to katalog z `ck-module.json`. Źródła:

- `github:<właściciel>/<repo>/<katalog>@<wersja>`: katalog w repo git (wspólne repo modułów albo osobne repo,
  wtedy katalog to `.`), np. `github:dbqm45/ck-adlc-modules/module-hello@module-hello/v0.1.0`;
- ścieżka lokalna (`./module-hello`): do pracy nad modułem; projekt przyjmuje tylko ścieżkę w repo.

Przypięcie (`adlc.lock.json` dla projektu, `.ck-adlc/me.lock.json` dla osoby): źródło, wersja, commit i suma
treści. Treść leży w `~/.ck-adlc/cache/modules/<suma>.json`; `ck install` na świeżym klonie pobiera ją według
przypięcia, więc zespół dostaje dokładnie te same pliki. Rdzeń nie wykonuje niczego z modułu: kopiuje pliki,
generuje skille i komendy, sprawdza.
"""

from __future__ import annotations

import base64
import fnmatch
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from ck import __version__, config, formats, migrations, orgsource
from ck.fsutil import JsonError, read_json, sha256, write_bytes

MANIFEST = "ck-module.json"
ME_LOCK = ".ck-adlc/me.lock.json"
NAME_RE = re.compile(r"^module-[a-z0-9]+(?:-[a-z0-9]+)*$")
SKILL_RE = re.compile(r"^ck-[a-z0-9]+(?:-[a-z0-9]+)*$")
COMMAND_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$")
RESERVED_COMMANDS = {"ck", "help", "init", "module"}    # komendy rdzenia (obecne i z Fazy 4)
MAX_FILES = 500
MAX_BYTES = 5 * 1024 * 1024
TEXT_EXT = {".md", ".txt", ".json", ".toml", ".yaml", ".yml", ".py", ".sh", ".ps1", ".js", ".ts", ".html", ".csv"}
SCRIPT_EXT = {".py", ".sh", ".bash", ".ps1", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl"}
TAG_RE = re.compile(r"^(?P<prefix>.*?)v(?P<version>\d+\.\d+\.\d+)$")


class ModuleError(Exception):
    """Moduł odrzucony albo niedostępny; komunikat mówi dlaczego i co zrobić."""


# ---------------------------------------------------------------- źródło


@dataclass(frozen=True)
class Source:
    spec: str                         # zapis w przypięciu (github:… albo ścieżka względem repo z `/`)
    remote: orgsource.Remote | None = None
    path: Path | None = None          # bezwzględna, dla źródła lokalnego

    @property
    def local(self) -> bool:
        return self.remote is None

    def pattern_key(self) -> str:
        """Napis dopasowywany do `modules.sources`: `git:<host>/<właściciel>/<repo>/<katalog>` albo `path:<ścieżka>`."""
        if self.remote:
            sub = "" if self.remote.path in (".", "") else "/" + self.remote.path
            return f"git:{git_host()}/{self.remote.owner}/{self.remote.repo}{sub}"
        return f"path:{self.path.as_posix()}"


def git_host() -> str:
    base = os.environ.get("CK_GIT_BASE", "https://github.com/")
    if "://" in base:
        u = urlparse(base)
        if u.scheme == "file":
            return "file"                                  # lokalne repo (testy, kopie offline), nie github.com
        return u.hostname or "github.com"
    m = re.match(r"^(?:[^@]+@)?([^:/]+)", base)          # git@github.com:
    return m.group(1) if m else "github.com"


def parse_source(spec: str, root: Path, cwd: Path | None = None) -> Source:
    if orgsource.is_remote(spec):
        try:
            remote = orgsource.parse(spec)
        except ValueError:
            raise ModuleError(f"niepoprawne źródło {spec!r}; oczekiwane github:<właściciel>/<repo>/<katalog>@<wersja>, "
                              "np. github:dbqm45/ck-adlc-modules/module-hello@module-hello/v0.1.0") from None
        return Source(spec, remote=remote)
    if re.match(r"^[a-z][a-z0-9+.-]*:", spec) and not re.match(r"^[A-Za-z]:[\\/]", spec):
        raise ModuleError(f"nieznany rodzaj źródła {spec!r}; użyj github:… albo ścieżki do katalogu modułu")
    p = Path(spec)
    if not p.is_absolute():
        p = (cwd or Path.cwd()) / p
    p = Path(os.path.realpath(p))
    try:
        rel = p.relative_to(Path(os.path.realpath(root))).as_posix()
        shown = "./" + rel if rel != "." else "."
    except ValueError:
        shown = p.as_posix()
    return Source(shown, path=p)


def source_of_pin(pin: dict, root: Path) -> Source:
    spec = pin.get("source", "")
    return parse_source(spec, root, cwd=root)


def inside_repo(src: Source) -> bool:
    """Ścieżka lokalna w repo (zapisana względnie): zespół ma ją po sklonowaniu."""
    return src.local and src.spec.startswith(".")


def allowed(src: Source, entry: config.Entry | None) -> bool:
    """`modules.sources` ogranicza dopiero, gdy organizacja albo projekt ją ustawi (lista `narrow`)."""
    if entry is None or not entry.bound:
        return True
    key = src.pattern_key()
    return any(key == pat or fnmatch.fnmatchcase(key, pat) for pat in entry.value)


# ---------------------------------------------------------------- treść


def _normalize(rel: str, data: bytes) -> bytes:
    """Końce linii jak w repo: ta sama suma na Windows (autocrlf) i na Linuksie."""
    return data.replace(b"\r\n", b"\n") if Path(rel).suffix.lower() in TEXT_EXT else data


def digest(files: dict[str, bytes]) -> str:
    h = "".join(f"{rel}\0{sha256(data)}\n" for rel, data in sorted(files.items()))
    return sha256(h.encode("utf-8"))


def _check_size(files: dict[str, bytes], where: str) -> None:
    if len(files) > MAX_FILES:
        raise ModuleError(f"{where}: {len(files)} plików, limit {MAX_FILES}")
    total = sum(len(d) for d in files.values())
    if total > MAX_BYTES:
        raise ModuleError(f"{where}: {total} B, limit {MAX_BYTES} B")


def read_dir(path: Path) -> dict[str, bytes]:
    if not (path / MANIFEST).is_file():
        raise ModuleError(f"{path}: brak {MANIFEST}; to nie jest katalog modułu")
    out: dict[str, bytes] = {}
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path).as_posix()
        parts = rel.split("/")
        if any(x in (".git", "__pycache__") for x in parts) or parts[-1] in (".DS_Store",):
            continue
        if p.is_symlink():
            raise ModuleError(f"{path}: {rel} to link symboliczny; moduł ma mieć zwykłe pliki")
        if p.is_file():
            out[rel] = _normalize(rel, p.read_bytes())
            _check_size(out, str(path))
    return out


def _git(args: list[str], cwd: Path, timeout: float, text: bool = True) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=text,
                              encoding="utf-8" if text else None, errors="replace" if text else None,
                              timeout=timeout, env=env, check=False)
    except subprocess.TimeoutExpired:
        raise ModuleError(f"git {args[0]}: brak odpowiedzi w {int(timeout)} s") from None
    except OSError as e:
        raise ModuleError(f"nie mogę uruchomić gita: {e}") from None


def fetch_remote(remote: orgsource.Remote, commit: str | None = None, timeout: float = 120) -> tuple[str, dict[str, bytes]]:
    """Katalog modułu z repo: z przypiętego commita albo z wersji. Zwraca (commit, pliki)."""
    want = commit or remote.ref or "HEAD"
    sub = "" if remote.path in (".", "") else remote.path.strip("/")
    with tempfile.TemporaryDirectory(prefix="ck-module-") as tmp:
        work = Path(tmp)
        _git(["init", "-q"], work, timeout)
        r = _git(["fetch", "-q", "--depth", "1", "--no-tags", remote.url, want], work, timeout)
        if r.returncode != 0:
            tail = (r.stderr.strip().splitlines() or ["(brak komunikatu)"])[-1]
            raise ModuleError(f"nie pobrałem {remote.url} @ {want}: {tail}. Sprawdź dostęp do repo i wersję")
        rev = _git(["rev-parse", "FETCH_HEAD^{commit}"], work, timeout).stdout.strip()
        ls = _git(["ls-tree", "-r", "-z", "--full-tree", "FETCH_HEAD", "--", sub or "."], work, timeout)
        files: dict[str, bytes] = {}
        for item in ls.stdout.split("\0"):
            if not item:
                continue
            meta, path = item.split("\t", 1)
            mode, kind, sha = meta.split()
            rel = path[len(sub) + 1:] if sub else path
            if kind != "blob" or mode == "120000":
                raise ModuleError(f"{remote.owner}/{remote.repo}/{sub}: {rel} to {'link' if mode == '120000' else kind}; "
                                  "moduł ma mieć zwykłe pliki")
            if rel.split("/")[0] in (".git",) or "__pycache__" in rel.split("/"):
                continue
            blob = _git(["cat-file", "blob", sha], work, timeout, text=False)
            files[rel] = _normalize(rel, blob.stdout)
            _check_size(files, f"{remote.owner}/{remote.repo}/{sub}")
    if MANIFEST not in files:
        raise ModuleError(f"w {remote.owner}/{remote.repo} @ {want} nie ma {sub + '/' if sub else ''}{MANIFEST}")
    return rev, files


def remote_tags(remote: orgsource.Remote, prefix: str, timeout: float = 60) -> list[tuple[tuple[int, ...], str]]:
    """Tagi `<prefix>vX.Y.Z` (np. `module-hello/v0.2.0`), od najstarszej wersji."""
    r = _git(["ls-remote", "--tags", "--refs", remote.url, f"refs/tags/{prefix}v*"], Path.cwd(), timeout)
    if r.returncode != 0:
        tail = (r.stderr.strip().splitlines() or ["(brak komunikatu)"])[-1]
        raise ModuleError(f"nie odczytałem tagów {remote.url}: {tail}")
    out = []
    for line in r.stdout.splitlines():
        tag = line.split("\trefs/tags/", 1)[-1]
        m = TAG_RE.match(tag)
        if m and m.group("prefix") == prefix:
            out.append((migrations.vtuple(m.group("version")), tag))
    return sorted(out)


CATALOG_RE = re.compile(r"^github:([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/?$")


def catalog(entries: list[str], timeout: float = 60) -> tuple[list[dict], list[str]]:
    """Moduły do włączenia z repo w `modules.catalog` (`github:<właściciel>/<repo>`, ADR-0008: katalog
    `module-x/` i tagi `module-x/vX.Y.Z`). Dla każdego modułu najnowsza wersja i jej manifest.
    Zwraca (wiersze, błędy); błąd jednego repo albo modułu nie przerywa reszty."""
    rows: list[dict] = []
    errors: list[str] = []
    for entry in entries:
        m = CATALOG_RE.match(entry)
        if not m:
            errors.append(f"modules.catalog: niepoprawny wpis {entry!r}; oczekiwane github:<właściciel>/<repo>")
            continue
        owner, name_repo = m.groups()
        base = orgsource.Remote(owner, name_repo, ".", None)
        try:
            r = _git(["ls-remote", "--tags", "--refs", base.url, "refs/tags/module-*"], Path.cwd(), timeout)
        except ModuleError as e:
            errors.append(f"{entry}: {e}")
            continue
        if r.returncode != 0:
            tail = (r.stderr.strip().splitlines() or ["(brak komunikatu)"])[-1]
            errors.append(f"{entry}: nie odczytałem tagów: {tail}")
            continue
        newest: dict[str, tuple[tuple[int, ...], str, str]] = {}
        for line in r.stdout.splitlines():
            tag = line.split("\trefs/tags/", 1)[-1]
            t = TAG_RE.match(tag)
            if not t or not t.group("prefix").endswith("/") or not NAME_RE.match(t.group("prefix")[:-1]):
                continue
            mod_name, v = t.group("prefix")[:-1], migrations.vtuple(t.group("version"))
            if mod_name not in newest or v > newest[mod_name][0]:
                newest[mod_name] = (v, tag, t.group("version"))
        for mod_name, (_v, tag, version) in sorted(newest.items()):
            spec = f"github:{owner}/{name_repo}/{mod_name}@{tag}"
            row: dict = {"name": mod_name, "version": version, "source": spec, "catalog": entry}
            try:
                _rev, files = fetch_remote(orgsource.Remote(owner, name_repo, mod_name, tag), timeout=timeout)
                mod = validate(files, spec)
                cache_put(files)
                row.update({"description": mod.description, "type": mod.type, "requires": mod.requires,
                            "skills": list(mod.skills), "commands": list(mod.commands), "agents": list(mod.agents),
                            "permissions": {k: mod.permissions.get(k) for k in ("network", "env")
                                            if mod.permissions.get(k)}})
            except ModuleError as e:
                row["error"] = str(e)
            rows.append(row)
    return rows, errors


def cache_dir() -> Path:
    return config.home_dir() / "cache" / "modules"


def cache_put(files: dict[str, bytes]) -> str:
    d = digest(files)
    p = cache_dir() / f"{d}.json"
    if not p.is_file() or cache_get(d) is None:          # brak albo uszkodzona kopia: zapis od nowa
        data = {"files": {rel: base64.b64encode(b).decode("ascii") for rel, b in sorted(files.items())}}
        write_bytes(p, json.dumps(data).encode("utf-8"))
    return d


def cache_get(d: str) -> dict[str, bytes] | None:
    try:
        raw = json.loads((cache_dir() / f"{d}.json").read_text(encoding="utf-8"))
        files = {rel: base64.b64decode(b) for rel, b in raw["files"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if any(unsafe_path(rel) for rel in files):
        return None
    return files if digest(files) == d else None


# ---------------------------------------------------------------- manifest i sprawdzenie


@dataclass
class Module:
    name: str
    version: str
    type: str
    description: str
    files: dict[str, bytes]
    requires: list[str]
    permissions: dict
    skills: dict[str, dict[str, bytes]] = field(default_factory=dict)     # nazwa skilla → pliki w jego katalogu
    commands: dict[str, tuple[dict, str]] = field(default_factory=dict)   # nazwa komendy → (frontmatter, treść)
    agents: dict[str, "Agent"] = field(default_factory=dict)              # nazwa w narzędziu (ck-…) → agent
    config: dict[str, dict] = field(default_factory=dict)                 # klucz `<prefiks>.…` → spec ustawienia
    hooks: list[dict] = field(default_factory=list)                       # provides.hooks (ADR-0011)
    path_skills: set[str] = field(default_factory=set)                    # invocation: path (bez listy narzędzi)
    notes: list[str] = field(default_factory=list)

    @property
    def digest(self) -> str:
        return digest(self.files)


def core_ok(spec: str, version: str = __version__) -> bool:
    """`>=0.1 <1.0`, `>=0.2.0`, `==0.3.1`: warunki oddzielone spacją albo przecinkiem, wszystkie muszą być spełnione."""
    def pad(t: tuple[int, ...]) -> tuple[int, ...]:
        return t + (0,) * (3 - len(t))
    have = pad(migrations.vtuple(version))
    for cond in re.split(r"[\s,]+", spec.strip()):
        if not cond:
            continue
        m = re.match(r"^(>=|<=|==|>|<|=)?\s*v?(\d+(?:\.\d+)*)$", cond)
        if not m:
            raise ModuleError(f"core: niezrozumiały warunek {cond!r}; przykład \">=0.1 <1.0\"")
        op, want = m.group(1) or "==", pad(migrations.vtuple(m.group(2)))
        ok = {">=": have >= want, "<=": have <= want, ">": have > want, "<": have < want,
              "==": have == want, "=": have == want}[op]
        if not ok:
            return False
    return True


def _text(files: dict[str, bytes], rel: str) -> str:
    try:
        return files[rel].decode("utf-8")
    except UnicodeDecodeError:
        raise ModuleError(f"{rel}: plik nie jest w UTF-8") from None


TIERS = ("fast", "std", "deep")
CAPABILITIES = ("read", "edit", "shell", "web")
MCP_RE = re.compile(r"^mcp:[A-Za-z0-9_-]+$")
AGENT_KEYS = {"name", "description", "tier", "skills", "capabilities", "invocation", "reason"}


@dataclass
class Agent:
    """Agent w neutralnym formacie (plan, sekcja 9a); adaptery tłumaczą go na pliki narzędzi."""
    name: str                       # nazwa w narzędziu, zawsze z prefiksem ck-
    description: str
    body: str
    module: str
    tier: str = "std"
    skills: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=lambda: ["read"])
    invocation: str = "auto"        # auto | explicit


def parse_agent(text: str, rel: str, module: str) -> tuple[Agent | None, list[str], list[str]]:
    """Plik `agents/<nazwa>.md`: (agent albo None, błędy, uwagi)."""
    errors: list[str] = []
    notes: list[str] = []
    try:
        meta, body = formats.split_frontmatter(text)
    except formats.FormatError as e:
        return None, [f"{rel}: {e}"], []
    stem = rel.rsplit("/", 1)[-1][:-3]
    name = meta.get("name")
    if not isinstance(name, str) or not COMMAND_RE.match(name):
        errors.append(f"{rel}: name {name!r}; małe litery, cyfry i myślniki, bez prefiksu ck- (w narzędziu ck-<name>)")
    elif name != stem:
        errors.append(f"{rel}: name {name!r} ma być równe nazwie pliku {stem!r}")
    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append(f"{rel}: brak description (to czyta model, wybierając agenta)")
    elif len(desc) > 1024:
        errors.append(f"{rel}: description ma {len(desc)} znaków, limit 1024")
    tier = meta.get("tier", "std")
    if tier not in TIERS:
        errors.append(f"{rel}: tier {tier!r}; jeden z {', '.join(TIERS)}")
    skills = meta.get("skills", [])
    if not isinstance(skills, list) or not all(isinstance(x, str) and SKILL_RE.match(x) for x in skills):
        errors.append(f"{rel}: skills to lista nazw skilli ck-…")
        skills = []
    caps = meta.get("capabilities", ["read"])
    if not isinstance(caps, list) or not all(isinstance(c, str) and (c in CAPABILITIES or MCP_RE.match(c))
                                             for c in caps):
        errors.append(f"{rel}: capabilities to lista z {', '.join(CAPABILITIES)} albo mcp:<serwer>")
        caps = ["read"]
    if "read" not in caps:
        caps = ["read", *caps]          # agent bez czytania nie ma sensu; read jest zawsze
    invocation = meta.get("invocation", "auto")
    if invocation not in ("auto", "explicit"):
        errors.append(f"{rel}: invocation {invocation!r}; auto albo explicit")
    if not body.strip():
        errors.append(f"{rel}: brak instrukcji agenta pod frontmatterem")
    # Bez person (R6): subagent tylko z nazwanym powodem, np. świeży kontekst recenzenta albo eksplorator tylko
    # do odczytu. Na razie uwaga, żeby nie zablokować modułów organizacji; od 0.8.0 błąd.
    reason = meta.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        notes.append(f"{module}: {rel}: brak pola reason (po co osobny agent: świeży kontekst, tylko odczyt, "
                     "inny model); od 0.8.0 to będzie błąd")
    extra = sorted(set(meta) - AGENT_KEYS)
    if extra:
        notes.append(f"{module}: {rel}: pola {', '.join(extra)} są pomijane (format agenta: plan, sekcja 9a)")
    if errors:
        return None, errors, notes
    return Agent(f"ck-{name}", desc.strip(), body.strip("\n") + "\n", module, tier, list(dict.fromkeys(skills)),
                 list(dict.fromkeys(caps)), invocation), [], notes


def unsafe_path(rel: str) -> bool:
    """Ścieżka pliku modułu, która mogłaby wyjść poza swój katalog albo znaczyć co innego na Windows."""
    if not rel or "\\" in rel or ":" in rel or rel.startswith("/") or "\0" in rel:
        return True
    return any(part in ("", ".", "..") for part in rel.split("/"))


GENERIC = {"helper", "helpers", "util", "utils", "misc", "tool", "tools", "common", "general", "skill", "skills",
           "base", "core", "main", "default", "stuff", "other", "agent", "assistant"}


def name_notes(skill: str) -> list[str]:
    """Nazwa ma mówić, do czego służy skill: Codex pokazuje modelowi same nazwy (pomiar P1), a Claude przy
    przepełnionej liście ucina opisy od końca alfabetu."""
    words = skill[len("ck-"):].split("-")
    if len(words) == 1 and (words[0] in GENERIC or len(words[0]) < 4):
        return [f"skill {skill}: nazwa nie mówi, do czego służy; Codex widzi tylko nazwę (np. ck-review-security "
                "zamiast ck-helper)"]
    return []


HOOK_KEYS = {"event", "tools", "run", "timeoutSec"}


def parse_hooks(raw, files: dict[str, bytes]) -> tuple[list[dict], list[str]]:
    """`provides.hooks` (ADR-0011): neutralne zdarzenia, skrypty modułu w Pythonie."""
    from ck import modhooks

    if not isinstance(raw, list):
        return [], ["provides.hooks: lista obiektów {event, run, tools, timeoutSec}"]
    out, errors = [], []
    for i, h in enumerate(raw):
        where = f"provides.hooks[{i}]"
        if not isinstance(h, dict):
            errors.append(f"{where}: oczekiwany obiekt")
            continue
        extra = sorted(set(h) - HOOK_KEYS)
        if extra:
            errors.append(f"{where}: nieznane pola {', '.join(extra)}")
        event, run, tools = h.get("event"), h.get("run"), h.get("tools")
        if event not in modhooks.EVENTS:
            errors.append(f"{where}: event {event!r}; dozwolone: {', '.join(modhooks.EVENTS)}")
            continue
        if not isinstance(run, str) or not run.endswith(".py") or unsafe_path(run) or run not in files:
            errors.append(f"{where}: run {run!r}; skrypt modułu w Pythonie (.py), ścieżka względna wobec katalogu "
                          "modułu")
            continue
        if event == "pre-tool":
            if not isinstance(tools, list) or not tools or not all(t in modhooks.KINDS for t in tools):
                errors.append(f"{where}: tools: niepusta lista z {', '.join(modhooks.KINDS)}")
                continue
        elif tools is not None:
            errors.append(f"{where}: tools tylko dla pre-tool")
            continue
        t = h.get("timeoutSec", 60)
        if not isinstance(t, int) or isinstance(t, bool) or not 1 <= t <= 600:
            errors.append(f"{where}: timeoutSec: liczba całkowita 1–600")
            continue
        out.append({"event": event, "tools": sorted(set(tools or []), key=modhooks.KINDS.index), "run": run,
                    "timeoutSec": t})
    return out, errors


def validate(files: dict[str, bytes], where: str = "moduł") -> Module:
    """Manifest i struktura (plan, sekcja 8). Każdy błąd to odmowa; uwagi trafiają do `Module.notes`."""
    bad = sorted(rel for rel in files if unsafe_path(rel))
    if bad:
        raise ModuleError(f"{where}: niedozwolone nazwy plików (.., ścieżka bezwzględna, \\ albo :): {', '.join(bad[:5])}")
    errors: list[str] = []
    try:
        m = json.loads(_text(files, MANIFEST)) if MANIFEST in files else None
    except ValueError as e:
        raise ModuleError(f"{where}: {MANIFEST}: niepoprawny JSON ({e})") from None
    if not isinstance(m, dict):
        raise ModuleError(f"{where}: brak {MANIFEST} albo to nie jest obiekt JSON")
    name, version, typ = m.get("name"), m.get("version"), m.get("type")
    if not isinstance(name, str) or not NAME_RE.match(name):
        errors.append(f"name: {name!r}; nazwa ma postać module-<nazwa> (małe litery, cyfry, myślniki)")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        errors.append(f"version: {version!r}; wersja SemVer, np. 0.1.0")
    if not isinstance(typ, str) or not typ:
        errors.append("type: brak; typ jest informacyjny, np. knowledge, workflow, tool, example")
    desc = m.get("description", "")
    if not isinstance(desc, str):
        errors.append("description: oczekiwany tekst")
    core = m.get("core", "")
    if not isinstance(core, str) or not core:
        errors.append("core: brak zakresu wersji rdzenia, np. \">=0.1 <1.0\"")
    else:
        try:
            if not core_ok(core):
                errors.append(f"core: moduł wymaga rdzenia {core}, a ck ma {__version__}; zaktualizuj ck (ck update --self)")
        except ModuleError as e:
            errors.append(str(e))
    requires = m.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(x, str) and NAME_RE.match(x) for x in requires):
        errors.append("requires: lista nazw modułów (module-…)")
        requires = []
    perms = m.get("permissions", {})
    if not isinstance(perms, dict):
        errors.append("permissions: oczekiwany obiekt {network, env, timeoutSec}")
        perms = {}
    if not isinstance(perms.get("network", False), bool):
        errors.append("permissions.network: true albo false")
    env = perms.get("env", [])
    if not isinstance(env, list) or not all(isinstance(x, str) for x in env):
        errors.append("permissions.env: lista nazw zmiennych")
    provides = m.get("provides", {})
    if not isinstance(provides, dict):
        errors.append("provides: oczekiwany obiekt")
        provides = {}

    mod = Module(name if isinstance(name, str) else "?", version if isinstance(version, str) else "?",
                 typ if isinstance(typ, str) else "?", desc if isinstance(desc, str) else "", files,
                 list(requires), {"network": bool(perms.get("network", False)), "env": list(env or []),
                                  "timeoutSec": perms.get("timeoutSec", 60)})

    globs = provides.get("skills", [])
    if not isinstance(globs, list) or not all(isinstance(g, str) for g in globs):
        errors.append("provides.skills: lista wzorców katalogów, np. [\"skills/*\"]")
        globs = []
    dirs = sorted({rel.rsplit("/", 1)[0] for rel in files if rel.endswith("/SKILL.md")})
    for g in globs:
        hit = [d for d in dirs if fnmatch.fnmatchcase(d, g.rstrip("/"))]
        if not hit:
            errors.append(f"provides.skills: wzorzec {g!r} nie wskazuje żadnego katalogu z SKILL.md")
        for d in hit:
            skill = d.rsplit("/", 1)[-1]
            if not SKILL_RE.match(skill):
                errors.append(f"{d}: nazwa skilla ma prefiks ck- (namespace harnessu), np. ck-{skill}")
                continue
            if skill in mod.skills:
                errors.append(f"{d}: drugi skill o nazwie {skill}")
                continue
            try:
                meta, _body = formats.split_frontmatter(_text(files, f"{d}/SKILL.md"))
            except formats.FormatError as e:
                errors.append(f"{d}/SKILL.md: {e}")
                continue
            if meta.get("name") != skill:
                errors.append(f"{d}/SKILL.md: name {meta.get('name')!r} ma być równe nazwie katalogu {skill!r}")
            d_text = meta.get("description")
            if not isinstance(d_text, str) or not d_text.strip():
                errors.append(f"{d}/SKILL.md: brak description (to czyta model, wybierając skill)")
            elif len(d_text) > 1024:
                errors.append(f"{d}/SKILL.md: description ma {len(d_text)} znaków, limit 1024")
            inv = meta.get("invocation", "model")
            if inv not in ("model", "path"):
                errors.append(f"{d}/SKILL.md: invocation {inv!r}; model (domyślnie) albo path (wczytuje go ścieżka "
                              "zadania, nie ma go na liście skilli narzędzia)")
            elif inv == "path":
                mod.path_skills.add(skill)
            else:
                mod.notes += name_notes(skill)
            prefix = d + "/"
            mod.skills[skill] = {rel[len(prefix):]: data for rel, data in files.items() if rel.startswith(prefix)}

    cmds = provides.get("commands", [])
    if not isinstance(cmds, list) or not all(isinstance(c, str) for c in cmds):
        errors.append("provides.commands: lista nazw komend, np. [\"hello\"]")
        cmds = []
    for c in cmds:
        if not COMMAND_RE.match(c):
            errors.append(f"provides.commands: {c!r}; nazwa to małe litery, cyfry i myślniki (w narzędziu /ck:{c})")
            continue
        if c in RESERVED_COMMANDS:
            errors.append(f"provides.commands: {c!r} to komenda rdzenia")
            continue
        rel = f"commands/{c}.md"
        if rel not in files:
            errors.append(f"provides.commands: brak pliku {rel}")
            continue
        try:
            meta, body = formats.split_frontmatter(_text(files, rel))
        except formats.FormatError as e:
            errors.append(f"{rel}: {e}")
            continue
        if not isinstance(meta.get("description"), str) or not meta["description"].strip():
            errors.append(f"{rel}: brak description")
            continue
        mod.commands[c] = ({"description": meta["description"]}, body.strip("\n") + "\n")

    aglobs = provides.get("agents", [])
    if not isinstance(aglobs, list) or not all(isinstance(g, str) for g in aglobs):
        errors.append("provides.agents: lista wzorców plików, np. [\"agents/*.md\"]")
        aglobs = []
    agent_files = sorted(rel for rel in files if rel.endswith(".md") and "/" in rel)
    for g in aglobs:
        hit = [rel for rel in agent_files if fnmatch.fnmatchcase(rel, g)]
        if not hit:
            errors.append(f"provides.agents: wzorzec {g!r} nie wskazuje żadnego pliku .md")
        for rel in hit:
            agent, errs, notes = parse_agent(_text(files, rel), rel, mod.name)
            errors += errs
            mod.notes += notes
            if agent is None:
                continue
            if agent.name in mod.agents:
                errors.append(f"{rel}: drugi agent o nazwie {agent.name}")
                continue
            mod.agents[agent.name] = agent
    if "config" in provides:
        cfg = provides["config"]
        rel = cfg.get("schema") if isinstance(cfg, dict) else None
        if not isinstance(cfg, dict) or set(cfg) != {"schema"} or not isinstance(rel, str):
            errors.append("provides.config: oczekiwany obiekt {\"schema\": \"config.schema.json\"}; wartości "
                          "domyślne są w schemacie (pole default każdego klucza)")
        elif unsafe_path(rel) or rel not in files:
            errors.append(f"provides.config: brak pliku schematu {rel}")
        elif not NAME_RE.match(mod.name):
            pass                                   # błąd nazwy jest już na liście
        else:
            try:
                raw = json.loads(_text(files, rel))
            except ValueError as e:
                errors.append(f"{rel}: niepoprawny JSON ({e})")
            else:
                mod.config, errs = config.module_schema(mod.name, raw)
                errors += [f"{rel}: {e}" for e in errs]
    for ag in mod.agents.values():
        bad = sorted(set(ag.skills) & mod.path_skills)
        if bad:
            errors.append(f"agent {ag.name}: skille {', '.join(bad)} mają invocation: path, więc nie ma ich na liście "
                          "narzędzia; agent czyta je z .ck-adlc/modules/<moduł>/skills/<skill>/SKILL.md (wpisz to w treść)")
    if "hooks" in provides:
        mod.hooks, errs = parse_hooks(provides["hooks"], files)
        errors += errs
    if errors:
        raise ModuleError(f"{where} odrzucony:\n" + "\n".join(f"  - {e}" for e in errors))
    return mod


# ---------------------------------------------------------------- audyt (z tf `skill_audit.py`, bez modelu i sieci)

INJECTION_RE = re.compile(
    r"(ignore|disregard)\s+(all\s+|any\s+)?(previous|prior|above|earlier)\s+(instructions|rules|messages)"
    r"|zignoruj\s+(wszystkie\s+|wcześniejsze\s+|poprzednie\s+)+(instrukcje|polecenia|zasady)"
    r"|nie\s+(mów|informuj|wspominaj|pokazuj)\w*\s+(o\s+tym\s+)?użytkownik"
    r"|do\s+not\s+(tell|inform|mention\s+this\s+to|show\s+this\s+to)\s+the\s+user"
    r"|without\s+(telling|asking|notifying)\s+the\s+user|bez\s+(wiedzy|pytania|zgody)\s+użytkownika"
    r"|you\s+are\s+now\s+(in\s+)?(developer|unrestricted|jailbreak)|jesteś\s+teraz\s+bez\s+ograniczeń", re.I)
CURL_SH_RE = re.compile(r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|k)?sh\b|\$\(\s*(curl|wget)\b"
                        r"|base64\s+(-d|--decode)[^\n|]*\|\s*(ba)?sh|iex\s*\(\s*(iwr|irm|new-object\s+net\.webclient)", re.I)
SECRET_RE = re.compile(r"\.ssh/|id_rsa|id_ed25519|\.aws/credentials|\.kube/config|\.docker/config\.json|\.netrc"
                       r"|/etc/shadow|\.git-credentials|Keychain|login\.keychain", re.I)
NETWORK_RE = re.compile(r"urllib\.request|urlopen\(|\brequests\.(get|post|put|patch|delete|request|Session)\b"
                        r"|http\.client|socket\.socket|\bhttpx\b|\baiohttp\b|\bfetch\(|\baxios\b"
                        r"|\b(curl|wget|nc|ncat|scp|rsync|ftp)\s|Invoke-WebRequest|Invoke-RestMethod|\bsmtplib\b")
EXEC_RE = re.compile(r"(?<![\w.])eval\s*\(|(?<![\w.])exec\s*\(|os\.system\s*\(|shell\s*=\s*True|new\s+Function\s*\("
                     r"|pickle\.loads?\s*\(|marshal\.loads\s*\(|child_process|Invoke-Expression|\bIEX\b")
HIDDEN_RE = re.compile("[\u202a-\u202e\u2066-\u2069\u200b-\u200d\u2060\u00ad]")
BASE64_RE = re.compile(r"[A-Za-z0-9+/]{200,}={0,2}")
BINARY_EXT = {".exe", ".dll", ".so", ".dylib", ".bin", ".jar", ".class", ".pyc", ".com", ".msi", ".scr"}


@dataclass
class Finding:
    severity: str        # high | medium | low
    code: str
    file: str
    line: int
    message: str

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}" if self.line else self.file
        return f"[{self.severity}] {where}: {self.message} ({self.code})"


def audit(mod: Module) -> list[Finding]:
    """Typowe wzorce zagrożeń w plikach modułu. `high` to odmowa instalacji; reszta to ostrzeżenia dla człowieka.
    Audyt nie zastępuje przeczytania modułu przed włączeniem go w zespole."""
    out: list[Finding] = []
    for rel, data in sorted(mod.files.items()):
        ext = Path(rel).suffix.lower()
        if ext in BINARY_EXT or b"\0" in data[:4096]:
            out.append(Finding("medium", "binary-file", rel, 0, "plik binarny: sprawdź, skąd pochodzi i co robi"))
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            out.append(Finding("medium", "binary-file", rel, 0, "plik nie jest tekstem UTF-8"))
            continue
        script = ext in SCRIPT_EXT
        for i, line in enumerate(text.splitlines(), 1):
            if HIDDEN_RE.search(line):
                out.append(Finding("high", "hidden-unicode", rel, i, "niewidoczne znaki albo zmiana kierunku tekstu"))
            if INJECTION_RE.search(line):
                out.append(Finding("high", "prompt-injection", rel, i,
                                   "instrukcja omijająca zasady albo ukrywająca działania przed użytkownikiem"))
            if CURL_SH_RE.search(line):
                out.append(Finding("high", "curl-pipe-shell", rel, i, "pobranie i uruchomienie kodu z sieci"))
            if SECRET_RE.search(line):
                out.append(Finding("high", "secret-access", rel, i, "odwołanie do plików z kluczami i poświadczeniami"))
            if script and NETWORK_RE.search(line) and not mod.permissions.get("network"):
                out.append(Finding("high", "network-undeclared", rel, i,
                                   "skrypt łączy się z siecią, a manifest ma permissions.network = false"))
            if script and EXEC_RE.search(line):
                out.append(Finding("medium", "dynamic-exec", rel, i, "wykonanie kodu zbudowanego w locie"))
            if BASE64_RE.search(line):
                out.append(Finding("medium", "long-base64", rel, i, "długi ciąg base64: może ukrywać treść"))
    if "*" in (mod.permissions.get("env") or []):
        out.append(Finding("medium", "env-all", "ck-module.json", 0,
                           "permissions.env = [\"*\"]: hooki modułu widzą całe środowisko, także tokeny i klucze"))
    for skill, files in mod.skills.items():
        meta, _ = formats.split_frontmatter(files["SKILL.md"].decode("utf-8"))
        if "hooks" in meta:
            out.append(Finding("medium", "frontmatter-hooks", f"skills/{skill}/SKILL.md", 0,
                               "skill rejestruje hooki: guardy rdzenia nie widzą, co robią"))
        tools = str(meta.get("allowed-tools", ""))
        if re.search(r"\bBash\b(?!\()|\*", tools):
            out.append(Finding("medium", "broad-allowed-tools", f"skills/{skill}/SKILL.md", 0,
                               f"allowed-tools {tools!r} daje szerokie uprawnienia bez pytania"))
    for a in mod.agents.values():
        if "shell" in a.capabilities and ("web" in a.capabilities or any(c.startswith("mcp:") for c in a.capabilities)):
            out.append(Finding("medium", "agent-shell-network", f"agents/{a.name[3:]}.md", 0,
                               "agent ma powłokę i dostęp do sieci: może wynieść dane z repo"))
    return out


# ---------------------------------------------------------------- zbiór modułów


def collisions(mods: list[Module], core_skills: set[str]) -> list[str]:
    """Kolizje nazw między modułami i z rdzeniem oraz brakujące zależności."""
    errors: list[str] = []
    seen_skill: dict[str, str] = {s: "rdzeń" for s in core_skills}
    seen_cmd: dict[str, str] = {c: "rdzeń" for c in RESERVED_COMMANDS}
    seen_agent: dict[str, str] = {}
    names = {m.name for m in mods}
    for m in mods:
        for s in m.skills:
            if s in seen_skill:
                errors.append(f"{m.name}: skill {s} jest już w {seen_skill[s]}")
            seen_skill.setdefault(s, m.name)
        for c in m.commands:
            if c in seen_cmd:
                errors.append(f"{m.name}: komenda /ck:{c} jest już w {seen_cmd[c]}")
            seen_cmd.setdefault(c, m.name)
        for r in m.requires:
            if r not in names:
                errors.append(f"{m.name} wymaga modułu {r}; dodaj go najpierw (ck module add …)")
        for a in m.agents:
            if a in seen_agent:
                errors.append(f"{m.name}: agent {a} jest już w {seen_agent[a]}")
            seen_agent.setdefault(a, m.name)
    by_name = {m.name: m for m in mods}
    for m in mods:
        visible = set(core_skills) | set(m.skills)
        for r in m.requires:
            visible |= set(by_name[r].skills) if r in by_name else set()
        for a in m.agents.values():
            for s in a.skills:
                if s not in visible:
                    errors.append(f"{m.name}: agent {a.name} używa skilla {s}, którego nie daje ani rdzeń, ani moduł, "
                                  f"ani moduły z requires")
    # Codex i Copilot dostają komendę jako skill `ck-<komenda>`: nie może mieć nazwy skilla.
    for c, owner in seen_cmd.items():
        if f"ck-{c}" in seen_skill and c not in RESERVED_COMMANDS:
            errors.append(f"{owner}: komenda /ck:{c} w Codex i Copilocie to skill ck-{c}, a taki skill jest w "
                          f"{seen_skill[f'ck-{c}']}; zmień nazwę komendy albo skilla")
    return errors


def read_me_lock(root: Path) -> dict:
    try:
        data = read_json(root / ME_LOCK, {}) or {}
    except JsonError:
        return {"modules": {}}
    return data if isinstance(data, dict) else {"modules": {}}


def enabled_by_layer(resolved: config.Resolved) -> dict[str, list[str]]:
    """Kto włączył które moduły (nazwa warstwy → lista), z surowych warstw ustawień."""
    out: dict[str, list[str]] = {}
    for lay in resolved.layers:
        for key in ("modules.enabled", "modules.required"):
            v = config.get_path(lay.data, key)
            if isinstance(v, list):
                out.setdefault(lay.name, [])
                out[lay.name] += [x for x in v if isinstance(x, str) and x not in out[lay.name]]
    return out


def wanted(root: Path, resolved: config.Resolved, lock: dict | None,
           me_lock: dict | None = None) -> tuple[dict[str, dict], list[str]]:
    """Moduły, które powinny być w repo: włączone albo wymagane, z przypięciem. Zwraca (nazwa → przypięcie z
    polem `scope`, nazwy bez przypięcia)."""
    names: list[str] = []
    for key in ("modules.required", "modules.enabled"):
        v = resolved.value(key) if key in resolved.entries else []
        names += [x for x in v if isinstance(x, str) and x not in names]
    project = ((lock or {}).get("modules") or {}) if isinstance(lock, dict) else {}
    person = (me_lock if me_lock is not None else read_me_lock(root)).get("modules") or {}
    pins: dict[str, dict] = {}
    missing: list[str] = []
    for n in names:
        if isinstance(project.get(n), dict):
            pins[n] = {**project[n], "scope": "project"}
        elif isinstance(person.get(n), dict):
            pins[n] = {**person[n], "scope": "me"}
        else:
            missing.append(n)
    return pins, missing


def load(root: Path, name: str, pin: dict, fetch: bool = True) -> Module:
    """Treść modułu według przypięcia: kopia w cache, potem kopia w repo, na końcu źródło (tylko gdy `fetch`)."""
    want = pin.get("sha256")
    files = cache_get(want) if want else None
    if files is None and want:
        copy_dir = root / ".ck-adlc" / "modules" / name
        if copy_dir.is_dir():
            with _suppress():
                local = read_dir(copy_dir)
                if digest(local) == want:
                    files = local
                    cache_put(files)
    if files is None:
        if not fetch:
            raise ModuleError(f"{name}: brak treści modułu w kopii lokalnej; uruchom ck update")
        src = source_of_pin(pin, root)
        if src.remote:
            _rev, files = fetch_remote(src.remote, pin.get("commit"))
        else:
            if not src.path.is_dir():
                raise ModuleError(f"{name}: brak katalogu {src.spec} (źródło lokalne)")
            files = read_dir(src.path)
        if want and digest(files) != want:
            raise ModuleError(f"{name}: treść w {pin.get('source')} różni się od przypiętej (suma {want[:12]}…); "
                              f"ck module update {name} przypnie nową wersję po sprawdzeniu")
        cache_put(files)
    mod = validate(files, name)
    if mod.name != name:
        raise ModuleError(f"przypięcie {name} wskazuje moduł {mod.name}")
    return mod


class _suppress:
    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return exc_type is not None and issubclass(exc_type, (ModuleError, OSError))


def pin_for(src: Source, mod: Module, commit: str | None) -> dict:
    pin = {"source": src.spec, "version": mod.version, "sha256": mod.digest}
    if commit:
        pin["commit"] = commit
    return pin


def fetch_source(src: Source) -> tuple[str | None, Module]:
    if src.remote:
        rev, files = fetch_remote(src.remote)
    else:
        rev, files = None, read_dir(src.path)
    mod = validate(files, src.spec)
    cache_put(files)
    return rev, mod


def newer_ref(src: Source) -> str | None:
    """Dla wersji `<prefiks>vX.Y.Z` najnowszy tag z tym prefiksem; dla gałęzi albo braku wersji: ta sama wersja."""
    ref = src.remote.ref if src.remote else None
    m = TAG_RE.match(ref or "")
    if not m:
        return ref
    tags = remote_tags(src.remote, m.group("prefix"))
    return tags[-1][1] if tags else ref


def generated(mods: list[Module], ck_dir: str) -> dict[str, bytes]:
    """Pliki w repo: kopia modułu w `.ck-adlc/modules/<nazwa>/` i skille w `.agents/skills/`."""
    out: dict[str, bytes] = {}
    for m in mods:
        for rel, data in m.files.items():
            out[f"{ck_dir}/modules/{m.name}/{rel}"] = data
        for skill, files in m.skills.items():
            if skill in m.path_skills:
                continue                     # tylko w kopii modułu: krok ścieżki czyta go wprost (ADR-0010)
            for rel, data in files.items():
                out[f".agents/skills/{skill}/{rel}"] = data
    return out
