"""module-paths: the task paths quick change, bug and feature, and the router rules (ADR-0010, ADR-0012, ADR-0015,
ADR-0018, ADR-0021).

One script in two roles:

- **hook** (`ck hook stop|pre-tool` calls it without arguments, JSON on stdin): guards the path of the active task;
- **command for the agent** (`python .ck-adlc/modules/module-paths/hooks/paths.py <command>`): `route`, `start`,
  `repro`, `verify`, `spec-check`, `spec-review`, `approve` (only with the human's consent), `test`, `resume`,
  `finish`, `handoff`, `status`, `clear`.

The state of the active task is in `.git/ck-adlc/paths/task.json` (outside the git tree), and the task file with
the evidence is in `paths.dir` (default `docs/ck/tasks/`, goes into the commit).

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
import subprocess
import sys
import unicodedata
from pathlib import Path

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
}
PATHS = ("quick", "bug", "feature")
DONE = ("verified", "escalated", "done")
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
# Build and run artifacts (repo without .gitignore): neither a code change nor part of the change size
GENERATED = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|node_modules|\.venv|venv|"
                       r"\.tox|\.gradle|\.next|\.nuxt|coverage|htmlcov)/|\.(pyc|pyo|class|o|obj)$")
RUN_TIMEOUT = 300
EXCERPT_LINES = 30
SELF = ".ck-adlc/modules/module-paths/hooks/paths.py"


# ---------------------------------------------------------------- common


def git(root: Path, *args: str) -> str | None:
    r = subprocess.run(["git", "-C", str(root), "-c", "core.quotePath=false", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else None


def repo_root(cwd: Path) -> Path | None:
    out = git(cwd, "rev-parse", "--show-toplevel")
    return Path(out.strip()) if out else None


def event(root: Path, action: str, **fields) -> None:
    """Module event in the core hook log (`ck info --stats`); local, a write error changes nothing."""
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/hooks/log.jsonl") or "").strip()
    p = Path(out or ".git/ck-adlc/hooks/log.jsonl")
    p = p if p.is_absolute() else root / p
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
    write_text(p, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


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


def run_cmd(cmd: str, root: Path) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, shell=True, cwd=root, capture_output=True, timeout=RUN_TIMEOUT)
    except subprocess.TimeoutExpired:
        return -1, f"timed out after {RUN_TIMEOUT} s"
    return r.returncode, (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace")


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
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/hooks/log.jsonl") or "").strip()
    p = Path(out or ".git/ck-adlc/hooks/log.jsonl")
    p = p if p.is_absolute() else root / p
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
    settings = settings_from_ck(root)
    res = route(args.kind, args.unclear == "yes", args.oracle == "yes",
                [p.strip().strip("/") for p in (args.paths or "").split(",") if p.strip()], args.lines,
                settings, protected_paths(root))
    level = (settings.get("effort") or {}).get("feature.spec" if res["path"] == "feature" else res["path"]) \
        if isinstance(settings.get("effort"), dict) else None
    defaults = {"quick": "low", "bug": "medium", "feature": "high"}
    if res["path"] in defaults:
        res["effort"] = level if level in ("low", "medium", "high", "max") else defaults[res["path"]]
    event(root, "route", labels={"path": res["path"]}, kind=args.kind)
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
              f"(`finish`) or pass --replace.", file=sys.stderr)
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
    if args.path == "quick":
        dod = " ".join((args.dod or "").split())
        if not dod or len(dod) > 300:
            print("a quick change requires the DoD in one sentence (--dod, up to 300 characters)", file=sys.stderr)
            return 2
        body = f"# Quick change: {title}\n\nPath: quick\nStatus: open\nStart: {now()}\n\n" + section("DoD", dod)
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
        body = (f"# Bug: {title}\n\nPath: bug\nStatus: open\nStart: {now()}\n\n"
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


def set_status(text: str, status: str) -> str:
    return re.sub(r"^Status: .*$", f"Status: {status}", text, count=1, flags=re.M)


def run_record(cmd: str, code: int, out: str) -> str:
    return f"{now()}, exit code {code}\n\n```\n$ {cmd}\n{excerpt(out)}\n```"


def did_not_run(code: int, out: str, expect: str = "") -> bool:
    """The environment failed, not the test; a message that is the expected one does not count."""
    return code in (126, 127) or bool(ENV_PROBLEM.search(out)) and not (expect and expect in out)


def failing_run(cmd: str, expect: str, root: Path) -> tuple[int, str, str]:
    """Runs a test that has to fail with the expected message: (exit code, output, what is wrong). The last one is
    `passes`, `not run`, `other reason` or empty."""
    code, out = run_cmd(cmd, root)
    if code == 0:
        return code, out, "passes"
    if did_not_run(code, out, expect):
        return code, out, "not run"
    return code, out, "" if expect in out else "other reason"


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
    code, out, wrong = failing_run(args.cmd, args.expect, root)
    if wrong == "passes":
        print("The repro test passes on the unchanged code: it does not reproduce the bug. Fix the test.\n"
              + excerpt(out),
              file=sys.stderr)
        return 1
    if wrong == "not run":
        print("The test did not run (environment, not the bug): " + excerpt(out), file=sys.stderr)
        return 1
    if wrong:
        print(f"The test fails, but not for the given reason (no {args.expect!r} in the output). "
              "Fix the test or --expect.\n"
              + excerpt(out), file=sys.stderr)
        return 1
    state.update({"status": "reproduced", "repro": {"cmd": args.cmd, "expect": args.expect, "code": code,
                                                     "at": now()}})
    save_state(root, state)
    p = root / state["file"]
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    text = replace_section(text, "Repro", f"`{args.cmd}`; expected reason: `{args.expect}`")
    text = replace_section(text, "Before the fix", run_record(args.cmd, code, out))
    write_text(p, set_status(text, "reproduced"))
    event(root, "repro", labels={"path": "bug", "task": state["file"]})
    print(f"Repro saved in {state['file']}: the test fails for the given reason. Now fix the code and run "
          f"`python {SELF} verify`.")
    return 0


def cmd_verify(args, root: Path) -> int:
    state = load_state(root)
    if state.get("path") != "bug" or not state.get("repro"):
        print("no saved repro test (run `repro` first)", file=sys.stderr)
        return 1
    cmd = state["repro"]["cmd"]
    code, out = run_cmd(cmd, root)
    if code != 0:
        print(f"The repro test still fails (code {code}).\n" + excerpt(out), file=sys.stderr)
        return 1
    settings = settings_from_ck(root)
    counts, _ = changes(root, state["base"])
    if not code_files(counts, settings):
        print("The test passes but the code did not change: the repro test may have been changed instead of a fix. "
              "If the bug is in the test itself, this is not the bug path: `clear`, then `start quick` with the DoD "
              "\"the test passes and still checks the same thing\".",
              file=sys.stderr)
        return 1
    state.update({"status": "verified", "verified": now()})
    save_state(root, state)
    p = root / state["file"]
    text = p.read_text(encoding="utf-8") if p.exists() else ""
    text = replace_section(text, "After the fix", run_record(cmd, code, out))
    write_text(p, set_status(text, "verified"))
    event(root, "verify", labels={"path": "bug", "task": state["file"]})
    print(f"Verified: the same test passes. Add {state['file']} and the test to the commit.")
    return 0


def cmd_feature(args, root: Path) -> int:
    import feature
    return {"spec-check": feature.cmd_check, "spec-review": feature.cmd_review, "approve": feature.cmd_approve,
            "test": feature.cmd_test, "finish": feature.cmd_finish, "resume": feature.cmd_resume}[args.command](args, root)


def cmd_handoff(args, root: Path) -> int:
    """Closing a phase: a handoff file next to the task file; the next phase starts in a new session."""
    import feature
    state = load_state(root)
    if not state:
        print("no active task", file=sys.stderr)
        return 1
    rel, text = feature.handoff_text(root, state, settings_from_ck(root), args.note or "")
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
    if not state or state.get("status") in DONE:
        features = feature.unfinished(root, settings_from_ck(root))
        state = {**(state or {"path": None}), **({"unfinished_features": features} if features else {})}
    print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0


def abandon(root: Path, state: dict, how: str) -> None:
    """Task abandoned before the end: an event for telemetry (does not count towards the main pair)."""
    event(root, "abandon", labels={"path": state.get("path", ""), "task": state.get("file", "")}, how=how,
          status=str(state.get("status", "")))


def cmd_finish(args, root: Path) -> int:
    """finish: feature after the implementation (feature.py); quick after the change and the verifiers."""
    state = load_state(root)
    if state.get("path") != "quick":
        return cmd_feature(args, root)
    settings = settings_from_ck(root)
    counts, _ = changes(root, state["base"])
    if not [f for f in counts if not is_task_file(f, settings)]:
        print("no changes against the task base (other than the task file)", file=sys.stderr)
        return 1
    state.update({"status": "done", "done": now()})
    save_state(root, state)
    path = root / state["file"]
    try:
        write_text(path, set_status(path.read_text(encoding="utf-8"), "done"))
    except OSError:
        pass
    event(root, "finish", labels={"path": "quick", "task": state["file"]})
    print(f"Quick change finished. Add {state['file']} to the commit.")
    return 0


def cmd_clear(args, root: Path) -> int:
    old = load_state(root)
    if old and old.get("status") not in DONE:
        abandon(root, old, "clear")
    try:
        state_file(root).unlink()
    except OSError:
        pass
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


def hook_stop(data: dict, root: Path, state: dict, settings: dict) -> dict:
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
        max_lines, max_files = limits(settings)
        ignore = list(settings.get("quick.ignore") or [])
        counted = {f: n for f, n in counts.items() if not is_task_file(f, settings) and not glob_match(f, ignore)}
        lines, files = sum(counted.values()), len(counted)
        risky = sorted(needs_plan(counted, settings, protected_paths(root)))
        deps = sorted(f for f in counted if DEP_FILE.search(f))
        why = []
        if lines > max_lines:
            why.append(f"{lines} changed lines (limit {max_lines})")
        if files > max_files:
            why.append(f"{files} files (limit {max_files})")
        if risky:
            why.append("paths that need a plan: " + ", ".join(risky[:5]))
        if deps:
            why.append("dependencies: " + ", ".join(deps[:5]))
        if why and not acked(root, state, "quick:" + "|".join(why)):
            state["status"] = "escalated"
            save_state(root, state)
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
    if state.get("status") != "verified":
        if code:
            return {"block": True, "kind": "bug-verify", "reason": f"fix without verification: run `python {SELF} verify` (the same "
                    "repro test must pass). Only status verified ends the bug path."}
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
        res = feature.approve_blocked(data, root)
        if res:
            print(json.dumps(res, ensure_ascii=False))
            return 0
    state = load_state(root)
    if not state:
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
    sub.add_parser("verify", help="bug: the same repro test passes after the fix")
    sub.add_parser("spec-check", help="feature: spec completeness, Unchanged references, domain documents")
    v = sub.add_parser("spec-review", help="feature: save the spec review result")
    v.add_argument("--verdict", choices=["ok", "conflict"], required=True)
    v.add_argument("--notes", default="")
    a = sub.add_parser("approve", help="feature: approve the spec and the plan (the human's decision)")
    a.add_argument("--despite-conflict", action="store_true", help="approve despite the conflict with the domain")
    t = sub.add_parser("test", help="feature: save the test of a requirement, before the code of this requirement")
    t.add_argument("--requirement", type=int, required=True, help="number of the requirement")
    t.add_argument("--cmd", required=True, help="command that runs the test")
    t.add_argument("--expect", help="error message fragment; not for a test that passes before the change")
    m = sub.add_parser("resume", help="feature: restore the task from its committed spec file (another machine)")
    m.add_argument("file", help="spec file")
    m.add_argument("--base", default="", help="commit the task started from; only for a file without `Base:`")
    m.add_argument("--replace", action="store_true", help="replace the active, unfinished task")
    sub.add_parser("finish", help="quick or feature: task finished")
    h = sub.add_parser("handoff", help="close the phase: handoff file for a new session")
    h.add_argument("--note", default="", help="what was settled and what is left")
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
    return {"route": cmd_route, "start": cmd_start, "repro": cmd_repro, "verify": cmd_verify,
            "spec-check": cmd_feature, "spec-review": cmd_feature, "approve": cmd_feature, "test": cmd_feature,
            "finish": cmd_finish, "resume": cmd_feature,
            "handoff": cmd_handoff, "status": cmd_status, "clear": cmd_clear}[args.command](args, root)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
