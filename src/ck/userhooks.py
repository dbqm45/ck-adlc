"""Hooks at the user level for Claude Code sessions with several repos (ADR-0020).

A cloud session with several repos starts above the clones and does not read the hooks of a repo. `ck hooks on` adds the
same hooks with `--user` to the settings of the person. This module has what they share:

- the command `ck hooks on|off|status`;
- the known repos: those with ck in the start folder (`CLAUDE_PROJECT_DIR`) down to three levels, their worktrees and the
  repo of the current folder; read from the file system, without running git, because this happens before every tool call;
- the repos an event concerns;
- the record of the session: which hooks ran in it, so that `ck info` can say when they do not run.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shlex
import shutil
import sys
import threading
import time
from pathlib import Path

from ck import config, fsutil

# Seconds: the time limit in the settings, and the shorter budget of ck. The tool lets everything through when its limit
# is exceeded, so ck has to answer first.
TIMEOUT = {"guard": 20, "pre-tool": 60, "stop": 600}
BUDGET = {"guard": 15, "pre-tool": 50, "stop": 570}
LEVELS = 3
SKIP = {".git", "node_modules", ".venv", "venv", "__pycache__", ".tox", ".cache", ".ck-adlc", ".gradle", ".next"}
SYSTEM_DIRS = {"proc", "sys", "dev"}              # skipped only when the session starts in the root of the file system
KEEP_DAYS = 7


class HooksError(Exception):
    """`ck hooks` cannot change the settings; nothing was written."""


def expired(deadline: float | None) -> bool:
    return deadline is not None and time.monotonic() >= deadline


# ---------------------------------------------------------------- repos on the disk


def git_dir(root: Path) -> Path | None:
    """The git directory of a working directory with its root in `root`, or None."""
    dot = root / ".git"
    try:
        if dot.is_dir():
            return dot if os.path.lexists(dot / "HEAD") else None
        text = dot.read_text(encoding="utf-8", errors="replace").strip() if dot.is_file() else ""
    except OSError:
        return None
    if not text.startswith("gitdir:"):
        return None
    target = root / text[len("gitdir:"):].strip()
    return Path(os.path.realpath(target)) if target.is_dir() else None


def _common(gdir: Path) -> Path:
    try:
        return Path(os.path.realpath(gdir / (gdir / "commondir").read_text(encoding="utf-8").strip()))
    except (OSError, UnicodeDecodeError):
        return Path(os.path.realpath(gdir))


def _own_ck(root: Path) -> bool:
    return (root / config.PROJECT_FILE).is_file() or (root / ".ck-adlc" / "manifest.json").is_file()


def settings_root(root: Path) -> Path | None:
    """The folder with the ck settings of a repo: the repo, or the main repo of a worktree (private mode keeps the ck files
    out of git, so a worktree does not have them). None: a repo without ck."""
    if _own_ck(root):
        return root
    gdir = git_dir(root)
    common = _common(gdir) if gdir else None
    if common is not None and common.name == ".git" and common.parent != root and _own_ck(common.parent):
        return common.parent
    return None


def _worktrees(root: Path) -> list[Path]:
    gdir = git_dir(root)
    out = []
    try:
        for d in sorted((_common(gdir) / "worktrees").iterdir()) if gdir else []:
            out.append((d / (d / "gitdir").read_text(encoding="utf-8").strip()).parent)
    except (OSError, UnicodeDecodeError):
        pass
    return [p for p in out if git_dir(p)]


def enclosing(path: Path) -> list[Path]:
    """Repos with the path inside, the innermost first; both for the path as written and with links resolved."""
    out: dict[Path, None] = {}
    for form in dict.fromkeys((os.path.normpath(path), os.path.realpath(path))):
        for p in (Path(form), *Path(form).parents):
            if git_dir(p):
                out.setdefault(Path(os.path.realpath(p)))
    return list(out)


def label(root: Path, start: Path | None) -> str:
    """The name of a repo in messages: relative to the start folder, or the whole path outside it."""
    try:
        return root.relative_to(os.path.realpath(start)).as_posix() if start else root.as_posix()
    except ValueError:
        return root.as_posix()


def known_repos(start: Path | None, cwd: Path, deadline: float | None = None) -> list[Path]:
    """The known repos in the order of names. Raises TimeoutError when the time runs out."""
    found: dict[Path, None] = {}

    def add(root: str | Path) -> None:
        if git_dir(Path(root)):
            for p in (Path(root), *_worktrees(Path(root))):
                found.setdefault(Path(os.path.realpath(p)))

    def visit(folder: str, level: int) -> None:
        if expired(deadline):
            raise TimeoutError("finding the repos in the start folder took too long")
        try:
            with os.scandir(folder) as entries:
                dirs = [(e.name, e.path, e.is_symlink()) for e in entries if e.name != ".git" and e.is_dir()]
        except OSError:
            return
        for name, path, link in dirs:
            if os.path.lexists(os.path.join(path, ".git")):
                add(path)
            if level < LEVELS and not link and name not in SKIP \
                    and not (name in SYSTEM_DIRS and folder == os.path.dirname(folder)):
                visit(path, level + 1)

    if start is not None:
        visit(os.path.realpath(start), 1)
    for p in enclosing(cwd):
        found.setdefault(p)
    return sorted((p for p in found if settings_root(p)), key=lambda p: label(p, start))


def start_folder() -> Path | None:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    return Path(env) if env and Path(env).is_dir() else None


def active(cwd: Path, deadline: float | None = None, session: str = "") -> tuple[Path, list[Path]] | None:
    """(start folder, known repos) when the user-level hooks work in this session, otherwise None: they are silent when the
    session started in a repo (its own hooks work there) or when there is no repo with ck. A `.git` that appears in the start
    folder later does not turn them off: a session in which they already ran did not start in a repo."""
    start = start_folder()
    if start is None or enclosing(start) and not worked(session, start):
        return None
    known = known_repos(start, cwd, deadline)
    return (start, known) if known else None


# ---------------------------------------------------------------- repos an event concerns

CD = {"cd", "pushd", "chdir", "set-location", "push-location", "sl"}
UNKNOWN = re.compile(r"[$`*?\[{\x0e]")
GIT_ELSEWHERE = re.compile(r"\bGIT_(?:DIR|WORK_TREE|COMMON_DIR)=|\benv\b[^;&|\n]*\s(?:-C|--chdir)\b|\bcore\.worktree=")
TOP = re.compile(r"\$\(\s*git\s+rev-parse\s+--show-toplevel\s*\)|`\s*git\s+rev-parse\s+--show-toplevel\s*`")
TOP_MARK = "\x0e"                                  # stands for the root of the current repo in a command


class _Folders:
    """Folders a shell command works in. It errs on the side of more: a folder after any earlier `cd` counts, and what
    cannot be worked out sets `unknown` (then the event concerns every known repo)."""

    def __init__(self, command: str, cwd: Path):
        from ck import guard

        self.bases, self.extra, self.calls, self.made = [cwd], [], [], []
        self.unknown = bool(GIT_ELSEWHERE.search(command))
        self.moved = bool(re.search(r"\bPWD=", command))
        for words in guard.commands(TOP.sub(TOP_MARK, command)):
            self._command(words)

    def _command(self, words: list[str]) -> None:
        from ck import guard

        first = True                                              # nothing but `env`, `if`, options before the word
        for i, word in enumerate(words):
            name, args = guard.base_name(word), words[i + 1:]
            if first and name in CD:
                return self._cd(args)
            if first and name == "mkdir":
                self.made += [Path(os.path.normpath(b / a)) for b in self.bases for a in args if not a.startswith("-")]
                return None
            if name in ("git", "gh") and (i == 0 or guard.is_lead(words[0])):
                end = next((k for k, a in enumerate(args) if a and all(c in "<>&" for c in a)), len(args))
                end -= end < len(args) and args[end - 1:end] in (["1"], ["2"])                # `2>&1`
                self.calls.append([name, *(a.replace(TOP_MARK, "$(git rev-parse --show-toplevel)")
                                           for a in args[:end] if a != "`")])
            first = first and (guard.is_lead(word) or bool(re.match(r"-|\d", word)))
            if name == "git":
                return self._git(args)
            if name == "make":
                return self._make(args)
            if name == "gh":
                return self._gh(words[:i], args)

    def _resolve(self, raw: str, bases: list[Path]) -> list[Path]:
        from ck import guard

        raw = os.path.expanduser(guard.HOME_VAR.sub(lambda _m: Path.home().as_posix(), raw))
        if not self.moved:
            raw = re.sub(r"^\$(?:PWD|\{PWD\})(?=/|$)", ".", raw)
        if raw.startswith(TOP_MARK):
            raw, bases = "." + raw[1:], [r[0] for r in map(enclosing, bases) if r]
        if UNKNOWN.search(raw):
            self.unknown = True
            return []
        out = [Path(os.path.normpath(b / raw)) for b in bases]
        out = [p for p in dict.fromkeys(out) if p.is_dir() or any(m.is_relative_to(p) for m in self.made)]
        self.unknown = self.unknown or not out                    # e.g. a clone that the same command makes
        return out

    def _cd(self, args: list[str]) -> None:
        dest = next((a for a in args if a == "-" or not a.startswith("-")), "~")
        if dest == "-":
            self.unknown = True
        else:
            self.bases += [p for p in self._resolve(dest, self.bases) if p not in self.bases]

    def _git(self, args: list[str]) -> None:
        bases, chosen, i = self.bases, False, 0
        while i < len(args) and args[i].startswith("-"):
            opt, eq, value = args[i].partition("=")
            if opt in ("-C", "--git-dir", "--work-tree"):
                if not eq:
                    i += 1
                    value = args[i] if i < len(args) else ""
                got = self._resolve(value, bases)
                self.extra += got
                chosen = True
                if opt == "-C":
                    bases = got
                if not any(enclosing(p) for p in got):
                    self.unknown = True
            elif opt == "-c":
                i += 1
            i += 1
        if not chosen and args[i:i + 1] in (["push"], ["merge"]) and not any(enclosing(p) for p in bases):
            self.unknown = True

    def _make(self, args: list[str]) -> None:
        for i, a in enumerate(args):
            if a in ("-C", "--directory"):
                self.extra += self._resolve(args[i + 1] if i + 1 < len(args) else "", self.bases)
            elif a.startswith("--directory=") or re.match(r"-C.", a):
                self.extra += self._resolve(a.partition("=")[2] if "=" in a else a[2:], self.bases)

    def _gh(self, before: list[str], args: list[str]) -> None:
        named = any(re.match(r"-R|--repo\b", a) or "://" in a or "github.com/" in a for a in args)
        if named or args[:1] == ["api"] or any(w.startswith("GH_REPO=") for w in before) \
                or not any(enclosing(p) for p in self.bases):
            self.unknown = True


def visible_command(command: str, cwd: Path) -> str:
    """The command for the scripts of the modules, which split it only at `;`, `&` and `|`: `git` and `gh` calls hidden in a
    subshell, a string for another shell or after `env -C` are added at the end as lines of their own."""
    seen = []
    for part in re.split(r"[;|\n&]", command):
        try:
            seen.append(shlex.split(part))
        except ValueError:
            continue
    hidden = [c for c in _Folders(command, cwd).calls if c not in seen]
    return "\n".join([command, *map(shlex.join, hidden)])


def split_variable(raw: str) -> str | None:
    """The part of a path after a variable or a substitution (`"$D/adlc.config.json"` -> `adlc.config.json`), or None when
    the path has none. `$HOME` is not one: the guard knows it."""
    from ck import guard

    text = guard.HOME_VAR.sub("~", raw).replace("\\", "/")
    at = max(text.rfind("$"), text.rfind("`"), text.rfind(")") if "$(" in text else -1)
    return text[at:].partition("/")[2] if at >= 0 else None


def absolute(raw: str, cwd: Path, root: Path) -> str:
    """The path of an event made absolute from its current folder; after a variable the path is read from `root`."""
    from ck import guard

    rest = split_variable(raw)
    return str(guard._abs(raw, guard.Context(None, cwd)) if rest is None else root / rest)


def event_repos(kind: str, command: str, paths: list[str], cwd: Path, known: list[Path]) -> list[Path]:
    """The repos with ck that an event concerns; `paths` are the files it reads or writes."""
    from ck import guard

    unknown, places = False, []
    if kind == "bash":
        folders = _Folders(command, cwd)
        unknown, places = folders.unknown, folders.bases + folders.extra
    for raw in paths:
        if split_variable(raw) is not None:
            unknown = unknown or kind != "read"
        else:
            places.append(guard._abs(raw, guard.Context(None, cwd)))
    found = {r for p in dict.fromkeys(places) for r in enclosing(p) if settings_root(r)}
    return sorted(found | set(known if unknown else []))


# ---------------------------------------------------------------- record of the session


def session_dir(session: str) -> Path:
    name = re.sub(r"[^A-Za-z0-9_.-]", "_", session)[:120].strip(".") or "no-session"
    return config.home_dir() / "sessions" / name


def write_file(path: Path, data: bytes) -> bool:
    """An atomic write that parallel hooks of one session do not disturb. False: it cannot be saved."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


