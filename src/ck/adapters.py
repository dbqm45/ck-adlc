"""Tool adapters (plan, section 10): from neutral sources to the files each tool reads.

Neutral sources: the block in `AGENTS.md`, skills `.agents/skills/ck-*`, command templates `assets/commands/*.md`,
`ck guard`. An adapter only translates them to the tool's format; the logic stays in `ck`.

| What        | Claude Code                         | Codex                          | Gemini CLI                         | Copilot                         |
| instructions| `CLAUDE.md` with `@AGENTS.md`       | `AGENTS.md`                    | `.gemini/settings.json` context    | `AGENTS.md`                     |
| skills      | copy in `.claude/skills/`           | `.agents/skills`               | `.agents/skills`                   | `.agents/skills`                |
| commands    | `.claude/commands/ck.md`, `ck/*.md` | `.codex/skills/ck*` → `$ck:x`  | `.gemini/commands/ck.toml`, `ck/*` | `.github/skills/ck*` → `/ck-x`  |
| guards      | `.claude/settings.local.json`       | `.codex/hooks.json`            | `.gemini/settings.json`            | `.github/hooks/ck.json`         |
| agents      | `.claude/agents/ck-*.md`            | `.codex/agents/ck-*.toml`      | `.gemini/agents/ck-*.md`           | `.github/agents/ck-*.agent.md`  |

Tool files are local in both modes (exclude). A settings file tracked in git is merged only in shared
mode; in private mode it stays unchanged and the plan says what is missing. Exception: `.github/hooks/ck.json`
is committed in shared mode, because the Copilot cloud agent reads hooks only from the default branch.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Callable

from ck import formats, modhooks

ADAPTERS = ("claude", "codex", "gemini", "copilot")
GUARD = "ck guard"                  # these prefixes identify our entries in the tools' settings
HOOK = "ck hook"                    # module hooks (ADR-0011)


# ---------------------------------------------------------------- commands

def command_templates() -> dict[str, tuple[dict, str]]:
    """Command templates: name (`ck` is the main command) → (frontmatter, body)."""
    out = {}
    base = resources.files("ck").joinpath("assets", "commands")
    for f in sorted(base.iterdir(), key=lambda p: p.name):
        if f.name.endswith(".md"):
            meta, body = formats.split_frontmatter(f.read_text(encoding="utf-8"))
            out[f.name[:-3]] = (meta, body.strip("\n") + "\n")
    return out


def invocation(adapter: str, name: str) -> str:
    """How the user invokes a command in a given tool (plan 10.1, rules 3 and 5)."""
    if name == "ck":
        return "$ck" if adapter == "codex" else "/ck"
    return {"codex": f"$ck:{name}", "copilot": f"/ck-{name}"}.get(adapter, f"/ck:{name}")


ARGS = {"claude": "$ARGUMENTS", "copilot": "$ARGUMENTS", "gemini": "{{args}}",
        "codex": "(the text the user wrote after the command name)"}


def render(adapter: str, body: str, names: list[str]) -> str:
    cmds = ", ".join(f"`{invocation(adapter, n)}`" for n in names)
    return body.replace("{{commands}}", cmds).replace("{{args}}", ARGS[adapter])


def _front(fields: dict) -> str:
    # json.dumps gives valid YAML scalars (quotes around colons)
    return "---\n" + "".join(f"{k}: {json.dumps(v, ensure_ascii=False)}\n" for k, v in fields.items()) + "---\n"


NAME_ONLY = "Invoke only by name: at the user's request, or from a command or another skill."


def name_only(skills: dict[str, bytes], prefixes: list[str]) -> tuple[dict[str, bytes], list[str]]:
    """`skills.nameOnlyPrefixes`: a skill with a matching name stays, but in the tool's skill directory it has a short,
    fixed description instead of the full one (less space in the context). The full one moves to the start of the body.
    A prefix matches the name with or without `ck-` (`sdd-` and `ck-sdd-` are the same)."""
    if not prefixes:
        return skills, []
    out, hit = dict(skills), []
    for rel, data in skills.items():
        if not rel.endswith("/SKILL.md"):
            continue
        name = rel.split("/")[-2]
        if not any(name.startswith(p) or name.startswith("ck-" + p) for p in prefixes):
            continue
        try:
            meta, body = formats.split_frontmatter(data.decode("utf-8"))
        except (UnicodeDecodeError, formats.FormatError):
            continue
        full = str(meta.get("description") or "").strip()
        meta["description"] = NAME_ONLY
        out[rel] = (_front(meta) + (f"\n> {full}\n" if full else "") + body).encode("utf-8")
        hit.append(name)
    return out, hit


def _toml_str(text: str) -> str:
    return '"""\n' + text.replace("\\", "\\\\").replace('"""', '\\"""') + '"""'


def command_files(adapter: str, extra: dict[str, tuple[dict, str]] | None = None) -> dict[str, bytes]:
    """Core and module commands (`extra`: name → (frontmatter, body)) in the tool's format."""
    out: dict[str, str] = {}
    tpl = {**command_templates(), **(extra or {})}
    names = list(tpl)
    for name, (meta, body) in tpl.items():
        text = render(adapter, body, names)
        desc = str(meta.get("description", ""))
        root = name == "ck"
        if adapter == "claude":
            rel = ".claude/commands/ck.md" if root else f".claude/commands/ck/{name}.md"
            out[rel] = _front({"description": desc, "disable-model-invocation": True}) + "\n" + text
        elif adapter == "codex":
            d = "ck" if root else f"ck-{name}"
            out[f".codex/skills/{d}/SKILL.md"] = _front({"name": "ck" if root else f"ck:{name}",
                                                          "description": desc}) + "\n" + text
        elif adapter == "gemini":
            rel = ".gemini/commands/ck.toml" if root else f".gemini/commands/ck/{name}.toml"
            out[rel] = f"description = {json.dumps(desc, ensure_ascii=False)}\nprompt = {_toml_str(text)}\n"
        elif adapter == "copilot":
            d = "ck" if root else f"ck-{name}"
            out[f".github/skills/{d}/SKILL.md"] = _front({"name": d, "description": desc,
                                                           "disable-model-invocation": True}) + "\n" + text
    return {k: v.encode("utf-8") for k, v in out.items()}


