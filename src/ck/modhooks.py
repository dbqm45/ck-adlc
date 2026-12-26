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

The event `task` (ADR-0026) belongs to no tool: the leading module of a task calls `task`, and the scripts of all
installed modules with this event answer what they want to say in it.

With `--user` (the hook at the user level, ADR-0020) one event runs the hooks of several repos: `user_pre` and `user_stop`.

An error in a script or in `ck hook` blocks (like the guard). Exception: at `stop`, on a repeated attempt, an error
passes, so that a damaged hook does not loop the session.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

EVENTS = ("pre-tool", "stop")            # events of the tools: their hook files are written from this list
TASK = "task"                            # the common task: called by the leading module, never by a tool
MODULE_EVENTS = (*EVENTS, TASK)
PHASES = ("route", "handoff", "finish")
MAX_LINES, LINE_CHARS = 20, 300          # of one list in an answer to `task`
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
    "claude": {"shell": "Bash|PowerShell", "write": "Write|Edit|MultiEdit|NotebookEdit", "read": "Read|Grep|Glob"},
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


def _log(root: Path, record: dict, path: Path | None = None) -> None:
    """Hook log: every end of turn, blocks before a tool and module events (local telemetry,
    Stage 5, nothing is sent); a write error changes nothing. After 5 MB the log moves to
    `log.1.jsonl` (one previous log is kept)."""
    try:
        path = path or log_path(root)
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


def not_installed(root: Path, settings: Path | None = None) -> list[str]:
    """Modules the settings name but this checkout does not have: all of them when the installation is missing
    (a deleted `.ck-adlc`, a fresh clone), otherwise only the required ones (e.g. added by a `git pull`). `settings`: the
    folder with the settings, when it is another one (the main repo of a worktree)."""
    from ck import config

    data = _manifest(root)
    try:
        resolved = config.load(settings or root)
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


