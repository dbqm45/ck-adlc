"""The state of each tool's own sandbox: on in its settings, off or unknown. Only reads files and variables: it changes
no setting, starts no tool and prints no value from the files. What the sandbox stops and the limits of this check:
docs/security.md, "The sandbox of the tools"."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from ck import adapters as tools, formats, selfver
from ck.system import SystemInfo

DOCS = f"{selfver.REPO}/blob/main/docs/security.md#4-the-sandbox-of-the-tools"
DEFAULT = "default"
# files of the administrator, for each system; tests point them to a temporary folder
MANAGED = {
    "linux": {"claude": "/etc/claude-code/managed-settings.json", "gemini": "/etc/gemini-cli/settings.json",
              "codex": "/etc/codex/config.toml"},
    "macos": {"claude": "/Library/Application Support/ClaudeCode/managed-settings.json",
              "gemini": "/Library/Application Support/GeminiCli/settings.json", "codex": "/etc/codex/config.toml"},
    "windows": {"claude": "C:/Program Files/ClaudeCode/managed-settings.json",
                "gemini": "C:/ProgramData/gemini-cli/settings.json"},
}
SWITCH = {True: "on", False: "off"}
GEMINI = {**SWITCH, **dict.fromkeys(("docker", "podman", "sandbox-exec", "runsc", "lxc"), "on")}
CODEX = {"read-only": "on", "workspace-write": "on", "danger-full-access": "off"}
MISSING, DAMAGED = object(), object()


@dataclass
class State:
    adapter: str
    state: str          # "on" | "off" | "unknown"
    source: str         # a file, a variable or "default"
    reason: str
    warning: str = ""   # on in the settings, but it cannot start on this computer


@dataclass
class Place:
    source: str
    value: object       # MISSING: says nothing, DAMAGED: a file that cannot be read or parsed
    project: bool = False


def _load(path: Path):
    try:
        text = path.read_text(encoding="utf-8")
        data = formats.load_toml(text) if path.suffix == ".toml" else json.loads(text)
    except (FileNotFoundError, NotADirectoryError):
        return {}
    except (OSError, ValueError, RecursionError):
        return DAMAGED
    return data if isinstance(data, dict) else DAMAGED


def _value(data, key: str):
    if data is DAMAGED:
        return DAMAGED
    for part in key.split("."):
        if not isinstance(data, dict):
            return None                     # a wrong type above the key: like an unknown value
        if part not in data:
            return MISSING
        data = data[part]
    return data


def _base(variable: str, folder: str) -> Path:
    """The settings folder of the user, which a variable can move."""
    return Path(os.environ[variable]) if os.environ.get(variable) else tools.tool_home() / folder


def _label(path: Path) -> str:
    try:
        return "~/" + path.relative_to(tools.tool_home()).as_posix()
    except ValueError:
        return str(path)


def _user_file(adapter: str) -> Path:
    if adapter == "gemini":
        return _base("GEMINI_CLI_HOME", "") / ".gemini" / "settings.json"
    variable, folder, name = {"claude": ("CLAUDE_CONFIG_DIR", ".claude", "settings.json"),
                              "codex": ("CODEX_HOME", ".codex", "config.toml"),
                              "copilot": ("COPILOT_HOME", ".copilot", "settings.json")}[adapter]
    return _base(variable, folder) / name


def _file(path: Path, key: str) -> Place:
    return Place(_label(path), _value(_load(path), key))


def _project(root: Path, rel: str, key: str) -> Place:
    return Place(rel, _value(_load(root / rel), key), project=True)


def _trust(root: Path, adapter: str) -> str:
    if adapter == "gemini" and os.environ.get("GEMINI_CLI_HOME"):
        return "unknown"                    # tools.trust does not follow this variable
    state = tools.trust(root, [adapter])[0].state
    if adapter == "codex" and state == "trusted":
        projects = _load(_user_file("codex"))["projects"]       # a trusted folder above says nothing about this repo
        levels = {e.get("trust_level") for k, e in projects.items() if tools._same(k, root) and isinstance(e, dict)}
        return "trusted" if levels == {"trusted"} else "untrusted" if "untrusted" in levels else "unknown"
    return state


def _first(adapter: str, root: Path, places: list[Place], words: dict) -> State | None:
    """The first place that says something decides; None when no place does."""
    for p in places:
        if p.value is MISSING:
            continue
        if p.value is DAMAGED:
            return State(adapter, "unknown", p.source, f"{p.source} cannot be read or parsed")
        trust = _trust(root, adapter) if p.project else "trusted"
        if trust != "trusted":
            return State(adapter, "unknown", p.source, "the repo is not trusted" if trust == "untrusted"
                         else "ck does not know whether the repo is trusted")
        state = words.get(p.value) if isinstance(p.value, (bool, str)) else None
        if state is None:
            return State(adapter, "unknown", p.source, f"{p.source} has a value that ck does not know")
        return State(adapter, state, p.source, f"set in {p.source}")
    return None


def _claude_managed(path: Path, key: str) -> Place:
    """`managed-settings.json` and then `managed-settings.d/*.json` in the order of the alphabet: the last one wins."""
    folder = path.with_name("managed-settings.d")
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith(".json") and not n.startswith("."))
    except FileNotFoundError:
        names = []
    except OSError:
        return Place(_label(folder), DAMAGED)
    out = Place(_label(path), MISSING)
    for p in (path, *(folder / n for n in names)):
        place = _file(p, key)
        if place.value is DAMAGED:
            return place
        if place.value is not MISSING:
            out = place
    return out


def _claude_key(root: Path, sysinfo: SystemInfo, key: str) -> State:
    places = [_claude_managed(Path(MANAGED[sysinfo.os]["claude"]), key),
              _project(root, ".claude/settings.local.json", key),
              _project(root, ".claude/settings.json", key),
              _file(_user_file("claude"), key)]
    return _first("claude", root, places, SWITCH) or State("claude", "off", DEFAULT, "nothing is set, off by default")


def _claude(root: Path, sysinfo: SystemInfo) -> State:
    out = _claude_key(root, sysinfo, "sandbox.enabled")
    if out.state == "on":
        out.warning = _claude_warning(root, sysinfo)
    return out


def _claude_warning(root: Path, sysinfo: SystemInfo) -> str:
    if sysinfo.os == "windows":
        why, fix = "it does not work on Windows outside WSL2", "run Claude Code in WSL2"
    elif sysinfo.os == "linux":
        lacking = [p for p in ("bwrap", "socat") if not shutil.which(p)]
        if not lacking:
            return ""
        why = f"{' and '.join(lacking)} {'is' if len(lacking) == 1 else 'are'} not in PATH"
        fix = "install " + " and ".join({"bwrap": "bubblewrap"}.get(p, p) for p in lacking)
    else:
        return ""
    fail = _claude_key(root, sysinfo, "sandbox.failIfUnavailable")
    then = {"on": "does not start", "off": "runs commands without a sandbox",
            "unknown": "runs commands without a sandbox or does not start (sandbox.failIfUnavailable is not known: "
                       f"{fail.reason})"}[fail.state]
    return f"claude: the sandbox is on in the settings, but {why}; Claude Code then {then}; {fix}"


def _gemini(root: Path, sysinfo: SystemInfo) -> State:
    key, variable = "tools.sandbox", os.environ.get("GEMINI_SANDBOX")
    places = [Place("GEMINI_SANDBOX", {"true": True, "false": False}.get(variable, variable) if variable else MISSING),
              _file(Path(MANAGED[sysinfo.os]["gemini"]), key),
              _project(root, ".gemini/settings.json", key),
              _file(_user_file("gemini"), key)]
    return _first("gemini", root, places, GEMINI) or State("gemini", "off", DEFAULT, "nothing is set, off by default")


def _codex(root: Path, sysinfo: SystemInfo) -> State:
    rel, system = ".codex/config.toml", MANAGED[sysinfo.os].get("codex")
    files = [(rel, root / rel)] + [(_label(p), p) for p in (_user_file("codex"), system and Path(system)) if p]
    loaded = [(source, _load(path)) for source, path in files]
    for source, data in loaded:
        if data is not DAMAGED and ("profile" in data or "default_permissions" in data):
            return State("codex", "unknown", source, f"a profile or default_permissions in {source} can change it")
    out = _first("codex", root, [Place(source, _value(data, "sandbox_mode"), project=source == rel)
                                 for source, data in loaded], CODEX)
    if out is None:
        if sysinfo.os == "linux" and _trust(root, "codex") == "trusted":
            return State("codex", "on", DEFAULT, "nothing is set, on by default in a trusted repo on Linux")
        return State("codex", "unknown", DEFAULT, "nothing is set, and ck does not know the default here")
    damaged = [source for source, data in loaded if data is DAMAGED]
    if out.state == "on" and damaged:       # it can hide a profile, which would change the mode
        return State("codex", "unknown", damaged[0], f"{damaged[0]} cannot be read or parsed")
    return out


def _copilot(root: Path, sysinfo: SystemInfo) -> State:
    return _first("copilot", root, [_file(_user_file("copilot"), "sandbox.enabled")], SWITCH) \
        or State("copilot", "off", DEFAULT, "nothing is set, off by default")


STATES = {"claude": _claude, "codex": _codex, "gemini": _gemini, "copilot": _copilot}


def states(root: Path, adapters: list[str], sysinfo: SystemInfo) -> list[State]:
    return [STATES[a](root, sysinfo) for a in adapters if a in STATES]


def line(rows: list[dict]) -> str:
    """The line of `ck info`, from the rows of its `--json`."""
    text = ", ".join(f"{r['adapter']} unknown ({r['reason']})" if r["state"] == "unknown"
                     else f"{r['adapter']} {r['state']} in the settings ({r['source']})" for r in rows)
    started = "; ck does not see whether it started" if any(r["state"] == "on" for r in rows) else ""
    return f"sandbox:  {text}{started}"


def hints(found: list[State]) -> list[str]:
    """For `ck install`: what the human does for each tool whose sandbox is not on, and a link to the docs."""
    out = []
    for s in found:
        if s.state == "on":
            continue
        if s.state == "unknown":
            text = f"unknown ({s.reason})"
            if s.adapter == "codex" and s.source == DEFAULT:
                text += f"; to turn it on: sandbox_mode = \"workspace-write\" in {_label(_user_file('codex'))}"
        elif s.source != DEFAULT:
            text = f"off: {s.source} turns it off and has to change first"
        else:
            text = "off by default; to turn it on: " + {
                "claude": "/sandbox in Claude Code (Linux and WSL2 need bubblewrap and socat, on Windows only in WSL2)",
                "gemini": f"\"tools\": {{\"sandbox\": true}} in {_label(_user_file('gemini'))}",
                "copilot": "/sandbox enable in Copilot CLI"}[s.adapter]
        out.append(f"Sandbox of {s.adapter}: {text}")
    return out + [f"What the sandbox stops and its limits: {DOCS}"] if out else []