def _last_used(folder: Path) -> float:
    try:
        return max([folder.stat().st_mtime, *(f.stat().st_mtime for f in folder.iterdir())])
    except OSError:
        return time.time()


def saw(kind: str, data: dict, host: str, user: bool = False) -> None:
    """Saves that a hook of this kind ran in the Claude Code session (one file per kind, so parallel hooks do not wait for
    each other). An error changes nothing: the warning is an aid, not a gate."""
    session = data.get("session_id")
    if host != "claude" or not isinstance(session, str) or not session or "toolName" in data:
        return
    folder = session_dir(session)
    path = folder / f"{kind}.json"
    start = start_folder() if user else os.environ.get("CLAUDE_PROJECT_DIR", "")
    content = json.dumps({"start": str(start), "user": user}).encode("utf-8")
    try:
        if path.is_file() and path.read_bytes() == content:
            os.utime(path)
            return
        new = not folder.is_dir()
        write_file(path, content)
        for old in folder.parent.iterdir() if new else []:
            if old != folder and old.is_dir() and time.time() - _last_used(old) > KEEP_DAYS * 86400:
                fsutil.remove_tree(old)
    except OSError:
        pass


def worked(session: str, start: Path) -> bool:
    """Whether the user-level hooks already ran in the session with this start folder."""
    seen = [_json(f) for f in session_dir(session).glob("*.json")] if session else []
    return any(s.get("user") is True and s.get("start") == str(start) for s in seen)


