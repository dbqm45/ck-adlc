"""module-team: teams of any field in the common task (ADR-0026).

One script in two roles:

- **hook** (the core calls it without arguments, JSON on stdin): before a write tool it asks for the knowledge of a role
  (`pre`), and in the phases of the common task it says what the team did (`speak`);
- **command for the agent** (`python .ck-adlc/modules/module-team/hooks/team.py <command>`): `list`, `start`, `brief`, `end`.

A role is knowledge of one field in a Markdown file, not a separate agent. A team is a list of roles and the command that
leads their task. Both come from the slots `roles` and `teams`, which other modules fill; no role or team is known here.

The state is in the git directory: `ck-adlc/team/task.json` says which team works on which task, and `log.jsonl` next to it
has the briefs and the writes in their order, so parallel hooks only add lines.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SELF = "python .ck-adlc/modules/module-team/hooks/team.py"
NAME = "module-team"
MAX_LINES = 150
SHOWN = 5                               # files named in one line
COMMAND_CHARS = 280                     # the start command has to fit in one line of the handoff file
ROLE_KEYS = {"name", "description", "files", "agent"}
TEAM_KEYS = {"name", "description", "roles", "lead", "review"}
PATTERN = re.compile(r"""[^\s/~"'`$!,\\\x00-\x1f][^"'`$!,\\\x00-\x1f]*""")      # safe in double quotes in every shell
NOT_MEASURED = "nobody measured whether the team made the result better"


class Wrong(Exception):
    """A file or a request that does not count; the text says why."""


# ---------------------------------------------------------------- common


def git(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="surrogateescape", stdin=subprocess.DEVNULL)
    return r.stdout if r.returncode == 0 else None


def git_dir(root: Path) -> Path:
    """`ck-adlc` in the git directory; a worktree has its own."""
    p = Path((git(root, "rev-parse", "--git-path", "ck-adlc") or ".git/ck-adlc").strip())
    return p if p.is_absolute() else root / p


def read_json(p: Path) -> dict | None:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def write(p: Path, text: str) -> None:
    """In one step, so that no hook reads a half of the file."""
    p.parent.mkdir(parents=True, exist_ok=True)
    new = p.with_name(f"{p.name}.{os.getpid()}.tmp")
    new.write_text(text, encoding="utf-8")
    os.replace(new, p)


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def named(files: list[str]) -> str:
    return f"{len(files)} ({', '.join(files[:SHOWN])}" + (", …)" if len(files) > SHOWN else ")")


def common_task(root: Path) -> dict:
    """The task of all modules, written by the leading one; {} when there is none that counts."""
    task = read_json(git_dir(root) / "task.json") or {}
    return task if isinstance(task.get("file"), str) and task.get("module") in modules_of(root) else {}


def modules_of(root: Path) -> dict:
    found = (read_json(root / ".ck-adlc/manifest.json") or {}).get("modules")
    return found if isinstance(found, dict) else {}


def matches(rel: str, patterns: list[str]) -> bool:
    """`**/` is any folders, also none; `*` stays in one folder; a pattern without `/` is a file name in any folder. Brackets
    are plain characters (folders of a router can have them), and the case of letters does not matter."""
    rel = rel.replace("\\", "/")
    for p in patterns:
        text = "".join({"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
                       for part in re.split(r"(\*\*/|\*\*|\*|\?)", p if "/" in p else f"**/{p}"))
        if re.fullmatch(text, rel, re.I | re.S):
            return True
    return False


def bad_patterns(patterns) -> str:
    if not isinstance(patterns, list) or not patterns or not all(isinstance(p, str) for p in patterns):
        return "a list of file patterns, e.g. [\"src/api/**\"]"
    bad = [p for p in patterns if not PATTERN.fullmatch(p) or ".." in p.split("/")]
    return f"{', '.join(map(repr, bad))}: a pattern is relative to the repo, with `/`, without quotes, commas and `..`" if bad else ""


def relative(root: str, raw: str, cwd: str, m=os.path) -> str | None:
    """The path in the repo with `/`, or None outside it. `m`: the rules of the system (another one in the tests)."""
    full = m.normpath(m.join(cwd, m.expanduser(raw)))
    for form in (m.normpath, m.realpath):
        try:
            rel = m.relpath(form(full), form(root))
        except ValueError:                           # another drive
            continue
        if rel != m.pardir and not rel.startswith(m.pardir + m.sep) and not m.isabs(rel):
            return rel.replace(m.sep, "/")
    return None


# ---------------------------------------------------------------- roles and teams of the installed modules


def frontmatter(text: str) -> tuple[dict, str]:
    """`key: value` lines between two `---`; a value is a text, a JSON text or list, or a list with `- ` lines. A small part of
    YAML: this script runs in any Python, without the core."""
    lines = text.lstrip("\ufeff").replace("\r\n", "\n").split("\n")
    end = next((i for i, ln in enumerate(lines[1:], 1) if ln.rstrip() == "---"), 0) if lines[0].rstrip() == "---" else 0
    if not end:
        raise Wrong("it has to start with a header between two lines ---")
    out: dict = {}
    key = ""
    for ln in lines[1:end]:
        item, pair = re.match(r"\s*-\s+(.+)", ln), re.match(r"([\w-]+):(?:\s+(.*))?$", ln.rstrip())
        if item and key and isinstance(out[key], list):
            out[key].append(value_of(item.group(1)))
        elif pair:
            key = pair.group(1)
            if key in out:
                raise Wrong(f"the header has {key} two times")
            out[key] = value_of(pair.group(2)) if pair.group(2) else []
        elif ln.strip():
            raise Wrong(f"the header has a line that is not `key: value`: {ln.strip()[:60]!r}")
    return out, "\n".join(lines[end + 1:]).strip("\n")


def value_of(text: str):
    text = text.strip()
    if text[:1] not in ('"', "'", "["):
        return text
    if text[0] == "'":
        return text[1:-1] if len(text) > 1 and text[-1] == "'" else text
    try:
        return json.loads(text)
    except ValueError:
        raise Wrong(f"the header has a value that cannot be read: {text[:60]!r}") from None


def told(data: dict, keys: set[str], stem: str) -> None:
    extra = sorted(set(data) - keys)
    if extra:
        raise Wrong(f"unknown field{'s' if len(extra) > 1 else ''} {', '.join(extra)}")
    if data.get("name") != stem:
        raise Wrong(f"name {data.get('name')!r} has to be the name of the file, {stem!r}")
    if not isinstance(data.get("description"), str) or not data["description"].strip():
        raise Wrong("description is missing")


def role_from(p: Path, agents: set[str]) -> dict:
    data, body = frontmatter(p.read_text(encoding="utf-8"))
    told(data, ROLE_KEYS, p.stem)
    if "files" in data and bad_patterns(data["files"]):
        raise Wrong(f"files: {bad_patterns(data['files'])}")
    if "agent" in data and (not isinstance(data["agent"], str) or data["agent"] not in agents):
        raise Wrong(f"the agent {data['agent']!r} is not installed")
    if len(body.split("\n")) > MAX_LINES:
        raise Wrong(f"the knowledge has {len(body.split(chr(10)))} lines, the limit is {MAX_LINES}")
    if not body.strip() and "agent" not in data:
        raise Wrong("it has neither knowledge nor an agent")
    return {"description": data["description"], "files": data.get("files") or [], "agent": data.get("agent") or "", "text": body}


def team_from(p: Path, roles: dict, commands: set[str]) -> dict:
    try:
        data = json.loads(p.read_text(encoding="utf-8").removeprefix("\ufeff"))
    except ValueError as e:
        raise Wrong(f"it is not JSON ({e})") from None
    if not isinstance(data, dict):
        raise Wrong("it is not a JSON object")
    told(data, TEAM_KEYS, p.stem)
    listed = data.get("roles")
    if not isinstance(listed, list) or not listed or not all(isinstance(r, str) for r in listed) or len(set(listed)) != len(listed):
        raise Wrong("roles has to be a list of different role names")
    missing = [r for r in listed if r not in roles]
    if missing:
        raise Wrong(f"no such role is installed, or its file is wrong: {', '.join(missing)}")
    for key in ("lead", "review"):
        if (key == "lead" or key in data) and (not isinstance(data.get(key), str) or data[key] not in commands):
            raise Wrong(f"{key}: the command {data.get(key)!r} is not in any installed module")
    return {"description": data["description"], "roles": listed, "lead": data["lead"], "review": data.get("review") or ""}


def catalog(root: Path) -> tuple[dict, dict, list[tuple[str, str]]]:
    """(roles, teams, wrong files with the reason), each role and team with its module. Only the modules from the manifest of
    the installation, from their copies: a folder that was left behind does not count."""
    slots: dict[str, list[tuple[str, Path]]] = {"roles": [], "teams": []}
    commands, agents = set(), set()
    for name in sorted(modules_of(root)):
        folder = root / ".ck-adlc/modules" / name
        gives = (read_json(folder / "ck-module.json") or {}).get("provides") or {}
        commands.update(gives.get("commands") or [])
        files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())

        def chosen(patterns) -> list[Path]:
            return [folder / f for f in files if any(fnmatch.fnmatchcase(f, g) for g in patterns or [])]

        agents.update(f"ck-{p.stem}" for p in chosen(gives.get("agents")))
        for slot, patterns in ((gives.get("fills") or {}).get(NAME) or {}).items():
            slots.setdefault(slot, []).extend((name, p) for p in chosen(patterns))
    found: dict[str, dict] = {"roles": {}, "teams": {}}
    wrong = []
    for slot, load in (("roles", lambda p: role_from(p, agents)), ("teams", lambda p: team_from(p, found["roles"], commands))):
        for name, p in slots[slot]:
            try:
                found[slot][p.stem] = {**load(p), "module": name}
            except (Wrong, OSError, UnicodeDecodeError) as e:
                wrong.append((f"{name}: {slot}/{p.name}", str(e)))
    return found["roles"], found["teams"], wrong


# ---------------------------------------------------------------- the team of the active task


def state_file(root: Path) -> Path:
    return git_dir(root) / "team" / "task.json"


def load_team(root: Path) -> dict:
    """The saved team, whatever its task; {} without one. A file that cannot be read is an error, not `no team`."""
    p = state_file(root)
    if not p.exists():
        return {}
    data = read_json(p) or {}
    roles, before = data.get("roles"), data.get("before")
    if not isinstance(data.get("task"), str) or not isinstance(roles, dict) or not isinstance(before, dict) \
            or not isinstance(data.get("team"), str) or not isinstance(data.get("agents"), dict) \
            or not all(isinstance(r, list) and all(isinstance(x, str) for x in r) for r in roles.values()):
        raise Wrong("the state of the team cannot be read")
    return data


def current(root: Path, task: dict) -> dict:
    """The team of this task, or {}: with another task it is off."""
    team = load_team(root)
    return team if task and team.get("task") == task["file"] else {}


def log(root: Path, **record) -> None:
    p = state_file(root).with_name("log.jsonl")
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")


class Read:
    """Who read what, from the log: a brief counts for the session that writes first after it."""

    def __init__(self, root: Path):
        self.loaded, self.waiting, self.sessions, self.seen = set(), set(), {}, set()
        try:
            lines = state_file(root).with_name("log.jsonl").read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            lines = []
        for line in lines:
            try:
                rec = json.loads(line)
                if "brief" in rec:
                    self.loaded.add(rec["brief"])
                    self.waiting.add(rec["brief"])
                else:
                    self.seen.update(rec["write"])
                    for role in self.waiting & set(rec["roles"]):
                        self.waiting.discard(role)
                        self.sessions.setdefault(role, set()).add(rec["session"])
            except (ValueError, KeyError, TypeError):
                continue                             # a line cut by an interrupted write: at worst one more brief

    def ready(self, role: str, session: str) -> bool:
        return role in self.waiting or session in self.sessions.get(role, ())


def sums(root: Path, files) -> dict[str, str]:
    out = {}
    for f in files:
        try:
            out[f] = hashlib.sha256((root / f).read_bytes()).hexdigest()
        except OSError:
            out[f] = ""                              # deleted, or not a regular file
    return out


def differ(root: Path, base: str) -> set[str] | None:
    """Files that differ from this commit, with new ones; None when git cannot say it."""
    changed = git(root, "diff", "--name-only", "--no-renames", "-z", base, "--")
    new = git(root, "ls-files", "--others", "--exclude-standard", "-z")
    return None if changed is None or new is None else {f for f in (changed + new).split("\0") if f}


def start_command(team: dict) -> str:
    given = team.get("given") or {}
    return f"{SELF} start --team {team['team']} --roles {','.join(team['roles'])}" + (
        " --files" + "".join(f' "{r}={",".join(p)}"' for r, p in given.items()) if given else "")


def cmd_start(args, root: Path) -> int:
    task = common_task(root)
    if not task or task.get("active") is not True:
        raise Wrong("there is no active task, and a team is a part of one: start the task first, for example with /ck:work")
    roles, teams, _ = catalog(root)
    if args.team not in teams:
        raise Wrong(f"no team {args.team!r} ({SELF} list)")
    chosen = list(dict.fromkeys(r.strip() for r in args.roles.split(",") if r.strip()))
    if not chosen:
        raise Wrong("pass --roles: the roles of the team that work on this task")
    given = {}
    for text in (x for group in args.files for x in group):
        role, _, patterns = text.partition("=")
        given[role] = [*given.get(role, []), *(p.strip() for p in patterns.split(",") if p.strip())]
        if role not in chosen:
            raise Wrong(f"--files names {role!r}, which is not in --roles")
        if bad_patterns(given[role]):
            raise Wrong(f"--files {role}: {bad_patterns(given[role])}")
    for r in chosen:
        if r not in teams[args.team]["roles"]:
            raise Wrong(f"the team {args.team} has no role {r!r} (it has: {', '.join(teams[args.team]['roles'])})")
        if not roles[r]["text"].strip():
            raise Wrong(f"the role {r} has no knowledge to load: it belongs to the agent {roles[r]['agent']}, so it is not started here")
        if not given.get(r) and not roles[r]["files"]:
            raise Wrong(f"the role {r} has no files of its own: say which it has in this task, --files \"{r}=folder/**\"")
    agents = {r: roles[r]["agent"] for r in teams[args.team]["roles"] if roles[r]["agent"]}
    team = {"task": task["file"], "team": args.team, "module": teams[args.team]["module"], "agents": agents, "given": given,
            "roles": {r: given.get(r) or roles[r]["files"] for r in chosen}}
    if len(start_command(team)) > COMMAND_CHARS:
        raise Wrong("the start command would be too long for the handoff file: give fewer and wider patterns in --files")
    try:
        old = current(root, task)
    except Wrong:
        old = {}
    if old:                                          # the same task goes on: what was changed and read still counts
        team.update({k: old.get(k) for k in ("at", "base", "before")})
        off = old.get("ended") or old.get("off")
        if off:
            team["off"] = off
    else:
        base = (git(root, "rev-parse", "HEAD") or "").strip()
        files = differ(root, base) if base else None
        if files is None:
            raise Wrong("git cannot compare the files with the last commit, so later nobody could say what the team changed")
        team.update({"at": now(), "base": base, "before": sums(root, files)})
        state_file(root).with_name("log.jsonl").unlink(missing_ok=True)
    write(state_file(root), json.dumps(team, indent=2) + "\n")
    print(f"The team {args.team} is on for the task {task['file']}.")
    for r, patterns in team["roles"].items():
        print(f"- {r}: {', '.join(patterns)}. Before the first write in these files: `{SELF} brief {r}`")
    for r, agent in agents.items():
        print(f"- {r}: done by the agent {agent}")
    return 0


def cmd_brief(args, root: Path) -> int:
    roles, _, wrong = catalog(root)
    role = roles.get(args.role)
    if not role or not role["text"].strip():
        why = next((w for f, w in wrong if f.endswith(f": roles/{args.role}.md")), "") or (
            f"it belongs to the agent {role['agent']}" if role else f"see {SELF} list")
        raise Wrong(f"no knowledge for the role {args.role!r}: {why}")
    task = common_task(root)
    team = current(root, task)
    print(f"Knowledge of the role {args.role} ({role['module']}):\n\n{role['text']}", flush=True)
    if task.get("active") is True and not team.get("ended") and args.role in team.get("roles", {}):
        log(root, t=now(), brief=args.role)          # after the print: a brief that failed does not count
        print(f"\nRecorded for the next session that writes in: {', '.join(team['roles'][args.role])}")
    else:
        print("\nNot recorded: this role is not in the team of an active task.")
    return 0


def cmd_end(args, root: Path) -> int:
    """The way out of a wrong start or of a damaged state. The report still says that there was a team."""
    task = common_task(root)
    try:
        team = current(root, task)
        if not team and load_team(root):
            state_file(root).unlink()                # of another task: it is off anyway
    except Wrong:
        team = {"task": task["file"], "team": "(unknown, its state was damaged)", "roles": {}, "agents": {}, "before": {}} if task else {}
        if not task:
            state_file(root).unlink()
    if team:
        write(state_file(root), json.dumps({**team, "ended": now()}, indent=2) + "\n")
    print("The team is off." if team else "There was no team in this task.")
    return 0


def cmd_list(args, root: Path) -> int:
    roles, teams, wrong = catalog(root)
    if args.json:
        print(json.dumps({"roles": {n: {k: v for k, v in r.items() if k != "text"} for n, r in roles.items()}, "teams": teams,
                          "wrong": [{"file": f, "why": why} for f, why in wrong]}, indent=2))
        return 0
    for n, t in teams.items():
        print(f"team {n} ({t['module']}): {t['description']}\n  roles: {', '.join(t['roles'])}; lead: {t['lead']}"
              + (f"; review: {t['review']}" if t["review"] else ""))
    for n, r in roles.items():
        print(f"role {n} ({r['module']}): {r['description']}" + (f"\n  files: {', '.join(r['files'])}" if r["files"] else "")
              + (f"\n  agent: {r['agent']}" if r["agent"] else ""))
    if not teams:
        print("No team is installed. A team comes with a module: `ck module available` shows the catalog, `ck module add <source>` adds one, and "
              f"`ck module new <directory> --for {NAME}` starts your own.")
    if wrong:
        print("Files that do not count:")
        for f, why in wrong:
            print(f"- {f}: {why}")
    return 0


# ---------------------------------------------------------------- hooks


def pre(data: dict, root: Path) -> dict:
    """A write to a file of a chosen role waits until this session has read the knowledge of one of its roles."""
    task = common_task(root)
    if task.get("active") is not True:
        return {}
    own = task["file"].removesuffix(".md")           # the task file and its handoff file belong to the leading module
    rels = [r for r in (relative(str(root), p, data.get("cwd") or str(root)) for p in data.get("paths") or [])
            if r and not r.startswith(".git/") and r not in (task["file"], own + ".handoff.md")]
    try:
        team = current(root, task)
    except Wrong as e:
        return {"block": True, "reason": f"{e}, so nobody can say whose file this is. End the team: `{SELF} end`; "
                "then start it again if the task needs it."} if rels else {}
    if not team or team.get("ended") or not rels:
        return {}
    read, session, waits, claimed = Read(root), str(data.get("session_id") or ""), {}, set()
    for rel in rels:
        mine = [r for r, patterns in team["roles"].items() if matches(rel, patterns)]
        claimed |= {r for r in mine if r in read.waiting}
        if mine and not any(read.ready(r, session) for r in mine):
            waits[rel] = mine
    if waits:
        there = catalog(root)[0]                     # a role whose module was removed has nothing to read
        waits = {rel: left for rel, mine in waits.items() if (left := [r for r in mine if there.get(r, {}).get("text")])}
    if waits:
        rel, mine = next(iter(waits.items()))
        return {"block": True, "reason": f"{rel} belongs to the role {' or '.join(mine)}, and this session has not read "
                f"its knowledge yet. Run `{SELF} brief {mine[0]}`, read it, then write again."}
    if claimed or not read.seen.issuperset(rels):
        log(root, t=now(), write=rels, session=session, roles=sorted(claimed))
    return {}


def suggest(data: dict, root: Path) -> dict:
    """In `route`: which writing roles the files have. It only names them; who works is decided after the start of the task."""
    files = [f for f in data.get("files") or [] if isinstance(f, str)]
    if data.get("path") not in ("quick", "bug", "feature") or (data.get("settings") or {}).get("suggest") is False or not files:
        return {}
    roles, teams, _ = catalog(root)
    lines = []
    for name, team in teams.items():
        found = {r: [f for f in files if matches(f, roles[r]["files"])] for r in team["roles"] if roles[r]["text"].strip()}
        found = {r: fs for r, fs in found.items() if fs}
        if found:
            lines += [f"the team {name} has roles for these files: " + "; ".join(f"{r}: {named(fs)}" for r, fs in found.items()),
                      "to use it, after the start of the task and before the first change:",
                      f"`{start_command({'team': name, 'roles': found})}`"]
    return {"lines": lines} if lines else {}


def hand_over(team: dict) -> dict:
    return {"lines": [f"the team {team['team']} works on this task: {', '.join(team['roles'])}",
                      "in a new session or on another machine, after the task is active and before the first change:",
                      f"`{start_command(team)}`",                    # a line of its own: the core cuts long ones
                      f"a new session reads the knowledge of each role again: `{SELF} brief <role>`"]}


def summary(data: dict, root: Path, team: dict) -> dict:
    """In `finish`: the team, who read what, and the files since the start, as far as ck sees it."""
    lines, points = [f"the team {team['team']}" + (f" ({team['module']}), from {team['at']}" if team.get("at") else "")], []
    if team.get("ended"):
        lines.append(f"the team was ended before the end of the task ({team['ended']}): later writes were not checked")
    elif team.get("off"):
        lines.append(f"the team was off for a time, from {team['off']}: writes in that time were not checked")
    read, since = Read(root), differ(root, team["base"]) if team.get("base") else None
    if since is None:
        files: list[str] = []
        points.append("the files changed since the start of the team are not known: git cannot compare them")
    else:
        before = team["before"]
        same = {f for f, s in sums(root, before).items() if s == before[f]}
        files = sorted(f for f in data.get("files") or [] if f in since | set(before) and f not in same)
    for r, patterns in team["roles"].items():
        mine = [f for f in files if matches(f, patterns)]
        lines.append(f"role {r}: {'loaded' if r in read.loaded else 'not loaded'}; files changed since the start: {named(mine) if mine else 'none'}")
    other = [f for f in files if not any(matches(f, p) for p in team["roles"].values())]
    if other:
        lines.append(f"changed files of no chosen role: {named(other)}")
    seen = {f.casefold() for f in read.seen}         # Windows, macOS: a tool can write the name in other letters than git
    unseen = [f for f in files if f.casefold() not in seen]
    if unseen:
        points.append(f"changed without the hook of the team seeing it, for example through the shell: {named(unseen)}")
    lines += [f"role {r}: belongs to the agent {agent}; ck does not see whether it ran" for r, agent in team["agents"].items()]
    return {"lines": [*lines, NOT_MEASURED], "open": points}


def speak(data: dict, root: Path) -> dict:
    if data.get("phase") == "route":
        return suggest(data, root)
    try:
        team = current(root, common_task(root))
    except Wrong as e:
        return {"open": [f"{e}, so the report cannot say what the team did"]}
    if not team or data.get("phase") == "handoff" and team.get("ended"):
        return {}
    return hand_over(team) if data.get("phase") == "handoff" else summary(data, root, team)


def hook(raw: str) -> int:
    data = json.loads(raw)
    root = Path(data["root"])
    print(json.dumps(speak(data, root) if data.get("event") == "task" else pre(data, root)))
    return 0


def main(argv: list[str]) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    if not argv:
        return hook(sys.stdin.buffer.read().decode("utf-8", "replace"))
    ap = argparse.ArgumentParser(prog="team.py", description="ck-adlc teams (module-team)")
    sub = ap.add_subparsers(dest="command", required=True)
    ls = sub.add_parser("list", help="the teams and roles of the installed modules, and the files that are wrong")
    ls.add_argument("--json", action="store_true")
    s = sub.add_parser("start", help="the team joins the active task")
    s.add_argument("--team", required=True)
    s.add_argument("--roles", required=True, help="roles that work on this task, separated by commas")
    s.add_argument("--files", nargs="+", action="append", default=[], metavar="ROLE=PATTERN[,PATTERN]", help="the files of a role in this task")
    b = sub.add_parser("brief", help="prints the knowledge of a role and records it for the next session that writes")
    b.add_argument("role")
    sub.add_parser("end", help="the team is off for this task")
    args = ap.parse_args(argv)
    top = git(Path.cwd(), "rev-parse", "--show-toplevel")
    if not top:
        print("not in a git repo", file=sys.stderr)
        return 1
    try:
        return {"list": cmd_list, "start": cmd_start, "brief": cmd_brief, "end": cmd_end}[args.command](args, Path(top.strip()))
    except Wrong as e:
        print(str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
