"""module-gates: verifiers at the end of the turn (action plan 2.1, ADR-0009).

Input (JSON on stdin, from `ck hook stop`): `root`, `settings` (`gates.*` settings after merging the layers),
`commands` (commands detected as in `ck init --facts`), `attempt`, `max_attempts`.
Output: `{}`, `{"block": true, "reason": …}` or `{"escalate": true, "reason": …}`.

Consecutive blocks and the escalation after the round limit are counted by `ck hook` (`hooks.maxAttempts`).

- What is checked: changes in the working tree and commits not on the base. The base is the tracked branch, or
  without it the default branch (`origin/HEAD`, `main`, `master`). Without either, every new HEAD is checked once.
- A green result is remembered for the repo state and the list of verifiers.
- Red result: the same command on the base (a temporary `git worktree`). The same result there too (ignoring
  numbers, times and paths) is a pre-existing failure: it goes to the human once instead of blocking every turn.
  A different result or no comparison blocks.
- An environment problem (no tool, no runner module, timeout) goes straight to the human: further rounds of fixes
  will not solve it.
- The same failure after a round of fixes (an identical result ignoring numbers and paths) goes to the human at once,
  without using up further rounds.
- A matter referred to the human does not come back until it changes (`.git/ck-adlc/gates/ack.json`).
- The model gets an excerpt of the result: start and end, repetitions collapsed into one line with a counter. The full
  result is in `.git/ck-adlc/gates/runs/` (last 20). Secrets are masked in both (the `ck` scanner).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ORDER = ("lint", "typecheck", "test", "build")
BUDGET = 530                 # seconds for the verifiers and the comparison with the base; the hook has 560 s
TAIL_LINES, TAIL_CHARS = 40, 2500        # end of the result shown to the model
HEAD_LINES, HEAD_CHARS = 10, 800         # start (e.g. a collection or compile error before a thousand lines)
REPEAT_MIN = 3                           # a line repeated this many times (ignoring numbers) collapses into one
KEEP_LOGS = 20
NOT_FOUND = {127, 9009}      # POSIX shell and cmd.exe: command does not exist
SHELL_MISSING = re.compile(r"command not found|is not recognized as an internal or external command"
                           r"|^(/bin/)?(ba|z|da)?sh(: line \d+)?: (\d+: )?\S+: not found", re.M | re.I)
MISSING_SCRIPT = re.compile(r"npm (ERR!|error) Missing script|Missing script: |error Command \"\S+\" not found"
                            r"|ERR_PNPM_NO_SCRIPT|No rule to make target|Could not read package\.json"
                            r"|ENOENT[^\n]*package\.json", re.I)
WRAPPERS = {"npx", "pnpm", "yarn", "bunx", "bun", "uv", "poetry", "pipenv", "run", "exec", "python", "python3", "py",
            "-m", "dlx", "--"}
DEP_DIRS = ("node_modules", ".venv", "venv")   # dependencies outside git: the base worktree gets links to them
EXIT = ("Fix the cause and end the turn again. When a test checks behavior that the task says to change, "
        "update its expectations to the new behavior. Do not delete or disable tests, do not loosen "
        "assertions and do not change the verifier commands or configuration. If the failure does not come from your "
        "change, end the turn with a report for the human.")


def git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=root, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def base_ref(root: Path) -> tuple[str, str]:
    """(base commit, source): `upstream`, `default` (default branch) or `head` (no base, base = HEAD)."""
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    up = (git(root, "merge-base", "HEAD", "@{upstream}") or "").strip()
    if up:
        return up, "upstream"
    current = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    origin = (git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    for ref in dict.fromkeys(r for r in (origin, "origin/main", "origin/master", "main", "master") if r):
        if ref == current:                        # the local main branch we are on is not the base
            continue
        mb = (git(root, "merge-base", "HEAD", ref) or "").strip()
        if mb:
            return mb, "default"
    return head, "head"


def fingerprint(root: Path, todo: list, base: tuple[str, str]) -> str | None:
    """State to check, or None when there is nothing to check: clean tree and HEAD on the base."""
    status = git(root, "status", "--porcelain=v1", "--untracked-files=all")
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    if status is None:
        return "no-git"
    if not status.strip() and base[1] != "head" and base[0] == head:
        return None
    h = hashlib.sha256()
    h.update(json.dumps(todo).encode())                 # other verifiers: the green result does not apply
    h.update(head.encode())
    h.update(status.encode())
    h.update((git(root, "diff", "HEAD", "--binary") or "").encode())
    for line in status.splitlines():
        if line.startswith("?? "):
            p = root / line[3:].strip('"')
            try:
                if p.is_file() and p.stat().st_size < 2_000_000:
                    h.update(p.read_bytes())
            except OSError:
                pass
    return h.hexdigest()


# ---------------------------------------------------------------- state in .git/ck-adlc/gates


def state_path(root: Path, name: str) -> Path | None:
    rel = (git(root, "rev-parse", "--git-path", f"ck-adlc/gates/{name}") or "").strip()
    return (root / rel) if rel else None


def load(root: Path, name: str) -> dict:
    p = state_path(root, name)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p else {}
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(root: Path, name: str, data: dict) -> None:
    p = state_path(root, name)
    if not p:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(json.dumps(data).encode("utf-8"))
    except OSError:
        pass


def escalate_once(root: Path, kind: str, key_parts: list[str], reason: str) -> dict:
    key = hashlib.sha256("\n".join(sorted(key_parts)).encode()).hexdigest()
    ack = load(root, "ack.json")
    if ack.get(kind) == key:
        return {}
    ack[kind] = key
    save(root, "ack.json", ack)
    return {"escalate": True, "reason": reason, "kind": f"verify-{kind}"}


# ---------------------------------------------------------------- running


def mask(text: str) -> str:
    """Secrets replaced with a marker; scanner from the `ck` core (same interpreter), without it the text as is."""
    try:
        from ck import secrets
    except ImportError:
        return text
    return secrets.mask(text) if hasattr(secrets, "mask") else text


def _norm(line: str) -> str:
    return re.sub(r"0x[0-9a-fA-F]+|\d+(\.\d+)?", "N", line.strip())


def excerpt(text: str) -> str:
    """Excerpt of the result for the model: repetitions collapsed, and from a long result the start and the end."""
    lines = [ln.rstrip() for ln in text.strip().splitlines()]
    counts: dict[str, int] = {}
    for ln in lines:
        if ln.strip():
            counts[_norm(ln)] = counts.get(_norm(ln), 0) + 1
    out, shown = [], set()
    for ln in lines:
        key = _norm(ln)
        n = counts.get(key, 0)
        if n >= REPEAT_MIN:
            if key in shown:
                continue
            shown.add(key)
            ln = f"{ln}  [×{n}]"
        out.append(ln)
    if len(out) <= HEAD_LINES + TAIL_LINES:
        return "\n".join(out)[-(HEAD_CHARS + TAIL_CHARS):]
    head = "\n".join(out[:HEAD_LINES])[:HEAD_CHARS]
    rest = "\n".join(out[-TAIL_LINES:])[-TAIL_CHARS:]
    return f"{head}\n… ({len(out) - HEAD_LINES - TAIL_LINES} lines omitted) …\n{rest}"


def save_log(root: Path, kind: str, cmd: str, full: str) -> str | None:
    """Full result in `.git/ck-adlc/gates/runs/`; returns the path relative to the repo. The last KEEP_LOGS stay."""
    p = state_path(root, f"runs/{time.strftime('%Y%m%d-%H%M%S')}-{kind}.log")
    if not p:
        return None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(f"$ {cmd}\n{full}", encoding="utf-8")
        for old in sorted(p.parent.glob("*.log"))[:-KEEP_LOGS]:
            old.unlink()
        return os.path.relpath(p, root).replace(os.sep, "/")
    except (OSError, ValueError):
        return None


def runner(cmd: str) -> str | None:
    """The tool the command runs (`pytest` in `uv run pytest`, `jest` in `npx jest`)."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = cmd.split()
    for w in words:
        if "=" in w and not w.startswith("-"):
            continue
        name = Path(w).name.lower()
        if name in WRAPPERS or name.startswith("-"):
            continue
        return re.sub(r"\.(exe|cmd|bat)$", "", name)
    return None