# ---------------------------------------------------------------- agents (plan, section 9a; S7)

# capabilities → product tools. Codex has no agent tool list: only sandbox_mode.
AGENT_TOOLS = {
    "claude": {"read": ["Read", "Grep", "Glob"], "edit": ["Edit", "Write", "NotebookEdit"],
               "shell": ["Bash", "PowerShell"], "web": ["WebFetch", "WebSearch"]},
    "gemini": {"read": ["read_file", "read_many_files", "grep_search", "glob", "list_directory"],
               "edit": ["write_file", "replace"], "shell": ["run_shell_command"],
               "web": ["web_fetch", "google_web_search"]},
    "copilot": {"read": ["read", "search"], "edit": ["edit"], "shell": ["execute"], "web": ["web"]},
}
MCP_TOOL = {"claude": "mcp__{}", "gemini": "mcp_{}_*", "copilot": "{}/*"}
EXPLICIT = "Run only at the user's explicit request."
CLAUDE_ALIASES = ("haiku", "sonnet", "opus", "fable")


def agent_tools(adapter: str, caps: list[str]) -> list[str]:
    out: list[str] = []
    for c in caps:
        if c.startswith("mcp:"):
            out.append(MCP_TOOL[adapter].format(c[4:]))
        else:
            out += AGENT_TOOLS[adapter][c]
    return list(dict.fromkeys(out))


def _model_allowed(adapter: str, model: str, allowed: list[str]) -> bool:
    ids = {model}
    if adapter == "claude" and model in CLAUDE_ALIASES:
        ids.add(f"claude-{model}")              # Claude Code alias → identifier for the claude-* patterns
    return any(fnmatch.fnmatchcase(i, p) for i in ids for p in allowed)


