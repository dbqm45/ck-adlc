"""`ck hook <event>`: runs module hooks (ADR-0011) and translates the result to the tool's format.

The tool calls one entry per event (`ck hook stop --host codex`). `ck hook`:

1. reads the tool's input and turns it into neutral input (`event`, `session_id`, `cwd`, `root`, `tool`,
   `paths`, `contents`, `command`, `last_message`, `attempt`, `transcript`);
2. takes the hook list from the installation manifest (`.ck-adlc/manifest.json`, key `hooks`) in module order
   and checks the checksum of every script; a script changed after installation is a block;
3. runs the scripts one by one with the same interpreter; the first block wins; the script also gets
   `settings` (its module's settings after merging the layers), and at `stop` `commands` (project commands
   detected as in `ck init --facts`);
4. replies: `stop` with JSON `{"decision": "block", "reason": …}` (the only form that blocks in Claude,
   Codex, Gemini and Copilot), `pre-tool` with code 2 and the reason on stderr (like `ck guard`).

Round limit: the tools only give `stop_hook_active`, so `ck` counts consecutive blocks in a state file in the git
directory (`ck-adlc/hooks/<session>.json`). After `hooks.maxAttempts` blocks the last block tells the agent to end
the turn with a report for the human, and the next end of turn passes. Codex and Gemini have no limit of their own.

An error in a script or in `ck hook` blocks (like the guard). Exception: at `stop`, on a repeated attempt, an error
passes, so that a damaged hook does not loop the session.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

EVENTS = ("pre-tool", "stop")
KINDS = ("shell", "write", "read")
MANIFEST = ".ck-adlc/manifest.json"
DEFAULT_ATTEMPTS = 2
ENV_KEEP = {"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP",
            "TMP", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "PYTHONPATH", "PYTHONIOENCODING", "APPDATA",
            "LOCALAPPDATA"}
SESSION_RE = re.compile(r"[^A-Za-z0-9_.-]")
MAX_SUBJECTS, SUBJECT_CHARS = 10, 120

# Events and tool matchers for each adapter (docs/adapters.md, "End-of-turn hooks").
STOP_EVENT = {"claude": "Stop", "codex": "Stop", "gemini": "AfterAgent", "copilot": "agentStop"}
PRE_EVENT = {"claude": "PreToolUse", "codex": "PreToolUse", "gemini": "BeforeTool", "copilot": "preToolUse"}
MATCHERS = {
    "claude": {"shell": "Bash", "write": "Write|Edit|MultiEdit|NotebookEdit", "read": "Read|Grep|Glob"},
    "codex": {"shell": "Bash", "write": "apply_patch|Edit|Write"},
    "gemini": {"shell": "run_shell_command", "write": "write_file|replace",
               "read": "read_file|read_many_files|grep_search|search_file_content|glob"},
    "copilot": {"shell": "bash|powershell", "write": "create|edit|apply_patch|str_replace_editor",
                "read": "view|grep|glob"},
}
MS = {"gemini": 1000}                  # Gemini counts the hook timeout in milliseconds


def matcher(adapter: str, kinds: set[str]) -> str | None:
    parts = [MATCHERS[adapter][k] for k in KINDS if k in kinds and k in MATCHERS[adapter]]
    if not parts:
        return None
    joined = "|".join(parts)
    return f"^({joined})$" if adapter == "gemini" else joined


def missing_kinds(adapter: str, kinds: set[str]) -> list[str]:
    """Tool kinds the adapter cannot match (e.g. Codex reads files through the shell)."""
    return [k for k in KINDS if k in kinds and k not in MATCHERS[adapter]]


def timeout(adapter: str, seconds: int) -> int:
    return seconds * MS.get(adapter, 1)


def command(event: str, adapter: str) -> str:
    return f"ck hook {event} --host {adapter}"


# ---------------------------------------------------------------- input


def neutral(event: str, data: dict, host: str) -> dict:
    """Tool input → neutral input for module scripts."""
    from ck import guard

    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else os.getcwd()
    out = {"event": event, "host": host, "cwd": cwd,
           "session_id": str(data.get("session_id") or data.get("sessionId") or ""),
           "stop_active": bool(data.get("stop_hook_active") or data.get("stopHookActive"))}
    tr = data.get("transcript_path") or data.get("transcriptPath")
    out["transcript"] = tr if isinstance(tr, str) else ""      # session transcript, when the tool gives it
    if event == "stop":
        msg = data.get("last_assistant_message") or data.get("prompt_response") or ""
        out["last_message"] = msg if isinstance(msg, str) else ""
    else:
        ev = guard.parse_event(data, host)
        out["tool"] = {"bash": "shell"}.get(ev.kind, ev.kind)
        out["tool_name"] = ev.tool
        out["command"] = ev.command
        # shell: files the command writes to (as the guard sees them); write: the content for each path
        out["paths"] = guard.write_targets(ev.command) if ev.kind == "bash" else ev.paths
        out["contents"] = [[p, t] for p, t in ev.contents]
    return out


# ---------------------------------------------------------------- round state


def _state_path(root: Path, session: str) -> Path:
    from ck import repo

    name = SESSION_RE.sub("_", session)[:120] or "no-session"
    return repo.git_path(root, "ck-adlc/hooks") / f"{name}.json"


def _load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(path: Path, state: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(json.dumps(state).encode("utf-8"))
    except OSError:
        pass


LOG_MAX = 5 * 1024 * 1024


def _labels(trace: list) -> dict:
    """Labels from module replies (e.g. the task path from module-paths), merged in order."""
    out: dict = {}
    for t in trace:
        out.update(t.get("labels") or {})
    return out


def clean_subject(text) -> str:
    """What a block was about (a path, a verifier kind) as one safe word: letters, digits and `_ . / -`; anything else
    becomes `_`. The subject is part of a lesson key, the only log content that reaches files of the repo."""
    return re.sub(r"[^\w./-]", "_", text)[:SUBJECT_CHARS] if isinstance(text, str) else ""


def _subjects(res: dict) -> dict:
    """The log field with the subjects of a block; no field when the module gave none."""
    return {"subjects": res["subjects"]} if res.get("subjects") else {}


def _version(root: Path, module) -> dict:
    """The log field with the installed version of the module that blocked, so that a mistake repeated after an update can
    be told from an older one; no field when the manifest does not say it."""
    modules = (_manifest(root) or {}).get("modules")
    entry = modules.get(module) if isinstance(modules, dict) and isinstance(module, str) else None
    version = entry.get("version") if isinstance(entry, dict) else None
    return {"version": version[:40]} if isinstance(version, str) and version else {}


def log_path(root: Path) -> Path:
    from ck import repo

    return repo.git_path(root, "ck-adlc/hooks") / "log.jsonl"


def _log(root: Path, record: dict) -> None:
    """Hook log: every end of turn, blocks before a tool and module events (local telemetry,
    Stage 5, nothing is sent); a write error changes nothing. After 5 MB the log moves to
    `log.1.jsonl` (one previous log is kept)."""
    try:
        path = log_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file() and path.stat().st_size > LOG_MAX:
            os.replace(path, path.with_name("log.1.jsonl"))
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), **record}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def max_attempts(root: Path) -> int:
    try:
        from ck import config

        return int(config.load(root).value("hooks.maxAttempts"))
    except Exception:            # noqa: BLE001 - damaged settings: the strictest sensible value
        return 1


# ---------------------------------------------------------------- running


def _manifest(root: Path) -> dict | None:
    try:
        data = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def not_installed(root: Path) -> list[str]:
    """Modules the settings name but this checkout does not have: all of them when the installation is missing
    (a deleted `.ck-adlc`, a fresh clone), otherwise only the required ones (e.g. added by a `git pull`)."""
    from ck import config

    data = _manifest(root)
    try:
        resolved = config.load(root)
        names = list(resolved.value("modules.required") or [])
        if data is None:
            names += resolved.value("modules.enabled") or []
    except Exception:            # noqa: BLE001 - damaged settings: ck info reports them
        return []
    have = (data or {}).get("modules") or {}
    return sorted({n for n in names if isinstance(n, str) and n not in have})


def entries(root: Path, event: str) -> list[dict]:
    data = _manifest(root) or {}
    hooks = data.get("hooks")
    return [h for h in hooks or [] if isinstance(h, dict) and h.get("event") == event]


def module_settings(root: Path) -> dict[str, dict]:
    """Module settings after merging the layers: {module: {key without the namespace: value}}."""
    from ck import config

    try:
        resolved = config.load(root)
    except Exception:            # noqa: BLE001 - damaged settings: the module gets its default values
        return {}
    out: dict[str, dict] = {}
    for key, entry in resolved.entries.items():
        spec = getattr(entry, "spec", None) or {}
        mod = spec.get("module") if isinstance(spec, dict) else None
        if mod:
            out.setdefault(mod, {})[key[len(config.module_prefix(mod)) + 1:]] = entry.value
    return out


def _env(entry: dict) -> dict:
    """Environment of a module script: a short list of variables and the module's `permissions.env`. `"*"` is the tool's
    whole environment (e.g. module-gates verifiers run the project's tests, which need JAVA_HOME,
    VIRTUAL_ENV or DATABASE_URL); the audit shows this at installation."""
    wanted = {k for k in entry.get("env") or [] if isinstance(k, str)}
    keep = ENV_KEEP | wanted
    env = {k: v for k, v in os.environ.items() if "*" in wanted or k in keep or k.startswith("CK_")}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_one(root: Path, entry: dict, payload: dict) -> dict:
    """One module script. Returns {"block": bool, "reason": str, "escalate": bool, "error": bool}."""
    module = entry.get("module", "?")
    rel = str(entry.get("run") or "")
    script = root / rel
    try:
        data = script.read_bytes()
    except OSError:
        return {"block": True, "error": True, "reason": f"{module}: hook script {rel} missing (run ck update)"}
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        return {"block": True, "error": True,
                "reason": f"{module}: hook script {rel} changed after installation; restore it (ck update) "
                          "or install the module again"}
    try:
        given = {**payload, "settings": (payload.get("_settings") or {}).get(module, {})}
        given.pop("_settings", None)
        r = subprocess.run([sys.executable, str(script)], input=json.dumps(given, ensure_ascii=False),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=root,
                           env=_env(entry), timeout=int(entry.get("timeoutSec") or 60))
    except subprocess.TimeoutExpired:
        return {"block": True, "error": True, "reason": f"{module}: hook exceeded {entry.get('timeoutSec')} s"}
    except OSError as e:
        return {"block": True, "error": True, "reason": f"{module}: cannot run the hook ({e})"}
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or [f"code {r.returncode}"]
        return {"block": True, "error": True, "reason": f"{module}: hook ended with an error ({tail[0][:300]})"}
    try:
        out = json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        return {"block": True, "error": True, "reason": f"{module}: hook returned something other than JSON"}
    if not isinstance(out, dict):
        return {"block": True, "error": True, "reason": f"{module}: hook returned something other than a JSON object"}
    reason = out.get("reason") if isinstance(out.get("reason"), str) else ""
    kind = out.get("kind") if isinstance(out.get("kind"), str) else ""
    labels = out.get("labels") if isinstance(out.get("labels"), dict) else {}
    subjects = out.get("subjects") if isinstance(out.get("subjects"), list) else []
    return {"block": bool(out.get("block")), "escalate": bool(out.get("escalate")), "error": False,
            "reason": f"{module}: {reason}" if reason else module, "kind": kind[:40],
            "labels": {str(k)[:40]: str(v)[:200] for k, v in list(labels.items())[:10]},
            "subjects": [s for s in map(clean_subject, subjects[:MAX_SUBJECTS]) if s]}


def run_all(root: Path, event: str, payload: dict, trace: list | None = None) -> dict | None:
    """The first block or None. `trace` gets an entry for every script run (module, time, result, kind,
    labels) for the log."""
    found = entries(root, event)
    lacking = not_installed(root) if event == "stop" else []
    if lacking:
        return {"block": True, "error": True, "kind": "not-installed", "module": lacking[0], "reason":
                f"modules from the project settings are not installed here: {', '.join(lacking)}, so their gates did "
                "not run. Do not change the settings; ask the human to restore them: ck install (a new module: "
                "ck update)"}
    if found:
        payload["_settings"] = module_settings(root)
        if event == "stop":
            from ck import facts

            payload["commands"] = facts.detect(root)[1]
    for entry in found:
        if event == "pre-tool" and payload.get("tool") not in (entry.get("tools") or []):
            continue
        t0 = time.monotonic()
        res = run_one(root, entry, payload)
        if trace is not None:
            trace.append({"module": entry.get("module"), "ms": int((time.monotonic() - t0) * 1000),
                          "result": "error" if res.get("error") else "escalate" if res.get("escalate")
                          else "block" if res["block"] else "pass", "kind": res.get("kind", ""),
                          "labels": res.get("labels") or {}})
        if res["block"] or res.get("escalate"):
            res["module"] = entry.get("module")
            return res
    return None


# ---------------------------------------------------------------- reply


def stop_block(reason: str) -> tuple[int, str, str]:
    return 0, json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False) + "\n", ""


ESCALATE = ("Round limit reached ({n} of {n}). Do not fix any further. End the turn with a report for the human: what "
            "does not pass, what you tried and what you propose. Last block: {reason}")
ESCALATE_EARLY = ("A module refers this to the human. Do not fix any further. End the turn with a report: what does "
                  "not pass and why. Reason: {reason}")


def handle_stop(root: Path, payload: dict) -> tuple[int, str, str]:
    path = _state_path(root, payload["session_id"])
    state = _load_state(path) if payload["stop_active"] else {}
    if state.get("escalated"):
        _save_state(path, {})
        return 0, "", ""
    limit = max_attempts(root)
    blocks = int(state.get("blocks") or 0)
    payload["attempt"] = blocks + 1
    payload["max_attempts"] = limit
    trace: list = []
    t0 = time.monotonic()
    res = run_all(root, "stop", payload, trace)
    base = {"event": "stop", "session": payload["session_id"], "host": payload.get("host", ""),
            "attempt": blocks + 1, "ms": int((time.monotonic() - t0) * 1000), "modules": trace,
            "labels": _labels(trace)}
    if res is None:
        _save_state(path, {})
        if trace:
            _log(root, {**base, "result": "pass"})
        return 0, "", ""
    base["kind"] = res.get("kind", "")
    if res.get("error") and payload["stop_active"]:
        _log(root, {**base, "result": "error-pass", "module": res.get("module"), "reason": res["reason"]})
        _save_state(path, {})
        return 0, "", f"ck hook: {res['reason']} (repeated attempt, passing)\n"
    if res.get("escalate") or blocks + 1 >= limit + 1:
        msg = (ESCALATE_EARLY if res.get("escalate") else ESCALATE).format(n=limit, reason=res["reason"])
        _save_state(path, {"blocks": blocks + 1, "escalated": True})
        _log(root, {**base, "result": "escalate", "early": bool(res.get("escalate")), "module": res.get("module"),
                    **_version(root, res.get("module")), **_subjects(res), "reason": res["reason"]})
        return stop_block(f"ck hook: {msg}")
    _save_state(path, {"blocks": blocks + 1})
    _log(root, {**base, "result": "block", "module": res.get("module"), **_version(root, res.get("module")),
                **_subjects(res), "reason": res["reason"]})
    left = limit - blocks - 1
    return stop_block(f"ck hook: {res['reason']} (round {blocks + 1} of {limit}"
                      + (f"; {left} left)" if left else "; the next block ends in escalation)"))


def handle_pre(root: Path, payload: dict) -> tuple[int, str, str]:
    trace: list = []
    res = run_all(root, "pre-tool", payload, trace)
    if res is None:
        return 0, "", ""
    _log(root, {"event": "pre-tool", "session": payload["session_id"], "host": payload.get("host", ""),
                "result": "block", "module": res.get("module"), **_version(root, res.get("module")),
                "kind": res.get("kind", ""),
                "labels": _labels(trace), "tool": payload.get("tool_name"), **_subjects(res), "reason": res["reason"]})
    return 2, "", f"ck hook: {res['reason']}\n"


def run_hook(event: str, raw: str, host: str) -> tuple[int, str, str]:
    from ck import repo

    data = None
    try:
        data = json.loads(raw) if raw.strip() else None
        if not isinstance(data, dict):
            raise ValueError("empty or invalid hook input")
        payload = neutral(event, data, host)
        root = repo.git_root(Path(payload["cwd"]))
        if root is None:
            return 0, "", ""                     # outside a repo: no modules, no gates
        payload["root"] = str(root)
        return handle_stop(root, payload) if event == "stop" else handle_pre(root, payload)
    except Exception as e:      # noqa: BLE001 - ck hook error: refusal, unless it is a repeated attempt to end
        reason = f"ck hook: error ({type(e).__name__}: {e})"
        if event == "stop":
            if isinstance(data, dict) and (data.get("stop_hook_active") or data.get("stopHookActive")):
                return 0, "", reason + "; repeated attempt, passing\n"
            return stop_block(reason + "; fix the installation (ck info) or end the turn with a report")
        return 2, "", reason + "; refused for safety\n"


def main(event: str, host: str) -> int:
    if sys.stdin is None or sys.stdin.isatty():
        sys.stderr.write("ck hook: no hook input on stdin (this command is called by tool hooks)\n")
        return 2
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    code, out, err = run_hook(event, raw, host)
    if out:
        sys.stdout.write(out)
        sys.stdout.flush()
    if err:
        sys.stderr.write(err)
        sys.stderr.flush()
    return code
