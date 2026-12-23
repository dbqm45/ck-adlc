"""module-gates (action plan 2.1–2.2, ADR-0009): verifiers in the `stop` hook, round limit, escalation.

The module from `modules/module-gates` is copied to a test repo and added by path. The test project is
a Python package with a unittest test, so `ck init --facts` detects the test command itself."""

import importlib.util
import json
import re
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import SRC, TempDirMixin, git, make_repo

from ck import modules

# verifier red only when the change added the file new.dat (green on the base)
FAIL3 = "python -c \"import os,sys; sys.exit(3 if os.path.exists('new.dat') else 0)\""
GATES = Path(__file__).resolve().parents[1] / "modules" / "module-gates"
TEST = """import unittest
from pathlib import Path


class T(unittest.TestCase):
    def test_value(self):
        git = Path(__file__).parent.parent / ".git"
        if git.is_dir():                           # in the base worktree .git is a file
            with open(git / "runs.txt", "a") as f:
                f.write("x")
        from calc import value
        self.assertEqual(value(), 1)
"""


def module_files() -> dict[str, bytes]:
    return {p.relative_to(GATES).as_posix(): p.read_bytes() for p in GATES.rglob("*")
            if p.is_file() and "__pycache__" not in p.parts}


class ModuleTest(unittest.TestCase):
    def test_module_validates(self):
        mod = modules.validate(module_files())
        self.assertEqual(mod.name, "module-gates")
        self.assertEqual([h["event"] for h in mod.hooks], ["stop", "stop", "pre-tool"])
        self.assertEqual(list(mod.agents), ["ck-gates-reviewer"])
        self.assertEqual(mod.agents["ck-gates-reviewer"].capabilities, ["read"])
        self.assertEqual(list(mod.commands), ["review"])
        self.assertIn("env-all", {f.code for f in modules.audit(mod)})   # whole environment: visible in the audit

    def test_env_all_passes_whole_environment(self):
        from ck import modhooks
        os.environ["CK_GATES_PROBE_X"] = "1"
        os.environ["GATES_PROBE_Y"] = "2"
        try:
            self.assertIn("GATES_PROBE_Y", modhooks._env({"env": ["*"]}))
            self.assertNotIn("GATES_PROBE_Y", modhooks._env({"env": []}))
        finally:
            del os.environ["CK_GATES_PROBE_X"], os.environ["GATES_PROBE_Y"]