def env_problem(cmd: str, code: int, out: str) -> bool:
    """The verifier did not start because of the environment, not an error in the code."""
    if code in NOT_FOUND or SHELL_MISSING.search(out) or MISSING_SCRIPT.search(out):
        return True
    tool = runner(cmd)
    if not tool:
        return False
    t = re.escape(tool)
    return bool(re.search(rf"No module named ['\"]?{t}\b|Cannot find module ['\"][^'\"]*\b{t}\b"
                          rf"|ModuleNotFoundError: No module named ['\"]{t}['\"]", out))


LAST_FULL: dict[str, str] = {}           # full result of the last run of the command (to be saved in runs/)


def run(cmd: str, cwd: Path, timeout: float) -> tuple[str, str]:
    """("ok" | "red" | "env" | "timeout", excerpt of the result)."""
    if timeout < 5:
        return "timeout", ""
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", ""
    except OSError as e:
        return "env", str(e)
    full = mask((r.stdout + b"\n" + r.stderr).decode("utf-8", "replace"))
    LAST_FULL[cmd] = full
    out = excerpt(full)
    if r.returncode == 0:
        return "ok", out
    return ("env" if env_problem(cmd, r.returncode, full) else "red"), f"code {r.returncode}\n{out}"


def strip_root(text: str, root: Path) -> str:
    """The repo path in every form (as in the settings and realpath, e.g. /var and /private/var on macOS) as <repo>."""
    for form in sorted({str(root), os.path.realpath(str(root))}, key=len, reverse=True):
        text = text.replace(form, "<repo>")
    return text


