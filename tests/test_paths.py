"""module-paths (action plan 3.1–3.3, ADR-0010, ADR-0012): router, quick change, bug.

The modules from `modules/module-gates` and `modules/module-paths` are copied to a test repo and added by path.
The `module-gates` verifiers get a command that always passes, so that the tests see the answers of
`module-paths` (the first block wins)."""

import importlib.util
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import SRC, TempDirMixin, git, make_repo

from ck import modules

ROOT = Path(__file__).resolve().parents[1]
GATES = ROOT / "modules" / "module-gates"
PATHS = ROOT / "modules" / "module-paths"
SCRIPT = ".ck-adlc/modules/module-paths/hooks/paths.py"


def files_of(d: Path) -> dict[str, bytes]:
    return {p.relative_to(d).as_posix(): p.read_bytes() for p in d.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}


def load_paths_module():
    spec = importlib.util.spec_from_file_location("ck_paths_hook", PATHS / "hooks" / "paths.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ModuleTest(unittest.TestCase):
    def test_module_validates(self):
        mod = modules.validate(files_of(PATHS))
        self.assertEqual(mod.name, "module-paths")
        self.assertEqual(mod.requires, ["module-gates"])
        self.assertEqual(sorted(mod.commands), ["bug", "feature", "handoff", "quick", "work"])
        self.assertEqual(sorted(mod.path_skills), ["ck-path-bug", "ck-path-feature", "ck-path-quick"])   # outside the skill list
        self.assertEqual([h["event"] for h in mod.hooks], ["stop", "pre-tool"])

    def test_commands_point_to_path_skills_and_script(self):
        for name in ("work", "quick", "bug", "feature"):
            text = (PATHS / "commands" / f"{name}.md").read_text("utf-8")
            if name != "work":
                self.assertIn(f".ck-adlc/modules/module-paths/skills/ck-path-{name}/SKILL.md", text)
        self.assertIn(SCRIPT + " route", (PATHS / "commands" / "work.md").read_text("utf-8"))
        for skill in ("ck-path-quick", "ck-path-bug", "ck-path-feature"):
            self.assertIn(SCRIPT, (PATHS / "skills" / skill / "SKILL.md").read_text("utf-8"))


# Routing table (3.1): kind, ambiguity, oracle, files, lines → path
ROUTES = [
    ("bug", False, True, ["calc.py"], 5, "bug"),
    ("bug", False, True, ["tests/test_calc.py"], 4, "quick"),               # bug in the test itself
    ("bug", False, False, ["tests/test_calc.py"], 4, "quick"),
    ("bug", False, True, ["calc.py", "tests/test_calc.py"], 30, "bug"),
    ("bug", False, False, ["calc.py"], 5, "feature"),                       # cannot be reproduced with a test
    ("bug", True, True, ["calc.py"], 5, "ask"),
    ("bug", False, True, ["src/auth/login.py"], 3, "feature"),              # reach: auth
    ("bug", False, True, ["db/migrations/0002.sql"], 3, "feature"),         # reach: migration
    ("story", False, True, ["calc.py"], 20, "quick"),                    # labeled story, but clear and small
    ("task", False, True, ["README.md"], 2, "quick"),
    ("task", False, False, ["docs/a.md"], 10, "quick"),                  # documentation without tests
    ("feature", False, True, ["a.py", "b.py", "c.py"], 60, "quick"),
    ("feature", False, True, ["a.py", "b.py", "c.py", "d.py", "e.py", "f.py"], 60, "feature"),   # 6 files
    ("feature", False, True, ["a.py"], 250, "feature"),                     # 250 lines
    ("task", True, True, ["a.py"], 5, "ask"),
    ("task", False, True, ["requirements.txt"], 1, "feature"),              # a dependency is never quick
    ("task", False, True, ["web/package.json"], 1, "feature"),
    ("task", False, True, [".github/workflows/ci.yml"], 4, "feature"),      # CI
    ("task", False, True, ["infra/main.tf"], 4, "feature"),
    ("epic", False, True, ["a.py"], 5, "human"),
    ("spike", False, False, [], 0, "human"),
    ("story", False, True, ["src/billing.py"], 10, "feature"),              # path protected in the project
]


class RouterTest(unittest.TestCase):
    def test_routing_table(self):
        mod = load_paths_module()
        self.assertEqual(len(ROUTES), 22)
        for kind, unclear, oracle, paths, lines, want in ROUTES:
            with self.subTest(kind=kind, paths=paths, lines=lines):
                got = mod.route(kind, unclear, oracle, paths, lines, dict(mod.DEFAULTS), ["src/billing.py"])
                self.assertEqual(got["path"], want, got["reason"])

    def test_limits_from_settings(self):
        mod = load_paths_module()
        settings = {**mod.DEFAULTS, "quick.limits": {"lines": 20, "files": 2}}
        self.assertEqual(mod.route("task", False, True, ["a.py"], 30, settings, [])["path"], "feature")
        self.assertEqual(mod.route("task", False, True, ["a.py"], 10, settings, [])["path"], "quick")


class PathsBase(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "proj", {
            "calc.py": "def value():\n    return 2\n",
            "tests/__init__.py": "",
            "tests/test_calc.py": "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n"
                                  "        self.assertTrue(True)\n"})
        for name, src in (("module-gates", GATES), ("module-paths", PATHS)):
            for rel, data in files_of(src).items():
                p = self.root / name / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "modules")
        self.ok("install", "--yes", "--adapter", "claude")
        self.ok("module", "add", "./module-gates", "--yes")
        self.ok("module", "add", "./module-paths", "--yes")
        self.ok("config", "set", "gates.verify.commands", json.dumps({"test": "python -c pass"}), "--project")
        git(self.root, "add", "-A")
        if git(self.root, "status", "--porcelain").stdout.strip():
            git(self.root, "commit", "-qm", "ck")
        self.main = git(self.root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        git(self.root, "checkout", "-qb", "feature")

    def ok(self, *args):
        r = self.ck(self.root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def env(self):
        # no .pyc: a test file changed in the same second and with the same size would give old bytecode
        return dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=str(self.home),
                    PYTHONDONTWRITEBYTECODE="1")

    def task(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], cwd=self.root, env=self.env(), capture_output=True,
                              text=True, encoding="utf-8")

    def hook(self, event, data):
        payload = {"cwd": str(self.root), "session_id": "s1", **data}
        return subprocess.run([sys.executable, "-m", "ck", "hook", event, "--host", "claude"], cwd=self.root,
                              env=self.env(), input=json.dumps(payload), capture_output=True, text=True,
                              encoding="utf-8")

    def stop(self, active=False):
        r = self.hook("stop", {"stop_hook_active": active, "last_assistant_message": "done"})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["reason"] if r.stdout.strip() else None

    def pre_write(self, rel, content="x"):
        r = self.hook("pre-tool", {"hook_event_name": "PreToolUse", "tool_name": "Write",
                                   "tool_input": {"file_path": str(self.root / rel), "content": content}})
        return r.returncode, r.stderr

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class QuickTest(PathsBase):
    def start(self):
        r = self.task("start", "quick", "--title", "Function description", "--dod", "value() has a docstring.")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.splitlines()[0])["file"]

    def test_quick_requires_dod(self):
        r = self.task("start", "quick", "--title", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("DoD in one sentence", r.stderr)

    def test_small_change_passes_and_task_file_is_written(self):
        rel = self.start()
        self.assertTrue(rel.startswith("docs/ck/tasks/") and rel.endswith("-function-description.md"))
        self.assertIn("value() has a docstring.", (self.root / rel).read_text("utf-8"))
        self.write("calc.py", 'def value():\n    """The value."""\n    return 2\n')
        self.assertIsNone(self.stop())

    def test_finish_closes_task_and_clear_logs_abandon(self):
        rel = self.start()
        self.assertEqual(self.task("finish").returncode, 1)                 # without a change there is nothing to close
        self.write("calc.py", 'def value():\n    """The value."""\n    return 2\n')
        r = self.task("finish")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Status: done", (self.root / rel).read_text("utf-8"))
        self.assertEqual(self.task("start", "quick", "--title", "Second", "--dod", "d.").returncode, 0)
        self.assertEqual(self.task("clear").returncode, 0)                    # abandoned midway
        log = [json.loads(x) for x in (self.root / ".git/ck-adlc/hooks/log.jsonl").read_text("utf-8").splitlines()]
        actions = [(r.get("action"), (r.get("labels") or {}).get("task", "")) for r in log if r.get("event") == "module"]
        self.assertIn(("finish", rel), actions)
        self.assertEqual([a for a in actions if a[0] == "abandon"][0][1].endswith("-second.md"), True)
        self.assertNotIn(("abandon", rel), actions)                            # finished is not abandoned

    def test_slug_keeps_polish_l(self):
        # deliberate Polish title: ł does not decompose under Unicode normalization
        self.assertEqual(load_paths_module().slug("Błąd w łączeniu"), "blad-w-laczeniu")

    def test_over_limit_escalates_once(self):
        self.start()
        self.write("big.py", "".join(f"x{i} = {i}\n" for i in range(150)))
        reason = self.stop()
        self.assertIn("A module refers this to the human", reason)
        self.assertIn("exceeded the quick path: 150 changed lines (limit 100)", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())                       # status escalated: it does not return
        self.assertEqual(json.loads(self.task("status").stdout)["status"], "escalated")

    def test_too_many_files_and_risk_paths(self):
        self.start()
        for i in range(6):
            self.write(f"m{i}.py", "a = 1\n")
        self.assertIn("6 files (limit 5)", self.stop())

    def test_risk_path_escalates(self):
        self.ok("config", "set", "gates.sast.missing", '"off"', "--project")   # SAST from module-gates goes first
        self.start()
        self.write("app/auth/token.py", "TTL = 5\n")
        self.assertIn("paths that need a plan: app/auth/token.py", self.stop())

    def test_dependency_escalates(self):
        self.ok("config", "set", "gates.scope.dependencies", '"off"', "--project")
        self.start()
        self.write("requirements.txt", "requests==2.32.0\n")
        self.assertIn("dependencies: requirements.txt", self.stop())

    def test_no_task_means_no_path_checks(self):
        self.write("big.py", "".join(f"x{i} = {i}\n" for i in range(150)))
        self.assertIsNone(self.stop())


class BugTest(PathsBase):
    REPRO = "python -m unittest tests.test_value"
    TEST = ("import unittest\nfrom calc import value\n\n\nclass V(unittest.TestCase):\n    def test_value(self):\n"
            "        self.assertEqual(value(), 1)\n")

    def start(self):
        # deliberate non-ASCII title ("wrong value"): it goes through the arguments, the task file and the state
        r = self.task("start", "bug", "--title", "Zła wartość", "--current", "value() returns 2.",
                      "--expected", "value() returns 1.", "--unchanged", "The signature of value().")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.splitlines()[0])["file"]

    def test_bug_requires_three_sections(self):
        r = self.task("start", "bug", "--title", "x", "--current", "a")
        self.assertEqual(r.returncode, 2)
        self.assertIn("expected, unchanged", r.stderr)

    def test_code_write_before_repro_is_refused(self):
        self.start()
        code, err = self.pre_write("calc.py", "def value():\n    return 1\n")
        self.assertEqual(code, 2)
        self.assertIn("before the repro test", err)
        self.assertEqual(self.pre_write("tests/test_value.py", self.TEST)[0], 0)      # a test is allowed
        self.assertEqual(self.pre_write("docs/ck/tasks/note.md")[0], 0)        # a task file is allowed

    def test_fix_without_repro_blocks_stop(self):
        self.start()
        self.write("calc.py", "def value():\n    return 1\n")          # bypassing the hook (e.g. sed -i)
        self.assertIn("without a repro test", self.stop())

    def test_repro_refuses_changed_code_and_passing_test(self):
        self.start()
        self.write("tests/test_value.py", self.TEST.replace("value(), 1", "value(), 2"))
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError")
        self.assertEqual(r.returncode, 1)
        self.assertIn("does not reproduce the bug", r.stderr)
        self.write("tests/test_value.py", self.TEST)
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "KeyError")
        self.assertIn("not for the given reason", r.stderr)
        self.write("calc.py", "def value():\n    return 1\n")
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError")
        self.assertIn("Code was changed before the repro test: calc.py", r.stderr)

    def test_full_bug_path(self):
        rel = self.start()
        self.write("tests/test_value.py", self.TEST)
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError: 2 != 1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pre_write("calc.py", "def value():\n    return 1\n")[0], 0)   # allowed after repro
        self.write("calc.py", "def value():\n    return 1\n")
        self.assertIn("fix without verification", self.stop())
        r = self.task("verify")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = (self.root / rel).read_text("utf-8")
        self.assertIn("Status: verified", text)
        self.assertIn("AssertionError: 2 != 1", text)                 # before the fix
        self.assertIn("exit code 0", text)                          # after the fix
        self.assertIsNone(self.stop(active=True))
        # commit without the task file and the test: the artifacts must go into the repo
        git(self.root, "add", "calc.py")
        git(self.root, "commit", "-qm", "fix: value")
        reason = self.stop()
        self.assertIn(f"the task file {rel}", reason)
        self.assertIn("the repro test", reason)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "test and task file")
        self.assertIsNone(self.stop(active=True))
        # telemetry: module events and turns with the path label, metrics in ck info --stats
        data = json.loads(self.ok("info", "--stats", "--json").stdout)["paths"]["bug"]
        self.assertEqual(data["started"], 1)
        self.assertGreaterEqual(data["block"], 2)
        self.assertIn("bug-verify", data["blocks"])
        self.assertIn("bug-artifacts", data["blocks"])
        self.assertIsNotNone(data["gateWaitMinMedian"])
        self.assertIsNotNone(data["stopMsMedian"])
        git(self.root, "checkout", "-q", self.main)
        git(self.root, "merge", "-q", "--no-ff", "-m", "merge", "feature")
        pair = json.loads(self.ok("info", "--stats", "--json").stdout)["paths"]["bug"]["pair"]
        self.assertEqual((pair["merged"], pair["followup"]), (1, 0))

    def test_verify_requires_code_change(self):
        self.start()
        self.write("tests/test_value.py", self.TEST)
        self.assertEqual(self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError").returncode, 0)
        self.write("tests/test_value.py", self.TEST.replace("value(), 1", "value(), 2"))   # a "fix" of the test
        r = self.task("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn("the code did not change", r.stderr)

    def test_analysis_only_turn_passes(self):
        self.start()
        self.assertIsNone(self.stop())                       # a question to the human without code changes

    def test_active_task_blocks_new_start(self):
        self.start()
        r = self.task("start", "quick", "--title", "other", "--dod", "x.")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Active task", r.stderr)


class FeatureTest(PathsBase):
    def start(self, questions=""):
        args = ["start", "feature", "--title", "Regular discount", "--problem", "Regular customers have no discount.",
                "--outcome", "value() returns 1 for a regular customer.", "--affected", "calc.py"]
        if questions:
            args += ["--questions", questions]
        r = self.task(*args)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.splitlines()[0])["file"]

    def fill(self, rel, unchanged="- Signature of value() without arguments: `calc.py`"):
        p = self.root / rel
        t = p.read_text("utf-8")
        t = re.sub(r"## Requirements\n\n.*?\n\n## ",
                   "## Requirements\n\n1. value() returns 1. Criterion: test_value.\n\n## ", t, flags=re.S)
        t = re.sub(r"## Unchanged\n\n.*?\n\n## ", f"## Unchanged\n\n{unchanged}\n\n## ", t, flags=re.S)
        t = re.sub(r"## Plan\n\n.*?\n\n## ", "## Plan\n\n1. Test in tests/test_value.py, then calc.py.\n\n## ", t,
                   flags=re.S)
        p.write_text(t, encoding="utf-8")

    def ready(self):
        rel = self.start()
        self.fill(rel)
        self.assertEqual(self.task("spec-check").returncode, 0)
        r = self.task("spec-review", "--verdict", "ok", "--notes", "no comments")
        self.assertEqual(r.returncode, 0, r.stderr)
        return rel

    def approve(self):
        r = subprocess.run([sys.executable, SCRIPT, "approve"], cwd=self.root, env=self.env(), capture_output=True,
                           text=True, encoding="utf-8")       # the human in their terminal
        self.assertEqual(r.returncode, 0, r.stderr)

    def shell(self, command):
        r = self.hook("pre-tool", {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                   "tool_input": {"command": command}})
        return r.returncode, r.stderr

    def test_feature_requires_intent(self):
        r = self.task("start", "feature", "--title", "x", "--problem", "p")
        self.assertEqual(r.returncode, 2)
        self.assertIn("--problem and --outcome", r.stderr)

    def test_spec_check_finds_gaps(self):
        rel = self.start(questions="Does the discount combine with a promotion?")
        r = self.task("spec-check")
        self.assertEqual(r.returncode, 1)
        for part in ("section Requirements to fill in", "section Plan to fill in", "open questions"):
            self.assertIn(part, r.stderr)
        self.fill(rel, unchanged="- Signature of value() unchanged\n- Prices: `src/prices.py`")
        r = self.task("spec-check")
        self.assertIn("Unchanged without a reference", r.stderr)
        self.assertIn("file that is not in the repo: src/prices.py", r.stderr)

    def test_reference_to_a_file_in_a_dot_folder(self):
        self.write(".github/ci.yml", "x\n")
        rel = self.start()
        self.fill(rel, unchanged="- CI: `.github/ci.yml`")
        self.assertNotIn("not in the repo", self.task("spec-check").stderr)

    def test_domain_docs_must_be_cited(self):
        # deliberate Polish file name: docs/domena*.md is one of the default domain document patterns
        self.write("docs/domena.md", "# Domain\n\n## Discounts\n\nA discount does not combine with a promotion.\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "domain")
        rel = self.start()
        self.fill(rel)
        r = self.task("spec-check")
        self.assertIn("the project has domain documents (docs/domena.md)", r.stderr)
        self.fill(rel, unchanged="- A discount does not combine with a promotion: `docs/domena.md#discounts`")
        self.assertEqual(self.task("spec-check").returncode, 0)
        facts = self.ok("init", "--facts", "--json")
        self.assertEqual(json.loads(facts.stdout)["domain"], ["docs/domena.md"])

    def test_code_write_blocked_until_approved(self):
        rel = self.ready()
        code, err = self.pre_write("calc.py", "def value():\n    return 1\n")
        self.assertEqual(code, 2)
        self.assertIn("the spec is not approved", err)
        self.assertEqual(self.pre_write("tests/test_value.py")[0], 2)            # tests also only after approval
        self.assertEqual(self.pre_write(rel)[0], 0)                              # the spec is allowed
        self.write("calc.py", "def value():\n    return 1\n")                    # bypassing the hook
        self.assertIn("Revert them", self.stop())

    def test_agent_cannot_approve(self):
        self.ready()
        code, err = self.shell(f"python {SCRIPT} approve")
        self.assertEqual(code, 2)
        self.assertIn("approved by the human", err)
        self.assertEqual(self.shell(f"python3 {SCRIPT} status")[0], 0)

    def test_reviewed_spec_waits_for_human_once(self):
        self.ready()
        reason = self.stop()
        self.assertIn("A module refers this to the human", reason)
        self.assertIn("approve", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())

    def test_conflict_escalates_and_blocks_approval(self):
        rel = self.start()
        self.fill(rel)
        self.assertEqual(self.task("spec-review", "--verdict", "conflict").returncode, 2)     # comments are required
        r = self.task("spec-review", "--verdict", "conflict", "--notes", "Point 1 breaks docs/domena.md#discounts")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("contradiction with the domain documents", self.stop())
        r = subprocess.run([sys.executable, SCRIPT, "approve"], cwd=self.root, env=self.env(), capture_output=True,
                           text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 1)
        self.assertIn("conflict with the domain", r.stderr)

    def test_full_feature_path(self):
        rel = self.ready()
        self.approve()
        self.assertEqual(self.pre_write("calc.py")[0], 0)
        r = self.task("handoff", "--note", "Spec approved, plan in 1 step.")
        self.assertEqual(r.returncode, 0, r.stderr)
        handoff = (self.root / rel.replace(".md", ".handoff.md")).read_text("utf-8")
        self.assertIn("Next: impl", handoff)
        self.assertIn("claude --effort medium", handoff)
        self.assertIn("codex -c model_reasoning_effort=medium", handoff)
        self.write("calc.py", "def value():\n    return 1\n")
        self.write("tests/test_value.py", BugTest.TEST)
        self.assertIsNone(self.stop())
        git(self.root, "add", "calc.py", "tests")
        git(self.root, "commit", "-qm", "feat: discount")
        self.assertIn("does not contain the spec", self.stop())
        self.assertEqual(self.task("finish").returncode, 0)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "spec")
        self.assertIsNone(self.stop(active=True))
        data = json.loads(self.ok("info", "--stats", "--json").stdout)["paths"]["feature"]
        self.assertEqual((data["started"], data["handoffs"]), (1, 1))
        self.assertIn("feature-artifacts", data["blocks"])
        self.assertIsNotNone(data["gateWaitMinMedian"])               # from review ok to approval

    def test_spec_change_after_approval_invalidates(self):
        rel = self.ready()
        self.approve()
        p = self.root / rel
        p.write_text(p.read_text("utf-8").replace("value() returns 1. Criterion", "value() returns 3. Criterion"),
                     encoding="utf-8")
        code, err = self.pre_write("calc.py")
        self.assertEqual(code, 2)
        self.assertIn("changed after approval", err)

    def test_context_warning_from_transcript(self):
        self.ready()
        self.approve()
        tr = self.base / "t.jsonl"
        usage = {"input_tokens": 5, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 90000}
        tr.write_text(json.dumps({"message": {"usage": usage}}) + "\n", encoding="utf-8")
        r = self.hook("stop", {"stop_hook_active": False, "last_assistant_message": "x", "transcript_path": str(tr)})
        reason = json.loads(r.stdout)["reason"]
        self.assertIn("about 91k tokens", reason)
        self.assertIn("handoff", reason)


if __name__ == "__main__":
    unittest.main()