class GatesBase(TempDirMixin, unittest.TestCase):
    """A repo with module-gates; no tests."""

    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "proj", {"calc.py": "def value():\n    return 1\n",
                                                  "tests/test_calc.py": TEST})
        for rel, data in module_files().items():
            p = self.root / "module-gates" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "module")
        self.ok("install", "--yes", "--adapter", "claude,codex")
        self.ok("module", "add", "./module-gates", "--yes")
        git(self.root, "add", "-A")
        if git(self.root, "status", "--porcelain").stdout.strip():
            git(self.root, "commit", "-qm", "ck")
        self.assertEqual(git(self.root, "status", "--porcelain").stdout, "")
        self.main = git(self.root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        git(self.root, "checkout", "-qb", "feature")     # work on a branch without upstream; base: the main branch

    def ok(self, *args):
        r = self.ck(self.root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def hook(self, event, data):
        env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=str(self.home),
                   CK_TEST_JAVA_HOME="/opt/jdk")
        payload = {"cwd": str(self.root), "session_id": "s1", **data}
        return subprocess.run([sys.executable, "-m", "ck", "hook", event, "--host", "claude"], cwd=self.root,
                              env=env, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")

    def stop(self, active=False):
        r = self.hook("stop", {"stop_hook_active": active, "last_assistant_message": "done"})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["reason"] if r.stdout.strip() else None

    def pre(self, tool, tool_input):
        """Exit code and stderr of the pre-tool hook (2 = refusal)."""
        r = self.hook("pre-tool", {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input})
        return r.returncode, r.stderr

    def runs(self) -> int:
        p = self.root / ".git" / "runs.txt"
        return len(p.read_text()) if p.exists() else 0

    def break_code(self):
        # a different size than the original: Python compares .pyc by size and time in seconds
        (self.root / "calc.py").write_text("def value():\n    return 2  # broken\n", encoding="utf-8")



class VerifierTest(GatesBase):
    """2.1–2.2: verifiers, rounds, escalation."""

    def test_clean_tree_runs_nothing(self):
        self.assertIsNone(self.stop())
        self.assertEqual(self.runs(), 0)

    def test_commit_on_branch_without_upstream_is_verified(self):
        self.break_code()
        git(self.root, "commit", "-qam", "broken")
        self.assertIn("verifiers do not pass", self.stop())

    def test_without_any_base_each_head_is_verified_once(self):
        git(self.root, "checkout", "-q", self.main)
        git(self.root, "branch", "-qD", "feature")
        self.assertIsNone(self.stop())
        self.assertEqual(self.runs(), 1)
        self.assertIsNone(self.stop())
        self.assertEqual(self.runs(), 1)
        self.break_code()
        git(self.root, "commit", "-qam", "broken")
        self.assertIn("verifiers do not pass", self.stop())

    def test_tool_environment_reaches_verifiers(self):
        check = "python -c \"import os,sys; sys.exit(0 if os.environ.get('CK_TEST_JAVA_HOME') and " \
                "os.environ.get('JAVA_HOME_LIKE') else 5)\""
        self.ok("config", "set", "gates.verify.commands", json.dumps({"test": check}), "--project")
        (self.root / "new.dat").write_text("x", encoding="utf-8")
        os.environ["JAVA_HOME_LIKE"] = "1"
        try:
            self.assertIsNone(self.stop())
        finally:
            del os.environ["JAVA_HOME_LIKE"]

    def test_red_blocks_with_output_and_exit_route(self):
        self.break_code()
        reason = self.stop()
        self.assertIn("module-gates: verifiers do not pass", reason)
        self.assertIn("python -m unittest discover -s tests", reason)
        self.assertIn("AssertionError: 2 != 1", reason)
        self.assertIn("Do not delete or disable tests", reason)
        self.assertIn("round 1 of 2", reason)

    def test_rounds_escalation_then_pass(self):
        self.break_code()
        out = [self.stop()]
        for i in range(3):
            # a different failure in every round: ck counts rounds, the same failure cuts them short (test below)
            (self.root / "calc.py").write_text(f"def value():\n    return {i + 3}  # broken {'x' * i}\n",
                                               encoding="utf-8")
            out.append(self.stop(active=True))
        self.assertIn("round 1 of 2", out[0])
        self.assertIn("round 2 of 2", out[1])
        self.assertIn("Round limit reached", out[2])
        self.assertIsNone(out[3])
        self.assertEqual(self.runs(), 6)                 # a red test is run a second time (flakiness)

    def test_same_failure_after_fix_round_escalates_at_once(self):
        self.break_code()
        first = self.stop()
        self.assertIn("round 1 of 2", first)
        second = self.stop(active=True)                  # the agent "fixed" it, but the result is the same
        self.assertIn("A module refers this to the human", second)
        self.assertIn("the same failure as before the fix", second)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())                   # the human has it: it does not return in this state

    def test_full_output_in_log_and_excerpt_for_model(self):
        # deliberate non-ASCII in the output ("wywołanie" = call): it must survive the log and the excerpt
        noisy = ("import unittest, warnings\nfrom calc import value\n\n\nclass T(unittest.TestCase):\n"
                 "    def test_value(self):\n"
                 "        for i in range(200):\n            print(f'DeprecationWarning: old API (wywołanie {i})')\n"
                 "        print('token ghp_' + 'a' * 36)\n"
                 "        self.assertEqual(value(), 1)\n")
        (self.root / "tests/test_calc.py").write_text(noisy, encoding="utf-8")
        git(self.root, "commit", "-qam", "noisy test")
        self.break_code()
        reason = self.stop()
        self.assertIn("[×200]", reason)                 # 200 warning lines collapsed to one
        self.assertEqual(reason.count("DeprecationWarning"), 1)
        self.assertNotIn("ghp_" + "a" * 36, reason)
        self.assertIn("<hidden secret: GitHub token>", reason)
        log = re.search(r"full result: (\S+\.log)", reason).group(1)
        full = (self.root / log).read_text(encoding="utf-8")
        self.assertEqual(full.count("DeprecationWarning"), 200)
        self.assertNotIn("ghp_" + "a" * 36, full)
        self.assertTrue(log.startswith(".git/ck-adlc/gates/runs/"))

    def test_fix_passes_and_green_is_remembered(self):
        self.break_code()
        self.assertIsNotNone(self.stop())
        (self.root / "calc.py").write_text("def value():\n    return 1  # fix\n", encoding="utf-8")
        self.assertIsNone(self.stop(active=True))
        runs = self.runs()
        self.assertIsNone(self.stop())                   # the same state: no second run
        self.assertEqual(self.runs(), runs)
        (self.root / "new.dat").write_text("x", encoding="utf-8")
        self.assertIsNone(self.stop())                   # a new state: tests once more
        self.assertEqual(self.runs(), runs + 1)

    def test_unpushed_commit_is_verified(self):
        upstream = self.base / "remote.git"
        git(self.root, "clone", "-q", "--bare", str(self.root), str(upstream))
        git(self.root, "remote", "add", "origin", str(upstream))
        git(self.root, "fetch", "-q", "origin")
        branch = git(self.root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        git(self.root, "branch", "-q", "--set-upstream-to", f"origin/{branch}")
        self.assertIsNone(self.stop())
        self.break_code()
        git(self.root, "commit", "-qam", "broken")
        self.assertIn("verifiers do not pass", self.stop())

    def test_own_command_from_settings(self):
        self.ok("config", "set", "gates.verify.commands", json.dumps({"lint": FAIL3}),
                "--project")
        (self.root / "new.dat").write_text("x", encoding="utf-8")
        reason = self.stop()
        self.assertIn("lint: `python -c", reason)
        self.assertIn("exited with code 3", reason)

    def test_missing_tool_escalates(self):
        self.ok("config", "set", "gates.verify.commands", json.dumps({"test": "ck-no-such-command"}),
                "--project")
        (self.root / "new.dat").write_text("x", encoding="utf-8")
        reason = self.stop()
        self.assertIn("A module refers this to the human", reason)
        self.assertIn("verifier did not start", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())                   # the same matter: the human already knows
        (self.root / "other.dat").write_text("x", encoding="utf-8")
        self.assertIsNone(self.stop())                   # a new state, the same cause: it does not return

    def test_missing_runner_module_is_environment(self):
        cmds = ["python -m ck_missing_runner"] + (["npm run ck-missing-script"] if shutil.which("npm") else [])
        for cmd in cmds:
            with self.subTest(cmd):
                self.ok("config", "set", "gates.verify.commands", json.dumps({"test": cmd}), "--project")
                (self.root / f"{len(cmd)}.dat").write_text("x", encoding="utf-8")
                self.assertIn("verifier did not start", self.stop() or "")
                self.stop(active=True)

    def test_import_error_in_code_is_red_not_environment(self):
        (self.root / "calc.py").write_text("import ck_no_such_module\n", encoding="utf-8")
        reason = self.stop()
        self.assertIn("verifiers do not pass", reason)
        self.assertIn("No module named 'ck_no_such_module'", reason)

    def test_red_on_base_escalates_once(self):
        git(self.root, "checkout", "-q", self.main)
        self.break_code()
        git(self.root, "commit", "-qam", "red base")
        git(self.root, "checkout", "-q", "feature")
        git(self.root, "merge", "-q", "--ff-only", self.main)
        (self.root / "data.dat").write_text("description\n", encoding="utf-8")
        reason = self.stop()
        self.assertIn("A module refers this to the human", reason)
        self.assertIn("red on the base too", reason)
        self.assertIsNone(self.stop(active=True))
        (self.root / "data.dat").write_text("description 2\n", encoding="utf-8")
        self.assertIsNone(self.stop())                   # the pre-existing failure is already reported
        self.assertEqual(git(self.root, "worktree", "list").stdout.count("\n"), 1)

    def test_new_failure_blocks_even_with_base_green(self):
        self.break_code()
        reason = self.stop()
        self.assertIn("verifiers do not pass", reason)
        self.assertNotIn("on the base too", reason)

    def test_new_failure_next_to_old_one_blocks(self):
        git(self.root, "checkout", "-q", self.main)
        self.break_code()
        git(self.root, "commit", "-qam", "red base")
        git(self.root, "checkout", "-q", "feature")
        git(self.root, "merge", "-q", "--ff-only", self.main)
        (self.root / "tests" / "test_more.py").write_text(
            "import unittest\n\n\nclass M(unittest.TestCase):\n    def test_more(self):\n"
            "        self.assertEqual('a', 'b')\n", encoding="utf-8")
        reason = self.stop()
        self.assertIn("verifiers do not pass", reason)
        self.assertIn("test_more", reason)

    def test_kinds_select_verifiers(self):
        self.ok("config", "set", "gates.verify.commands", json.dumps({"build": FAIL3}),
                "--project")
        (self.root / "new.dat").write_text("x", encoding="utf-8")
        self.assertIsNone(self.stop())                   # build is not among the default kinds
        self.ok("config", "set", "gates.verify.kinds", json.dumps(["lint", "typecheck", "test", "build"]),
                "--project")
        self.assertIn("build: `python -c", self.stop())



OTHER_TEST = """import unittest
from pathlib import Path


class O(unittest.TestCase):
    def test_other(self):
        git = Path(__file__).parent.parent / ".git"
        if git.is_dir():
            with open(git / "other.txt", "a") as f:
                f.write("o")
        from other import name
        self.assertEqual(name(), "x")
"""
FLAKY_TEST = """import unittest
from pathlib import Path


class F(unittest.TestCase):
    def test_flaky(self):
        mark = Path(__file__).parent.parent / ".git" / "flaky-mark"
        first = not mark.exists()
        mark.write_text("x")
        self.assertFalse(first, "first run is red")
"""


class DailyWorkTest(GatesBase):
    """Cost of daily work: quick commands at the end of a turn, the full set on a commit, documentation without
    verifiers, a flaky test without a block."""

    def setUp(self):
        super().setUp()
        git(self.root, "checkout", "-q", self.main)
        (self.root / "other.py").write_text("def name():\n    return 'x'\n", encoding="utf-8")
        (self.root / "tests" / "test_other.py").write_text(OTHER_TEST, encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "other")
        git(self.root, "checkout", "-q", "feature")
        git(self.root, "merge", "-q", "--ff-only", self.main)

    def other_runs(self) -> int:
        p = self.root / ".git" / "other.txt"
        return len(p.read_text()) if p.exists() else 0

    def test_turn_uses_quick_commands_and_commit_runs_all(self):
        self.ok("config", "set", "gates.verify.quick",
                json.dumps({"test": "python -m unittest discover -s tests -p test_other.py"}), "--project")
        (self.root / "other.py").write_text("def name():\n    return 'x'  # change\n", encoding="utf-8")
        self.assertIsNone(self.stop())
        self.assertEqual((self.runs(), self.other_runs()), (0, 1))        # the command from verify.quick
        git(self.root, "commit", "-qam", "change")
        self.assertIsNone(self.stop())
        self.assertEqual((self.runs(), self.other_runs()), (1, 2))        # commit: the full set
        self.assertIsNone(self.stop())
        self.assertEqual((self.runs(), self.other_runs()), (1, 2))        # the same commit: no repetition

    def test_turn_without_quick_runs_full_commands(self):
        (self.root / "other.py").write_text("def name():\n    return 'y'  # broken\n", encoding="utf-8")
        reason = self.stop()
        self.assertIn("verifiers do not pass", reason)
        self.assertIn("test_other", reason)
        self.assertEqual(self.runs(), 2)                                   # the full command (2×: flakiness)

    def test_docs_only_change_runs_nothing_until_commit(self):
        (self.root / "docs").mkdir()
        (self.root / "docs" / "description.md").write_text("# description\n", encoding="utf-8")
        self.assertIsNone(self.stop())
        self.assertEqual((self.runs(), self.other_runs()), (0, 0))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "docs")
        self.assertIsNone(self.stop())
        self.assertEqual((self.runs(), self.other_runs()), (1, 1))

    def test_when_commit_skips_turns(self):
        self.ok("config", "set", "gates.verify.when", "commit", "--project")
        self.break_code()
        self.assertIsNone(self.stop())
        self.assertEqual(self.runs(), 0)
        git(self.root, "commit", "-qam", "broken")
        self.assertIn("verifiers do not pass", self.stop())

    def test_quick_command_red_blocks(self):
        self.ok("config", "set", "gates.verify.quick", json.dumps({"test": FAIL3}), "--project")
        (self.root / "new.dat").write_text("x", encoding="utf-8")
        self.assertIn("test: `python -c", self.stop())

    def test_flaky_test_does_not_block(self):
        (self.root / "tests" / "test_flaky.py").write_text(FLAKY_TEST, encoding="utf-8")
        reason = self.stop()
        self.assertIn("A module refers this to the human", reason)
        self.assertIn("flaky test", reason)
        self.assertIn("test_flaky", reason)
        self.assertIsNone(self.stop(active=True))
        log = (self.root / ".git" / "ck-adlc" / "gates" / "flaky.jsonl").read_text("utf-8")
        self.assertIn("test_flaky", log + reason)


class ScopeTest(GatesBase):
    """2.3: protected and allowed paths."""

    def test_protected_path_blocks_write_and_shell(self):
        self.ok("config", "set", "gates.scope.protectedPaths", json.dumps(["ci/**"]), "--project")
        code, err = self.pre("Write", {"file_path": str(self.root / "ci" / "a.yml"), "content": "x"})
        self.assertEqual(code, 2)
        self.assertIn("ci/a.yml is protected", err)
        self.assertIn("Do not extend it yourself", err)
        self.assertEqual(self.pre("Bash", {"command": "echo x > ci/b.yml"})[0], 2)
        self.assertEqual(self.pre("Write", {"file_path": str(self.root / "calc.py"), "content": "x"})[0], 0)
        self.assertEqual(self.pre("Bash", {"command": "cat ci/a.yml"})[0], 0)

    def test_protected_path_with_leading_dot(self):
        self.ok("config", "set", "gates.scope.protectedPaths", json.dumps([".github/workflows/**", "./ci/**"]), "--project")
        for rel in (".github/workflows/ci.yml", "ci/a.yml"):
            with self.subTest(rel):
                self.assertEqual(self.pre("Edit", {"file_path": str(self.root / rel), "new_string": "x"})[0], 2)
        self.assertEqual(self.pre("Bash", {"command": "echo x > .github/workflows/b.yml"})[0], 2)
        self.assertEqual(self.pre("Write", {"file_path": "github/workflows/ci.yml", "content": "x"})[0], 0)

    def test_allowed_paths(self):
        self.ok("config", "set", "gates.scope.allowedPaths", json.dumps(["calc.py", "tests/**"]), "--project")
        self.assertEqual(self.pre("Write", {"file_path": str(self.root / "tests" / "t.py"), "content": "x"})[0], 0)
        code, err = self.pre("Write", {"file_path": "README.md", "content": "x"})
        self.assertEqual(code, 2)
        self.assertIn("outside the allowed paths", err)

    def test_stop_escalates_once_per_change(self):
        self.ok("config", "set", "gates.scope.protectedPaths", json.dumps(["ci/**"]), "--project")
        (self.root / "ci").mkdir()
        (self.root / "ci" / "a.yml").write_text("x", encoding="utf-8")
        reason = self.stop()
        self.assertIn("A module refers this to the human", reason)
        self.assertIn("files out of scope: ci/a.yml", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())                    # the same matter: the human already knows
        (self.root / "ci" / "b.yml").write_text("x", encoding="utf-8")
        self.assertIn("ci/a.yml, ci/b.yml", self.stop())



class VerifierConfigTest(GatesBase):
    """A change of what the work is checked with goes to the human."""

    def test_runner_config_escalates_once(self):
        (self.root / "pytest.ini").write_text("[pytest]\naddopts = -k nothing\n", encoding="utf-8")
        reason = self.stop()
        self.assertIn("changed verifier configuration: pytest.ini", reason)
        self.assertIn("A module refers this to the human", reason)
        self.assertIsNone(self.stop(active=True))
        # pytest.ini also changes the test command (python -m pytest): filtered-out tests give code 5 (red),
        # and without pytest in the environment it is an environment matter, once to the human
        if importlib.util.find_spec("pytest"):
            self.assertIn("exited with code 5", self.stop())
        else:
            self.assertIn("No module named pytest", self.stop())

    def test_package_scripts_and_pyproject_sections(self):
        git(self.root, "checkout", "-q", self.main)
        (self.root / "package.json").write_text(json.dumps({"name": "x", "scripts": {"lint": "true"}}), "utf-8")
        (self.root / "pyproject.toml").write_text("[project]\nname = 'x'\n", "utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "files")
        git(self.root, "checkout", "-q", "feature")
        git(self.root, "merge", "-q", "--ff-only", self.main)
        self.ok("config", "set", "gates.verify.commands", json.dumps({"lint": "python -c pass"}), "--project")
        (self.root / "package.json").write_text(json.dumps({"name": "x", "version": "2", "scripts": {"lint": "true"}}),
                                                "utf-8")
        (self.root / "pyproject.toml").write_text("[project]\nname = 'x'\ndescription = 'y'\n", "utf-8")
        self.assertIsNone(self.stop())                   # version and description are not verifiers
        (self.root / "package.json").write_text(json.dumps({"name": "x", "scripts": {"lint": "exit 0"}}), "utf-8")
        self.assertIn("package.json (scripts)", self.stop())
        self.stop(active=True)
        with open(self.root / "pyproject.toml", "a", encoding="utf-8") as f:
            f.write("[tool.pytest.ini_options]\naddopts = '-k nothing'\n")
        self.assertIn("pyproject.toml (verifier [tool.*])", self.stop())


class DependencySecretCiTest(GatesBase):
    """0.6.1: dependency and CI changes go to the human once, a secret in the change blocks."""

    def test_lockfile_and_manifest_dependencies_escalate_once(self):
        (self.root / "requirements.txt").write_text("requests==2.32.0\n", encoding="utf-8")
        reason = self.stop()
        self.assertIn("changed dependencies: requirements.txt", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())                   # the same change: it does not return
        (self.root / "package.json").write_text(json.dumps({"name": "x", "dependencies": {"left-pad": "1"}}), "utf-8")
        self.assertIn("package.json (dependencies)", self.stop())

    def test_dependencies_off(self):
        self.ok("config", "set", "gates.scope.dependencies", '"off"', "--project")
        (self.root / "pnpm-lock.yaml").write_text("lockfileVersion: 9\n", encoding="utf-8")
        self.assertIsNone(self.stop())

    def test_ci_workflow_change_is_verifier_config(self):
        (self.root / ".github/workflows").mkdir(parents=True)
        (self.root / ".github/workflows/ci.yml").write_text("on: push\n", encoding="utf-8")
        self.assertIn("changed verifier configuration: .github/workflows/ci.yml", self.stop())

    def test_secret_in_uncommitted_change_blocks(self):
        (self.root / "config.py").write_text("KEY = 'AKIA" + "QWERTYUIOPASDFGH'\n", encoding="utf-8")
        reason = self.stop()
        self.assertIn("probable secrets in the change: config.py:1: AWS key", reason)
        self.assertNotIn("QWERTYUIOPASDFGH", reason)
        (self.root / "config.py").write_text("import os\nKEY = os.environ['KEY']\n", encoding="utf-8")
        self.assertIsNone(self.stop(active=True))


class SastTest(GatesBase):
    """4.5: a change in auth, input and logs gets SAST; without a SAST command the matter goes to the human once."""

    def auth_change(self):
        (self.root / "app" / "auth").mkdir(parents=True)
        (self.root / "app" / "auth" / "login.py").write_text("def login(u, p):\n    return u == p\n", "utf-8")

    def test_auth_change_without_sast_command_escalates_once(self):
        self.auth_change()
        reason = self.stop()
        self.assertIn("A module refers this to the human", reason)
        self.assertIn("the project has no SAST verifier", reason)
        self.assertIn("app/auth/login.py", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())

    def test_sast_runs_only_for_matching_paths_and_blocks_on_findings(self):
        marker = self.root / ".git" / "sast.txt"
        cmd = (f"\"{sys.executable}\" -c \"import pathlib,sys; pathlib.Path(r'{marker}').open('a').write('x'); "
               "print('login.py:2: B105 hardcoded comparison'); sys.exit(1)\"")
        self.ok("config", "set", "gates.verify.commands", json.dumps({"sast": cmd}), "--project")
        (self.root / "calc.py").write_text("def value():\n    return 1  # no behavior change\n", "utf-8")
        self.stop()
        self.assertFalse(marker.exists())                           # does not concern the SAST paths
        self.auth_change()
        reason = self.stop()
        self.assertIn("B105 hardcoded comparison", reason)
        self.assertTrue(marker.exists())

    def test_sast_missing_off(self):
        self.ok("config", "set", "gates.sast.missing", '"off"', "--project")
        self.auth_change()
        self.assertIsNone(self.stop())


class TestProtectionTest(GatesBase):
    """2.4: disabling, deleting and losing tests."""

    TEST_FILE = "tests/test_calc.py"

    def edit_test(self, old, new):
        p = self.root / self.TEST_FILE
        p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def test_pre_tool_blocks_skip_in_existing_test(self):
        path = str(self.root / self.TEST_FILE)
        code, err = self.pre("Edit", {"file_path": path, "old_string": "    def test_value",
                                      "new_string": "    @unittest.skip('later')\n    def test_value"})
        self.assertEqual(code, 2)
        self.assertIn("the change disables a test", err)
        self.assertIn("report for the human", err)
        new_file = str(self.root / "tests" / "test_new.py")
        self.assertEqual(self.pre("Write", {"file_path": new_file, "content": "@unittest.skip('x')"})[0], 0)
        self.assertEqual(self.pre("Edit", {"file_path": path, "old_string": "1)", "new_string": "1, 'note')"})[0], 0)

    def test_stop_blocks_skip_then_escalates_once(self):
        self.edit_test("    def test_value", "    @unittest.skip('later')\n    def test_value")
        out = [self.stop(active=i > 0) for i in range(4)]
        self.assertIn("weakened tests: tests/test_calc.py: added marker that disables a test (1)", out[0])
        self.assertIn("round 1 of 2", out[0])
        self.assertIn("Round limit reached", out[2])
        self.assertIsNone(out[3])
        self.assertIsNone(self.stop())                    # referred to the human: the next turn passes

    def test_deleted_test_file(self):
        (self.root / self.TEST_FILE).unlink()
        self.assertIn("fewer tests (1): tests/test_calc.py", self.stop())

    def test_moved_test_and_deleted_helper_pass(self):
        git(self.root, "checkout", "-q", self.main)
        (self.root / "tests" / "helpers.py").write_text("X = 1\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "helper")
        git(self.root, "checkout", "-q", "feature")
        git(self.root, "merge", "-q", "--ff-only", self.main)
        git(self.root, "mv", self.TEST_FILE, "tests/test_value.py")
        (self.root / "tests" / "helpers.py").unlink()
        self.assertIsNone(self.stop())

    def test_removed_test_function(self):
        self.edit_test("    def test_value(self):", "    def helper(self):")
        self.assertIn("fewer tests (1)", self.stop())

    def test_renamed_and_added_tests_pass(self):
        self.edit_test("    def test_value(self):", "    def test_value_is_one(self):")
        self.assertIsNone(self.stop())



class MergeTest(GatesBase):
    """2.7: merges and pushes to the main branch are done by the human."""

    def test_push_and_merge_to_main_are_blocked(self):
        for cmd in ("git push origin main", "git push -u origin HEAD:master", "git push --all",
                    "npm test && git push origin +feature:refs/heads/main", "gh pr merge 7 --squash",
                    "gh api -X PUT repos/a/b/pulls/7/merge"):
            with self.subTest(cmd):
                code, err = self.pre("Bash", {"command": cmd})
                self.assertEqual(code, 2, err)
                self.assertIn("Merges and changes on the main branch are done by the human", err)
        for cmd in ("git push -u origin feature", "git push", "git merge main", "git status"):
            with self.subTest(cmd):
                self.assertEqual(self.pre("Bash", {"command": cmd})[0], 0)

    def test_ff_only_exception(self):
        branch = git(self.root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        self.ok("config", "set", "gates.merge.branches", json.dumps(["main", "master", branch]), "--project")
        self.ok("config", "set", "gates.merge.agent", "ff-only", "--project")
        for cmd in ("git merge --ff-only origin/feature", "git push origin main", "git push",
                    "git merge --ff-only origin/feature && git push origin main"):
            with self.subTest(cmd):
                self.assertEqual(self.pre("Bash", {"command": cmd})[0], 0)
        for cmd in ("git merge origin/feature", "git push --force origin main", "git push -f",
                    "git push origin +feature:main", "git push --force-with-lease origin main", "git push --all",
                    "git push origin :main", "gh pr merge 7 --squash"):
            with self.subTest(cmd):
                self.assertEqual(self.pre("Bash", {"command": cmd})[0], 2)

    def test_on_main_plain_push_and_merge_are_blocked(self):
        branch = git(self.root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
        self.ok("config", "set", "gates.merge.branches", json.dumps(["main", "master", branch]), "--project")
        self.assertEqual(self.pre("Bash", {"command": "git push"})[0], 2)
        self.assertEqual(self.pre("Bash", {"command": "git merge feature"})[0], 2)
        self.assertEqual(self.pre("Bash", {"command": "git merge --abort"})[0], 0)


class ReviewerTest(TempDirMixin, unittest.TestCase):
    """2.5–2.6: a fresh read-only reviewer in every adapter, the /ck:review command, the REVIEW.md template."""

    def test_reviewer_is_read_only_everywhere(self):
        root = make_repo(self.base, "proj")
        shutil.copytree(GATES, root / "module-gates", ignore=shutil.ignore_patterns("__pycache__"))
        for args in (("install", "--yes", "--adapter", "claude,codex,gemini,copilot"),
                     ("module", "add", "./module-gates", "--yes")):
            r = self.ck(root, *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        claude = (root / ".claude/agents/ck-gates-reviewer.md").read_text("utf-8")
        self.assertIn('tools: "Read, Grep, Glob"', claude)
        self.assertIn('sandbox_mode = "read-only"', (root / ".codex/agents/ck-gates-reviewer.toml").read_text("utf-8"))
        gemini = (root / ".gemini/agents/ck-gates-reviewer.md").read_text("utf-8")
        self.assertNotIn("write_file", gemini)
        self.assertNotIn("run_shell_command", gemini)
        self.assertIn('tools: ["read", "search"]', (root / ".github/agents/ck-gates-reviewer.agent.md").read_text("utf-8"))
        self.assertIn("REVIEW.md", claude)
        self.assertTrue((root / ".ck-adlc/modules/module-gates/review/REVIEW.md").is_file())
        self.assertIn("ck-gates-reviewer", (root / ".claude/commands/ck/review.md").read_text("utf-8"))


class PolicyTest(TempDirMixin, unittest.TestCase):
    """2.8: the organization policy makes module-gates a gate that the project can neither remove nor weaken."""

    def test_project_cannot_remove_module_or_drop_verifier(self):
        root = make_repo(self.base, "proj")
        shutil.copytree(GATES, root / "module-gates", ignore=shutil.ignore_patterns("__pycache__"))
        policy = json.loads((Path(__file__).resolve().parents[1] / "docs/examples/adlc.org.json").read_text("utf-8"))
        self.assertEqual(policy["enforced"]["modules"]["required"], ["module-gates"])
        del policy["enforced"]["modules"]["sources"]      # the example allows only modules from the organization repo
        (root / "policy").mkdir()
        (root / "policy/org.json").write_text(json.dumps(policy), encoding="utf-8")
        for args in (("install", "--yes", "--adapter", "claude"), ("module", "add", "./module-gates", "--yes")):
            r = self.ck(root, *args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        cfg = json.loads((root / "adlc.config.json").read_text("utf-8"))
        (root / "adlc.config.json").write_text(json.dumps({"extends": "./policy/org.json", **cfg}), encoding="utf-8")
        r = self.ck(root, "module", "remove", "module-gates")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("module-gates is required", r.stdout + r.stderr)
        # grow list: the project may add a verifier, and the enforced value stays despite an attempt to narrow it
        for kinds, want in ((["lint"], ["lint", "typecheck", "test"]), (["build"], ["lint", "typecheck", "test", "build"])):
            self.ck(root, "config", "set", "gates.verify.kinds", json.dumps(kinds), "--project")
            r = self.ck(root, "config", "gates.verify.kinds", "--json")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            keys = json.loads(r.stdout)["keys"]
            value = (keys[0] if isinstance(keys, list) else keys["gates.verify.kinds"])["value"]
            self.assertEqual(sorted(value), sorted(want))



class InfoTest(TempDirMixin, unittest.TestCase):
    """ADR-0009: ck info says when the shared finish is off or the gate has no commands."""

    def info(self, root):
        r = self.ck(root, "info", "--json")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return "\n".join(json.loads(r.stdout)["warnings"])

    def test_warnings(self):
        root = make_repo(self.base, "proj")
        self.assertEqual(self.ck(root, "install", "--yes", "--adapter", "claude").returncode, 0)
        self.assertIn("shared finish is off", self.info(root))
        shutil.copytree(GATES, root / "module-gates", ignore=shutil.ignore_patterns("__pycache__"))
        self.assertEqual(self.ck(root, "module", "add", "./module-gates", "--yes").returncode, 0)
        warnings = self.info(root)
        self.assertNotIn("shared finish is off", warnings)
        self.assertIn("module-gates: no verifier commands", warnings)
        self.ck(root, "config", "set", "gates.verify.commands", json.dumps({"test": "make check"}), "--project")
        self.assertNotIn("no verifier commands", self.info(root))


if __name__ == "__main__":
    unittest.main()