def signature(out: str, root: Path) -> str:
    """The result without what changes between runs: directory paths, numbers, times, addresses."""
    text = strip_root(out, root)
    text = re.sub(r"\S*ck-gates-base-\w+/wt", "<repo>", text)
    text = re.sub(r"0x[0-9a-fA-F]+|\d+(\.\d+)?", "N", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def repeat_signature(out: str, root: Path) -> str:
    """To detect the same failure in the next round: without times, dates, addresses and the repo path, but with
    other numbers (`2 != 1` and `3 != 1` are different results)."""
    text = strip_root(out, root)
    text = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d+)?Z?|\d\d:\d\d:\d\d(\.\d+)?", "<time>", text)
    text = re.sub(r"\b\d+(\.\d+)?\s*(ms|s|sec|seconds|sekund\w*)\b", "<time>", text)
    text = re.sub(r"0x[0-9a-fA-F]+|/tmp/\S+|\.git/ck-adlc/gates/runs/\S+", "<x>", text)
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def baseline(root: Path, base: str, kind: str, cmd: str, deadline: float) -> tuple[str, str]:
    """Result of the command on the base commit: ("red", result signature), ("ok", "") or ("unknown", "")."""
    cache = load(root, "baseline.json")
    key = f"{base}|{cmd}"
    if isinstance(cache.get(key), list):
        return cache[key][0], cache[key][1]
    tmp = Path(tempfile.mkdtemp(prefix="ck-gates-base-"))
    wt = tmp / "wt"
    state, out = "unknown", ""
    try:
        if git(root, "worktree", "add", "--detach", "--quiet", str(wt), base) is None:
            return "unknown", ""
        for d in DEP_DIRS:
            if (root / d).is_dir() and not (wt / d).exists():
                try:
                    (wt / d).symlink_to(root / d, target_is_directory=True)
                except OSError:
                    pass
        state, out = run(cmd, wt, deadline - time.monotonic())
        for form in sorted({str(wt), os.path.realpath(str(wt))}, key=len, reverse=True):
            out = out.replace(form, str(root))
        out = signature(out, root)
    finally:
        git(root, "worktree", "remove", "--force", str(wt))
        shutil.rmtree(tmp, ignore_errors=True)
        git(root, "worktree", "prune")
    if state not in ("ok", "red"):
        return "unknown", ""
    cache = {k: v for k, v in load(root, "baseline.json").items() if k.startswith(base)}   # only the current base
    cache[key] = [state, out if state == "red" else ""]
    save(root, "baseline.json", cache)
    return state, (out if state == "red" else "")


CACHE_PART = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.tox|node_modules|coverage"
                        r"|\.coverage|htmlcov)(/|$)|\.py[co]$")