GUARD, GATES = "guard-shell", "gates-shell"               # what the hooks before a shell command are saved as
NAMES = {GUARD: "guard", GATES: "gates"}
ENTRY = {GUARD: re.compile(r"\bck(?:\.exe)?['\"]?\s+guard\s+bash\b"),
         GATES: re.compile(r"\bck(?:\.exe)?['\"]?\s+hook\s+pre-tool\b")}


def _expected(root: Path) -> set[str]:
    """Hooks the installation of the repo needs before a shell command; without an installation both."""
    try:
        manifest = json.loads((root / ".ck-adlc" / "manifest.json").read_text(encoding="utf-8"))
        hooks = manifest.get("hooks") or []
        gates = any(h.get("event") == "pre-tool" and "shell" in (h.get("tools") or []) for h in hooks)
    except (OSError, ValueError, AttributeError):
        return {GUARD, GATES}
    return {GUARD, GATES} if gates else {GUARD}


def _json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _commands(settings: dict, event: str) -> list[str]:
    hooks = settings.get("hooks")
    groups = hooks.get(event) if isinstance(hooks, dict) else None
    return [str(h.get("command", "")) for g in groups if isinstance(g, dict) and isinstance(g.get("hooks"), list)
            for h in g["hooks"] if isinstance(h, dict)] if isinstance(groups, list) else []


