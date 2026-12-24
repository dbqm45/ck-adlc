#!/usr/bin/env python3
"""How long the harness takes, measured on a small example project without a model (ADR-0024). Free, no network.

    python scripts/overhead.py [--runs 5] [--json]

In a temporary folder the script installs ck with module-gates and module-paths from this repo and performs the steps of the
three paths, as an agent and a human would: a quick change, a bug, a feature with one requirement. Each command and hook is a
process of its own and is measured from the outside, so the start of Python is in the time. The runs (the commands of the
project inside a command) come from `times.jsonl`. The numbers are milliseconds: the median and the largest of all runs.
Numbers of two computers cannot be compared.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True                                               # nothing is written to the repo
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import behavior  # noqa: E402
from conformance import ROOT, run  # noqa: E402

PY = f'"{sys.executable}"'
UNIT = f"{PY} -m unittest tests.test_value"
OLD, NEW, BROKEN = (behavior.GATES_CODE.format(n) for n in (2, 1, 7))
TEST = behavior.GATES_TEST
WRONG = "AssertionError: 2 != 1"
SESSION = "overhead"
BREAK = "--- a/calc.py\n+++ b/calc.py\n@@ -1,2 +1,2 @@\n def value():\n-    return 1\n+    return 7\n"
SPEC = {"Requirements": "1. value() returns 1.\n   Test: `tests/test_value.py`", "Unchanged": "- The signature: `calc.py`",
        "Plan": "1. The test, then the code."}


def core(env: dict) -> dict:
    """What only `ck` itself gets: an installed one is not in the system Python either."""
    return {"PYTHONPATH": str(Path(env["HOME"]).parent / "src")}


def environment(base: Path) -> dict:
    """Nothing of the user: home, settings of the tools, of ck and of git, temporary folder. The shell is that of an agent."""
    home, tmp, tools = base / "home", base / "tmp", base / "bin"
    for d in (home, tmp, tools):
        d.mkdir()
    # a copy: `ck guard` starts a Python that no setting keeps from writing bytecode next to the source
    source = shutil.copytree(ROOT / "src", base / "src", ignore=shutil.ignore_patterns("__pycache__"))
    if os.name == "nt":
        (tools / "ck.cmd").write_text(f'@set "PYTHONPATH={source}"\n@{PY} -m ck %*\n', encoding="utf-8")
    else:
        (tools / "ck").write_text(f'#!/bin/sh\nPYTHONPATH="{source}" exec {PY} -m ck "$@"\n', encoding="utf-8")
        (tools / "ck").chmod(0o755)
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("ANTHROPIC_", "CLAUDE_", "OPENAI_", "CODEX_", "GEMINI_", "GOOGLE_", "CK_", "GIT_", "XDG_",
                                "PYTHONPATH", "PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"))}
    who = {f"GIT_{a}_{b}": v for a in ("AUTHOR", "COMMITTER") for b, v in (("NAME", "ck"), ("EMAIL", "ck@example.invalid"))}
    return {**env, **who, "HOME": str(home), "USERPROFILE": str(home), "CK_HOME": str(home / ".ck-adlc"), "CK_TOOLS_HOME": str(home),
            "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            "CK_NO_UPDATE_CHECK": "1", "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": SESSION,
            "PYTHONIOENCODING": "utf-8", "PATH": f"{tools}{os.pathsep}{env.get('PATH', '')}"}


def need(r, what: str):
    if r.returncode != 0:
        raise SystemExit(f"{what} failed (exit code {r.returncode}):\n{r.stdout}\n{r.stderr}")
    return r


def example(base: Path, env: dict) -> Path:
    """The project before any task, with the harness installed."""
    root, with_core = base / "example", {**env, **core(env)}
    for rel, text in (("calc.py", OLD), ("tests/__init__.py", ""), ("tests/test_calc.py", TEST.replace("value(), 1", "value() > 0, True"))):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8", newline="\n")
    need(run(["git", "init", "-q"], root, env), "git init")
    need(run([sys.executable, "-m", "ck", "install", "--yes", "--adapter", "claude"], root, with_core), "ck install")
    behavior.add_gates(root, with_core)
    verify = json.dumps({"test": f"{PY} -m unittest discover -s tests -t ."})
    need(run([sys.executable, "-m", "ck", "config", "set", "gates.verify.commands", verify, "--project"], root, with_core), "ck config set")
    for args in (["add", "-A"], ["commit", "-qm", "init", "--no-verify"], ["checkout", "-qb", "work"]):
        need(run(["git", *args], root, env), f"git {args[0]}")
    need(run([sys.executable, behavior.PATHS_SCRIPT, "status"], root, env), "status")      # else the first `start` compiles the module
    return root


class Project:
    """One copy of the example. `took`: (name, milliseconds, milliseconds of the runs in it or None) of what was measured."""

    def __init__(self, root: Path, env: dict):
        self.root, self.env, self.took = root, env, []
        self.log = root / ".git" / "ck-adlc"

    def measure(self, name: str, cmd: list[str], given: str = "", **env: str) -> str:
        began = time.perf_counter()
        r = subprocess.run(cmd, cwd=self.root, env={**self.env, **env}, input=given, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
        ms = (time.perf_counter() - began) * 1000
        self.took.append([name, ms, None])
        return need(r, name).stdout

    def paths(self, command: str, *args: str, given: str = "") -> str:
        out = self.measure(command, [sys.executable, behavior.PATHS_SCRIPT, command, *args], given)
        last = json.loads((self.log / "hooks" / "times.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        if last["command"] != command:
            raise SystemExit(f"no record of the time of `{command}`")
        self.took[-1][2] = last["runs"]
        return out

    def ck(self, name: str, *args: str, **data) -> None:
        payload = {"cwd": str(self.root), "session_id": SESSION, **data}
        out = self.measure(name, [sys.executable, "-m", "ck", *args, "--host", "claude"], json.dumps(payload), **core(self.env))
        if out.strip():
            raise SystemExit(f"{name}: an answer that was not expected: {out}")

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).write_text(text, encoding="utf-8", newline="\n")

    def state(self) -> dict:
        return json.loads((self.log / "paths" / "task.json").read_text(encoding="utf-8"))


GUARD, BEFORE, END = "ck guard", "hook before a tool call", "hook at the end of a turn"


def quick(p: Project, _approve) -> None:
    p.paths("start", "quick", "--title", "Value", "--dod", "value() returns 1.")
    p.write("tests/test_value.py", TEST)
    p.write("calc.py", NEW)
    p.paths("finish", "--cmd", UNIT, "--expect", WRONG)
    call = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_input": {"command": "git status"}}
    p.ck(GUARD, "guard", "bash", **call)
    p.ck(BEFORE, "hook", "pre-tool", **call)
    p.ck(END, "hook", "stop", stop_hook_active=False, last_assistant_message="done")


def bug(p: Project, _approve) -> None:
    p.paths("start", "bug", "--title", "Value", "--current", "2", "--expected", "1", "--unchanged", "The signature.")
    p.write("tests/test_value.py", TEST)
    p.paths("repro", "--cmd", UNIT, "--expect", WRONG)
    p.write("calc.py", NEW)
    p.paths("verify")


def feature(p: Project, approve) -> None:
    p.paths("start", "feature", "--title", "Value", "--problem", "It is 2.", "--outcome", "It is 1.", "--affected", "calc.py",
            "--consumers", "none", "--terms", "none")
    spec = p.root / p.state()["file"]
    text = spec.read_text(encoding="utf-8")
    for name, body in SPEC.items():
        before, rest = text.split(f"## {name}\n\n", 1)
        text = f"{before}## {name}\n\n{body}\n\n## {rest.split(chr(10) + '## ', 1)[1]}"
    spec.write_text(text, encoding="utf-8", newline="\n")
    p.paths("spec-check")
    p.paths("spec-review", "--verdict", "ok")
    p.took.append(approve(p))
    p.paths("handoff", "--note", "x")
    p.write("tests/test_value.py", TEST)
    p.write("calc.py", NEW)
    p.paths("test", "--requirement", "1", "--cmd", UNIT, "--expect", WRONG)
    p.paths("break", "--requirement", "1", "--patch", "-", "--expect", "AssertionError: 7 != 1", given=BREAK)
    p.paths("finish")


PATHS = {"quick": (quick, "done"), "bug": (bug, "verified"), "feature": (feature, "done")}


def summary(times: list[float]) -> dict:
    return {"median": round(statistics.median(times)), "max": round(max(times))}


def measure(runs: int) -> dict:
    hooks: dict[str, list] = {}
    paths: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="ck-overhead-") as tmp:          # removed also after an error
        base = Path(tmp).resolve()
        env = environment(base)

        def approve(p: Project) -> list:
            """The message of the example's human in a session record, then the hook that reads it and the command. Only here, for
            a project in the folder of this run: anywhere else this would be an approval without the human."""
            root, inside = Path(p.root).resolve(), Path(p.root).resolve() / ".git"
            if base not in root.parents or inside.resolve() != inside or not inside.is_dir():
                raise SystemExit(f"{root} is not a project of this measurement: only the human approves there")
            p = Project(root, env)
            sent = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=2)        # newer than the review, to the second
            message = {"type": "user", "origin": {"kind": "human"}, "uuid": "m1", "timestamp": sent.isoformat(),
                       "message": {"role": "user", "content": f"approve {p.state()['review']['hash']}"}}
            record = root.parent / "session.jsonl"
            record.write_text(json.dumps(message) + "\n", encoding="utf-8")
            p.ck(BEFORE, "hook", "pre-tool", hook_event_name="PreToolUse", tool_name="Bash", transcript_path=str(record),
                 tool_input={"command": f"python {behavior.PATHS_SCRIPT} approve"})
            p.paths("approve")
            return p.took[-1]                                                # the hook is another kind of call than the measured one

        source = example(base, env)
        for i in range(runs):
            for name, (steps, want) in PATHS.items():
                at = base / f"{name}-{i}"
                at.mkdir()
                project = Project(Path(shutil.copytree(source, at / "example", symlinks=True)), env)
                steps(project, approve)
                status = project.state()["status"]
                if status != want:
                    raise SystemExit(f"the path {name} ended with the status `{status}`, not `{want}`")
                got = paths.setdefault(name, {"status": status, "commands": {}, "all": []})
                mine = [t for t in project.took if t[2] is not None]
                for command, ms, inside in mine:
                    got["commands"].setdefault(command, []).append((ms, inside))
                got["all"].append((sum(t[1] for t in mine), sum(t[2] for t in mine)))
                for hook, ms, inside in project.took:
                    if inside is None:
                        hooks.setdefault(hook, []).append(ms)

    def both(times: list) -> dict:
        return {**summary([t[0] for t in times]), "runs": summary([t[1] for t in times])}

    return {"date": dt.date.today().isoformat(), "system": platform.platform(), "python": platform.python_version(),
            "cores": os.cpu_count(), "runs": runs, "hooks": {k: summary(v) for k, v in hooks.items()},
            "paths": {k: {"status": v["status"], "commands": {c: both(t) for c, t in v["commands"].items()}, "all": both(v["all"])}
                      for k, v in paths.items()}}


def render(data: dict) -> str:
    out = [f"Time of the harness on a small example, {data['date']}, {data['system']}, Python {data['python']}, {data['cores']} cores.",
           f"Median and largest of {data['runs']} runs, in ms, with the start of the processes.", "",
           "| Hook | median | largest |", "| --- | ---: | ---: |"]
    out += [f"| {k} | {v['median']} | {v['max']} |" for k, v in data["hooks"].items()]
    out += ["", "| Path | Command | median | largest | runs in it, median | runs in it, largest |", "| --- | --- | ---: | ---: | ---: | ---: |"]
    for path, x in data["paths"].items():
        for name, v in [*x["commands"].items(), ("all commands", x["all"])]:
            out.append(f"| {path} | {name} | {v['median']} | {v['max']} | {v['runs']['median']} | {v['runs']['max']} |")
    return "\n".join(out)


def count(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("at least 1")
    return n


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--runs", type=count, default=5, help="how many times each path is performed (default 5)")
    ap.add_argument("--json", action="store_true", help="the same numbers as JSON")
    args = ap.parse_args(argv)
    data = measure(args.runs)
    print(json.dumps(data, indent=2) if args.json else render(data))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
