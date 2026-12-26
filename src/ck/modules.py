"""Modules (plan, sections 4.6, 8, 9; ADR-0003, ADR-0008): source, fetching, checking and pinning.

A module is a directory with `ck-module.json`. Sources:

- `github:<owner>/<repo>/<directory>@<version>`: a directory in a git repo (a shared module repo or a separate repo,
  then the directory is `.`), e.g. `github:dbqm45/ck-adlc-modules/module-hello@module-hello/v0.1.0`;
- a local path (`./module-hello`): for working on a module; a project accepts only a path in the repo.

The pin (`adlc.lock.json` for the project, `.ck-adlc/me.lock.json` for the person): source, version, commit and content
checksum. The content is in `~/.ck-adlc/cache/modules/<checksum>.json`; `ck install` on a fresh clone fetches it by the
pin, so the team gets exactly the same files. The core runs nothing from a module: it copies files,
generates skills and commands, and checks.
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
RESERVED_COMMANDS = {"ck", "help", "init", "module"}    # core commands (current and from Phase 4)
MAX_FILES = 500
MAX_BYTES = 5 * 1024 * 1024
TEXT_EXT = {".md", ".txt", ".json", ".toml", ".yaml", ".yml", ".py", ".sh", ".ps1", ".js", ".ts", ".html", ".csv"}
SCRIPT_EXT = {".py", ".sh", ".bash", ".ps1", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl"}
TAG_RE = re.compile(r"^(?P<prefix>.*?)v(?P<version>\d+\.\d+\.\d+)$")


class ModuleError(Exception):
    """Module rejected or unavailable; the message says why and what to do."""


# ---------------------------------------------------------------- source


@dataclass(frozen=True)
class Source:
    spec: str                         # form in the pin (github:… or a path relative to the repo with `/`)
    remote: orgsource.Remote | None = None
    path: Path | None = None          # absolute, for a local source

    @property
    def local(self) -> bool:
        return self.remote is None

    def pattern_key(self) -> str:
        """String matched against `modules.sources`: `git:<host>/<owner>/<repo>/<directory>` or `path:<path>`."""
        if self.remote:
            sub = "" if self.remote.path in (".", "") else "/" + self.remote.path
            return f"git:{git_host()}/{self.remote.owner}/{self.remote.repo}{sub}"
        return f"path:{self.path.as_posix()}"


def git_host() -> str:
    base = os.environ.get("CK_GIT_BASE", "https://github.com/")
    if "://" in base:
        u = urlparse(base)
        if u.scheme == "file":
            return "file"                                  # local repo (tests, offline copies), not github.com
        return u.hostname or "github.com"
    m = re.match(r"^(?:[^@]+@)?([^:/]+)", base)          # git@github.com:
    return m.group(1) if m else "github.com"


def parse_source(spec: str, root: Path, cwd: Path | None = None) -> Source:
    if orgsource.is_remote(spec):
        try:
            remote = orgsource.parse(spec)
        except ValueError:
            raise ModuleError(f"invalid source {spec!r}; expected github:<owner>/<repo>/<directory>@<version>, "
                              "e.g. github:dbqm45/ck-adlc-modules/module-hello@module-hello/v0.1.0") from None
        return Source(spec, remote=remote)
    if re.match(r"^[a-z][a-z0-9+.-]*:", spec) and not re.match(r"^[A-Za-z]:[\\/]", spec):
        raise ModuleError(f"unknown source type {spec!r}; use github:… or a path to a module directory")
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
    """A local path in the repo (saved as relative): the team has it after cloning."""
    return src.local and src.spec.startswith(".")


def allowed(src: Source, entry: config.Entry | None) -> bool:
    """`modules.sources` restricts only once the organization or project sets it (a `narrow` list)."""
    if entry is None or not entry.bound:
        return True
    key = src.pattern_key()
    return any(key == pat or fnmatch.fnmatchcase(key, pat) for pat in entry.value)


# ---------------------------------------------------------------- content


def _normalize(rel: str, data: bytes) -> bytes:
    """Line endings as in the repo: the same checksum on Windows (autocrlf) and on Linux."""
    return data.replace(b"\r\n", b"\n") if Path(rel).suffix.lower() in TEXT_EXT else data


def digest(files: dict[str, bytes]) -> str:
    h = "".join(f"{rel}\0{sha256(data)}\n" for rel, data in sorted(files.items()))
    return sha256(h.encode("utf-8"))


def _check_size(files: dict[str, bytes], where: str) -> None:
    if len(files) > MAX_FILES:
        raise ModuleError(f"{where}: {len(files)} files, limit {MAX_FILES}")
    total = sum(len(d) for d in files.values())
    if total > MAX_BYTES:
        raise ModuleError(f"{where}: {total} B, limit {MAX_BYTES} B")


def read_dir(path: Path) -> dict[str, bytes]:
    if not (path / MANIFEST).is_file():
        raise ModuleError(f"{path}: {MANIFEST} missing; this is not a module directory")
    out: dict[str, bytes] = {}
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path).as_posix()
        parts = rel.split("/")
        if any(x in (".git", "__pycache__") for x in parts) or parts[-1] in (".DS_Store",):
            continue
        if p.is_symlink():
            raise ModuleError(f"{path}: {rel} is a symbolic link; a module must have regular files")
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
        raise ModuleError(f"git {args[0]}: no reply within {int(timeout)} s") from None
    except OSError as e:
        raise ModuleError(f"cannot run git: {e}") from None


def fetch_remote(remote: orgsource.Remote, commit: str | None = None, timeout: float = 120) -> tuple[str, dict[str, bytes]]:
    """Module directory from a repo: from the pinned commit or from a version. Returns (commit, files)."""
    want = commit or remote.ref or "HEAD"
    sub = "" if remote.path in (".", "") else remote.path.strip("/")
    with tempfile.TemporaryDirectory(prefix="ck-module-") as tmp:
        work = Path(tmp)
        _git(["init", "-q"], work, timeout)
        r = _git(["fetch", "-q", "--depth", "1", "--no-tags", remote.url, want], work, timeout)
        if r.returncode != 0:
            tail = (r.stderr.strip().splitlines() or ["(no message)"])[-1]
            raise ModuleError(f"could not fetch {remote.url} @ {want}: {tail}. Check repo access and the version")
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
                raise ModuleError(f"{remote.owner}/{remote.repo}/{sub}: "
                                  f"{rel} is a {'link' if mode == '120000' else kind}; "
                                  "a module must have regular files")
            if rel.split("/")[0] in (".git",) or "__pycache__" in rel.split("/"):
                continue
            blob = _git(["cat-file", "blob", sha], work, timeout, text=False)
            files[rel] = _normalize(rel, blob.stdout)
            _check_size(files, f"{remote.owner}/{remote.repo}/{sub}")
    if MANIFEST not in files:
        raise ModuleError(f"{remote.owner}/{remote.repo} @ {want} has no {sub + '/' if sub else ''}{MANIFEST}")
    return rev, files


def remote_tags(remote: orgsource.Remote, prefix: str, timeout: float = 60) -> list[tuple[tuple[int, ...], str]]:
    """Tags `<prefix>vX.Y.Z` (e.g. `module-hello/v0.2.0`), from the oldest version."""
    r = _git(["ls-remote", "--tags", "--refs", remote.url, f"refs/tags/{prefix}v*"], Path.cwd(), timeout)
    if r.returncode != 0:
        tail = (r.stderr.strip().splitlines() or ["(no message)"])[-1]
        raise ModuleError(f"could not read tags of {remote.url}: {tail}")
    out = []
    for line in r.stdout.splitlines():
        tag = line.split("\trefs/tags/", 1)[-1]
        m = TAG_RE.match(tag)
        if m and m.group("prefix") == prefix:
            out.append((migrations.vtuple(m.group("version")), tag))
    return sorted(out)


CATALOG_RE = re.compile(r"^github:([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/?$")


def catalog(entries: list[str], timeout: float = 60) -> tuple[list[dict], list[str]]:
    """Modules that can be enabled from the repos in `modules.catalog` (`github:<owner>/<repo>`, ADR-0008: directory
    `module-x/` and tags `module-x/vX.Y.Z`). For each module the latest version and its manifest.
    Returns (rows, errors); an error in one repo or module does not stop the rest."""
    rows: list[dict] = []
    errors: list[str] = []
    for entry in entries:
        m = CATALOG_RE.match(entry)
        if not m:
            errors.append(f"modules.catalog: invalid entry {entry!r}; expected github:<owner>/<repo>")
            continue
        owner, name_repo = m.groups()
        base = orgsource.Remote(owner, name_repo, ".", None)
        try:
            r = _git(["ls-remote", "--tags", "--refs", base.url, "refs/tags/module-*"], Path.cwd(), timeout)
        except ModuleError as e:
            errors.append(f"{entry}: {e}")
            continue
        if r.returncode != 0:
            tail = (r.stderr.strip().splitlines() or ["(no message)"])[-1]
            errors.append(f"{entry}: could not read tags: {tail}")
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
    if not p.is_file() or cache_get(d) is None:          # missing or damaged copy: write it again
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


# ---------------------------------------------------------------- manifest and checks


@dataclass
class Module:
    name: str
    version: str
    type: str
    description: str
    files: dict[str, bytes]
    requires: list[str]
    permissions: dict
    skills: dict[str, dict[str, bytes]] = field(default_factory=dict)     # skill name → files in its directory
    commands: dict[str, tuple[dict, str]] = field(default_factory=dict)   # command name → (frontmatter, content)
    agents: dict[str, "Agent"] = field(default_factory=dict)              # name in the tool (ck-…) → agent
    config: dict[str, dict] = field(default_factory=dict)                 # key `<prefix>.…` → setting spec
    hooks: list[dict] = field(default_factory=list)                       # provides.hooks (ADR-0011)
    path_skills: set[str] = field(default_factory=set)                    # invocation: path (not in the tool's list)
    slots: dict[str, dict] = field(default_factory=dict)                  # places for files of other modules (ADR-0026)
    fills: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # owner → slot → own files
    notes: list[str] = field(default_factory=list)

    @property
    def digest(self) -> str:
        return digest(self.files)


def core_ok(spec: str, version: str = __version__) -> bool:
    """`>=0.1 <1.0`, `>=0.2.0`, `==0.3.1`: conditions separated by a space or comma, all must be met."""
    def pad(t: tuple[int, ...]) -> tuple[int, ...]:
        return t + (0,) * (3 - len(t))
    have = pad(migrations.vtuple(version))
    for cond in re.split(r"[\s,]+", spec.strip()):
        if not cond:
            continue
        m = re.match(r"^(>=|<=|==|>|<|=)?\s*v?(\d+(?:\.\d+)*)$", cond)
        if not m:
            raise ModuleError(f"core: cannot parse condition {cond!r}; example \">=0.1 <1.0\"")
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
        raise ModuleError(f"{rel}: the file is not UTF-8") from None


TIERS = ("fast", "std", "deep")
CAPABILITIES = ("read", "edit", "shell", "web")
MCP_RE = re.compile(r"^mcp:[A-Za-z0-9_-]+$")
AGENT_KEYS = {"name", "description", "tier", "skills", "capabilities", "invocation", "reason"}


@dataclass
class Agent:
    """Agent in a neutral format (plan, section 9a); adapters translate it into tool files."""
    name: str                       # name in the tool, always with the ck- prefix
    description: str
    body: str
    module: str
    tier: str = "std"
    skills: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=lambda: ["read"])
    invocation: str = "auto"        # auto | explicit


def parse_agent(text: str, rel: str, module: str) -> tuple[Agent | None, list[str], list[str]]:
    """File `agents/<name>.md`: (agent or None, errors, notes)."""
    errors: list[str] = []
    notes: list[str] = []
    try:
        meta, body = formats.split_frontmatter(text)
    except formats.FormatError as e:
        return None, [f"{rel}: {e}"], []
    stem = rel.rsplit("/", 1)[-1][:-3]
    name = meta.get("name")
    if not isinstance(name, str) or not COMMAND_RE.match(name):
        errors.append(f"{rel}: name {name!r}; lowercase letters, digits and hyphens, "
                      "no ck- prefix (in the tool ck-<name>)")
    elif name != stem:
        errors.append(f"{rel}: name {name!r} must equal the file name {stem!r}")
    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errors.append(f"{rel}: description missing (the model reads it when choosing an agent)")
    elif len(desc) > 1024:
        errors.append(f"{rel}: description has {len(desc)} characters, limit 1024")
    tier = meta.get("tier", "std")
    if tier not in TIERS:
        errors.append(f"{rel}: tier {tier!r}; one of {', '.join(TIERS)}")
    skills = meta.get("skills", [])
    if not isinstance(skills, list) or not all(isinstance(x, str) and SKILL_RE.match(x) for x in skills):
        errors.append(f"{rel}: skills is a list of skill names ck-…")
        skills = []
    caps = meta.get("capabilities", ["read"])
    if not isinstance(caps, list) or not all(isinstance(c, str) and (c in CAPABILITIES or MCP_RE.match(c))
                                             for c in caps):
        errors.append(f"{rel}: capabilities is a list of {', '.join(CAPABILITIES)} or mcp:<server>")
        caps = ["read"]
    if "read" not in caps:
        caps = ["read", *caps]          # an agent that cannot read makes no sense; read is always there
    invocation = meta.get("invocation", "auto")
    if invocation not in ("auto", "explicit"):
        errors.append(f"{rel}: invocation {invocation!r}; auto or explicit")
    if not body.strip():
        errors.append(f"{rel}: no agent instructions below the frontmatter")
    # No personas (R6): a subagent only with a named reason, e.g. a reviewer's fresh context or a read-only
    # explorer. For now a note, so as not to block organizations' modules; from 0.8.0 an error.
    reason = meta.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        notes.append(f"{module}: {rel}: field reason missing (why a separate agent: fresh context, read-only, "
                     "another model); from 0.8.0 this will be an error")
    extra = sorted(set(meta) - AGENT_KEYS)
    if extra:
        notes.append(f"{module}: {rel}: fields {', '.join(extra)} are ignored (agent format: plan, section 9a)")
    if errors:
        return None, errors, notes
    return Agent(f"ck-{name}", desc.strip(), body.strip("\n") + "\n", module, tier, list(dict.fromkeys(skills)),
                 list(dict.fromkeys(caps)), invocation), [], notes


def unsafe_path(rel: str) -> bool:
    """A module file path that could leave its directory or mean something else on Windows."""
    if not rel or "\\" in rel or ":" in rel or rel.startswith("/") or "\0" in rel:
        return True
    return any(part in ("", ".", "..") for part in rel.split("/"))


GENERIC = {"helper", "helpers", "util", "utils", "misc", "tool", "tools", "common", "general", "skill", "skills",
           "base", "core", "main", "default", "stuff", "other", "agent", "assistant"}


def name_notes(skill: str) -> list[str]:
    """The name should say what the skill is for: Codex shows the model only names (measurement P1), and Claude, when
    the list overflows, cuts descriptions from the end of the alphabet."""
    words = skill[len("ck-"):].split("-")
    if len(words) == 1 and (words[0] in GENERIC or len(words[0]) < 4):
        return [f"skill {skill}: the name does not say what it is for; Codex sees only the name (e.g. "
                "ck-review-security instead of ck-helper)"]
    return []


HOOK_KEYS = {"event", "tools", "run", "timeoutSec"}


def parse_hooks(raw, files: dict[str, bytes]) -> tuple[list[dict], list[str]]:
    """`provides.hooks` (ADR-0011): neutral events, module scripts in Python."""
    from ck import modhooks

    if not isinstance(raw, list):
        return [], ["provides.hooks: a list of objects {event, run, tools, timeoutSec}"]
    out, errors = [], []
    for i, h in enumerate(raw):
        where = f"provides.hooks[{i}]"
        if not isinstance(h, dict):
            errors.append(f"{where}: expected an object")
            continue
        extra = sorted(set(h) - HOOK_KEYS)
        if extra:
            errors.append(f"{where}: unknown fields {', '.join(extra)}")
        event, run, tools = h.get("event"), h.get("run"), h.get("tools")
        if event not in modhooks.MODULE_EVENTS:
            errors.append(f"{where}: event {event!r}; allowed: {', '.join(modhooks.MODULE_EVENTS)}")
            continue
        if not isinstance(run, str) or not run.endswith(".py") or unsafe_path(run) or run not in files:
            errors.append(f"{where}: run {run!r}; a module script in Python (.py), path relative to the module "
                          "directory")
            continue
        if event == "pre-tool":
            if not isinstance(tools, list) or not tools or not all(t in modhooks.KINDS for t in tools):
                errors.append(f"{where}: tools: a non-empty list of {', '.join(modhooks.KINDS)}")
                continue
        elif tools is not None:
            errors.append(f"{where}: tools only for pre-tool")
            continue
        t = h.get("timeoutSec", 60)
        if not isinstance(t, int) or isinstance(t, bool) or not 1 <= t <= 600:
            errors.append(f"{where}: timeoutSec: an integer 1–600")
            continue
        out.append({"event": event, "tools": sorted(set(tools or []), key=modhooks.KINDS.index), "run": run,
                    "timeoutSec": t})
    return out, errors


SLOT_KEYS = {"help", "files", "template"}
SLOT_FILES = re.compile(r"\*\.[A-Za-z0-9]+")


def base(rel: str) -> str:
    return rel.rsplit("/", 1)[-1]


def parse_slots(raw, files: dict[str, bytes]) -> tuple[dict[str, dict], list[str]]:
    """`provides.slots` (ADR-0026): named places that other modules fill with files."""
    if not isinstance(raw, dict):
        return {}, ["provides.slots: an object {slot: {help, files, template}}"]
    out, errors = {}, []
    for name, spec in raw.items():
        where = f"provides.slots.{name}"
        if not COMMAND_RE.match(name):
            errors.append(f"{where}: a name is lowercase letters, digits and hyphens")
        elif not isinstance(spec, dict) or set(spec) != SLOT_KEYS or not all(isinstance(v, str) and v.strip() for v in spec.values()):
            errors.append(f"{where}: an object with exactly these texts: help, files, template")
        elif not SLOT_FILES.fullmatch(spec["files"]):
            errors.append(f"{where}: files {spec['files']!r}; the form is *.<extension>, e.g. *.md")
        elif spec["template"] not in files or not fnmatch.fnmatchcase(base(spec["template"]), spec["files"]):
            errors.append(f"{where}: template {spec['template']!r}; a file of the module that fits {spec['files']}")
        else:
            out[name] = dict(spec)
    return out, errors


def parse_fills(raw, files: dict[str, bytes], requires: list[str]) -> tuple[dict[str, dict[str, list[str]]], list[str]]:
    """`provides.fills` (ADR-0026): own files for the slots of other modules, as {owner: {slot: files}}."""
    if not isinstance(raw, dict):
        return {}, ["provides.fills: an object {module: {slot: [file patterns]}}"]
    out: dict[str, dict[str, list[str]]] = {}
    errors = []
    for owner, slots in raw.items():
        where = f"provides.fills.{owner}"
        if owner not in requires:
            errors.append(f"{where}: add {owner} to requires")
        if not isinstance(slots, dict) or not slots:
            errors.append(f"{where}: an object {{slot: [file patterns]}}")
            continue
        for slot, globs in slots.items():
            if not isinstance(globs, list) or not globs or not all(isinstance(g, str) for g in globs):
                errors.append(f"{where}.{slot}: a list of file patterns, e.g. [\"{slot}/*.md\"]")
                continue
            hits = {g: [rel for rel in files if fnmatch.fnmatchcase(rel, g)] for g in globs}
            errors += [f"{where}.{slot}: pattern {g!r} does not match any file" for g, hit in hits.items() if not hit]
            out.setdefault(owner, {})[slot] = found = sorted({rel for hit in hits.values() for rel in hit})
            names = [base(rel).lower() for rel in found]
            errors += [f"{where}.{slot}: two files are named {n}" for n in sorted({n for n in names if names.count(n) > 1})]
    return out, errors


def stems(rels: list[str]) -> list[str]:
    return sorted(base(rel).rsplit(".", 1)[0] for rel in rels)


def links(mod: Module) -> dict:
    """What the module offers to others and adds to them, for `--json`; no field without content."""
    fills = {owner: {slot: stems(rels) for slot, rels in slots.items()} for owner, slots in mod.fills.items()}
    return {**({"slots": mod.slots} if mod.slots else {}), **({"fills": fills} if fills else {})}


def link_lines(found: dict) -> list[str]:
    """The same for a person."""
    return [f"slot {name} ({spec['files']}): {spec['help']}" for name, spec in (found.get("slots") or {}).items()] + [
        f"adds to {owner}: " + "; ".join(f"{slot} {', '.join(names)}" for slot, names in slots.items())
        for owner, slots in (found.get("fills") or {}).items()]


def validate(files: dict[str, bytes], where: str = "module") -> Module:
    """Manifest and structure (plan, section 8). Every error is a refusal; notes go to `Module.notes`."""
    bad = sorted(rel for rel in files if unsafe_path(rel))
    if bad:
        raise ModuleError(f"{where}: file names not allowed (.., absolute path, \\ or :): {', '.join(bad[:5])}")
    errors: list[str] = []
    try:
        m = json.loads(_text(files, MANIFEST)) if MANIFEST in files else None
    except ValueError as e:
        raise ModuleError(f"{where}: {MANIFEST}: invalid JSON ({e})") from None
    if not isinstance(m, dict):
        raise ModuleError(f"{where}: {MANIFEST} missing or not a JSON object")
    name, version, typ = m.get("name"), m.get("version"), m.get("type")
    if not isinstance(name, str) or not NAME_RE.match(name):
        errors.append(f"name: {name!r}; the name has the form module-<name> (lowercase letters, digits, hyphens)")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        errors.append(f"version: {version!r}; a SemVer version, e.g. 0.1.0")
    if not isinstance(typ, str) or not typ:
        errors.append("type: missing; the type is informational, e.g. knowledge, workflow, tool, example")
    desc = m.get("description", "")
    if not isinstance(desc, str):
        errors.append("description: expected text")
    core = m.get("core", "")
    if not isinstance(core, str) or not core:
        errors.append("core: core version range missing, e.g. \">=0.1 <1.0\"")
    else:
        try:
            if not core_ok(core):
                errors.append(f"core: the module requires core {core}, but ck is {__version__}; "
                              "update ck (ck update --self)")
        except ModuleError as e:
            errors.append(str(e))
    requires = m.get("requires", [])
    if not isinstance(requires, list) or not all(isinstance(x, str) and NAME_RE.match(x) for x in requires):
        errors.append("requires: a list of module names (module-…)")
        requires = []
    perms = m.get("permissions", {})
    if not isinstance(perms, dict):
        errors.append("permissions: expected an object {network, env, timeoutSec}")
        perms = {}
    if not isinstance(perms.get("network", False), bool):
        errors.append("permissions.network: true or false")
    env = perms.get("env", [])
    if not isinstance(env, list) or not all(isinstance(x, str) for x in env):
        errors.append("permissions.env: a list of variable names")
    provides = m.get("provides", {})
    if not isinstance(provides, dict):
        errors.append("provides: expected an object")
        provides = {}

    mod = Module(name if isinstance(name, str) else "?", version if isinstance(version, str) else "?",
                 typ if isinstance(typ, str) else "?", desc if isinstance(desc, str) else "", files,
                 list(requires), {"network": bool(perms.get("network", False)), "env": list(env or []),
                                  "timeoutSec": perms.get("timeoutSec", 60)})

    globs = provides.get("skills", [])
    if not isinstance(globs, list) or not all(isinstance(g, str) for g in globs):
        errors.append("provides.skills: a list of directory patterns, e.g. [\"skills/*\"]")
        globs = []
    dirs = sorted({rel.rsplit("/", 1)[0] for rel in files if rel.endswith("/SKILL.md")})
    for g in globs:
        hit = [d for d in dirs if fnmatch.fnmatchcase(d, g.rstrip("/"))]
        if not hit:
            errors.append(f"provides.skills: pattern {g!r} does not match any directory with SKILL.md")
        for d in hit:
            skill = d.rsplit("/", 1)[-1]
            if not SKILL_RE.match(skill):
                errors.append(f"{d}: a skill name has the ck- prefix (harness namespace), e.g. ck-{skill}")
                continue
            if skill in mod.skills:
                errors.append(f"{d}: second skill named {skill}")
                continue
            try:
                meta, _body = formats.split_frontmatter(_text(files, f"{d}/SKILL.md"))
            except formats.FormatError as e:
                errors.append(f"{d}/SKILL.md: {e}")
                continue
            if meta.get("name") != skill:
                errors.append(f"{d}/SKILL.md: name {meta.get('name')!r} must equal the directory name {skill!r}")
            d_text = meta.get("description")
            if not isinstance(d_text, str) or not d_text.strip():
                errors.append(f"{d}/SKILL.md: description missing (the model reads it when choosing a skill)")
            elif len(d_text) > 1024:
                errors.append(f"{d}/SKILL.md: description has {len(d_text)} characters, limit 1024")
            inv = meta.get("invocation", "model")
            if inv not in ("model", "path"):
                errors.append(f"{d}/SKILL.md: invocation {inv!r}; model (default) or path (loaded by the task "
                              "path, not in the tool's skill list)")
            elif inv == "path":
                mod.path_skills.add(skill)
            else:
                mod.notes += name_notes(skill)
            prefix = d + "/"
            mod.skills[skill] = {rel[len(prefix):]: data for rel, data in files.items() if rel.startswith(prefix)}

    cmds = provides.get("commands", [])
    if not isinstance(cmds, list) or not all(isinstance(c, str) for c in cmds):
        errors.append("provides.commands: a list of command names, e.g. [\"hello\"]")
        cmds = []
    for c in cmds:
        if not COMMAND_RE.match(c):
            errors.append(f"provides.commands: {c!r}; a name is lowercase letters, digits and hyphens "
                          f"(in the tool /ck:{c})")
            continue
        if c in RESERVED_COMMANDS:
            errors.append(f"provides.commands: {c!r} is a core command")
            continue
        rel = f"commands/{c}.md"
        if rel not in files:
            errors.append(f"provides.commands: file {rel} missing")
            continue
        try:
            meta, body = formats.split_frontmatter(_text(files, rel))
        except formats.FormatError as e:
            errors.append(f"{rel}: {e}")
            continue
        if not isinstance(meta.get("description"), str) or not meta["description"].strip():
            errors.append(f"{rel}: description missing")
            continue
        mod.commands[c] = ({"description": meta["description"]}, body.strip("\n") + "\n")

    aglobs = provides.get("agents", [])
    if not isinstance(aglobs, list) or not all(isinstance(g, str) for g in aglobs):
        errors.append("provides.agents: a list of file patterns, e.g. [\"agents/*.md\"]")
        aglobs = []
    agent_files = sorted(rel for rel in files if rel.endswith(".md") and "/" in rel)
    for g in aglobs:
        hit = [rel for rel in agent_files if fnmatch.fnmatchcase(rel, g)]
        if not hit:
            errors.append(f"provides.agents: pattern {g!r} does not match any .md file")
        for rel in hit:
            agent, errs, notes = parse_agent(_text(files, rel), rel, mod.name)
            errors += errs
            mod.notes += notes
            if agent is None:
                continue
            if agent.name in mod.agents:
                errors.append(f"{rel}: second agent named {agent.name}")
                continue
            mod.agents[agent.name] = agent
    if "config" in provides:
        cfg = provides["config"]
        rel = cfg.get("schema") if isinstance(cfg, dict) else None
        if not isinstance(cfg, dict) or set(cfg) != {"schema"} or not isinstance(rel, str):
            errors.append("provides.config: expected an object {\"schema\": \"config.schema.json\"}; default "
                          "values are in the schema (the default field of each key)")
        elif unsafe_path(rel) or rel not in files:
            errors.append(f"provides.config: schema file {rel} missing")
        elif not NAME_RE.match(mod.name):
            pass                                   # the name error is already on the list
        else:
            try:
                raw = json.loads(_text(files, rel))
            except ValueError as e:
                errors.append(f"{rel}: invalid JSON ({e})")
            else:
                mod.config, errs = config.module_schema(mod.name, raw)
                errors += [f"{rel}: {e}" for e in errs]
    for ag in mod.agents.values():
        bad = sorted(set(ag.skills) & mod.path_skills)
        if bad:
            errors.append(f"agent {ag.name}: skills {', '.join(bad)} have invocation: path, so they are not in the "
                          "tool's list; the agent reads them from .ck-adlc/modules/<module>/skills/<skill>/SKILL.md "
                          "(put this in the content)")
    if "hooks" in provides:
        mod.hooks, errs = parse_hooks(provides["hooks"], files)
        errors += errs
    if "slots" in provides:
        mod.slots, errs = parse_slots(provides["slots"], files)
        errors += errs
    if "fills" in provides:
        mod.fills, errs = parse_fills(provides["fills"], files, requires)
        errors += errs
    if errors:
        raise ModuleError(f"{where} rejected:\n" + "\n".join(f"  - {e}" for e in errors))
    return mod


# ---------------------------------------------------------------- audit (from tf `skill_audit.py`, no model or network)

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
    """Typical threat patterns in module files. `high` is a refusal to install; the rest are warnings for the human.
    The audit does not replace reading a module before enabling it in the team."""
    out: list[Finding] = []
    for rel, data in sorted(mod.files.items()):
        ext = Path(rel).suffix.lower()
        if ext in BINARY_EXT or b"\0" in data[:4096]:
            out.append(Finding("medium", "binary-file", rel, 0, "binary file: check its origin and what it does"))
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            out.append(Finding("medium", "binary-file", rel, 0, "the file is not UTF-8 text"))
            continue
        script = ext in SCRIPT_EXT
        for i, line in enumerate(text.splitlines(), 1):
            if HIDDEN_RE.search(line):
                out.append(Finding("high", "hidden-unicode", rel, i, "invisible characters or a text direction change"))
            if INJECTION_RE.search(line):
                out.append(Finding("high", "prompt-injection", rel, i,
                                   "an instruction that bypasses the rules or hides actions from the user"))
            if CURL_SH_RE.search(line):
                out.append(Finding("high", "curl-pipe-shell", rel, i, "downloading and running code from the network"))
            if SECRET_RE.search(line):
                out.append(Finding("high", "secret-access", rel, i, "a reference to files with keys and credentials"))
            if script and NETWORK_RE.search(line) and not mod.permissions.get("network"):
                out.append(Finding("high", "network-undeclared", rel, i,
                                   "the script connects to the network, but the manifest has "
                                   "permissions.network = false"))
            if script and EXEC_RE.search(line):
                out.append(Finding("medium", "dynamic-exec", rel, i, "running code built on the fly"))
            if BASE64_RE.search(line):
                out.append(Finding("medium", "long-base64", rel, i, "a long base64 string: it may hide content"))
    if "*" in (mod.permissions.get("env") or []):
        out.append(Finding("medium", "env-all", "ck-module.json", 0,
                           "permissions.env = [\"*\"]: module hooks see the whole environment, "
                           "including tokens and keys"))
    for skill, files in mod.skills.items():
        meta, _ = formats.split_frontmatter(files["SKILL.md"].decode("utf-8"))
        if "hooks" in meta:
            out.append(Finding("medium", "frontmatter-hooks", f"skills/{skill}/SKILL.md", 0,
                               "the skill registers hooks: the core guards do not see what they do"))
        tools = str(meta.get("allowed-tools", ""))
        if re.search(r"\bBash\b(?!\()|\*", tools):
            out.append(Finding("medium", "broad-allowed-tools", f"skills/{skill}/SKILL.md", 0,
                               f"allowed-tools {tools!r} gives broad permissions without asking"))
    for a in mod.agents.values():
        if "shell" in a.capabilities and ("web" in a.capabilities or any(c.startswith("mcp:") for c in a.capabilities)):
            out.append(Finding("medium", "agent-shell-network", f"agents/{a.name[3:]}.md", 0,
                               "the agent has a shell and network access: it can take data out of the repo"))
    return out


# ---------------------------------------------------------------- set of modules


def collisions(mods: list[Module], core_skills: set[str]) -> list[str]:
    """Name collisions between modules and with the core, missing dependencies, and files that do not fit a slot."""
    errors: list[str] = []
    seen_skill: dict[str, str] = {s: "core" for s in core_skills}
    seen_cmd: dict[str, str] = {c: "core" for c in RESERVED_COMMANDS}
    seen_agent: dict[str, str] = {}
    names = {m.name for m in mods}
    for m in mods:
        for s in m.skills:
            if s in seen_skill:
                errors.append(f"{m.name}: skill {s} is already in {seen_skill[s]}")
            seen_skill.setdefault(s, m.name)
        for c in m.commands:
            if c in seen_cmd:
                errors.append(f"{m.name}: command /ck:{c} is already in {seen_cmd[c]}")
            seen_cmd.setdefault(c, m.name)
        for r in m.requires:
            if r not in names:
                errors.append(f"{m.name} requires module {r}; add it first (ck module add …)")
        for a in m.agents:
            if a in seen_agent:
                errors.append(f"{m.name}: agent {a} is already in {seen_agent[a]}")
            seen_agent.setdefault(a, m.name)
    by_name = {m.name: m for m in mods}
    for m in mods:
        visible = set(core_skills) | set(m.skills)
        for r in m.requires:
            visible |= set(by_name[r].skills) if r in by_name else set()
        for a in m.agents.values():
            for s in a.skills:
                if s not in visible:
                    errors.append(f"{m.name}: agent {a.name} uses skill {s}, provided by neither the core, the module "
                                  f"nor the modules in requires")
    given: dict[tuple[str, str, str], str] = {}
    for m in mods:
        for owner, slot, rel in ((o, s, rel) for o, slots in m.fills.items() for s, rels in slots.items() for rel in rels):
            if owner not in by_name:
                continue                             # already on the list: a missing module from requires
            spec, name = by_name[owner].slots.get(slot), base(rel)
            if spec is None:
                line = f"{m.name}: fills the slot {slot} of {owner}, which has no such slot (it has: {', '.join(by_name[owner].slots) or 'none'})"
                errors += [] if line in errors else [line]
            elif not fnmatch.fnmatchcase(name, spec["files"]):
                errors.append(f"{m.name}: {rel} does not fit the slot {slot} of {owner}, which takes {spec['files']}")
            elif given.setdefault((owner, slot, name.lower()), m.name) != m.name:
                errors.append(f"{m.name}: {rel} in the slot {slot} of {owner}: {given[owner, slot, name.lower()]} already has a file with this name")
    # Codex and Copilot get a command as the skill `ck-<command>`: it must not have the name of a skill.
    for c, owner in seen_cmd.items():
        if f"ck-{c}" in seen_skill and c not in RESERVED_COMMANDS:
            errors.append(f"{owner}: command /ck:{c} in Codex and Copilot is the skill ck-{c}, and such a skill is in "
                          f"{seen_skill[f'ck-{c}']}; rename the command or the skill")
    return errors


def check_with(mod: Module, there: list[Module], core_skills: set[str]) -> tuple[list[str], list[str]]:
    """(errors, notes) of one module next to `there`, the installed ones from its `requires`. What depends on a module that is
    not there is a note: `collisions` gets a stand-in for it that has everything this module uses."""
    missing = [n for n in mod.requires if n not in {m.name for m in there} | {mod.name}]
    notes = [f"not checked here: {n}, which is not installed" for n in missing]
    stands = [Module(n, "", "", "", {}, [], {}, slots={s: {"files": "*"} for s in mod.fills.get(n, {})}) for n in missing]
    notes += [f"not checked here: the slot {s} of {m.name}" for m in stands for s in m.slots]
    if stands:
        seen = set(core_skills).union(mod.skills, *(m.skills for m in there))
        unknown = sorted({s for a in mod.agents.values() for s in a.skills} - seen)
        stands[0].skills = {s: {} for s in unknown}
        notes += [f"not checked here: the skill {s} of an agent" for s in unknown]
    before = collisions(there, core_skills)          # e.g. a module that one of them requires
    return [e for e in collisions([*there, *stands, mod], core_skills) if e not in before], notes


# ---------------------------------------------------------------- a new module


# where a module cannot be created: git, the harness and the folders of the tools (the guard protects them)
NOT_FOR_MODULES = {".git", ".ck-adlc", ".agents", ".claude", ".codex", ".gemini", ".copilot", ".github", ".husky"}


def new_files(name: str, owner: Module | None = None) -> dict[str, bytes]:
    """A module that passes the check unchanged: with an example for each slot of `owner`, or with one command."""
    if not NAME_RE.match(name):
        raise ModuleError(f"{name!r}: the name of the directory is the name of the module, in the form module-<name> (lowercase "
                          "letters, digits, hyphens)")
    if owner is not None and not owner.slots:
        raise ModuleError(f"{owner.name} has no slots, so there is nothing to add to it")
    short = name[len("module-"):]
    files: dict[str, bytes] = {}
    if owner is None:
        command = f"{short}-example" if short in RESERVED_COMMANDS else short
        files[f"commands/{command}.md"] = (f"---\ndescription: \"{command}: what this command does, in one sentence\"\n---\n"
                                           "Describe here, step by step, what the agent has to do.\n\nUser arguments: {{args}}\n").encode()
        provides: dict = {"commands": [command]}
    else:
        provides = {"fills": {owner.name: {}}}
        for slot, spec in owner.slots.items():
            rel = f"{slot}/{short}{spec['files'][1:]}"
            files[rel] = owner.files[spec["template"]].replace(b"{{name}}", short.encode())
            provides["fills"][owner.name][slot] = [f"{slot}/{spec['files']}"]
    major = migrations.vtuple(__version__)
    manifest = {"name": name, "version": "0.1.0", "type": "knowledge", "description": f"{short}: what this module adds, in one sentence.",
                "core": f">={'.'.join(map(str, major[:3]))} <{major[0] + 1}.0", "requires": [owner.name] if owner else [],
                "provides": provides, "permissions": {"network": False, "env": []}}
    files = {MANIFEST: (json.dumps(manifest, indent=2) + "\n").encode(), **files}
    validate(files, name)
    return files


def new_place(raw: str, root: Path, cwd: Path | None = None) -> Path:
    """The directory of a new module: empty, in the repo and outside the protected places."""
    path = Path(os.path.realpath((cwd or Path.cwd()) / raw))
    try:
        parts = path.relative_to(Path(os.path.realpath(root))).parts
    except ValueError:
        raise ModuleError(f"{raw} is outside the repo") from None
    bad = [p for p in parts if p.lower().rstrip(". ") in NOT_FOR_MODULES]
    if bad:
        raise ModuleError(f"{raw} is in {bad[0]}/, which belongs to git, to the harness or to a tool; choose another place, e.g. ./modules/{path.name}")
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise ModuleError(f"{raw} exists and is not an empty directory")
    return path


def read_me_lock(root: Path) -> dict:
    try:
        data = read_json(root / ME_LOCK, {}) or {}
    except JsonError:
        return {"modules": {}}
    return data if isinstance(data, dict) else {"modules": {}}


def enabled_by_layer(resolved: config.Resolved) -> dict[str, list[str]]:
    """Who enabled which modules (layer name → list), from the raw settings layers."""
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
    """Modules that should be in the repo: enabled or required, with a pin. Returns (name → pin with
    the `scope` field, names without a pin)."""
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
    """Module content by its pin: the cached copy, then the copy in the repo, finally the source (only if `fetch`)."""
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
            raise ModuleError(f"{name}: module content missing in the local copy; run ck update")
        src = source_of_pin(pin, root)
        if src.remote:
            _rev, files = fetch_remote(src.remote, pin.get("commit"))
        else:
            if not src.path.is_dir():
                raise ModuleError(f"{name}: directory {src.spec} missing (local source)")
            files = read_dir(src.path)
        if want and digest(files) != want:
            raise ModuleError(f"{name}: the content in {pin.get('source')} differs from the pinned one "
                              f"(checksum {want[:12]}…); "
                              f"ck module update {name} pins the new version after a check")
        cache_put(files)
    mod = validate(files, name)
    if mod.name != name:
        raise ModuleError(f"the pin of {name} points to module {mod.name}")
    return mod


def verify_required(root: Path, names: list[str]) -> list[str]:
    """Check for CI (`ck info --require-modules`): the project itself requires the modules, each has a pin in the lock and
    the source still has exactly the pinned content. Reads the source, not the local copies."""
    try:
        project, lock = read_json(root / config.PROJECT_FILE, {}) or {}, read_json(root / "adlc.lock.json", {}) or {}
    except JsonError as e:
        return [f"modules: {e}"]
    required, pins = config.get_path(project, "modules.required"), lock.get("modules") or {}
    out = []
    for n in names:
        if n not in (required if isinstance(required, list) else []):
            out.append(f"{n} is not in modules.required of {config.PROJECT_FILE}")
        pin = pins.get(n)
        if not isinstance(pin, dict):
            out.append(f"{n} has no pin in adlc.lock.json")
            continue
        try:
            src = source_of_pin(pin, root)
            files = fetch_remote(src.remote, pin.get("commit"))[1] if src.remote else read_dir(src.path)
            if digest(files) != pin.get("sha256"):
                out.append(f"{n}: the content in {pin.get('source')} differs from the pin in adlc.lock.json")
        except (ModuleError, OSError) as e:
            out.append(f"{n}: {e}")
    return out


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
    """For version `<prefix>vX.Y.Z` the latest tag with this prefix; for a branch or no version: the same version."""
    ref = src.remote.ref if src.remote else None
    m = TAG_RE.match(ref or "")
    if not m:
        return ref
    tags = remote_tags(src.remote, m.group("prefix"))
    return tags[-1][1] if tags else ref


def generated(mods: list[Module], ck_dir: str) -> dict[str, bytes]:
    """Files in the repo: the module copy in `.ck-adlc/modules/<name>/` and skills in `.agents/skills/`."""
    out: dict[str, bytes] = {}
    for m in mods:
        for rel, data in m.files.items():
            out[f"{ck_dir}/modules/{m.name}/{rel}"] = data
        for skill, files in m.skills.items():
            if skill in m.path_skills:
                continue                     # only in the module copy: the path step reads it directly (ADR-0010)
            for rel, data in files.items():
                out[f".agents/skills/{skill}/{rel}"] = data
    return out