def off_here(root: Path | None, cwd: Path) -> dict | None:
    """What does not run in this Claude Code session although the repo needs it: {"off": ["guard", "gates"], "message"}, or
    None when everything runs or when it is not known. The hooks run before a shell command, so in the shell a missing
    record of a kind means that it does not run."""
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not os.environ.get("CLAUDECODE") or not session:
        return None
    folder = session_dir(session)
    try:
        ran = {p.stem for p in folder.iterdir() if p.suffix == ".json"}
    except FileNotFoundError:
        ran = set()
    except OSError:
        return None
    start = next((Path(s) for k in (GUARD, GATES) for s in [_json(folder / f"{k}.json").get("start")] if s), None) \
        or start_folder()
    try:
        above = root if root and not settings_root(root) else start or cwd           # a repo without ck, with others below
        repos = [root] if root and above != root else known_repos(above, cwd, time.monotonic() + BUDGET["guard"])
    except TimeoutError:
        return None
    expected = set().union(*(_expected(r) for r in repos if settings_root(r)))
    if not expected:
        return None
    place = start or root                                         # entries in a clone below the start folder do not count
    files = [settings_file(), *([place / ".claude" / n for n in ("settings.json", "settings.local.json")] if place else [])]
    loaded = {f: _json(f) for f in files}
    disabled = next((f for f, s in loaded.items() if s.get("disableAllHooks") is True), None)
    commands = [c for s in loaded.values() for c in _commands(s, "PreToolUse")]
    if start is not None and enclosing(start) and not worked(session, start):
        commands = [c for c in commands if "--user" not in c]     # silent in a session that started in a repo
    outer = next((r for r in reversed(enclosing(start or root or cwd)) if not settings_root(r)), None)
    off = [NAMES[k] for k in (GUARD, GATES) if k in expected
           and (disabled or k not in ran or not any(ENTRY[k].search(c) for c in commands))]
    if not off:
        return None
    return {"off": off, "message": 
            f"the ck {' and '.join(off)} do{'es' if off == ['guard'] else ''} not run in this session: "
            + (f"`disableAllHooks` in {disabled} turns all hooks off. The human can remove it. " if disabled else
               f"{outer} is a git repo without ck, and the hooks of `ck hooks on` are silent in a session that starts "
               "there. The human can remove its .git, when it should not be a repo, and start a new session. "
               if outer and any("--user" in c for c in commands) else
               "Claude Code did not run the hooks. The human can turn them on: `ck install` in a session that started in "
               "one repo, `ck hooks on` in a session with several repos. ")
            + "The rules of AGENTS.md still apply"}


