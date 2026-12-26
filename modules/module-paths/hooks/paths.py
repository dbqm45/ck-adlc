"""module-paths: the task paths quick change, bug and feature, and the router rules (ADR-0010, ADR-0012, ADR-0015,
ADR-0018, ADR-0021, ADR-0022, ADR-0023, ADR-0024).

One script in two roles:

- **hook** (`ck hook stop|pre-tool` calls it without arguments, JSON on stdin): guards the path of the active task;
- **command for the agent** (`python .ck-adlc/modules/module-paths/hooks/paths.py <command>`): `route`, `start`,
  `repro`, `verify`, `spec-check`, `spec-review`, `approve` (only with the human's consent), `test`, `resume`,
  `finish`, `report`, `handoff`, `status`, `clear`.

The state of the active task is in `.git/ck-adlc/paths/task.json` (outside the git tree), and the task file with
the evidence is in `paths.dir` (default `docs/ck/tasks/`, goes into the commit). The same task, for all modules, is in
`.git/ck-adlc/task.json` (`share`), and `ask` lets the other modules speak in it (ADR-0026).

Quick change: DoD in one sentence, no plan. A change above `paths.quick.limits` (lines, files), in risk paths
(`paths.riskPaths`, `gates.scope.protectedPaths`), in contract files (`paths.contractFiles`) or in dependencies goes to
the human once: the task needs a plan.

Bug: Current / Expected / Unchanged, then a repro test that fails for the given reason before the code changes
(`repro` refuses when the code has already changed; the `pre-tool` hook rejects code writes before repro), the fix
and `verify` (the same test passes). The pair of runs goes into the task file. Only status `verified` ends the path.

Feature: intent, specification, review, approval by the human, handoff, implementation with a saved test for every
requirement (`test`, `feature.py`). `resume` restores a feature from its committed spec file on another machine.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

RUN_TIMEOUT = 300
DEFAULTS = {
    "dir": "docs/ck/tasks",
    "quick.limits": {"lines": 100, "files": 5},
    "quick.ignore": [],
    "riskPaths": ["**/auth/**", "**/security/**", "**/migrations/**", "**/*.sql", "infra/**", "terraform/**",
                  "deploy/**", "k8s/**", "helm/**", ".github/**", "**/.env*", "**/secrets/**"],
    "contractFiles": ["openapi*.json", "openapi*.yaml", "openapi*.yml", "swagger*.json", "swagger*.yaml", "swagger*.yml",
                      "asyncapi*.json", "asyncapi*.yaml", "asyncapi*.yml", "*.proto", "schema*.graphql", "*.graphqls",
                      "*.avsc", "*.wsdl"],
    "domainDocs": [],                       # empty list: default patterns from feature.DOMAIN_DEFAULT
    "effort": {},                           # empty: feature.EFFORT_DEFAULT
    "phase.warn": {"tokens": 80000},
    "approve.inChat": "allow",
    "proof.prepare": "",
    "proof.timeout": {"seconds": RUN_TIMEOUT},
    "proof.oldTests": "",                   # the three for the old tests are read from the starting version (proof.Start)
    "proof.testFiles": [],
    "proof.oldTestsTimeout": {"seconds": 900},
}
NAME = "module-paths"
PATHS = ("quick", "bug", "feature")
UNPROVEN = "done, not proven"
TO_CHECK = "to check"                   # the proof is made, a human still has to confirm what a program cannot
DONE = ("verified", "escalated", "done", UNPROVEN)
FINISHED = ("verified", "done", UNPROVEN, TO_CHECK)      # statuses that a proof gave
EARLIER = {"feature": "approved", "bug": "reproduced", "quick": "open"}       # the status before a proof
TEST_FILE = re.compile(r"(^|/)(tests?|__tests__|spec|specs|testing)/|(^|/)(test_[^/]*|[^/]*_test\.[^/]+|"
                       r"[^/]*\.(test|spec)\.[^/]+|[^/]*Tests?\.[^/]+|conftest\.py)$")
DEP_FILE = re.compile(
    r"(^|/)(package(-lock)?\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|poetry\.lock|uv\.lock"
    r"|pyproject\.toml|Pipfile(\.lock)?|pdm\.lock|requirements[\w.-]*\.(txt|in)|go\.(mod|sum)|Cargo\.(toml|lock)"
    r"|Gemfile(\.lock)?|composer\.(json|lock)|pom\.xml|build\.gradle(\.kts)?|gradle\.lockfile|libs\.versions\.toml"
    r"|packages\.lock\.json|Directory\.Packages\.props|[^/]+\.csproj|Package\.(swift|resolved)|pubspec\.(yaml|lock)"
    r"|mix\.(exs|lock)|conanfile\.(txt|py)|vcpkg\.json)$")
ENV_PROBLEM = re.compile(r"command not found|is not recognized as an internal or external command|"
                         r"No module named (pytest|unittest)\b|ModuleNotFoundError: No module named '(pytest|jest)'|"
                         r"Cannot find module|ENOENT|not found: ", re.I)
# The command itself or the check that it names is missing, whatever else the output says; whole lines, so that a test may
# speak about such a message
TOOL_MISSING = re.compile(
    r"^(?:\S*sh(?:\.exe)?:.*\bnot found\b.*|\S*py(?:thon[\d.]*)?(?:\.exe)?: No module named .*|"
    r"'[^'\n]+' is not recognized as an internal or external command.*|"
    r"\S*py(?:thon[\d.]*)?(?:\.exe)?: can't open file .*|"
    r"(?:\S*[/\\])?(?:ba|da|z|k)?sh(?:\.exe)?: (?:(?:line )?\d+: )?(?:cannot open )?[^:\n]+: No such file.*|"
    r"(?-i:ERROR: file or directory not found: .*|ERROR: not found: \S*::.*)|"
    r"stat \S+: directory not found|(?:\S+: )?no Go files in .*|"
    r"g?make(?:\[\d+\])?: \*\*\* No (?:rule to make target [`'][^'\n]+'|targets\b.*)\.\s+Stop\.|"
    r"(?:npm \S+ |\s*ERR_PNPM_\w+\s+)Missing script: .*|error Command \"[^\"\n]+\" not found.*|error: Script not found .*|"
    r"ruby: No such file or directory -- .*|Can't open perl script .*)$", re.M | re.I)
# The code or the test does not load: known messages, not a complete list (ADR-0022)
LOAD_FAILURE = re.compile(
    r"^\s*(?:E\s+)?(?:Uncaught |\[)?(?:Syntax|Indentation|Tab|Import|ModuleNotFound)Error\b|\bcannot load such file\b|"
    r"\bFailed to import test module\b|\bERROR collecting\b|\bTest suite failed to run\b|\bERR_MODULE_NOT_FOUND\b|"
    r"^\s*(?:E\s+|Error: )?Cannot find (?:module|package) |\berror (?:TS|CS)\d+\b|\[(?:build|setup) "
    r"failed\]|\berror\[E\d+\]|"
    r"\bcould not compile\b|\bCOMPILATION ERROR\b|\bCompilation (?:failed|error)\b|\bcompile\w* FAILED\b|\(CompileError\)|"
    r"^\S+?[:(]\d+(?:[:,]\d+)?\)?: (?:fatal )?error\b|\bundefined reference to\b|\bParse error: |"
    r"\bsyntax error[,:]? (?:unexpected|near|at|in)\b|^e: \S+\.kts?\b", re.M)
# Build and run artifacts (repo without .gitignore): neither a code change nor part of the change size
GENERATED = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules|\.venv|venv|"
                       r"\.tox|\.gradle|\.next|\.nuxt|coverage|htmlcov)/|\.(pyc|pyo|class|o|obj)$")
TIMED_OUT = -1000                       # not a code that a process can end with
EXCERPT_LINES = 30
LOAD_NOTE = "accepted with --load: on the old version the code or the test does not load, so the check itself did not run"
SELF = ".ck-adlc/modules/module-paths/hooks/paths.py"


# ---------------------------------------------------------------- common


def git(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else None


def repo_root(cwd: Path) -> Path | None:
    out = git(cwd, "rev-parse", "--show-toplevel")
    return Path(out.strip()) if out else None


def log_file(root: Path) -> Path:
    """The hook log of the core; the times of the commands are next to it (report.py)."""
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/hooks/log.jsonl") or "").strip()
    p = Path(out or ".git/ck-adlc/hooks/log.jsonl")
    return p if p.is_absolute() else root / p


def event(root: Path, action: str, **fields) -> None:
    """Module event in the core hook log (`ck info --stats`); local, a write error changes nothing."""
    p = log_file(root)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"t": int(dt.datetime.now().timestamp()), "event": "module", "module": "module-paths",
                                "action": action, **fields}, ensure_ascii=False) + "\n")
    except OSError:
        pass


def state_file(root: Path) -> Path:
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/paths/task.json") or "").strip()
    p = Path(out or ".git/ck-adlc/paths/task.json")
    return p if p.is_absolute() else root / p


def load_state(root: Path) -> dict:
    try:
        data = json.loads(state_file(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("path") in PATHS else {}
    except (OSError, ValueError):
        return {}


def save_state(root: Path, data: dict) -> None:
    p = state_file(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    write_text(p, json.dumps(data, indent=2) + "\n")      # ASCII: a file name that is not UTF-8 has to come back unchanged
    share(root, data)


# ---------------------------------------------------------------- the common task (ADR-0026)


def common_file(root: Path) -> Path:
    return state_file(root).parent.parent / "task.json"


def installed(root: Path) -> dict:
    """The manifest of the installation; {} without one."""
    try:
        data = json.loads((root / ".ck-adlc/manifest.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def common_task(root: Path) -> dict:
    """The one task of all modules, as its leading module wrote it; {} without a file that can be read."""
    try:
        data = json.loads(common_file(root).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("module"), str) else {}
    except (OSError, ValueError):
        return {}


def led_by_other(root: Path) -> dict:
    """The active task of another leading module, or {}. The file of a module that is not installed any more does not count."""
    task = common_task(root)
    return task if task.get("module") not in (None, NAME) and task.get("active") is True \
        and task["module"] in (installed(root).get("modules") or {}) else {}


def share(root: Path, state: dict) -> None:
    """The common task as this state says it, written only when the file says something else. In one step, so that no module
    reads a half of it. An active task of another module stays: nobody takes a task over."""
    if led_by_other(root):
        return
    p, before = common_file(root), common_task(root)
    try:
        if not state:
            if before.get("module") == NAME:
                p.unlink()
            return
        status = state.get("status")
        want = {"module": NAME, "file": state.get("file"), "path": state.get("path"), "status": status,
                "active": status not in (*DONE, TO_CHECK)}
        if before == want:
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        new = p.with_name(f"task.{os.getpid()}.tmp")
        write_text(new, json.dumps(want, indent=2) + "\n")
        for wait in (0.02, 0.1, 0.5, None):          # Windows: not while another program reads the file
            try:
                os.replace(new, p)
                return
            except PermissionError:
                if wait is None:
                    new.unlink()
                else:
                    time.sleep(wait)
    except OSError:
        pass                                         # the next command or hook writes it


def ask(root: Path, phase: str, state: dict, **data) -> list[dict]:
    """What the other modules say in this phase: `[{"module", "lines", "open"}]`. The core asks them; without the core this
    is said, and with an older one there is no such event."""
    names = sorted({str(h.get("module")) for h in installed(root).get("hooks") or []
                    if isinstance(h, dict) and h.get("event") == "task"})
    if not names:
        return []
    import proof
    if not proof.load_core():
        return [{"module": n, "lines": [], "open": ["was not asked, because the ck core cannot be loaded (`ck` in PATH)"]}
                for n in names]
    from ck import modhooks
    if not hasattr(modhooks, "task"):
        return []
    return modhooks.task(root, phase, {"file": state.get("file"), "path": state.get("path"), "status": state.get("status"), **data})


def settings_from_ck(root: Path) -> dict:
    """Module settings after merging the layers (`ck config paths --json`); without `ck` the defaults."""
    out = dict(DEFAULTS)
    ck = shutil.which("ck")
    if not ck:
        return out
    try:
        r = subprocess.run([ck, "config", "paths", "--json"], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
        keys = json.loads(r.stdout).get("keys", {})
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return out
    for k, v in keys.items():
        if k.startswith("paths.") and isinstance(v, dict) and "value" in v:
            out[k[len("paths."):]] = v["value"]
    return out


def hooks_off(root: Path) -> dict:
    """`{"off": ["guard", "gates"], "message": …}` when the ck hooks do not run in this Claude Code session (`ck info`);
    {} when they run, or when it is not known (another tool, a terminal, an older core)."""
    ck = shutil.which("ck")
    if not ck or not os.environ.get("CLAUDECODE") or not os.environ.get("CLAUDE_CODE_SESSION_ID"):
        return {}
    try:
        r = subprocess.run([ck, "info", "--offline", "--json"], cwd=root, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30, stdin=subprocess.DEVNULL)
        off = json.loads(r.stdout).get("hooksOff")
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return {}
    return off if isinstance(off, dict) and isinstance(off.get("message"), str) else {}


def warn_hooks_off(root: Path) -> None:
    off = hooks_off(root)
    if off:
        print(f"Warning, tell the human: {off['message']}.", file=sys.stderr)


def protected_paths(root: Path) -> list[str]:
    """`gates.scope.protectedPaths` from module-gates (protected paths need a plan too)."""
    try:
        from ck import config
        value = config.load(root).value("gates.scope.protectedPaths")
        return [p for p in value or [] if isinstance(p, str)]
    except Exception:          # noqa: BLE001 - without the core or module-gates: no protected paths
        return []


def protected_known(root: Path) -> bool:
    """Whether `protected_paths` could read the settings, also those from the policy of the organization."""
    try:
        from ck import config
        return not any(i.kind == "org" for i in config.load(root).issues)
    except Exception:          # noqa: BLE001 - as in protected_paths
        return False


def glob_match(rel: str, patterns: list[str]) -> bool:
    for p in patterns:
        if not isinstance(p, str) or not p.strip():
            continue
        if fnmatch.fnmatchcase(rel, p) or (p.startswith("**/") and fnmatch.fnmatchcase(rel, p[3:])):
            return True
    return False


def contract_file(rel: str, settings: dict) -> bool:
    """A contract of an API or of messages, by the file name alone (`paths.contractFiles`)."""
    name = re.split(r"[/\\]", rel)[-1].lower()
    return any(isinstance(p, str) and fnmatch.fnmatchcase(name, p.strip().lower())
               for p in settings.get("contractFiles") or [])


def needs_plan(files, settings: dict, protected: list[str]) -> list[str]:
    patterns = list(settings.get("riskPaths") or []) + protected
    return [f for f in files if glob_match(f, patterns) or contract_file(f, settings)]


def limits(settings: dict) -> tuple[int, int]:
    raw = settings.get("quick.limits") or {}
    def num(key: str) -> int:
        try:
            return max(1, int(raw.get(key, DEFAULTS["quick.limits"][key])))
        except (TypeError, ValueError, AttributeError):
            return DEFAULTS["quick.limits"][key]
    return num("lines"), num("files")


def task_dir(settings: dict) -> str:
    d = str(settings.get("dir") or DEFAULTS["dir"]).strip().strip("/")
    return d or DEFAULTS["dir"]


def is_task_file(rel: str, settings: dict) -> bool:
    return rel == task_dir(settings) or rel.startswith(task_dir(settings) + "/")


def changes(root: Path, base: str) -> tuple[dict[str, int], list[str]]:
    """{file: changed lines} against the base (commits, index, tree, new files) and the list of new files."""
    counts: dict[str, int] = {}
    for line in (git(root, "diff", "--numstat", "--no-renames", base) or "").splitlines():
        parts = line.split("\t")
        if len(parts) == 3:
            added, removed, name = parts
            counts[name] = (int(added) if added.isdigit() else 1) + (int(removed) if removed.isdigit() else 0)
    new = [p for p in (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
           if p and not GENERATED.search(p)]
    for name in new:
        try:
            counts[name] = len((root / name).read_text(encoding="utf-8", errors="replace").splitlines()) or 1
        except OSError:
            counts[name] = 1
    return counts, new


def code_files(counts: dict[str, int], settings: dict) -> list[str]:
    """Changed files other than tests and task files."""
    return sorted(f for f in counts if not TEST_FILE.search(f) and not is_task_file(f, settings))


def relative(root: Path, raw: str, cwd: str) -> str | None:
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = Path(cwd) / p
    for norm in (os.path.normpath, os.path.realpath):
        a, b = os.path.normcase(norm(str(p))), os.path.normcase(norm(str(root)))
        try:
            rel = os.path.relpath(a, b)
        except ValueError:
            continue
        if rel != os.pardir and not rel.startswith(os.pardir + os.sep) and not os.path.isabs(rel):
            orig = norm(str(p))
            return Path(orig[len(orig) - len(rel):] if rel != "." else ".").as_posix()
    return None


def excerpt(text: str) -> str:
    lines = [ln.rstrip() for ln in text.strip().splitlines()]
    try:
        from ck import secrets
        return secrets.mask("\n".join(lines[-EXCERPT_LINES:]))[-3000:]
    except Exception:          # noqa: BLE001 - without the core: no masking
        return "\n".join(lines[-EXCERPT_LINES:])[-3000:]


def run_cmd(cmd: str, root: Path, timeout: float = RUN_TIMEOUT, env: dict | None = None,
            setting: str = "paths.proof.timeout") -> tuple[int, str]:
    """(exit code or TIMED_OUT, output with `\\n` at the end of lines). Nothing that the command started stays after it on
    POSIX; on Windows this holds for a timeout and an interrupt."""
    import report
    began = time.monotonic()
    group = {"start_new_session": True} if os.name == "posix" else {
        "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:       # not pipes: a server left behind holds them
        p = subprocess.Popen(cmd, shell=True, cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err, **group)
        try:
            code = p.wait(timeout)
        except subprocess.TimeoutExpired:
            code = TIMED_OUT
        finally:
            end_group(p)
            report.Clock.runs += time.monotonic() - began
        text = []
        for f in (out, err):
            f.seek(0)
            text.append(f.read().decode("utf-8", "replace"))
    note = [f"timed out after {timeout:g} s (the setting `{setting}`)"] if code == TIMED_OUT else []
    return code, "\n".join(text + note).replace("\r\n", "\n")


def end_group(p: subprocess.Popen) -> None:
    if os.name == "posix":
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    elif p.poll() is None:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
        p.kill()
    p.wait()


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def slug(text: str) -> str:
    s = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48] or "task"


# ---------------------------------------------------------------- router


def route(kind: str, unclear: bool, oracle: bool, paths: list[str], lines: int, settings: dict,
          protected: list[str]) -> dict:
    """Router rules (R4): the ticket type is only a starting value. Reach is checked deterministically
    (risk paths, protected paths, contract files, dependencies); ambiguity and the oracle are judged by the agent."""
    max_lines, max_files = limits(settings)
    risky = needs_plan(paths, settings, protected)
    deps = [p for p in paths if DEP_FILE.search(p)]
    if kind == "epic":
        return {"path": "human", "reason": "an epic is not done as a whole: split it with the human into "
                                           "independent, testable and reversible tasks"}
    if kind == "spike":
        return {"path": "human", "reason": "a spike (its result is a decision document) has no path yet: "
                                           "agree on the question and the time limit with the human"}
    if risky or deps:
        what = ", ".join((risky + deps)[:5])
        return {"path": "feature", "reason": f"the reach requires a spec and a plan approved by the human ({what})"}
    if unclear:
        return {"path": "ask", "reason": "the DoD cannot be written without questions: ask one question with "
                                         "a recommendation"}
    if kind == "bug" and paths and all(TEST_FILE.search(p) for p in paths) \
            and len(paths) <= max_files and lines <= max_lines:
        return {"path": "quick", "reason": "bug in the test itself: the bug path requires a code fix, so a quick "
                                           "change with the DoD \"the test passes and still checks the same thing\""}
    if kind == "bug":
        if oracle:
            return {"path": "bug", "reason": "bug with an oracle: repro test, fix, the same test green"}
        return {"path": "feature", "reason": "bug without an oracle (no tests, or it cannot be reproduced with one): "
                                             "spec and plan for approval"}
    if len(paths) <= max_files and lines <= max_lines:
        return {"path": "quick", "reason": f"clear and small (up to {max_lines} lines and {max_files} files)"}
    return {"path": "feature", "reason": f"larger than a quick change ({lines} lines, {len(paths)} files): "
                                         "spec and plan for approval"}


# ---------------------------------------------------------------- agent commands


def last_route(root: Path) -> str:
    """Path from the last `route` within the hour (to count de-escalations: a start milder than the route)."""
    p = log_file(root)
    try:
        lines = p.read_text(encoding="utf-8").splitlines()[-200:]
    except OSError:
        return ""
    limit = dt.datetime.now().timestamp() - 3600
    for line in reversed(lines):
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("event") == "module" and rec.get("action") == "route" and rec.get("t", 0) >= limit:
            return str((rec.get("labels") or {}).get("path", ""))
    return ""


def cmd_route(args, root: Path) -> int:
    settings, files = settings_from_ck(root), [p.strip().strip("/") for p in (args.paths or "").split(",") if p.strip()]
    res = route(args.kind, args.unclear == "yes", args.oracle == "yes", files, args.lines, settings, protected_paths(root))
    level = (settings.get("effort") or {}).get("feature.spec" if res["path"] == "feature" else res["path"]) \
        if isinstance(settings.get("effort"), dict) else None
    defaults = {"quick": "low", "bug": "medium", "feature": "high"}
    if res["path"] in defaults:
        res["effort"] = level if level in ("low", "medium", "high", "max") else defaults[res["path"]]
    event(root, "route", labels={"path": res["path"]}, kind=args.kind)
    # after the choice of the path: loading the core also shows the protected paths, which would change it
    said = ask(root, "route", {}, path=res["path"], kind=args.kind, files=files)
    if said:
        res["modules"] = said
    print(json.dumps(res, ensure_ascii=False))
    return 0


def write_text(p: Path, text: str) -> None:
    """A character that cannot be encoded (half of a pair, a wrong byte in an argument) becomes `?`: an error would come
    after the file has been emptied."""
    p.write_text(text, encoding="utf-8", errors="replace")


def section(title: str, body: str) -> str:
    return f"## {title}\n\n{body.strip() or '(fill in)'}\n"


def cmd_start(args, root: Path) -> int:
    settings = settings_from_ck(root)
    old = load_state(root)
    if old and old.get("status") not in DONE and not args.replace:
        print(f"Active task: {old['file']} ({old['path']}, status {old.get('status')}). Finish it "
              + ("(the human confirms it with `checked`)" if old.get("status") == TO_CHECK else "(`finish`)")
              + " or pass --replace.", file=sys.stderr)
        return 1
    if old and old.get("status") not in DONE:
        abandon(root, old, "replace")
    title = " ".join(args.title.split())
    if not title:
        print("pass --title", file=sys.stderr)
        return 2
    head = (git(root, "rev-parse", "HEAD") or "").strip()
    if not head:
        print("repo without commits: commit the initial state", file=sys.stderr)
        return 1
    about = f"Format: 2\nBase: {head}\nStart: {now()}\n\n"
    if args.path == "quick":
        dod = " ".join((args.dod or "").split())
        if not dod or len(dod) > 300:
            print("a quick change requires the DoD in one sentence (--dod, up to 300 characters)", file=sys.stderr)
            return 2
        body = f"# Quick change: {title}\n\nPath: quick\nStatus: open\n{about}" + section("DoD", dod)
        status = "open"
    elif args.path == "feature":
        import feature
        got = feature.cmd_start(args, root, settings, head)
        if isinstance(got, int):
            return got
        status, body = got
    else:
        missing = [n for n in ("current", "expected", "unchanged") if not (getattr(args, n) or "").strip()]
        if missing:
            print("bug requires --current, --expected and --unchanged (missing: " + ", ".join(missing) + ")",
                  file=sys.stderr)
            return 2
        body = (f"# Bug: {title}\n\nPath: bug\nStatus: open\n{about}"
                + section("Current", args.current) + "\n" + section("Expected", args.expected) + "\n"
                + section("Unchanged", args.unchanged) + "\n" + section("Repro", "(repro test: `paths.py repro`)")
                + "\n" + section("Before the fix", "(written by `paths.py repro`)") + "\n"
                + section("After the fix", "(written by `paths.py verify`)"))
        status = "open"
    rel = f"{task_dir(settings)}/{dt.date.today().isoformat()}-{slug(title)}.md"
    target = root / rel
    n = 2
    while target.exists():
        rel = f"{task_dir(settings)}/{dt.date.today().isoformat()}-{slug(title)}-{n}.md"
        target, n = root / rel, n + 1
    target.parent.mkdir(parents=True, exist_ok=True)
    write_text(target, body)
    save_state(root, {"path": args.path, "file": rel, "title": title, "base": head, "status": status,
                      "started": now(), "acked": []})
    event(root, "start", labels={"path": args.path, "task": rel}, routed=last_route(root))
    print(json.dumps({"path": args.path, "file": rel, "base": head[:12]}, ensure_ascii=False))
    if args.path == "bug":
        print("Next step: a repro test that fails for the given reason, and "
              f"`python {SELF} repro --cmd '<test command>' --expect '<error message fragment>'`. "
              "Do not change the code before repro.")
    if args.path == "feature":
        print(f"Next step: complete the spec {rel} (Consumers, Terms, Requirements with a line `Test:` "
              "each, Unchanged with references, Plan), then "
              f"`python {SELF} spec-check`. Change nothing outside the spec file before approval.")
    warn_hooks_off(root)
    return 0


def replace_section(text: str, title: str, body: str) -> str:
    pat = re.compile(rf"(^## {re.escape(title)}\n\n)(.*?)(?=^## |\Z)", re.S | re.M)
    if pat.search(text):
        return pat.sub(lambda m: m.group(1) + body.strip() + "\n\n", text, count=1)
    return text.rstrip() + "\n\n" + section(title, body)


def reopen(root: Path, state: dict) -> None:
    """The proof does not hold any more: the status from before it, in the state and in the file."""
    was = state.get("status")
    state["status"] = EARLIER[state["path"]]
    for key in ("proof", "check", "report"):
        state.pop(key, None)
    save_state(root, state)
    write_status(root, state)
    event(root, "reopen", labels={"path": state["path"], "task": state["file"]}, was=was)


def write_status(root: Path, state: dict) -> None:
    """The status of the state with the report and the confirmation that belong to it: the file can be an older one, e.g. from
    git. Without records of a proof only the status: the report is always after them."""
    import feature
    import report
    p = root / state["file"]
    if p.is_file():
        text = set_status(p.read_text(encoding="utf-8"), state["status"])
        if report.has_records(text):
            if state["status"] == TO_CHECK and (state.get("check") or {}).get("hash") and feature.section_at(text, feature.CHECKED):
                text = feature.put(text, feature.CHECKED, feature.waiting(state))
            known = state["status"] in FINISHED and report.saved(state)
            text = report.with_section(text, state) if known else report.without_section(text)
        write_text(p, text)


def drop_report(root: Path, state: dict) -> None:
    import feature
    import report
    text = feature.read_spec(root / state["file"])
    if text is not None:
        write_text(root / state["file"], report.without_section(text))


def set_status(text: str, status: str) -> str:
    """One line `Status:` in the header, however the lines there were written. A status from before a proof has no report."""
    import feature
    import report
    if status not in FINISHED:
        text = report.without_section(text)
    head, rest = feature.head_of(text)
    found = list(feature.STATUS_LINE.finditer(head))
    for m in reversed(found):
        first = m is found[0]
        head = head[:m.start()] + (f"Status: {status}" if first else "") + head[m.end() + (0 if first else 1):]
    return head + rest


def run_record(cmd: str, code: int, out: str) -> str:
    body = f"$ {cmd}\n{excerpt(out)}"
    fence = "`" * max(3, 1 + max(map(len, re.findall("`+", body)), default=0))       # the output cannot end the block
    return f"{now()}, exit code {code}\n\n{fence}\n{body}\n{fence}"


def did_not_run(code: int, out: str, expect: str = "") -> bool:
    """The environment failed, not the test; a message that is the expected one does not count, a missing tool always
    does."""
    return code in (126, 127, 9009) or bool(TOOL_MISSING.search(out)) \
        or bool(ENV_PROBLEM.search(out)) and not (expect and expect in out)


def load_failure(out: str, passing: str = "") -> bool:
    """The code or the test does not load. Lines that the passing run prints too say nothing."""
    usual = set(passing.split("\n"))
    return bool(LOAD_FAILURE.search("\n".join(ln for ln in out.split("\n") if ln not in usual)))


def failing_run(code: int, out: str, expect: str, passing: str = "", load: bool = True) -> str:
    """What is wrong with a run that had to fail with the expected message; empty: nothing. `passing` is the output of the
    passing run on the final version, `load`: may it be a failure to load."""
    expect = expect.replace("\r\n", "\n")
    if code == 0:
        return "passes"
    if code == TIMED_OUT:
        return "timed out"
    if did_not_run(code, out, expect):
        return "not run"
    if not load and load_failure(out, passing):
        return "load"
    if expect not in out:
        return "other reason"
    return "shown always" if expect and expect in passing else ""


def why_wrong(wrong: str, expect: str = "") -> str:
    """The text for a result of `failing_run` other than `passes`."""
    return {
        "timed out": "the run timed out, which is never a proof. A longer limit: the setting `paths.proof.timeout`; when "
                     "the dependencies are what is missing in the copy: `paths.proof.prepare`",
        "not run": "the test did not run (environment, not the code). When it runs outside the copy, the setting "
                   "`paths.proof.prepare` can install what is missing there",
        "other reason": f"it fails, but not for the given reason (no {expect!r} in the output). Fix the test or --expect",
        "shown always": f"the fragment {expect!r} is also in the output of the passing run on the final version, so it "
                        "shows nothing. Give a fragment that only the failure has",
        "load": "this is a failure to load (syntax, import, compile), so the check itself did not run"}[wrong]


def cmd_repro(args, root: Path) -> int:
    state = load_state(root)
    if state.get("path") != "bug":
        print("no active bug task (run `start bug` first)", file=sys.stderr)
        return 1
    settings = settings_from_ck(root)
    counts, _ = changes(root, state["base"])
    code_changed = code_files(counts, settings)
    if code_changed:
        print("Code was changed before the repro test: " + ", ".join(code_changed[:8]) + ". Revert the code changes "
              "(keep the test), run repro on the unchanged code, then fix.", file=sys.stderr)
        return 1
    if not args.expect.strip():
        print("pass --expect: a message fragment that shows the test fails for the right reason",
              file=sys.stderr)
        return 2
    import feature
    import proof
    v = proof.Versions(root, state["base"], settings)
    code, out, wrong, _ = v.on_old(args.cmd, args.expect, load=args.load)
    if wrong:
        print({"passes": "The repro test passes on the unchanged code: it does not reproduce the bug. Fix the test.",
               "load": "The repro test is not saved: " + why_wrong("load") + ". Write a test that loads on the unchanged "
                       "code and fails because of the bug. `--load` is only for a bug in loading itself."}.get(wrong)
              or f"The repro test is not saved: {why_wrong(wrong, args.expect)}.", excerpt(out), sep="\n", file=sys.stderr)
        return 1
    repro = {"cmd": args.cmd, "expect": args.expect, "code": code, "at": now(),
             "files": [f for f in v.tests() if f in v.files], **({"load": True} if args.load else {})}
    state.update({"status": "reproduced", "repro": repro})
    save_state(root, state)
    p = root / state["file"]
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    text = feature.put(text, "Repro", f"`{args.cmd}`; expected reason: `{args.expect}`"
                       + (f". {LOAD_NOTE}" if args.load else ""))
    text = feature.put(text, "Before the fix", run_record(args.cmd, code, out))
    write_text(p, set_status(feature.with_records(text, [repro]), "reproduced"))
    event(root, "repro", labels={"path": "bug", "task": state["file"]})
    print(f"Repro saved in {state['file']}: the test fails for the given reason. Now fix the code and run "
          f"`python {SELF} verify`." + (f"\nTell the human: {LOAD_NOTE}." if args.load else ""))
    return 0


NO_TASK_FILE = ("the task file {} is missing or cannot be read, and what the human confirms or reads belongs in it: restore it, "
                "then run the command again")


def cmd_verify(args, root: Path) -> int:
    """The final test passes on the final version and still shows the bug on the old one."""
    state = load_state(root)
    if state.get("path") != "bug" or not state.get("repro"):
        print("no saved repro test (run `repro` first)", file=sys.stderr)
        return 1
    import feature
    import proof
    import report
    if state.get("status") in FINISHED:
        reopen(root, state)                          # until the new proof is made, the old one does not count
    settings, repro = settings_from_ck(root), dict(state["repro"])
    if args.load:
        repro["load"] = True
    if not code_files(changes(root, state["base"])[0], settings):
        print("The code did not change: the repro test may have been changed instead of a fix, or the code did not change "
              "yet. If the bug is in the test itself, this is not the bug path: `clear`, then `start quick` with the DoD "
              "\"the test passes and still checks the same thing\".",
              file=sys.stderr)
        return 1
    v = proof.Versions(root, state["base"], settings)
    code, out = v.run(v.final, repro["cmd"])
    why = feature.not_final(code, out)
    if why:
        print(f"Not verified: {why}", file=sys.stderr)
        return 1
    old, before, wrong, files = v.on_old(repro["cmd"], repro["expect"], repro.get("files") or (), (), out,
                                         bool(repro.get("load")))
    if wrong:
        why = (f"the test passes on the old version, so it does not show the bug any more. Restore what it checks. "
               f"{proof.OUTSIDE}" if wrong == "passes" else "on the old version: " + why_wrong(wrong, repro["expect"])
               + ". A new test, for example of a name that the fix adds, belongs in a separate file, so that the repro test "
                 "loads and fails on the old version as before")
        if wrong == "load":
            why += ". Only for a bug in loading itself: `verify --load`"
        if "files" not in repro:
            why += (". This bug was started before module-paths 0.7.0, so the test files of `repro` are not known and there "
                    "was no second run with them alone")
        print(f"Not verified: {why}\n{excerpt(before)}", file=sys.stderr)
        return 1
    new = v.missing_check(repro["cmd"])
    if new:
        print(f"Not verified: {missing_check(new)}. Put the check in a test file (a folder `tests/` or a name such as "
              "`test_x.py`), so that it is there on the old version, name this file in the command, and start with `repro` "
              "again", file=sys.stderr)
        return 1
    old_tests = feature.old_tests(root, state)
    said = feature.ask_at_the_end(root, state, settings, "verified", old_tests)
    if load_state(root) != state or proof.final_tree(root, state["base"], settings) != v.final:
        print("the files or the task changed while the tests were running: run `verify` again", file=sys.stderr)
        return 1
    result = {"final": code, "old": old, "files": files, "tree": v.final, "at": now()}
    contracts = [f"`{f}`" for f in feature.contract_files(changes(root, state["base"])[0], settings)]
    text = feature.read_spec(root / state["file"])
    if text is None and (feature.in_doubt(old_tests) or (root / state["file"]).exists()):
        return feature.refuse(NO_TASK_FILE.format(state["file"]))
    state["repro"] = repro
    if text is not None:
        text = feature.put(text, "After the fix", run_record(repro["cmd"], code, out)
                           + (f"\n\n{LOAD_NOTE}" if repro.get("load") else ""))
        text = feature.with_old_tests(feature.with_records(text, [{**repro, "result": result}]), old_tests)
    _, ask = feature.close(root, state, text, settings, "verified", v.final, old_tests, parts=[report.bug(repro, result)], said=said, more=[
        f"the change touches a contract ({report.flat(', '.join(contracts))}), and a bug has no section Contract, so nothing says how "
        "it behaves for its consumers"] if contracts else [])
    # a verified bug has no status in its event: earlier versions of the core do not know `verified`
    event(root, "verify", labels={"path": "bug", "task": state["file"]}, **({"status": state["status"]} if ask else {}))
    print(feature.old_report(old_tests) + "\n")
    print(report.printed(root, state))
    print((ask or "Verified: the test passes on the final version and fails on the old one for the reason from `repro`.")
          + f" Add {state['file'] + ' and ' if (root / state['file']).is_file() else ''}the test to the commit."
          + (f"\nTell the human: {LOAD_NOTE}." if repro.get("load") else ""))
    return 0


def cmd_feature(args, root: Path) -> int:
    import feature
    return {"spec-check": feature.cmd_check, "spec-review": feature.cmd_review, "approve": feature.cmd_approve,
            "checked": feature.cmd_checked,
            "test": feature.cmd_test, "break": feature.cmd_break, "finish": feature.cmd_finish,
            "resume": feature.cmd_resume}[args.command](args, root)


def cmd_handoff(args, root: Path) -> int:
    """Closing a phase: a handoff file next to the task file; the next phase starts in a new session."""
    import feature
    state = load_state(root)
    if not state:
        print("no active task", file=sys.stderr)
        return 1
    rel, text = feature.handoff_text(root, state, settings_from_ck(root), args.note or "", ask(root, "handoff", state))
    target = root / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    write_text(target, text)
    state.setdefault("handoffs", []).append({"file": rel, "status": state.get("status"), "at": now()})
    save_state(root, state)
    event(root, "handoff", labels={"path": state["path"], "task": state["file"]}, status=state.get("status"))
    print(f"Handoff file: {rel}. End the turn; start the next phase in a new session from this file.")
    return 0


def cmd_status(args, root: Path) -> int:
    import feature
    state = load_state(root)
    state.pop("report", None)                        # long, and `report` prints it
    if not state or state.get("status") in DONE:
        features = feature.unfinished(root, settings_from_ck(root))
        state = {**(state or {"path": None}), **({"unfinished_features": features} if features else {})}
    print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0


def abandon(root: Path, state: dict, how: str) -> None:
    """Task abandoned before the end: an event for telemetry (does not count towards the main pair)."""
    event(root, "abandon", labels={"path": state.get("path", ""), "task": state.get("file", "")}, how=how,
          status=str(state.get("status", "")))


def missing_check(new: list[str]) -> str:
    return (f"with the new files alone ({', '.join(new[:5])}) the command passes on the old version. Either the check itself "
            "was missing there, or these files are the whole change; the command shows nothing about a change of other code")


def quick_result(v, cmd: str, expect: str, passing: str) -> tuple[int, str]:
    """The run on the old version: (exit code, why it does not prove the change)."""
    code, out = v.run(v.old(), cmd)
    wrong = failing_run(code, out, expect, passing, load=False)
    if wrong == "passes":
        return code, "the command passes on the old version too, so it does not show the change"
    if not expect and wrong not in ("timed out", "not run"):
        return code, "no --expect, so nothing says for what reason the command fails on the old version"
    if wrong:
        return code, f"on the old version: {why_wrong(wrong, expect)}"
    new = v.missing_check(cmd)
    return code, missing_check(new) if new else ""


NOT_CHECKED = ("the protected paths (`gates.scope.protectedPaths`) were not checked, or not all of them, because the ck core, its "
               "settings or the policy of the organization cannot be loaded")


def cmd_finish(args, root: Path) -> int:
    """finish: feature after the implementation (feature.py); quick with a command that shows the change, or a reason why
    there is none."""
    state = load_state(root)
    if state.get("path") != "quick":
        return cmd_feature(args, root)
    import feature
    import proof
    import report
    settings = settings_from_ck(root)
    counts, _ = changes(root, state["base"])
    if not [f for f in counts if not is_task_file(f, settings)]:
        print("no changes against the task base (other than the task file)", file=sys.stderr)
        return 1
    cmd, expect, unproven = ((x.strip() if x else x) for x in (args.cmd, args.expect, args.unproven))
    if bool(cmd) == bool(unproven) or unproven and expect is not None:
        print("finish of a quick change needs --cmd \"<command that shows the change>\" with --expect \"<message fragment "
              "of its failure on the old version>\", or --unproven \"<reason>\"", file=sys.stderr)
        return 2
    if state.get("status") in FINISHED:
        reopen(root, state)                          # until the new proof is made, the old one does not count
    v = proof.Versions(root, state["base"], settings)
    rec: dict = {}
    result: dict = {"tree": v.final, "at": now()}
    if cmd:
        rec = {"cmd": args.cmd, "expect": args.expect or None}
        result["final"], out = v.run(v.final, args.cmd)
        why = feature.not_final(result["final"], out)
        if why:
            print(f"The quick change is not finished: {why}", file=sys.stderr)
            return 1
        result["old"], unproven = quick_result(v, args.cmd, args.expect if expect else "", out)
    old_tests = feature.old_tests(root, state)
    said = feature.ask_at_the_end(root, state, settings, UNPROVEN if unproven else "done", old_tests)
    if load_state(root) != state or proof.final_tree(root, state["base"], settings) != v.final:
        print("the files or the task changed while the command was running: run `finish` again", file=sys.stderr)
        return 1
    if unproven:
        rec["not proven"] = unproven
    text = feature.read_spec(root / state["file"])
    if text is not None:
        text = feature.with_old_tests(feature.with_records(text, [{**rec, "result": result}]), old_tests)
    elif feature.in_doubt(old_tests):
        return feature.refuse(NO_TASK_FILE.format(state["file"]))
    proof.load_core()                                # for the protected paths of module-gates
    _, ask = feature.close(root, state, text, settings, UNPROVEN if unproven else "done", v.final, old_tests,
                           parts=[report.quick(rec, result, unproven, over_limits(root, counts, settings))],
                           said=said, more=[] if protected_known(root) else [NOT_CHECKED])
    event(root, "finish", labels={"path": "quick", "task": state["file"]}, status=state["status"])
    print(feature.old_report(old_tests) + "\n")
    print(report.printed(root, state))
    print((f"Quick change finished, but not proven. Tell the human: {UNPROVEN}, because {unproven}." if unproven else
           "Quick change finished: the command passes now and failed on the old version for the given reason.")
          + (f"\n{ask}" if ask else "") + (f" Add {state['file']} to the commit." if (root / state["file"]).is_file() else ""))
    return 0


def cmd_clear(args, root: Path) -> int:
    old = load_state(root)
    if old and old.get("status") not in DONE:
        abandon(root, old, "clear")
    try:
        state_file(root).unlink()
    except OSError:
        pass
    share(root, {})
    print("active task cleared (the task file stays)")
    return 0


# ---------------------------------------------------------------- hooks


EXIT_QUICK = ("Do not develop the change further. End the turn with a report for the human: what you did and why the "
              "task needs a plan (feature path). The plan and the consent belong to the human.")
EXIT_REPRO = (f"Bug path: first the repro test on the unchanged code (`python {SELF} repro --cmd '…' "
              "--expect '…'`), only then the fix.")


def acked(root: Path, state: dict, key: str) -> bool:
    if key in state.get("acked", []):
        return True
    state.setdefault("acked", []).append(key)
    save_state(root, state)
    return False


def hook_pre(data: dict, root: Path, state: dict, settings: dict) -> dict:
    if state.get("path") == "feature":
        import feature
        return feature.hook_pre(data, root, state, settings)
    if state.get("path") != "bug" or state.get("repro"):
        return {}
    cwd = data.get("cwd") or str(root)
    bad = []
    for raw in data.get("paths") or []:
        rel = relative(root, raw, cwd)
        if rel is None or rel.startswith(".git/") or TEST_FILE.search(rel) or is_task_file(rel, settings):
            continue
        bad.append(rel)
    if bad:
        return {"block": True, "kind": "bug-order", "reason": f"code change ({', '.join(bad[:5])}) before the repro test. " + EXIT_REPRO}
    return {}


def on_main(root: Path, file: str) -> bool:
    """The main branch has the finished task. A spec that was merged there before the work does not count."""
    import feature
    origin = (git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    return any(feature.header(git(root, "show", f"{ref}:{file}") or "").get("Status") in FINISHED
               for ref in dict.fromkeys((origin, "origin/main", "origin/master", "main", "master")) if ref)


def outdated(root: Path, state: dict, settings: dict) -> dict:
    """A finished task whose files changed after the proof, or a task file that says more than the state. First the status
    is corrected, so that nothing says `done` also when the turn ends anyway."""
    import feature
    import proof
    text = feature.read_spec(root / state["file"]) or ""
    status, written = state.get("status"), feature.claimed(text, state.get("status"))
    claimed = bool(written)
    if not claimed and not (status in FINISHED and state.get("proof")) or on_main(root, state["file"]):
        return {}
    command = f"`python {SELF} " + ("verify`" if state["path"] == "bug" else "finish`")
    if status in FINISHED and state.get("proof"):
        try:
            why = "" if proof.final_tree(root, state.get("base") or "HEAD", settings) == state["proof"].get("tree") else \
                "the files changed after the proof"
        except proof.ProofError as e:
            why = f"the files cannot be compared with the proof ({e})"
        if why:
            reopen(root, state)
            return {"block": True, "kind": "proof-outdated", "reason": f"{why}, so {state['file']} says `{state['status']}` "
                    f"again. Make the proof again: {command}."}
    if not claimed:
        return {}
    write_status(root, state)
    early = state["path"] == "feature" and status not in (*FINISHED, "approved")
    if early and state.get("resumed"):
        return {}                    # the status from the machine where the task was; the next checks say what is missing
    if early:
        command = f"`python {SELF} finish` after `spec-check`, the review and the approval by the human"
    return {"block": True, "kind": "proof-status",
            "reason": f"{state['file']} said `{written}`, but no proof gave this status. "
            f"It says `{state['status']}` again. Only a proof changes it: {command}."}


def over_limits(root: Path, counts: dict[str, int], settings: dict) -> list[str]:
    """Why a change is too large or too risky for the quick path."""
    max_lines, max_files = limits(settings)
    ignore = list(settings.get("quick.ignore") or [])
    counted = {f: n for f, n in counts.items() if not is_task_file(f, settings) and not glob_match(f, ignore)}
    lines, files = sum(counted.values()), len(counted)

    def named(found: list[str]) -> str:
        return ", ".join(found[:5]) + (f" and {len(found) - 5} more" if len(found) > 5 else "")

    risky = sorted(needs_plan(counted, settings, protected_paths(root)))
    deps = sorted(f for f in counted if DEP_FILE.search(f))
    why = []
    if lines > max_lines:
        why.append(f"{lines} changed lines (limit {max_lines})")
    if files > max_files:
        why.append(f"{files} files (limit {max_files})")
    if risky:
        why.append("paths that need a plan: " + named(risky))
    if deps:
        why.append("dependencies: " + named(deps))
    return why


def hook_stop(data: dict, root: Path, state: dict, settings: dict) -> dict:
    if state.get("status") in FINISHED and not (root / state["file"]).is_file():
        return {}                    # a branch without this task
    res = outdated(root, state, settings)
    if res:
        return res
    base = state.get("base") or ""
    if state["path"] == "feature":
        import feature
        base = feature.gate_base(root, state)
    if not base or git(root, "cat-file", "-e", f"{base}^{{commit}}") is None:
        return {}                    # the base is gone (e.g. rewritten history): no path checks
    counts, _ = changes(root, base)
    if state["path"] == "feature":
        return feature.hook_stop(data, root, state, settings, counts) or context_warning(data, root, state, settings)
    if state["path"] == "quick":
        if state.get("status") == "escalated":
            return {}
        why = over_limits(root, counts, settings)
        if why and not acked(root, state, "quick:" + "|".join(why)):
            if state.get("status") != TO_CHECK:                 # the proof and the confirmation of the human stay
                finished, state["status"] = state.get("status") in FINISHED, "escalated"
                state["limits"] = "; ".join(why)                # for `report`
                save_state(root, state)
                if finished:
                    drop_report(root, state)
            return {"escalate": True, "kind": "quick-limit", "reason": "the change exceeded the quick path: " + "; ".join(why) + ". "
                    + EXIT_QUICK}
        return {}
    # bug
    code = code_files(counts, settings)
    if not state.get("repro"):
        if code:
            return {"block": True, "kind": "bug-order", "reason": f"code change ({', '.join(code[:5])}) without a repro test. Revert "
                    "it, save the repro, then fix. " + EXIT_REPRO}
        return {}                    # analysis only or a question to the human
    if state.get("status") not in ("verified", TO_CHECK):
        if code:
            return {"block": True, "kind": "bug-verify",
                    "reason": f"fix without verification: run `python {SELF} verify` (the "
                    "repro test must pass now and still fail on the old version). Only status verified ends the bug path."}
        return {}
    committed = [f for f in (git(root, "diff", "--name-only", f"{base}..HEAD") or "").splitlines() if f]
    if committed and code_files({f: 1 for f in committed}, settings):
        missing = []
        if state["file"] not in committed:
            missing.append(f"the task file {state['file']}")
        if not any(TEST_FILE.search(f) for f in committed):
            missing.append("the repro test")
        if missing:
            return {"block": True, "kind": "bug-artifacts", "reason": "the commit with the fix does not contain: " + ", ".join(missing)
                    + ". Add them to the commit (the artifacts stay in the repo as evidence)."}
    return context_warning(data, root, state, settings)


def context_warning(data: dict, root: Path, state: dict, settings: dict) -> dict:
    """About 60–100k tokens of context is a signal to close the phase (R8): once per task and threshold."""
    import feature
    if state.get("status") in DONE:
        return {}
    try:
        limit = int((settings.get("phase.warn") or {}).get("tokens", 80000))
    except (TypeError, ValueError, AttributeError):
        limit = 80000
    tokens = feature.context_tokens(data.get("transcript") or "")
    if not tokens or limit <= 0 or tokens < limit or acked(root, state, f"context:{limit}"):
        return {}
    return {"escalate": True, "kind": "context", "reason": f"the session context has about {tokens // 1000}k tokens "
            f"(threshold {limit // 1000}k): quality drops with context length. Close the phase: `python {SELF} handoff --note '…'`, then "
            "a new session from the handoff file."}


def hook(raw: str) -> int:
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return 0
    root = Path(data.get("root") or data.get("cwd") or ".")
    if data.get("event") != "stop":
        import feature
        res = feature.human_command_blocked(data, root)
        if res:
            print(json.dumps(res, ensure_ascii=False))
            return 0
    state = load_state(root)
    share(root, state)                               # also for a task from before the common file
    if not state or led_by_other(root):
        print("{}")
        return 0
    settings = {**DEFAULTS, **(data.get("settings") or {})}
    res = hook_stop(data, root, state, settings) if data.get("event") == "stop" else \
        hook_pre(data, root, state, settings)
    # labels for core telemetry (ck info --stats counts metrics per path)
    res = {**res, "labels": {"path": state.get("path", ""), "status": str(state.get("status", "")),
                             "task": state.get("file", "")}}
    print(json.dumps(res, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- entry point


def main(argv: list[str]) -> int:
    if not argv:
        return hook(sys.stdin.read())
    began = time.monotonic()
    ap = argparse.ArgumentParser(prog="paths.py", description="ck-adlc task paths (module-paths)")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("route", help="router rules: which path to take")
    r.add_argument("--kind", choices=["bug", "task", "story", "feature", "epic", "spike"], default="task")
    r.add_argument("--unclear", choices=["yes", "no"], required=True, help="does the DoD need questions")
    r.add_argument("--oracle", choices=["yes", "no"], required=True, help="is there a test or CI that will check it")
    r.add_argument("--paths", default="", help="files the change concerns (comma-separated)")
    r.add_argument("--lines", type=int, default=0, help="estimated number of changed lines")
    s = sub.add_parser("start", help="start a task: task file and state")
    s.add_argument("path", choices=PATHS)
    s.add_argument("--title", required=True)
    s.add_argument("--dod", help="quick: DoD in one sentence")
    s.add_argument("--current", help="bug: what happens")
    s.add_argument("--expected", help="bug: what should happen")
    s.add_argument("--unchanged", help="bug: what must stay unchanged")
    s.add_argument("--problem", help="feature: problem (intent)")
    s.add_argument("--outcome", help="feature: expected outcome (intent)")
    s.add_argument("--affected", help="feature: who and what is affected")
    s.add_argument("--consumers", help="feature: who uses the thing that changes, or none")
    s.add_argument("--constraints", help="feature: constraints")
    s.add_argument("--terms", help="feature: words that could be understood in two ways, with their meaning, or none")
    s.add_argument("--questions", help="feature: open questions, separated by semicolons")
    s.add_argument("--replace", action="store_true", help="replace the active, unfinished task")
    p = sub.add_parser("repro", help="bug: save a repro test that fails for the given reason")
    p.add_argument("--cmd", required=True, help="command that runs the repro test")
    p.add_argument("--expect", required=True, help="error message fragment")
    w = sub.add_parser("verify", help="bug: the test passes after the fix and still fails on the old version")
    for x in (p, w):
        x.add_argument("--load", action="store_true", help="the bug is in loading itself: the code or the test may not load")
    sub.add_parser("spec-check", help="feature: spec completeness, Unchanged references, domain documents")
    v = sub.add_parser("spec-review", help="feature: save the spec review result")
    v.add_argument("--verdict", choices=["ok", "conflict"], required=True)
    v.add_argument("--notes", default="")
    a = sub.add_parser("approve", help="feature: approve the spec and the plan (the human's decision)")
    a.add_argument("--despite-conflict", action="store_true", help="approve despite the conflict with the domain")
    sub.add_parser("checked", help="the human confirms what a program cannot (status `to check`)")
    t = sub.add_parser("test", help="feature: save the test of a requirement after a run on the old version")
    t.add_argument("--requirement", type=int, required=True, help="number of the requirement")
    t.add_argument("--cmd", required=True, help="command that runs the test")
    t.add_argument("--expect", help="error message fragment; not for a test that passes before the change")
    t.add_argument("--with", dest="extra", action="append", default=[], metavar="FILE",
                   help="a file that the test needs on the old version, e.g. the settings of a new test runner")
    b = sub.add_parser("break", help="feature: save a small change of the code that the test of a requirement notices")
    b.add_argument("--requirement", type=int, required=True, help="number of the requirement")
    b.add_argument("--patch", required=True, help="file with the diff, outside the change; - reads it from the input")
    b.add_argument("--expect", required=True, help="error message fragment")
    b.add_argument("--load", action="store_true", help="the requirement is about loading itself: the code may not load")
    m = sub.add_parser("resume", help="feature: restore the task from its committed spec file (another machine)")
    m.add_argument("file", help="spec file")
    m.add_argument("--base", default="", help="commit the task started from; only for a file without `Base:`")
    m.add_argument("--replace", action="store_true", help="replace the active, unfinished task")
    f = sub.add_parser("finish", help="quick or feature: the proof on the final version, task finished")
    f.add_argument("--cmd", help="quick: command that passes now and failed on the old version")
    f.add_argument("--expect", help="quick: message fragment of the failure on the old version")
    f.add_argument("--unproven", metavar="REASON", help="quick: why there is no command that shows the change")
    h = sub.add_parser("handoff", help="close the phase: handoff file for a new session")
    h.add_argument("--note", default="", help="what was settled and what is left")
    sub.add_parser("report", help="what was checked in the finished task, what is not proven, and the time of the harness")
    sub.add_parser("status", help="active task")
    sub.add_parser("clear", help="clear the active task")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")       # a command or test output outside the console encoding
    root = repo_root(Path.cwd())
    if root is None:
        print("not in a git repo", file=sys.stderr)
        return 1
    import proof
    import report
    report.begin(began)
    before, code = load_state(root), 1
    share(root, before)
    other = led_by_other(root)
    if other and args.command not in ("route", "status", "report", "clear"):
        print(f"{other['module']} leads the active task {other.get('file')} here (status {other.get('status')}), and there is one task "
              "for all modules. Finish it or end it there first", file=sys.stderr)
        return 1
    try:
        code = {"route": cmd_route, "start": cmd_start, "repro": cmd_repro, "verify": cmd_verify,
                "spec-check": cmd_feature, "spec-review": cmd_feature, "approve": cmd_feature, "test": cmd_feature,
                "break": cmd_feature, "checked": cmd_feature,
                "finish": cmd_finish, "resume": cmd_feature, "report": report.cmd_report,
                "handoff": cmd_handoff, "status": cmd_status, "clear": cmd_clear}[args.command](args, root)
    except proof.ProofError as e:
        print(f"no proof: {e}", file=sys.stderr)
    except SystemExit as e:                          # an interrupted command
        code = e.code if isinstance(e.code, int) else 1
        raise
    finally:
        task = (before if args.command == "clear" else load_state(root)).get("file")
        if task and args.command != "route":
            report.note(root, task, args.command, code)
    return code


def interrupted(number, _frame) -> None:
    """The copy of a proof is removed on the way out."""
    signal.signal(number, signal.SIG_IGN)
    sys.exit(128 + number)


if __name__ == "__main__":
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name) and signal.getsignal(getattr(signal, name)) != signal.SIG_IGN:      # e.g. nohup
            signal.signal(getattr(signal, name), interrupted)
    sys.exit(main(sys.argv[1:]))