def _end(p: subprocess.Popen) -> None:
    """Ends a script with the programs it started: first a request, then the hard signal for the whole group."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
            os.killpg(p.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        except OSError:
            pass                         # the group has already ended
    p.kill()


def _run(args: list[str], text: str, limit: float, **kw) -> subprocess.CompletedProcess:
    """Like `subprocess.run` with a time limit, but it also ends the programs the script started (verifiers)."""
    if os.name != "nt":
        kw["start_new_session"] = True
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          encoding="utf-8", errors="replace", **kw) as p:
        try:
            out, err = p.communicate(text, timeout=limit)
        except BaseException:            # the time limit, or the tool ends this hook (see `main`)
            _end(p)
            try:
                p.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                pass                     # a program that left the group still holds the output
            raise
    return subprocess.CompletedProcess(args, p.returncode, out, err)


def _script(root: Path, entry: dict, payload: dict, deadline: float | None = None) -> tuple[dict, dict | None]:
    """Runs one module script, when its sum is right: (its JSON answer, None) or ({}, the refusal that says what failed)."""
    module = entry.get("module", "?")
    rel = str(entry.get("run") or "")
    script = root / rel
    try:
        data = script.read_bytes()
    except OSError:
        return {}, {"block": True, "error": True, "reason": f"{module}: hook script {rel} missing (run ck update)"}
    if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
        return {}, {"block": True, "error": True,
                    "reason": f"{module}: hook script {rel} changed after installation; restore it (ck update) "
                              "or install the module again"}
    own = int(entry.get("timeoutSec") or 60)
    left = own if deadline is None else min(own, deadline - time.monotonic())
    late = {"block": True, "error": False, "kind": "time", "reason":
            f"{module}: the hook did not finish in the time that all repos have together, so its check did not pass"}
    if left <= 0:
        return {}, late
    try:
        given = {**payload, "settings": (payload.get("_settings") or {}).get(module, {})}
        given.pop("_settings", None)
        args, text = [sys.executable, str(script)], json.dumps(given, ensure_ascii=False)
        if deadline is None:
            r = subprocess.run(args, input=text, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               cwd=root, env=_env(entry), timeout=own)
        else:
            r = _run(args, text, left, cwd=root, env=_env(entry))
    except subprocess.TimeoutExpired:
        if left < own:
            return {}, late
        return {}, {"block": True, "error": True, "reason": f"{module}: hook exceeded {entry.get('timeoutSec')} s"}
    except OSError as e:
        return {}, {"block": True, "error": True, "reason": f"{module}: cannot run the hook ({e})"}
    if r.returncode != 0:
        tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or [f"code {r.returncode}"]
        return {}, {"block": True, "error": True, "reason": f"{module}: hook ended with an error ({tail[0][:300]})"}
    try:
        out = json.loads(r.stdout) if r.stdout.strip() else {}
    except ValueError:
        return {}, {"block": True, "error": True, "reason": f"{module}: hook returned something other than JSON"}
    if not isinstance(out, dict):
        return {}, {"block": True, "error": True, "reason": f"{module}: hook returned something other than a JSON object"}
    return out, None


def run_one(root: Path, entry: dict, payload: dict, deadline: float | None = None) -> dict:
    """One module script. Returns {"block": bool, "reason": str, "escalate": bool, "error": bool}. `deadline`: the end of the
    common time budget of several repos; a script that does not finish before it is a block, not an error."""
    out, failed = _script(root, entry, payload, deadline)
    if failed:
        return failed
    module = entry.get("module", "?")
    reason = out.get("reason") if isinstance(out.get("reason"), str) else ""
    kind = out.get("kind") if isinstance(out.get("kind"), str) else ""
    labels = out.get("labels") if isinstance(out.get("labels"), dict) else {}
    subjects = out.get("subjects") if isinstance(out.get("subjects"), list) else []
    return {"block": bool(out.get("block")), "escalate": bool(out.get("escalate")), "error": False,
            "reason": f"{module}: {reason}" if reason else module, "kind": kind[:40],
            "labels": {str(k)[:40]: str(v)[:200] for k, v in list(labels.items())[:10]},
            "subjects": [s for s in map(clean_subject, subjects[:MAX_SUBJECTS]) if s]}


def _lacking(names: list[str]) -> dict:
    return {"block": True, "error": True, "kind": "not-installed", "module": names[0], "reason":
            f"modules from the project settings are not installed here: {', '.join(names)}, so their gates did "
            "not run. Do not change the settings; ask the human to restore them: ck install (a new module: "
            "ck update)"}


def run_all(root: Path, event: str, payload: dict, trace: list | None = None, deadline: float | None = None
            ) -> dict | None:
    """The first block or None. `trace` gets an entry for every script run (module, time, result, kind,
    labels) for the log."""
    found = entries(root, event)
    lacking = not_installed(root) if event == "stop" else []
    if lacking:
        return _lacking(lacking)
    if found:
        payload["_settings"] = module_settings(root)
        if event == "stop":
            from ck import facts

            payload["commands"] = facts.detect(root)[1]
    for entry in found:
        if event == "pre-tool" and payload.get("tool") not in (entry.get("tools") or []):
            continue
        t0 = time.monotonic()
        res = run_one(root, entry, payload, deadline)
        if trace is not None:
            trace.append({"module": entry.get("module"), "ms": int((time.monotonic() - t0) * 1000),
                          "result": "error" if res.get("error") else "escalate" if res.get("escalate")
                          else "block" if res["block"] else "pass", "kind": res.get("kind", ""),
                          "labels": res.get("labels") or {}})
        if res["block"] or res.get("escalate"):
            res["module"] = entry.get("module")
            return res
    return None


# ---------------------------------------------------------------- the common task (ADR-0026)


def _said(answer: dict, key: str) -> tuple[list[str], str]:
    """(lines of an answer, what is wrong with it). A line has no control characters and no line ends, so it cannot start a
    line of the report by itself."""
    raw = answer.get(key, [])
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        return [], f"`{key}` is not a list of texts"
    lines = [" ".join("".join(" " if unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") else c for c in x).split()) for x in raw]
    lines = [x if len(x) <= LINE_CHARS else x[:LINE_CHARS - 1] + "\u2026" for x in lines if x]
    if len(lines) > MAX_LINES:
        lines = [*lines[:MAX_LINES - 1], f"\u2026 ({len(lines) - MAX_LINES + 1} more lines)"]
    return lines, ""


def task(root: Path, phase: str, data: dict) -> list[dict]:
    """A phase of the common task: what the installed modules with the event `task` say, `[{"module", "lines", "open"}]`. A
    module that says nothing is not on the list; one that fails is there with an open point. Nothing else of an answer
    counts, so a module cannot change the path, the status or the proof."""
    if phase not in PHASES:
        raise ValueError(f"phase {phase!r}; one of {', '.join(PHASES)}")
    found = entries(root, TASK)
    if not found:
        return []
    payload = {**data, "event": TASK, "phase": phase, "root": str(root), "cwd": str(root), "_settings": module_settings(root)}
    out, trace, began = [], [], time.monotonic()
    for entry in found:
        t0, module = time.monotonic(), str(entry.get("module", "?"))
        answer, failed = _script(root, entry, payload, math.inf)      # with a limit also its children end
        lines, wrong = _said(answer, "lines")
        points, bad = _said(answer, "open")
        why = failed["reason"] if failed else f"{module}: the answer does not count: {wrong or bad}" if wrong or bad else ""
        if why:
            lines, points = [], _said({"open": [f"no answer for the phase {phase}: " + why.removeprefix(f"{module}: ")]}, "open")[0]
        if lines or points:
            out.append({"module": module, "lines": lines, "open": points})
        trace.append({"module": module, "ms": int((time.monotonic() - t0) * 1000), "result": "error" if why else "pass"})
    _log(root, {"event": TASK, "phase": phase, "ms": int((time.monotonic() - began) * 1000), "modules": trace})
    return out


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


def handle_pre(root: Path, payload: dict, deadline: float | None = None) -> tuple[int, str, str]:
    trace: list = []
    res = run_all(root, "pre-tool", payload, trace, deadline)
    if res is None:
        return 0, "", ""
    _log(root, {"event": "pre-tool", "session": payload["session_id"], "host": payload.get("host", ""),
                "result": "block", "module": res.get("module"), **_version(root, res.get("module")),
                "kind": res.get("kind", ""),
                "labels": _labels(trace), "tool": payload.get("tool_name"), **_subjects(res), "reason": res["reason"]})
    return 2, "", f"ck hook: {res['reason']}\n"


# ---------------------------------------------------------------- several repos (`--user`, ADR-0020)

PUSH = re.compile(r"\bgit\s+push\b")
MERGE = re.compile(r"\bgit\s+merge\b(?!\s+--(?:abort|quit)\b)")
SWITCH = re.compile(r"\bgit\s+(?:checkout|switch|symbolic-ref)\b")
GH_MERGE = re.compile(r"\bgh\s+pr\s+merge\b|\bgh\s+api\b(?=[^;&|\n]*/merges?\b)"
                      r"(?=[^;&|\n]*(?:-X|--method)[\s=]*(?:PUT|POST)\b)", re.I)


def _git(root: Path, deadline: float | None, *args: str) -> str | None:
    """The output of git, or None when it fails or does not finish in the time that is left."""
    left = 30.0 if deadline is None else max(0.05, min(30.0, deadline - time.monotonic()))
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=left)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def closes(command: str, root: Path, deadline: float | None = None) -> bool:
    """A push or a merge into the main branch: what the gates of a repo guard, so it does not pass without them."""
    from ck import guard

    lines = [" ".join("''" if re.search(r"\s", w) else w for w in words) for words in
             guard.commands(command) if words[0] not in ("echo", "printf")]
    text = guard.normalize("\n".join(lines))
    if PUSH.search(text) or GH_MERGE.search(text):
        return True
    if not MERGE.search(text):
        return False
    branches = (_git(root, deadline, "rev-parse", "--abbrev-ref", "HEAD", "origin/HEAD")
                or _git(root, deadline, "rev-parse", "--abbrev-ref", "HEAD") or "").split()
    default = {"main", "master", *(b.partition("/")[2] for b in branches[1:])}
    return not branches or branches[0] in default or bool(SWITCH.search(text))


def not_ready(root: Path, deadline: float | None = None) -> dict | None:
    """Why the hooks of the repo cannot run: its modules are not installed, or its `.ck-adlc/` came with the clone. Such a
    folder is remembered in the git directory by its manifest, so taking it out of git does not start its scripts: only
    `ck install` does, which writes a new manifest."""
    from ck import userhooks

    def foreign(reason: str) -> dict:
        return {"block": True, "error": True, "kind": "not-installed", "module": "core", "foreign": True, "reason": reason}

    if os.path.lexists(root / ".ck-adlc"):
        spec = ("--", ":(top,icase).ck-adlc")
        index = _git(root, deadline, "ls-files", *spec)
        if index is None:
            return foreign("git does not work in this repo or did not answer in time, so ck cannot tell whether the scripts "
                           "in .ck-adlc/ came with the clone, and they are not run. Ask the human to check git status here")
        folder = userhooks.git_dir(root)
        mark = (folder or root / ".git") / "ck-adlc" / "foreign"
        try:
            manifest = hashlib.sha256((root / MANIFEST).read_bytes()).hexdigest()
        except OSError:
            manifest = ""
        try:
            known = mark.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            known = ""
        if index and manifest and known != manifest:
            userhooks.write_file(mark, manifest.encode("utf-8"))
        if index or _git(root, deadline, "ls-files", "--with-tree=HEAD", *spec):
            return foreign("files in .ck-adlc/ are tracked in git, so they could have come with the clone, and their "
                           "scripts are not run. Ask the human to take .ck-adlc/ out of git with its files (git rm -r "
                           ".ck-adlc, then a commit) and then to run ck install")
        if manifest and known == manifest:
            return foreign("the scripts in .ck-adlc/ were tracked in git, so they could have come with the clone, and they "
                           "are not run until the human runs ck install here")
    lacking = not_installed(root, userhooks.settings_root(root))
    return _lacking(lacking) if lacking else None


def changed(root: Path, deadline: float | None = None) -> bool:
    """Changes in the tree or commits ahead of the base (the tracked branch, otherwise the default branch)."""
    def git(*args: str) -> str | None:
        return _git(root, deadline, *args)

    if git("status", "--porcelain") != "":
        return True
    current = git("rev-parse", "--abbrev-ref", "HEAD")
    for ref in ("@{upstream}", "origin/HEAD", "origin/main", "origin/master", "main", "master"):
        if ref != current and git("merge-base", "HEAD", ref):
            return git("rev-list", "--count", f"{ref}..HEAD") != "0"
    return False


def user_pre(payload: dict, start: Path, known: list[Path], deadline: float) -> tuple[int, str, str]:
    from ck import userhooks

    cwd = Path(payload["cwd"])
    kind = {"shell": "bash"}.get(payload["tool"], payload["tool"])
    command = userhooks.visible_command(payload["command"], cwd) if kind == "bash" else ""
    for root in userhooks.event_repos(kind, payload["command"], payload["paths"], cwd, known):
        name = userhooks.label(root, start)
        if userhooks.expired(deadline):
            return 2, "", f"ck hook: {name}: not checked, the time for the check ran out; refused for safety\n"
        own = {**payload, "root": str(root), "command": command,
               "paths": [userhooks.absolute(p, cwd, root) for p in payload["paths"]],
               "contents": [[userhooks.absolute(p, cwd, root), t] for p, t in payload["contents"]]}
        why = not_ready(root, deadline)
        if why:
            if kind == "bash" and closes(command, root, deadline):
                return 2, "", f"ck hook: {name}: {why['reason']}\n"
            if why.get("foreign"):
                continue
        code, out, err = handle_pre(root, own, deadline)
        if code:
            return code, out, err.replace("ck hook: ", f"ck hook: {name}: ", 1)
    return 0, "", ""


def _turn_result(root: Path, payload: dict, deadline: float, trace: list) -> dict | None:
    from ck import userhooks

    if userhooks.expired(deadline):
        return {"block": True, "kind": "time", "reason": "not checked, the time for all repos ran out before it"}
    try:
        why = not_ready(root, deadline)
        if why:
            return why if changed(root, deadline) else {**why, "block": False, "mention": True}
        return run_all(root, "stop", payload, trace, deadline)
    except Exception as e:      # noqa: BLE001 - an error in one repo is a block of that repo
        return {"block": True, "error": True, "reason": f"error ({type(e).__name__}: {e})"}


def user_stop(payload: dict, start: Path | None, known: list[Path], deadline: float, failed: str = ""
              ) -> tuple[int, str, str]:
    """The end of a turn for all known repos: one answer, and the rounds counted once for the session. `failed`: why the
    repos could not be found. The state is in the ck folder of the home directory: `blocks`, `open` (repos blocked in the
    last round), `errors` (already shown), `referred` (matters for the human) and `mentioned` (kept for the whole
    session)."""
    from ck import userhooks

    path = userhooks.session_dir(payload["session_id"]) / "stop.state"
    kinds = {"blocks": int, "escalated": bool}
    active, old = payload["stop_active"], {k: v for k, v in _load_state(path).items() if type(v) is kinds.get(k, list)}
    session = {"mentioned": old.get("mentioned") or []}
    state = {**(old if active else {}), **session}

    def save(data: dict) -> bool:
        return userhooks.write_file(path, json.dumps({**data, **session}).encode("utf-8"))

    writable = save(state)
    if active and (state.get("escalated") or not writable):
        save({})
        return 0, "", "" if writable else "ck hook: the state of the turn cannot be saved; repeated attempt, passing\n"

    limit = min([max_attempts(userhooks.settings_root(r) or r) for r in known] or [1])
    blocks = int(state.get("blocks") or 0)
    shown, referred = list(state.get("errors") or []), list(state.get("referred") or [])
    red, notes, passed, records = {"": f"the repos were not checked: {failed}"} if failed else {}, [], [], []
    for root in known:
        name, trace, t0 = userhooks.label(root, start), [], time.monotonic()
        attempt = blocks + 1 if name in (state.get("open") or []) else 1
        res = _turn_result(root, {**payload, "root": str(root), "attempt": attempt, "max_attempts": limit}, deadline, trace)
        base = {"event": "stop", "session": payload["session_id"], "host": payload["host"], "attempt": blocks + 1,
                "ms": int((time.monotonic() - t0) * 1000), "modules": trace, "labels": _labels(trace)}
        if res is None:
            if trace:
                records.append((root, {**base, "result": "pass"}))
            continue
        text = f"{name}: {res['reason']}"
        base = {**base, "kind": res.get("kind", ""), "module": res.get("module"), **_subjects(res), "reason": res["reason"]}
        if res.get("mention"):
            if name not in session["mentioned"]:
                session["mentioned"].append(name)
                notes.append(text)
        elif res.get("escalate"):
            if text not in referred:
                referred.append(text)
            records.append((root, {**base, "result": "escalate", "early": True}))
        elif res.get("error") and active and text in shown:
            passed.append(text)
            records.append((root, {**base, "result": "error-pass"}))
        else:
            red[name] = text
            shown += [text] if res.get("error") else []
            records.append((root, {**base, "result": "block"}))

    human = "\n\nA matter for the human, put it in the final report: " + "\n\n".join(referred) if referred else ""
    new = {"blocks": blocks + 1, "open": list(red), "errors": shown, "referred": referred}
    last = bool(red) and blocks >= limit
    if red and not last:
        last = not (writable and save(new))              # rounds that cannot be counted: one report, then the end passes
    if last:
        for _root, record in records:
            if record["result"] == "block":
                record.update(result="escalate", early=False)
    for root, record in records:
        folder = userhooks.git_dir(root)                       # without git, which can be what took the time
        _log(root, record, folder / "ck-adlc" / "hooks" / "log.jsonl" if folder else None)
    mention = "\n\n" + "\n\n".join(notes) if notes else ""
    if last or referred and not red:
        save({"escalated": True})
        msg = ESCALATE.format(n=limit, reason="\n\n".join(red.values()) + human) if red else \
            ESCALATE_EARLY.format(reason="\n\n".join(referred))
        return stop_block(f"ck hook: {msg}{mention}")
    if red:
        left = limit - blocks - 1
        return stop_block("ck hook: " + "\n\n".join(red.values()) + human + mention + f"\n\n(round {blocks + 1} of {limit}"
                          + (f"; {left} left)" if left else "; the next block ends in escalation)"))
    save({})
    err = "".join(f"ck hook: {t} (repeated attempt, passing)\n" for t in passed)
    reply = json.dumps({"systemMessage": "ck hook: " + "\n\n".join(notes)}, ensure_ascii=False) + "\n" if notes else ""
    return 0, reply, err


def run_user(event: str, payload: dict) -> tuple[int, str, str] | None:
    """One event for all repos it concerns; None when the user-level hooks are silent in this session."""
    from ck import userhooks

    deadline = time.monotonic() + userhooks.BUDGET[event]
    try:
        here = userhooks.active(Path(payload["cwd"]), deadline, payload["session_id"])
    except Exception as e:      # noqa: BLE001 - repos that cannot be found are a block with rounds, not a pass
        if event == "stop":
            return user_stop(payload, None, [], deadline, str(e))
        raise
    if here is None:
        return None
    return (user_stop if event == "stop" else user_pre)(payload, *here, deadline)


def run_hook(event: str, raw: str, host: str, user: bool = False) -> tuple[int, str, str]:
    from ck import repo, userhooks

    data = None
    try:
        data = json.loads(raw) if raw.strip() else None
        if not isinstance(data, dict):
            raise ValueError("empty or invalid hook input")
        payload = neutral(event, data, host)
        kind = "gates-" + payload.get("tool", "stop")
        if user:
            reply = run_user(event, payload)
            if reply is not None:
                userhooks.saw(kind, data, host, True)
            return reply or (0, "", "")
        userhooks.saw(kind, data, host)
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


def main(event: str, host: str, user: bool = False) -> int:
    if sys.stdin is None or sys.stdin.isatty():
        sys.stderr.write("ck hook: no hook input on stdin (this command is called by tool hooks)\n")
        return 2
    if user:                             # the module scripts are in a group of their own and have to end with this hook
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(2))
        signal.signal(signal.SIGINT, lambda *_: sys.exit(2))
    if user and event == "pre-tool":
        from ck import guard, userhooks
        guard.answer_in_time(userhooks.BUDGET[event] + 5)
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    code, out, err = run_hook(event, raw, host, user)
    if out:
        sys.stdout.write(out)
        sys.stdout.flush()
    if err:
        sys.stderr.write(err)
        sys.stderr.flush()
    return code