# ---------------------------------------------------------------- ck hooks on|off|status


def settings_file() -> Path:
    from ck import adapters

    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(env) if env else adapters.tool_home() / ".claude") / "settings.json"


def ck_path() -> str:
    """The absolute path of the `ck` command that is running, or of the one in PATH."""
    own = Path(sys.argv[0])
    found = str(own) if own.stem.lower() == "ck" and own.is_file() else shutil.which("ck")
    if not found:
        raise HooksError("cannot find the ck command to put in the settings; install it (uv tool install) first")
    return os.path.abspath(found)


def groups(ck: str) -> dict[str, list]:
    from ck import modhooks

    ck = shlex.quote(Path(ck).as_posix())
    kinds = modhooks.MATCHERS["claude"]

    def group(matcher: str | None, command: str, limit: str) -> dict:
        hook = {"type": "command", "command": f"{ck} {command} --user", "timeout": TIMEOUT[limit]}
        return {**({"matcher": matcher} if matcher else {}), "hooks": [hook]}

    return {"PreToolUse": [group(kinds["shell"], "guard bash", "guard"),
                           group(f"{kinds['write']}|{kinds['read']}", "guard paths", "guard"),
                           group("|".join(kinds.values()), modhooks.command("pre-tool", "claude")[3:], "pre-tool")],
            "Stop": [group(None, modhooks.command("stop", "claude")[3:], "stop")]}


def ours(hook) -> str | None:
    """The path of `ck` when the entry was written by `ck hooks on`."""
    try:
        words = shlex.split(str(hook.get("command", ""))) if isinstance(hook, dict) else []
    except ValueError:
        return None
    if len(words) > 3 and re.fullmatch(r"ck(\.exe)?", re.split(r"[/\\]", words[0])[-1], re.I) \
            and words[1] in ("guard", "hook") and "--user" in words[2:]:
        return words[0]
    return None