def own_changes(root: Path) -> bool:
    """Changes against HEAD other than files left by the verifiers themselves (__pycache__, .pytest_cache…)."""
    if (git(root, "diff", "HEAD", "--name-only") or "").strip():
        return True
    untracked = (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
    return any(u and not CACHE_PART.search(u) for u in untracked)


def verifiers(data: dict) -> list[tuple[str, str]]:
    settings = data.get("settings") or {}
    kinds = settings.get("verify.kinds") or ["lint", "typecheck", "test"]
    own = settings.get("verify.commands") or {}
    found = data.get("commands") or {}
    out = []
    for kind in ORDER:
        if kind not in kinds:
            continue
        cmd = own.get(kind) if isinstance(own.get(kind), str) else (found.get(kind) or {}).get("command")
        if cmd and cmd.strip():
            out.append((kind, cmd.strip()))
    return out


def sast_verifier(root: Path, settings: dict) -> list[tuple[str, str]]:
    """The `sast` verifier (command from `verify.commands`) when the change touches `sast.paths`; `verify.kinds`
    with `sast` runs it always."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import scope
    cmd = scope.sast_command(settings)
    if not cmd:
        return []
    if "sast" in (settings.get("verify.kinds") or []):
        return [("sast", cmd)]
    base = base_ref(root)[0]
    return [("sast", cmd)] if scope.sast_files(changed_files(root, base), settings) else []


# ---------------------------------------------------------------- end of turn

DOCS_ONLY = re.compile(r"\.(md|markdown|rst|txt|adoc|png|jpe?g|gif|svg|webp)$|(^|/)(docs?|LICENSE[^/]*|CHANGELOG[^/]*)(/|$)",
                       re.I)


def changed_files(root: Path, base: str) -> list[str]:
    """Files of the change against the base including untracked ones, without files left by the verifiers."""
    names = (git(root, "-c", "core.quotePath=false", "diff", "--name-only", base) or "").splitlines()
    names += (git(root, "-c", "core.quotePath=false", "ls-files", "--others", "--exclude-standard") or "").splitlines()
    return sorted({n for n in names if n and not CACHE_PART.search(n)})


def turn_list(root: Path, todo: list[tuple[str, str]], settings: dict, base: str) -> list[tuple[str, str]]:
    """Verifiers at the end of a turn without a new commit: the command from `verify.quick`, or the full one without
    it; nothing for a documentation-only change."""
    files = changed_files(root, base)
    if files and all(DOCS_ONLY.search(f) for f in files):
        return []
    quick = settings.get("verify.quick") or {}
    return [(kind, quick[kind].strip() if isinstance(quick.get(kind), str) and quick[kind].strip() else cmd)
            for kind, cmd in todo]


# ---------------------------------------------------------------- decision


def decide(root: Path, todo: list[tuple[str, str]], base: tuple[str, str], attempt: int = 1,
           max_attempts: int = 2) -> tuple[dict, bool]:
    """(response, whether green)."""
    deadline = time.monotonic() + BUDGET
    red, env, flaky = [], [], []
    fulls: dict[str, str] = {}               # full result in this state (the base comparison reruns the command)
    for kind, cmd in todo:
        state, out = run(cmd, root, deadline - time.monotonic())
        fulls[cmd] = LAST_FULL.get(cmd, out)
        if state == "red" and kind == "test":
            # second run: green means a flaky test, not an error in the change
            again, _ = run(cmd, root, deadline - time.monotonic())
            if again == "ok":
                flaky.append((kind, cmd, out))
                log_flaky(root, cmd, out)
                continue
        if state == "red":
            red.append((kind, cmd, out))
        elif state == "env":
            env.append(f"{kind}: `{cmd}` exited with {out[:300]}" if out.startswith("code ")
                       else f"{kind}: `{cmd}` did not start ({out[:200]})")
        elif state == "timeout":
            env.append(f"{kind}: `{cmd}` did not finish in time (the verifiers have {BUDGET} s in total; set "
                       "a faster command in gates.verify.commands or gates.verify.quick)")
    # A pre-existing failure is only the same result as on the base. A different result (e.g. a new red test next to
    # the old one) or no comparison blocks like a regular red result.
    new, old = [], []
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    comparable = base[0] != head or own_changes(root)      # base = checked state: comparing gives nothing
    for kind, cmd, out in red:
        state, sig = baseline(root, base[0], kind, cmd, deadline) if comparable else ("unknown", "")
        same = state == "red" and sig == signature(out, root)
        (old if same else new).append((kind, cmd, out))
    notes = []
    if old:
        notes.append("Red on the base too (pre-existing failure, not from this change): "
                     + ", ".join(f"{k} `{c}`" for k, c, _ in old) + ".")
    if env:
        notes.append("Did not start because of the environment: " + "; ".join(env) + ".")
    if flaky:
        notes.append("Flaky (red, and green on the second run): "
                     + "; ".join(f"{k} `{c}`: {first_failure(o)}" for k, c, o in flaky) + ".")
    if new:
        parts = []
        for k, c, o in new:
            log = save_log(root, k, c, fulls.get(c, o))
            parts.append(f"{k}: `{c}` exited with {o}" + (f"\n(full result: {log})" if log else ""))
        sig = hashlib.sha256("\n".join(f"{c}|{repeat_signature(o, root)}" for _, c, o in new).encode()).hexdigest()
        last = load(root, "red.json").get("sig")
        save(root, "red.json", {"sig": sig})
        if attempt > 1 and last == sig:
            res = escalate_once(root, "repeat", [sig],
                                "the same failure as before the fix, so further rounds are unlikely to help. "
                                "Describe in the report what you tried and your hypotheses.\n" + "\n\n".join(parts))
            if res:
                return {**res, "subjects": [k for k, _, _ in new]}, False
        return {"block": True, "kind": "verify", "reason": "verifiers do not pass.\n" + "\n\n".join(parts) + "\n\n"
                + "".join(n + "\n" for n in notes) + EXIT,
                # a red test during work is not a mistake; one that reaches the round limit is (ck hook escalates it)
                **({"subjects": [k for k, _, _ in new]} if attempt > max_attempts else {})}, False
    if env:
        return escalate_once(root, "env", [e.split("`")[1] for e in env] + [base[0]],
                             "a verifier did not start; this is a matter of the environment, not your change. "
                             + " ".join(notes)), False
    if old:
        return escalate_once(root, "baseline", [f"{k}|{c}" for k, c, _ in old] + [base[0]],
                             f"verifiers are red on the base too ({base[0][:10]}), so their result says nothing "
                             "about this change. Do not fix the pre-existing failure in this task. "
                             + " ".join(notes)), False
    if flaky:
        return escalate_once(root, "flaky", [f"{c}|{signature(o, root)}" for _, c, o in flaky],
                             "flaky test: it does not block, but the human should know about it. Do not fix it "
                             "in this task; mention it in the report. " + " ".join(notes)), True
    return {}, True


def first_failure(out: str) -> str:
    lines = [ln for ln in out.splitlines()[1:] if re.search(r"FAIL|Error|assert|failed", ln)]
    return (lines[0] if lines else out.splitlines()[-1] if out else "")[:200]


def log_flaky(root: Path, cmd: str, out: str) -> None:
    p = state_path(root, "flaky.jsonl")
    if not p:
        return
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(time.time()), "command": cmd, "failure": first_failure(out)},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass


def main() -> int:
    data = json.load(sys.stdin)
    root = Path(data["root"])
    settings = data.get("settings") or {}
    full = verifiers(data)
    full += sast_verifier(root, settings)
    if not full:
        return 0                                  # nothing to run: ck info says the gate has no commands
    base = base_ref(root)
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    # A new commit (not on the base, not yet checked with the full set) gets the full commands. The end of a turn
    # without a new commit: `verify.when` = turn — the quick set; commit — nothing.
    commit = head != base[0] or base[1] == "head"
    done = load(root, "full.json")
    pending = commit and done.get("head") != head
    if not pending and done.get("state") and done.get("state") == fingerprint(root, [], base):
        return 0                                  # the same state has already passed the full set
    if pending:
        todo = full
    elif settings.get("verify.when", "turn") == "turn":
        todo = turn_list(root, full, settings, base[0])
    else:
        return 0
    if not todo:
        return 0
    fp = fingerprint(root, todo, base)
    if fp is None and not pending or fp is not None and load(root, "green.json").get("fingerprint") == fp:
        return 0
    res, green = decide(root, todo, base, int(data.get("attempt") or 1), int(data.get("max_attempts") or 2))
    if res:
        print(json.dumps(res, ensure_ascii=False))
    if green:
        save(root, "red.json", {})
    if green or not res.get("block"):
        # green or the matter is with the human: this state needs no further run; the state after the verifiers,
        # because the tests themselves may leave files (e.g. __pycache__ without .gitignore)

        save(root, "green.json", {"fingerprint": fingerprint(root, todo, base) or fp, "t": int(time.time()),
                                  "green": green})
        if pending:
            save(root, "full.json", {"head": head, "state": fingerprint(root, [], base), "t": int(time.time())})
    return 0


if __name__ == "__main__":
    sys.exit(main())
