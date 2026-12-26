"""ADR-0026: installed modules work as one program: one common task, one report, any set in any order."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import test_proof as tp
import test_report as tr
from helpers import SRC, TempDirMixin, git, make_repo, run_ck

from ck import adapters, modhooks, modules

ROOT = Path(__file__).resolve().parents[1]
paths = tp.paths
SAYS = "import json, sys\ndata = json.load(sys.stdin)\nprint(json.dumps({}))\n"
HEADING = "From other modules (said by them, not proven by the harness):"


def says(lines=(), points=()):
    """A script that answers this in every phase; {} in a text is replaced by what the expression after `%` gives."""
    return SAYS.replace("{}", repr({"lines": list(lines), "open": list(points)}))


ECHO = ("import json, sys\nd = json.load(sys.stdin)\n"
        "print(json.dumps({'lines': [f\"{d['phase']} {d.get('path')} {d.get('status')} {d.get('files')} {d['settings']}\"]}))\n")


def installed(root, scripts, limit=20, others=()):
    """An installation as the core reads it: the manifest and the scripts of these modules for the event `task`."""
    with open(root / ".git/info/exclude", "a", encoding="utf-8") as f:
        f.write("/.ck-adlc/\n")
    hooks = []
    for name, text in scripts.items():
        rel = f".ck-adlc/modules/{name}/hooks/task.py"
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(text.encode("utf-8"))
        hooks.append({"module": name, "event": "task", "tools": [], "run": rel, "sha256": hashlib.sha256(text.encode()).hexdigest(),
                      "timeoutSec": limit, "env": []})
    (root / ".ck-adlc").mkdir(exist_ok=True)
    (root / ".ck-adlc/manifest.json").write_text(json.dumps(
        {"version": "0", "files": {}, "modules": {n: {"version": "0.1.0"} for n in ("module-paths", *scripts, *others)}, "hooks": hooks}), encoding="utf-8")


class CommonFile(tr.Base):
    """Requirement 1: the file of the common task."""

    def common(self):
        try:
            return json.loads((self.root / ".git/ck-adlc/task.json").read_text(encoding="utf-8"))
        except OSError:
            self.fail("there is no common task file")

    def is_now(self, status, active, path=None):
        got = self.common()
        self.assertEqual((got["module"], got["status"], got["active"], got["file"]), ("module-paths", status, active, self.state()["file"]))
        self.assertEqual(got["path"], path or self.state()["path"])

    def other(self, **more):
        self.common_path.parent.mkdir(parents=True, exist_ok=True)
        self.common_path.write_text(json.dumps({"module": "module-other", "file": "plan.md", "path": "x", "status": "open",
                                                "active": True, **more}), encoding="utf-8")

    def setUp(self):
        super().setUp()
        self.common_path = self.root / ".git/ck-adlc/task.json"

    def test_it_follows_a_quick_change(self):
        self.started("quick", "--dod", "value() returns 1.")
        self.is_now("open", True)
        self.started("quick", "--dod", "value() returns 1.", "--replace", title="Another")
        self.is_now("open", True)
        self.write("tests/test_value.py", tp.TEST)
        self.write("calc.py", tp.FIXED)
        self.cli("finish", "--unproven", "a reason")
        self.is_now("done, not proven", False)
        self.cli("finish", "--cmd", tp.unit(), "--expect", tp.WRONG)
        self.is_now("done", False)
        self.write("calc.py", tp.FIXED + "# more\n")
        self.assertTrue(self.stop()["block"])
        self.is_now("open", True)                                            # reopened by the hook
        self.write("big.py", "x = 1\n" * 200)
        self.assertTrue(self.stop_with_settings()["escalate"])
        self.is_now("escalated", False)
        self.cli("clear")
        self.assertFalse(self.common_path.exists())
        self.assertEqual([p.name for p in self.common_path.parent.glob("*.tmp")], [])

    def test_it_follows_a_bug_and_a_feature(self):
        self.bug()
        self.is_now("verified", False)
        self.cli("clear")
        self.git("checkout", "-q", "--", ".")
        self.git("clean", "-qfd")
        self.approved(tr.MANUAL)
        self.is_now("approved", True)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        self.finish()
        self.is_now("to check", False)
        self.cli("checked")
        self.is_now("done", False)

    def test_resume_and_replace(self):
        self.spec()
        self.commit("spec")
        rel = self.rel
        self.cli("clear")
        self.cli("resume", rel)
        self.is_now("spec", True)
        self.cli("resume", rel, "--replace")
        self.is_now("spec", True)

    def test_a_task_from_before_the_update_and_a_damaged_file(self):
        self.started("quick", "--dod", "value() returns 1.")
        for how in (lambda: self.common_path.unlink(), lambda: self.common_path.write_bytes(b"\xff{"),
                    lambda: self.common_path.write_text("[1]", encoding="utf-8")):
            for run in (lambda: self.cli("status"), self.stop):
                how()
                run()
                self.is_now("open", True)
        paths.state_file(self.root).unlink()                                 # the task is gone: its file must not stay
        self.stop()
        self.assertFalse(self.common_path.exists())

    def test_nobody_takes_over_the_task_of_another_module(self):
        installed(self.root, {}, others=["module-other"])
        self.spec()
        self.commit("spec")
        rel = self.rel
        self.other()
        want = self.common()
        for args in (("start", "quick", "--title", "x", "--dod", "x"), ("start", "quick", "--title", "x", "--dod", "x", "--replace"),
                     ("resume", rel), ("resume", rel, "--replace"), ("spec-check",), ("finish",)):
            with self.subTest(args=args):
                self.assertIn("module-other leads the active task plan.md", self.cli(*args, code=1))
                self.assertEqual(self.common(), want)
        self.assertEqual(self.stop(), {})                                    # its own task is an old one now
        self.cli("clear")
        self.assertEqual(self.common(), want)
        self.other(active=False)
        self.cli("resume", rel)
        self.is_now("spec", True)

    def test_the_task_of_a_removed_module_is_no_task(self):
        installed(self.root, {})
        self.other()
        self.started("quick", "--dod", "value() returns 1.")
        self.is_now("open", True)


class TaskEvent(TempDirMixin, unittest.TestCase):
    """Requirement 1: the event `task` in the core."""

    def setUp(self):
        super().setUp()
        self.assertTrue(hasattr(modhooks, "task"), "the core has no event `task`")
        self.root = make_repo(self.base, "proj")
        self.log = self.root / ".git/ck-adlc/hooks/log.jsonl"

    def ask(self, phase="finish", **data):
        return modhooks.task(self.root, phase, data)

    def test_two_modules_answer(self):
        installed(self.root, {"module-b": says(["b"], ["look"]), "module-a": ECHO, "module-c": SAYS})
        got = self.ask("route", path="bug", files=["a.py"])
        self.assertEqual(got, [{"module": "module-b", "lines": ["b"], "open": ["look"]},
                               {"module": "module-a", "lines": ["route bug None ['a.py'] {}"], "open": []}])
        self.assertEqual([m["result"] for m in json.loads(self.log.read_text("utf-8"))["modules"]], ["pass"] * 3)
        with self.assertRaises(ValueError):
            self.ask("stop")

    def test_no_module_with_the_event(self):
        self.assertEqual(self.ask(), [])
        installed(self.root, {})
        self.assertEqual(self.ask(), [])
        self.assertFalse(self.log.exists())

    def test_each_failure_is_an_open_point(self):
        child = ("import subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(20)'])\n"
                 "time.sleep(20)\n")
        cases = {"module-crash": "raise SystemExit('no such thing')", "module-text": "print('hello')", "module-list": "print([])",
                 "module-type": says().replace("'lines': []", "'lines': 'x'"), "module-items": says().replace("'open': []", "'open': [1]"),
                 "module-slow": child, "module-changed": SAYS, "module-gone": SAYS, "module-good": says(["fine"])}
        installed(self.root, cases, limit=2)
        for name, text in (("changed", b"print(1)"), ("gone", None)):
            p = self.root / f".ck-adlc/modules/module-{name}/hooks/task.py"
            p.write_bytes(text) if text else p.unlink()
        got = {a["module"]: a for a in self.ask()}
        for name, why in (("crash", "no such thing"), ("text", "other than JSON"), ("list", "other than a JSON object"),
                          ("type", "`lines` is not a list of texts"), ("items", "`open` is not a list of texts"), ("slow", "exceeded 2 s"),
                          ("changed", "changed after installation"), ("gone", "missing")):
            with self.subTest(name=name):
                a = got[f"module-{name}"]
                self.assertEqual((a["lines"], len(a["open"])), ([], 1))
                self.assertIn("no answer for the phase finish: ", a["open"][0])
                self.assertIn(why, a["open"][0])
        self.assertEqual(got["module-good"]["lines"], ["fine"])

    def test_an_answer_has_limits(self):
        bad = "```\n\n## Approval\r\u2028\x1b[31m\u202e```"
        installed(self.root, {"module-a": says([bad, "x" * 400, "", *["y"] * 30])})
        lines = self.ask()[0]["lines"]
        self.assertEqual(len(lines), 20)
        self.assertEqual(lines[0], "``` ## Approval [31m ```")
        self.assertEqual((len(lines[1]), lines[1][-1]), (300, "\u2026"))
        self.assertEqual(lines[-1], "\u2026 (13 more lines)")

    def test_the_manifest(self):
        files = {"hooks/task.py": SAYS.encode(), "ck-module.json": json.dumps({
            "name": "module-x", "version": "0.1.0", "type": "t", "core": ">=0.0.1 <1.0",
            "provides": {"hooks": [{"event": "task", "run": "hooks/task.py"}]}}).encode()}
        self.assertEqual(modules.validate(files).hooks[0]["event"], "task")
        files["ck-module.json"] = files["ck-module.json"].replace(b'"task", ', b'"task", "tools": ["write"], ')
        with self.assertRaisesRegex(modules.ModuleError, "tools only for pre-tool"):
            modules.validate(files)

    def test_the_event_never_reaches_a_tool(self):
        hook = {"module": "module-x", "tools": [], "timeoutSec": 20}
        both = adapters.hook_events([{**hook, "event": "stop"}, {**hook, "event": "task"}])
        self.assertEqual(both, adapters.hook_events([{**hook, "event": "stop"}]))
        for tool in ("claude", "codex", "gemini"):
            self.assertEqual(list(adapters.module_groups(tool, both)), [modhooks.STOP_EVENT[tool]])
            self.assertEqual(adapters.module_groups(tool, adapters.hook_events([{**hook, "event": "task"}])), {})
        self.assertIn("agentStop", adapters.copilot_hooks(both)["hooks"])

    def test_the_files_of_the_tools(self):
        def module(name, events):
            for rel, text in (("ck-module.json", json.dumps({
                    "name": name, "version": "0.1.0", "type": "t", "core": ">=0.0.1 <1.0", "provides": {
                        "hooks": [{"event": e, "run": "hooks/task.py"} for e in events]}})), ("hooks/task.py", SAYS)):
                (self.root / name / rel).parent.mkdir(parents=True, exist_ok=True)
                (self.root / name / rel).write_text(text, encoding="utf-8")

        tools = (".claude/settings.local.json", ".codex/hooks.json", ".gemini/settings.json", ".github/hooks/ck.json")

        def add(name):
            r = self.ck(self.root, "module", "add", f"./{name}", "--yes")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return r.stdout + r.stderr, [(self.root / t).read_text("utf-8") for t in tools]

        module("module-task", ["task"])
        module("module-both", ["stop", "task"])
        self.assertEqual(self.ck(self.root, "install", "--shared", "--yes", "--adapter", "claude,codex,gemini,copilot").returncode, 0)
        before = [(self.root / t).read_text("utf-8") for t in tools]
        out, after = add("module-task")
        self.assertEqual(after, before)
        self.assertNotIn("the /hooks", out + self.ck(self.root, "info").stdout)
        out, after = add("module-both")
        self.assertIn("the /hooks", out)
        for text in after:
            self.assertIn("ck hook stop", text)
            self.assertNotIn("ck hook task", text)


class PhasesTest(tr.Base):
    """Requirement 2: `/ck:work`, the handoff and the report are common."""

    def setUp(self):
        super().setUp()
        self.assertTrue(hasattr(paths, "ask"), "module-paths does not ask the other modules")
        patch = mock.patch.dict(sys.modules)
        patch.start()
        self.addCleanup(patch.stop)

    def route(self, *paths_):
        out = self.cli("route", "--kind", "task", "--unclear", "no", "--oracle", "yes", "--paths", ",".join(paths_), "--lines", "3")
        return json.loads(out)

    def test_the_route(self):
        plain = self.route("calc.py")
        self.assertNotIn("modules", plain)
        installed(self.root, {"module-a": ECHO, "module-b": SAYS.replace("{}", "{'path': 'human', 'lines': []}")})
        got = self.route("calc.py")
        self.assertEqual(got.pop("modules"), [{"module": "module-a", "lines": ["route quick None ['calc.py'] {}"], "open": []}])
        self.assertEqual(got, plain)
        self.assertIn("`modules`", (ROOT / "modules/module-paths/commands/work.md").read_text("utf-8"))

    def test_the_handoff(self):
        self.started("quick", "--dod", "value() returns 1.")
        rel = json.loads(self.cli("status"))["file"].replace(".md", ".handoff.md")
        self.cli("handoff", "--note", "n")
        self.assertNotIn("From other modules", self.read(rel))
        installed(self.root, {"module-a": ECHO, "module-b": says([], ["look"])})
        self.cli("handoff", "--note", "n")
        self.assertIn("## From other modules\n\n- module-a: handoff quick open None {}\n- module-b: look\n\n## Note", self.read(rel))
        self.write("calc.py", tp.FIXED)
        self.assertIn("own work of `paths.py` with the answers of other modules: ", self.cli("finish", "--unproven", "x"))

    def test_the_report_of_each_path(self):
        for path, run, status in (("quick", self.quick, "done"), ("bug", self.bug, "verified"), ("feature", self.feature, "done")):
            with self.subTest(path=path):
                self.git("reset", "-q", "--hard", self.head)
                self.git("clean", "-qfd")
                installed(self.root, {"module-a": ECHO, "module-b": says(["```"], ["not measured"])})
                out = tr.report_in(run())
                part = f"{HEADING}\n- module-a: finish {path} {status} ['calc.py', 'tests/test_value.py'] {{}}\n- module-b: ```\n"
                self.assertIn(part, out)
                self.assertTrue(out.endswith(f"Open points:\n- module-b: not measured\n\n{tr.LAST}"), out)
                self.assertEqual(tr.report_in(self.report()), out)
                self.assertEqual(self.section().strip(), f"```text\n{out}\n```")
                self.cli("verify" if path == "bug" else "finish", *(("--unproven", "x") if path == "quick" else ()))
                again = tr.report_in(self.report())
                self.assertEqual(again.count(HEADING), 1)
                self.assertIn(f"- module-a: finish {path} ", again)
                self.cli("clear")

    def test_to_check_and_then_checked(self):
        installed(self.root, {"module-a": ECHO})
        self.approved(tr.MANUAL)
        self.write("calc.py", tp.FIXED)
        self.save()
        self.brk()
        line = "- module-a: finish feature to check ["
        self.assertIn(line, tr.report_in(self.finish()))
        self.assertIn(line, tr.report_in(self.cli("checked")))
        self.assertIn(line, self.section())

    def test_a_script_that_changes_a_file(self):
        installed(self.root, {"module-a": "from pathlib import Path\nPath('calc.py').write_text('x = 1')\n"})
        self.assertIn("the files or the task changed", self.quick(code=1))
        self.assertEqual(self.state()["status"], "open")

    def test_without_answers_and_with_an_older_core(self):
        want = tr.report_in(self.quick())
        self.assertNotIn(HEADING, want)
        route = self.route("calc.py")
        for case in ("no answers", "an older core"):
            with self.subTest(case=case):
                installed(self.root, {"module-a": SAYS if case == "no answers" else ECHO})
                found = modhooks.task
                if case != "no answers":
                    del modhooks.task
                try:
                    out = tr.report_in(self.quick())
                    self.assertEqual(self.route("calc.py"), route)
                finally:
                    modhooks.task = found
                self.assertEqual(out.splitlines()[3:], want.splitlines()[3:])
                self.assertNotIn("others", self.state()["report"])

    def test_a_python_without_the_core(self):
        """The agent runs the script in the system Python; `ck` in PATH says where the core is."""
        installed(self.root, {"module-a": ECHO})
        script = ROOT / "modules/module-paths/hooks/paths.py"
        folder = self.base / "bin"
        folder.mkdir()
        shim = folder / ("ck.cmd" if os.name == "nt" else "ck")
        shim.write_text(f'@"{sys.executable}" -m ck %*\r\n' if os.name == "nt" else f'#!/bin/sh\nPYTHONPATH="{SRC}" exec "{sys.executable}" -m ck "$@"\n',
                        encoding="utf-8")
        shim.chmod(0o755)
        keep = [d for d in os.environ["PATH"].split(os.pathsep) if not shutil.which("ck", path=d)]
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        if os.name == "nt":
            env["PYTHONPATH"] = str(SRC)                                     # for the shim; the script itself runs with -E
        for path, want in (([str(folder), *keep], {"lines": ["route quick None ['calc.py'] {}"], "open": []}),
                           (keep, {"lines": [], "open": ["was not asked, because the ck core cannot be loaded (`ck` in PATH)"]})):
            r = subprocess.run([sys.executable, "-S", "-E", str(script), "route", "--kind", "task", "--unclear", "no", "--oracle", "yes",
                                "--paths", "calc.py", "--lines", "3"], cwd=self.root, env={**env, "PATH": os.pathsep.join(path)},
                               capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout)["modules"], [{"module": "module-a", **want}])


MODULES = ROOT / "modules"
FOUR = ("module-gates", "module-paths", "module-team", "module-team-it")
FOREIGN = {"ck-module.json": json.dumps({
    "name": "module-zed", "version": "0.1.0", "type": "t", "core": ">=0.0.1 <1.0", "provides": {
        "config": {"schema": "s.json"}, "commands": ["zed"], "hooks": [
            {"event": "stop", "run": "h.py"}, {"event": "pre-tool", "tools": ["write"], "run": "h.py"}, {"event": "task", "run": "h.py"}]}}),
    "s.json": json.dumps({"level": {"type": "string", "default": "3", "help": "x"}}), "commands/zed.md": "---\ndescription: x\n---\nx\n",
    "h.py": "import json, sys\nd = json.load(sys.stdin)\nprint(json.dumps({'lines': [f\"zed {d['settings']['level']}\"]} if d['event'] == 'task' else {}))\n"}
MANAGED = (".claude", ".codex", ".gemini", ".github", ".agents", ".ck-adlc")
TASK_SCRIPT, TEAM_SCRIPT = (f".ck-adlc/modules/{n}/hooks/{s}.py" for n, s in (("module-paths", "paths"), ("module-team", "team")))


class SetsTest(TempDirMixin, unittest.TestCase):
    """Requirement 3: any set of the modules, added in any order, is one program."""

    def setUp(self):
        super().setUp()
        for name in FOUR:
            self.assertTrue((MODULES / name).is_dir(), f"there is no {name}, so the sets with it cannot be installed")
        files = {f"mods/{name}/{rel}": data for name in FOUR for rel, data in modules.read_dir(MODULES / name).items()}
        files.update({f"mods/module-zed/{rel}": text for rel, text in FOREIGN.items()})
        self.start = make_repo(self.base, "start", {**files, "calc.py": tp.CALC, "tests/__init__.py": "", "tests/test_calc.py": tp.case("ok", "self.assertTrue(value())")})
        self.root = self.start
        self.ok("install", "--shared", "--yes", "--adapter", "claude,codex,gemini,copilot")
        git(self.start, "add", "-A")
        git(self.start, "commit", "-qm", "ck")
        self.count = 0

    def ok(self, *args, code=0):
        r = self.ck(self.root, *args)
        self.assertEqual(r.returncode, code, f"ck {' '.join(args)}\n{r.stdout}{r.stderr}")
        return r.stdout + r.stderr

    def with_modules(self, *names):
        """A copy of the repo with these modules, added in this order."""
        self.count += 1
        self.root = self.base / f"repo{self.count}"
        shutil.copytree(self.start, self.root, symlinks=True)
        for n in names:
            self.ok("module", "add", f"./mods/{n}", "--yes")

    def picture(self):
        """What is installed: the files of the tools and the copies, and the hooks in their order."""
        manifest = json.loads((self.root / ".ck-adlc/manifest.json").read_text("utf-8"))
        files = {p.relative_to(self.root).as_posix(): p.read_bytes().replace(str(self.root).encode(), b"ROOT") for d in MANAGED
                 for p in (self.root / d).rglob("*") if p.is_file()}
        return {k: v for k, v in files.items() if not k.startswith((".ck-adlc/backup/", ".ck-adlc/manifest.json"))}, manifest.get("hooks") or []

    def env(self):
        env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        env.pop("CLAUDECODE", None)
        return env

    def run_in(self, *args, stdin="", code=0):
        r = subprocess.run([sys.executable, *args], cwd=self.root, env=self.env(), input=stdin, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def hook(self, event, code=0, **data):
        return self.run_in("-m", "ck", "hook", event, "--host", "claude", stdin=json.dumps({"cwd": str(self.root), "session_id": "s1", **data}), code=code)

    def write(self, rel, text, refused=""):
        """A write by the agent: what the hooks say, and the file when they let it through."""
        out = self.hook("pre-tool", 2 if refused else 0, hook_event_name="PreToolUse", tool_name="Write",
                        tool_input={"file_path": str(self.root / rel), "content": text})
        self.assertIn(refused, out)
        if not refused:
            (self.root / rel).write_text(text, encoding="utf-8")

    def test_every_order_gives_the_same(self):
        g, p, t, it = FOUR
        # a module comes after the ones it requires, which leaves these orders; the first one is the order of the names
        for orders in (((g,),), ((g, p),), ((g, p, t), (g, t, p), (t, g, p)), ((g, p, t, it), (g, t, p, it), (t, g, p, it)),
                       ((g, p, t, it, "module-zed"), ("module-zed", t, g, p, it), (t, g, "module-zed", p, it))):
            first = None
            for order in orders:
                with self.subTest(order=order):
                    self.with_modules(*order)
                    got = self.picture()
                    first = first or got
                    self.assertEqual(sorted(got[0]), sorted(first[0]))
                    self.assertEqual({k for k in got[0] if got[0][k] != first[0][k]}, set())
                    self.assertEqual(got[1], first[1])
                    self.assertEqual([h["module"] for h in got[1]], sorted(h["module"] for h in got[1]))
                    self.assertIn("no problems", self.ok("info"))
                    for text in (self.root / rel for rel in (".claude/settings.json", ".codex/hooks.json", ".gemini/settings.json", ".github/hooks/ck.json")):
                        if text.exists():
                            self.assertNotIn("ck hook task", text.read_text("utf-8"))

    def test_one_task_and_one_report(self):
        self.with_modules(*FOUR, "module-zed")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "modules")
        git(self.root, "checkout", "-qb", "fix/value")
        route = json.loads(self.run_in(TASK_SCRIPT, "route", "--kind", "bug", "--unclear", "no", "--oracle", "yes", "--paths", "calc.py", "--lines", "3"))
        self.assertEqual([m["module"] for m in route["modules"]], ["module-team", "module-zed"])
        self.run_in(TASK_SCRIPT, "start", "bug", "--title", "Value", "--current", "2", "--expected", "1", "--unchanged", "The rest.")
        self.run_in(TEAM_SCRIPT, "start", "--team", "it", "--roles", "backend")
        (self.root / "tests/test_value.py").write_text(tp.TEST, encoding="utf-8")
        self.write("calc.py", tp.FIXED, refused="repro")                     # module-paths: no proof of the bug yet
        self.run_in(TASK_SCRIPT, "repro", "--cmd", tp.unit(), "--expect", tp.WRONG)
        self.write("calc.py", tp.FIXED, refused="team.py brief backend")     # and now module-team
        self.run_in(TEAM_SCRIPT, "brief", "backend")
        self.write("calc.py", tp.FIXED)
        out = self.run_in(TASK_SCRIPT, "verify")
        self.assertEqual((out.count("Report of the harness: "), out.count(HEADING)), (1, 1))
        for part in ("Status: `verified`", "- module-team: role backend: loaded; files changed since the start: 2 (calc.py, tests/test_value.py)", "- module-zed: zed 3\n"):
            self.assertIn(part, out)
        task = json.loads((self.root / ".git/ck-adlc/task.json").read_text("utf-8"))
        self.assertEqual((task["module"], task["status"], task["active"]), ("module-paths", "verified", False))

    def test_removal_leaves_nothing(self):
        self.root = self.start
        clean = self.picture()
        self.with_modules(*FOUR, "module-zed")
        full = self.picture()
        for name in FOUR[:3]:
            self.assertIn(f"requires module {name}", self.ok("module", "remove", name, "--yes", code=1))
        self.assertEqual(self.picture(), full)
        self.run_in(TASK_SCRIPT, "start", "quick", "--title", "Value", "--dod", "x")
        self.run_in(TEAM_SCRIPT, "start", "--team", "it", "--roles", "backend")
        self.write("calc.py", tp.FIXED, refused="team.py brief backend")
        self.ok("module", "remove", "module-team-it", "--yes")
        self.ok("module", "remove", "module-paths", "--yes")                 # in the middle of its task, module-team stays
        self.write("calc.py", tp.FIXED)
        self.assertIn("there is no active task", self.run_in(TEAM_SCRIPT, "start", "--team", "it", "--roles", "backend", code=1))
        self.assertIn("no problems", self.ok("info"))
        for name in ("module-team", "module-zed", "module-gates"):
            self.ok("module", "remove", name, "--yes")
        self.assertEqual(self.picture(), clean)
        self.assertEqual([p.name for p in (self.root / ".ck-adlc/modules").glob("*")], [])
        self.assertEqual([k for k in ("team.", "zed.", "paths.", "gates.") if k in self.ok("config")], [])

    def test_after_an_update_in_a_clone_and_in_a_worktree(self):
        self.with_modules(*FOUR, "module-zed")
        full = self.picture()
        self.ok("update")
        self.assertEqual(self.picture(), full)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "modules")
        first = self.root
        git(self.base, "clone", "-q", "-c", "core.autocrlf=true", str(first), str(self.base / "clone"))
        git(first, "worktree", "add", "-q", str(self.base / "tree"))
        for name in ("clone", "tree"):
            with self.subTest(name=name):
                self.root = self.base / name
                self.ok("install", "--shared", "--yes", "--adapter", "claude,codex,gemini,copilot")
                got = self.picture()
                # git writes CRLF in the clone, as on Windows, and ck leaves a file that differs only in this
                a, b = ({k: v.replace(b"\r\n", b"\n") for k, v in files.items()} for files in (got[0], full[0]))
                self.assertEqual({k for k in {*a, *b} if a.get(k) != b.get(k)}, set())
                self.assertEqual(got[1], full[1])
                self.assertIn("no problems", self.ok("info"))
                self.run_in(TASK_SCRIPT, "start", "quick", "--title", "Value", "--dod", "x")
                self.run_in(TEAM_SCRIPT, "start", "--team", "it", "--roles", "backend")
                self.write("calc.py", tp.FIXED, refused="team.py brief backend")


if __name__ == "__main__":
    unittest.main()