def _strip(data: dict) -> dict:
    hooks = {}
    for event, entries in (data.get("hooks") or {}).items():
        kept = []
        for g in entries:
            inner = [h for h in g["hooks"] if not ours(h)]
            if inner or not g["hooks"]:
                kept.append({**g, "hooks": inner})
        if kept or not entries:
            hooks[event] = kept
    out = {**data, "hooks": hooks}
    return out if hooks or data.get("hooks") == {} else {k: v for k, v in data.items() if k != "hooks"}


def _load(path: Path) -> tuple[bytes | None, dict]:
    if not fsutil.inside(path.parent, path):
        raise HooksError(f"{path} is a link to a file outside its folder; change that file by hand")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None, {}
    except OSError as e:
        raise HooksError(f"cannot read {path}: {e}") from None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except ValueError as e:
        raise HooksError(f"{path}: invalid JSON ({e}); fix it first") from None
    hooks = data.get("hooks", {}) if isinstance(data, dict) else None
    if not isinstance(hooks, dict) or not all(
            isinstance(v, list) and all(isinstance(g, dict) and isinstance(g.get("hooks"), list) for g in v)
            for v in hooks.values()):
        raise HooksError(f"{path}: the hooks do not have the form of Claude Code settings; fix them first")
    return raw, data


def _undo_file() -> Path:
    """The content of the settings before `on`, so that `off` gives the same bytes back."""
    return config.home_dir() / "user-hooks.json"


def _undo(path: Path, raw: bytes | None) -> dict:
    """The saved previous content, when the settings are still as `on` wrote them."""
    saved = _json(_undo_file())
    return saved if raw is not None and saved.get("file") == str(path) and saved.get("sha256") == fsutil.sha256(raw) else {}


def present(data: dict) -> list[tuple[str, str]]:
    """(command, path of ck) of the entries written by `on`."""
    return [(h["command"], ours(h)) for entries in (data.get("hooks") or {}).values() for g in entries
            for h in g["hooks"] if ours(h)]


def plan_on() -> tuple[Path, bytes | None, bytes | None, bytes, dict]:
    """(settings file, its content now, new content or None when nothing changes, previous content for `off`, added
    groups)."""
    path = settings_file()
    raw, data = _load(path)
    added = groups(ck_path())
    clean = _strip(data)
    hooks = dict(clean.get("hooks") or {})
    for event, entries in added.items():
        hooks[event] = [*(hooks.get(event) or []), *entries]
    new = {**clean, "hooks": hooks}
    if new == data:
        return path, raw, None, b"", added
    if present(data):
        undo = _undo(path, raw)
    else:
        undo = {"before": None if raw is None else base64.b64encode(raw).decode("ascii"), "folder": path.parent.is_dir()}
    text = fsutil.dump_json(new)
    keep = {**undo, "file": str(path), "sha256": fsutil.sha256(text)} if "before" in undo else {}
    return path, raw, text, json.dumps(keep).encode("utf-8"), added


def _unchanged(path: Path, raw: bytes | None) -> None:
    """Claude Code or the person can write the settings while `ck hooks` waits for an answer."""
    if _load(path)[0] != raw:
        raise HooksError(f"{path} changed in the meantime; nothing was written. Run the command again")


def turn_on(path: Path, raw: bytes | None, text: bytes, undo: bytes) -> None:
    _unchanged(path, raw)
    try:
        target = _undo_file()
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)             # settings may have secrets
        with os.fdopen(fd, "wb") as f:
            f.write(undo)
        fsutil.write_bytes(path, text)
    except OSError as e:
        raise HooksError(f"cannot write {path}: {e}") from None


def turn_off() -> tuple[Path, bool]:
    """Removes only the entries written by `on`. Returns (settings file, whether anything changed)."""
    path = settings_file()
    raw, data = _load(path)
    if not present(data):
        return path, False
    undo = _undo(path, raw)
    _unchanged(path, raw)
    try:
        if "before" not in undo:
            fsutil.write_bytes(path, fsutil.dump_json(_strip(data)))
        elif undo["before"] is None:
            path.unlink()
            if not undo.get("folder") and not any(path.parent.iterdir()):
                path.parent.rmdir()
        else:
            fsutil.write_bytes(path, base64.b64decode(undo["before"]))
        _undo_file().unlink(missing_ok=True)
    except (OSError, ValueError) as e:
        raise HooksError(f"cannot write {path}: {e}") from None
    return path, True