def agent_model(adapter: str, tier: str, tiers: dict, allowed: list[str]) -> tuple[str | None, str | None]:
    """Model from `models.tiers.<adapter>.<tier>` or None (the agent inherits the session model); second item: note."""
    per = tiers.get(adapter) if isinstance(tiers, dict) else None
    model = per.get(tier) if isinstance(per, dict) else None
    if not isinstance(model, str) or not model:
        return None, None
    if not _model_allowed(adapter, model, allowed or ["*"]):
        return None, (f"models.tiers.{adapter}.{tier} = {model} is outside models.allowed; "
                      f"agents with tier {tier} in {adapter} inherit the session model")
    return model, None


# Session effort (ADR-0015): set at session start, never during it. Only where the tool has a flag;
# Gemini CLI and Copilot have none (as of December 2026), so for them the hint mentions only the model.
EFFORT_LEVELS = ("low", "medium", "high", "max")
START = {"claude": "claude", "codex": "codex", "gemini": "gemini", "copilot": "copilot"}


def effort_flag(adapter: str, effort: str) -> str | None:
    if effort not in EFFORT_LEVELS:
        return None
    if adapter == "claude":
        return f"--effort {effort}"
    if adapter == "codex":                      # Codex has no max level: the highest is high
        return f"-c model_reasoning_effort={'high' if effort == 'max' else effort}"
    return None


def session_hint(adapter: str, effort: str) -> str:
    """The command that starts a new session with the phase's effort, or a note that the tool does not set it."""
    flag = effort_flag(adapter, effort)
    if flag:
        return f"{START.get(adapter, adapter)} {flag}"
    return f"{START.get(adapter, adapter)} (the tool has no command-line effort setting; choose the phase's model)"


def _skills_note(skills: list[str]) -> str:
    if not skills:
        return ""
    return "\n## Skills\n\nBefore you start, load the skills: " + ", ".join(f"`{x}`" for x in skills) + ".\n"


def agent_files(adapters: list[str], agents: list, tiers: dict | None = None,
                allowed: list[str] | None = None) -> tuple[dict[str, bytes], list[str]]:
    """Module agents in each tool's format (plan 10.1, the "agents" row); returns files and notes."""
    out: dict[str, str] = {}
    notes: list[str] = []
    tiers = tiers or {}
    for a in adapters:
        for ag in agents:
            model, note = agent_model(a, ag.tier, tiers, allowed or ["*"])
            if note and note not in notes:
                notes.append(note)
            desc = ag.description + (" " + EXPLICIT if ag.invocation == "explicit" and a in ("claude", "gemini") else "")
            if a == "claude":
                f = {"name": ag.name, "description": desc, "tools": ", ".join(agent_tools(a, ag.capabilities))}
                if ag.skills:
                    f["skills"] = ag.skills
                if model:
                    f["model"] = model
                out[f".claude/agents/{ag.name}.md"] = _front(f) + "\n" + ag.body
            elif a == "codex":
                writes = "edit" in ag.capabilities
                lines = [f"name = {json.dumps(ag.name, ensure_ascii=False)}",
                         f"description = {json.dumps(ag.description, ensure_ascii=False)}",
                         f"sandbox_mode = \"{'workspace-write' if writes else 'read-only'}\""]
                if model:
                    lines.append(f"model = {json.dumps(model)}")
                lines.append(f"developer_instructions = {_toml_str(ag.body + _skills_note(ag.skills))}")
                out[f".codex/agents/{ag.name}.toml"] = "\n".join(lines) + "\n"
            elif a == "gemini":
                tools = agent_tools(a, ag.capabilities) + (["activate_skill"] if ag.skills else [])
                f = {"name": ag.name, "description": desc, "kind": "local", "tools": tools}
                if model:
                    f["model"] = model
                out[f".gemini/agents/{ag.name}.md"] = _front(f) + "\n" + ag.body + _skills_note(ag.skills)
            elif a == "copilot":
                f = {"name": ag.name, "description": ag.description, "tools": agent_tools(a, ag.capabilities)}
                if model:
                    f["model"] = model
                if ag.invocation == "explicit":
                    f["disable-model-invocation"] = True
                out[f".github/agents/{ag.name}.agent.md"] = _front(f) + "\n" + ag.body + _skills_note(ag.skills)
    return {k: v.encode("utf-8") for k, v in out.items()}, notes


def files(adapters: list[str], skills: dict[str, bytes], mode: str,
          commands: dict[str, tuple[dict, str]] | None = None, events: dict | None = None) -> dict[str, bytes]:
    """Regular files generated for the adapters (relative paths); `commands` are the module commands."""
    out: dict[str, bytes] = {}
    for a in adapters:
        out.update(command_files(a, commands))
    if "claude" in adapters:                         # Claude Code does not read .agents/skills (S1, plan 10.1 rule 1)
        for rel, data in skills.items():
            out[".claude/" + rel[len(".agents/"):]] = data
    if "copilot" in adapters and (mode == "shared" or "claude" not in adapters):
        out[COPILOT_HOOKS] = (json.dumps(copilot_hooks(events), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return out


COPILOT_HOOKS = ".github/hooks/ck.json"


def shared_files(adapters: list[str], mode: str) -> set[str]:
    """Adapter files that are committed in shared mode (not excluded)."""
    return {COPILOT_HOOKS} if mode == "shared" and "copilot" in adapters else set()


def copilot_hooks(events: dict | None = None) -> dict:
    hooks = {"preToolUse": [
        {"type": "command", "command": f"{GUARD} bash --host copilot", "matcher": "bash|powershell", "timeoutSec": 10},
        {"type": "command", "command": f"{GUARD} paths --host copilot",
         "matcher": "create|edit|view|apply_patch|str_replace_editor|grep|glob", "timeoutSec": 10},
    ]}
    events = events or {}
    pre = events.get("pre-tool")
    m = modhooks.matcher("copilot", pre["kinds"]) if pre else None
    if m:
        hooks["preToolUse"].append({"type": "command", "command": modhooks.command("pre-tool", "copilot"),
                                    "matcher": m, "timeoutSec": pre["timeout"]})
    if "stop" in events:
        hooks[modhooks.STOP_EVENT["copilot"]] = [{"type": "command", "command": modhooks.command("stop", "copilot"),
                                                  "timeoutSec": events["stop"]["timeout"]}]
    return {"version": 1, "hooks": hooks}


def hook_events(hooks: list[dict]) -> dict:
    """Events from module hooks: {"pre-tool": {"kinds", "timeout"}, "stop": {"timeout"}}. The time limit of a tool's
    entry is the sum of the script limits (`ck hook` calls them one by one) plus a margin, at most 600 s. Only events of the
    tools: `task` never reaches their files."""
    out: dict = {}
    for h in hooks:
        if h["event"] not in modhooks.EVENTS:
            continue
        e = out.setdefault(h["event"], {"kinds": set(), "timeout": 5})
        e["kinds"] |= set(h.get("tools") or [])
        e["timeout"] = min(600, e["timeout"] + int(h.get("timeoutSec") or 60))
    return out


def module_groups(adapter: str, events: dict) -> dict[str, list]:
    """Module hook groups in the Claude, Codex and Gemini format: tool event → groups."""
    out: dict[str, list] = {}
    for event in modhooks.EVENTS:
        spec = events.get(event)
        if not spec:
            continue
        handler = {"type": "command", "command": modhooks.command(event, adapter),
                   "timeout": modhooks.timeout(adapter, spec["timeout"])}
        if adapter == "gemini":
            handler = {"name": f"ck-hook-{event}", **handler}
        if event == "pre-tool":
            m = modhooks.matcher(adapter, spec["kinds"])
            if m:
                out[modhooks.PRE_EVENT[adapter]] = [{"matcher": m, "hooks": [handler]}]
        else:
            out[modhooks.STOP_EVENT[adapter]] = [{"hooks": [handler]}]
    return out


# ---------------------------------------------------------------- merging JSON settings


def _ours(handler) -> bool:
    return isinstance(handler, dict) and str(handler.get("command", "")).startswith((GUARD, HOOK))


def _strip_event(groups: list) -> list:
    out = []
    for g in groups:
        if not isinstance(g, dict) or not isinstance(g.get("hooks"), list):
            out.append(g)
            continue
        kept = [h for h in g["hooks"] if not _ours(h)]
        if kept:
            out.append({**g, "hooks": kept})
        elif not g["hooks"]:
            out.append(g)
    return out


def strip_hooks(data: dict, event: str) -> dict:
    hooks = data.get("hooks")
    if not isinstance(hooks, dict) or not isinstance(hooks.get(event), list):
        return data
    groups = _strip_event(hooks[event])
    hooks = {**hooks, event: groups} if groups else {k: v for k, v in hooks.items() if k != event}
    return {**data, "hooks": hooks} if hooks else {k: v for k, v in data.items() if k != "hooks"}


def add_hooks(data: dict, event: str, groups: list) -> dict:
    data = strip_hooks(data, event)
    hooks = dict(data.get("hooks") or {}) if isinstance(data.get("hooks"), dict) else {}
    hooks[event] = list(hooks.get(event) or []) + groups
    return {**data, "hooks": hooks}


def _claude_groups() -> list:
    return [
        {"matcher": "Bash|PowerShell", "hooks": [{"type": "command", "command": f"{GUARD} bash", "timeout": 10}]},
        {"matcher": "Read|Write|Edit|MultiEdit|NotebookEdit|Grep|Glob",
         "hooks": [{"type": "command", "command": f"{GUARD} paths", "timeout": 10}]},
    ]


def _codex_groups() -> list:
    return [
        {"matcher": "Bash", "hooks": [{"type": "command", "command": f"{GUARD} bash --host codex", "timeout": 10}]},
        {"matcher": "apply_patch|Edit|Write",
         "hooks": [{"type": "command", "command": f"{GUARD} paths --host codex", "timeout": 10}]},
    ]


def _gemini_groups() -> list:
    return [
        {"matcher": "^run_shell_command$", "hooks": [
            {"name": "ck-guard-bash", "type": "command", "command": f"{GUARD} bash --host gemini", "timeout": 10000}]},
        {"matcher": "^(write_file|replace|read_file|read_many_files|grep_search|search_file_content|glob)$", "hooks": [
            {"name": "ck-guard-paths", "type": "command", "command": f"{GUARD} paths --host gemini", "timeout": 10000}]},
    ]


GEMINI_CONTEXT = ["AGENTS.md", "GEMINI.md"]


def _gemini_context(data: dict, added: list[str]) -> dict:
    ctx = dict(data.get("context") or {}) if isinstance(data.get("context"), dict) else {}
    cur = ctx.get("fileName")
    names = [cur] if isinstance(cur, str) else list(cur or [])
    for n in GEMINI_CONTEXT:
        if n not in names:
            names.append(n)
            added.append(n)
    ctx["fileName"] = names
    return {**data, "context": ctx}


def _gemini_uncontext(data: dict, added: list[str], was_str: bool = False) -> dict:
    ctx = data.get("context")
    if not isinstance(ctx, dict) or not added:
        return data
    cur = ctx.get("fileName")
    names = [cur] if isinstance(cur, str) else list(cur or [])
    names = [n for n in names if n not in added]
    ctx = {k: v for k, v in ctx.items() if k != "fileName"}
    if names:
        ctx["fileName"] = names[0] if was_str and len(names) == 1 else names
    return {**data, "context": ctx} if ctx else {k: v for k, v in data.items() if k != "context"}


@dataclass
class Merge:
    adapter: str
    rel: str
    apply: Callable[[dict, dict], dict]       # (data, state) → data with our entries; the state goes to the manifest
    strip: Callable[[dict, dict], dict]       # (data, state from the manifest) → data without our entries


def _with_modules(d: dict, adapter: str, event: str, guard_groups: list, events: dict) -> dict:
    """Guard and module hook entries; ck events that no longer exist disappear."""
    extra = module_groups(adapter, events)
    d = add_hooks(d, event, guard_groups + extra.pop(event, []))
    for ev in sorted({modhooks.PRE_EVENT[adapter], modhooks.STOP_EVENT[adapter]} - {event}):
        d = strip_hooks(d, ev)
    for ev, groups in extra.items():
        d = add_hooks(d, ev, groups)
    return d


def _strip_all(d: dict, adapter: str) -> dict:
    for ev in sorted({modhooks.PRE_EVENT[adapter], modhooks.STOP_EVENT[adapter]}):
        d = strip_hooks(d, ev)
    return d


def _hooks_merge(adapter: str, rel: str, event: str, groups: Callable[[], list], events: dict) -> Merge:
    return Merge(adapter, rel, lambda d, st: _with_modules(d, adapter, event, groups(), events),
                 lambda d, st: _strip_all(d, adapter))


def gemini_merge(events: dict | None = None) -> Merge:
    events = events or {}
    def apply(d: dict, st: dict) -> dict:
        prev = list(st.get("context") or [])
        d = _gemini_uncontext(d, prev, bool(st.get("fileNameWasStr")))
        cur = (d.get("context") or {}).get("fileName") if isinstance(d.get("context"), dict) else None
        added: list[str] = []
        d = _gemini_context(d, added)
        st["context"] = added
        st["fileNameWasStr"] = isinstance(cur, str)
        return _with_modules(d, "gemini", "BeforeTool", _gemini_groups(), events)

    def strip(d: dict, st: dict) -> dict:
        d = _gemini_uncontext(d, list(st.get("context") or []), bool(st.get("fileNameWasStr")))
        return _strip_all(d, "gemini")
    return Merge("gemini", ".gemini/settings.json", apply, strip)


def merges(events: dict | None = None) -> list[Merge]:
    """Merging of tool settings; `events` are the events from module hooks (`hook_events`)."""
    events = events or {}
    return [_hooks_merge("claude", ".claude/settings.local.json", "PreToolUse", _claude_groups, events),
            _hooks_merge("codex", ".codex/hooks.json", "PreToolUse", _codex_groups, events),
            gemini_merge(events)]


# ---------------------------------------------------------------- pointers to the instructions

POINTER_FILES = ("CLAUDE.md", "CLAUDE.local.md", "GEMINI.md")


def pointers(adapters: list[str], agents_path: str, tracked: Callable[[str], bool], mode: str
             ) -> tuple[dict[str, str], list[str]]:
    """Tool instruction files that should point to the ck block (rel → block body), and notes on what cannot be done."""
    out: dict[str, str] = {}
    notes: list[str] = []
    local = agents_path != "AGENTS.md"
    if "claude" in adapters:
        rel = "CLAUDE.local.md" if tracked("CLAUDE.md") and mode != "shared" else "CLAUDE.md"
        out[rel] = f"Project and ck-adlc harness instructions: @{agents_path}"
    if "gemini" in adapters and local:
        if tracked("GEMINI.md") and mode != "shared":
            notes.append(f"Gemini: GEMINI.md is in git and the harness block is in {agents_path}; Gemini will not "
                         "see it in private mode (shared mode will append the block to AGENTS.md).")
        else:
            out["GEMINI.md"] = f"ck-adlc harness instructions: @./{agents_path}"
    if local:
        for a in ("codex", "copilot"):
            if a in adapters:
                notes.append(f"{a}: reads only AGENTS.md from the repo; the block is in {agents_path} (AGENTS.md "
                             "is in git, private mode). It will see the harness rules after an install in shared mode.")
    return out, notes


# ---------------------------------------------------------------- the tool's trust in the repo (plan 10.1, rule 10)

def tool_home() -> Path:
    """The home directory where tools keep their settings; `CK_TOOLS_HOME` changes it in tests."""
    env = os.environ.get("CK_TOOLS_HOME")
    return Path(env) if env else Path.home()


def _same(a: str, root: Path) -> bool:
    try:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(root))
    except (OSError, ValueError):
        return False


def _inside(a: str, root: Path) -> bool:
    try:
        parent = Path(os.path.normcase(os.path.realpath(a)))
        here = Path(os.path.normcase(os.path.realpath(root)))
    except (OSError, ValueError):
        return False
    return parent == here or parent in here.parents


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _json(path: Path):
    text = _read(path)
    try:
        return json.loads(text) if text is not None else None
    except ValueError:
        return None


@dataclass
class Trust:
    adapter: str
    state: str          # "trusted" | "untrusted" | "unknown"
    hint: str = ""


def _claude(root: Path, home: Path) -> Trust:
    # CLAUDE_CONFIG_DIR moves the Claude Code settings (including .claude.json) out of the home directory.
    base = Path(os.environ["CLAUDE_CONFIG_DIR"]) if os.environ.get("CLAUDE_CONFIG_DIR") else home
    data = _json(base / ".claude.json")
    if not isinstance(data, dict):
        return Trust("claude", "unknown")
    for key, entry in (data.get("projects") or {}).items():
        if _same(key, root) and isinstance(entry, dict):
            if entry.get("hasTrustDialogAccepted"):
                return Trust("claude", "trusted")
            break
    return Trust("claude", "untrusted", "open the repo in Claude Code and accept the trust dialog; without it "
                                        "the project settings (ck guard hooks) do not work")


def _codex(root: Path, home: Path) -> Trust:
    base = Path(os.environ["CODEX_HOME"]) if os.environ.get("CODEX_HOME") else home / ".codex"
    text = _read(base / "config.toml")
    if text is None:
        return Trust("codex", "unknown")
    try:
        data = formats.load_toml(text)
    except formats.FormatError:
        return Trust("codex", "unknown")
    for key, entry in (data.get("projects") or {}).items():
        if _inside(key, root) and isinstance(entry, dict) and entry.get("trust_level") == "trusted":
            return Trust("codex", "trusted", "approve .codex/hooks.json hooks once in Codex with /hooks")
    return Trust("codex", "untrusted", "trust the repo in Codex (it asks on the first run); without it "
                                       "Codex skips .codex/ and the ck guard hooks")


def _gemini(root: Path, home: Path) -> Trust:
    data = _json(home / ".gemini" / "trustedFolders.json")
    if not isinstance(data, dict):
        return Trust("gemini", "unknown")
    best, state = -1, "unknown"
    for key, rule in data.items():
        target = os.path.dirname(os.path.realpath(key)) if rule == "TRUST_PARENT" else key
        if _inside(target, root):
            depth = len(Path(os.path.realpath(target)).parts)
            if depth > best:
                best, state = depth, "untrusted" if rule == "DO_NOT_TRUST" else "trusted"
    if state == "trusted":
        return Trust("gemini", "trusted")
    return Trust("gemini", "untrusted" if state == "untrusted" else "unknown",
                 "trust the folder in Gemini CLI (/permissions); in an untrusted folder .gemini/settings.json "
                 "with the ck guard hooks is skipped")


def _copilot(root: Path, home: Path) -> Trust:
    data = _json(home / ".copilot" / "config.json")
    if not isinstance(data, dict):
        return Trust("copilot", "unknown")
    if any(isinstance(k, str) and _inside(k, root) for k in data.get("trusted_folders") or []):
        return Trust("copilot", "trusted")
    return Trust("copilot", "untrusted", "trust the folder when Copilot CLI starts")


TRUST = {"claude": _claude, "codex": _codex, "gemini": _gemini, "copilot": _copilot}


def gemini_unacknowledged(root: Path) -> list[str]:
    """`ck-*` agents in `.gemini/agents/` that Gemini CLI has not acknowledged yet. Gemini loads a project agent
    only after the human's consent saved in `~/.gemini/acknowledgments/agents.json` (project directory →
    name → sha256 of the file content); a changed file needs new consent. `ck` writes nothing there."""
    adir = root / ".gemini" / "agents"
    if not adir.is_dir():
        return []
    data = _json(tool_home() / ".gemini" / "acknowledgments" / "agents.json")
    acks: dict = {}
    if isinstance(data, dict):
        for key, entry in data.items():
            if isinstance(entry, dict) and _same(key, root):
                acks.update(entry)
    out = []
    for f in sorted(adir.glob("ck-*.md")):
        try:
            h = hashlib.sha256(f.read_bytes()).hexdigest()
        except OSError:
            continue
        if acks.get(f.stem) != h:
            out.append(f.stem)
    return out


def trust(root: Path, adapters: list[str]) -> list[Trust]:
    """Whether each tool trusts the repo. Only reads files in the home directory; no file or one with content of another
    shape = unknown."""
    home, out = tool_home(), []
    for a in adapters:
        if a in TRUST:
            try:
                out.append(TRUST[a](root, home))
            except (AttributeError, TypeError, ValueError, RecursionError):
                out.append(Trust(a, "unknown"))
    return out
