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
        self.assertEqual(list(mod.commands), ["review", "lessons"])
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

    def log(self) -> list[dict]:
        """Records of the hook log."""
        p = self.root / ".git/ck-adlc/hooks/log.jsonl"
        return [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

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


class SubjectsTest(GatesBase):
    """Lesson loop, requirement 1: what a block was about goes to the log; decisions and red tests in work do not."""

    def last(self):
        r = self.log()[-1]
        return r["kind"], r["result"], r.get("subjects")

    def test_scope_one_per_file_before_a_write_and_at_the_end(self):
        self.ok("config", "set", "gates.scope.protectedPaths", json.dumps(["ci/**"]), "--project")
        self.pre("Bash", {"command": "echo x > ci/a.yml; echo y > ci/b.yml"})
        self.assertEqual(self.last(), ("scope", "block", ["ci/a.yml", "ci/b.yml"]))
        (self.root / "ci").mkdir()
        for name in ("a.yml", "b.yml"):
            (self.root / "ci" / name).write_text("x", encoding="utf-8")
        self.stop()
        self.assertEqual(self.last(), ("scope", "escalate", ["ci/a.yml", "ci/b.yml"]))

    def test_weakened_tests_and_merge(self):
        path = self.root / "tests" / "test_calc.py"
        self.pre("Edit", {"file_path": str(path), "old_string": "    def test_value",
                          "new_string": "    @unittest.skip('later')\n    def test_value"})
        self.assertEqual(self.last(), ("tests", "block", ["tests/test_calc.py"]))
        self.pre("Bash", {"command": "git push origin main"})
        self.assertEqual(self.last(), ("merge", "block", ["main-branch"]))
        path.unlink()
        self.stop()
        self.assertEqual(self.last(), ("tests", "block", ["tests/test_calc.py"]))

    def test_secret(self):
        (self.root / "config.py").write_text("KEY = 'AKIA" + "QWERTYUIOPASDFGH'\n", encoding="utf-8")
        self.stop()
        self.assertEqual(self.last(), ("secrets", "block", ["secret"]))

    def test_verifier_only_at_the_round_limit(self):
        self.ok("config", "set", "hooks.maxAttempts", "1", "--project")
        self.break_code()
        self.stop()
        self.assertEqual(self.last(), ("verify", "block", None))
        (self.root / "calc.py").write_text("def value():\n    return 33  # still broken\n", encoding="utf-8")
        self.stop(active=True)
        self.assertEqual(self.last(), ("verify", "escalate", ["test"]))

    def test_verifier_same_failure_again(self):
        self.break_code()
        self.stop()
        (self.root / "other.py").write_text("x = 1\n", encoding="utf-8")
        self.stop(active=True)
        self.assertEqual(self.last(), ("verify-repeat", "escalate", ["test"]))

    def test_matters_for_a_decision_have_none(self):
        (self.root / "requirements.txt").write_text("a==1\n", encoding="utf-8")
        self.stop()
        self.assertEqual(self.last(), ("deps", "escalate", None))
        (self.root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
        self.stop()
        self.assertEqual(self.last(), ("verifiers", "escalate", None))
        (self.root / "auth").mkdir()
        (self.root / "auth" / "a.py").write_text("x = 1\n", encoding="utf-8")
        self.stop()
        self.assertEqual(self.last(), ("sast", "escalate", None))


class ReviewCommentTest(GatesBase):
    """Lesson loop, requirement 2: categories of the reviewer's comments."""

    def review(self, *comments, cwd=None):
        args = [a for c in comments for a in ("--comment", c)]
        return subprocess.run([sys.executable, str(GATES / "hooks" / "scope.py"), "review", "--verdict", "important",
                               "--important", str(len(comments)), *args], cwd=cwd or self.root,
                              capture_output=True, text=True, encoding="utf-8",
                              env=dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8"))

    def test_folder_is_the_same_however_the_path_is_written(self):
        r = self.review("edge-case|./src/x/a.py|empty list", f"edge-case|{self.root / 'src' / 'x' / 'b.py'}|n",
                        "edge-case|src\\x\\c.py|n", "edge-case|src/x/d.py:12|n", "edge-case|src/`x`/d.py|n",
                        "other|src/x/a.py|n", "security|top.py|n", cwd=self.root / "tests")
        self.assertEqual(r.returncode, 0, r.stderr)
        verdict, *found = self.log()
        self.assertEqual((verdict["action"], verdict["important"]), ("review", 7))
        self.assertEqual({c["action"] for c in found}, {"review-comment"})
        self.assertEqual([(c["kind"], c.get("subjects")) for c in found],
                         [("edge-case", ["src/x"])] * 4 + [("edge-case", ["src/_x_"]), ("other", None),
                                                           ("security", ["."])])
        self.assertEqual(found[0]["note"], "empty list")

    def test_version_of_the_module_is_logged(self):
        """Sending lessons, requirement 8."""
        self.review("edge-case|a.py|n")
        version = json.loads((GATES / "ck-module.json").read_text("utf-8"))["version"]
        self.assertEqual([r["version"] for r in self.log()], [version, version])

    def test_unknown_category_is_a_usage_error_and_saves_nothing(self):
        r = self.review("edge-case|a.py|n", "style|a.py|n")
        self.assertEqual(r.returncode, 2)
        self.assertIn("missing-test, edge-case, error-handling, security, spec-mismatch, broken-behavior, "
                      "compatibility, other", r.stderr)
        self.assertEqual(self.review("edge-case").returncode, 2)
        self.assertEqual(self.log(), [])

    def test_secret_in_a_note_is_masked(self):
        key = "AKIA" + "QWERTYUIOPASDFGH"
        self.assertEqual(self.review(f"security|a.py|key {key} in code").returncode, 0)
        note = self.log()[-1]["note"]
        self.assertNotIn(key, note)
        self.assertIn("hidden secret", note)

    def test_three_comments_are_one_review(self):
        self.review("edge-case|a.py|n", "security|b.py|n", "other|c.py|n")
        data = json.loads(self.ok("info", "--stats", "--json").stdout)["paths"]["(no path)"]
        self.assertEqual((data["reviews"], data["reviewVetoes"]), (1, 1))

    def test_categories_are_the_same_everywhere(self):
        spec = importlib.util.spec_from_file_location("gates_scope", GATES / "hooks" / "scope.py")
        scope = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(scope)
        for rel in ("review/REVIEW.md", "agents/gates-reviewer.md", "commands/review.md"):
            text = (GATES / rel).read_text("utf-8")
            self.assertEqual([c for c in scope.CATEGORIES if c not in text], [], rel)


class LessonMergeTest(GatesBase):
    """Lesson loop, requirement 11: a human merges lessons, also with `gates.merge.agent = "ff-only"`."""

    LESSON = "docs/ck/lessons/x.md"

    def setUp(self):
        super().setUp()
        git(self.root, "checkout", "-q", self.main)
        git(self.root, "branch", "-M", "main")
        self.ok("config", "set", "gates.merge.agent", "ff-only", "--project")
        self.remote = self.base / "remote.git"
        git(self.base, "init", "-q", "--bare", "-b", "main", str(self.remote))
        git(self.root, "remote", "add", "origin", str(self.remote))
        git(self.root, "push", "-q", "-u", "origin", "main")
        self.commit("plain", "plain.py")
        self.commit("ck/lesson-x", self.LESSON)
        git(self.root, "checkout", "-qb", "other")                     # the same commit under another name
        git(self.root, "checkout", "-q", "main")

    def commit(self, branch, rel):
        git(self.root, "checkout", "-qb", branch, "main")
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text("x\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", branch)

    def run_pre(self, cmd):
        return self.pre("Bash", {"command": cmd})

    def refused(self, *commands, why="a human merges lessons"):
        for cmd in commands:
            with self.subTest(cmd):
                code, err = self.run_pre(cmd)
                self.assertEqual(code, 2, cmd)
                self.assertIn(why, err)

    def passes(self, *commands):
        for cmd in commands:
            with self.subTest(cmd):
                code, err = self.run_pre(cmd)
                self.assertEqual(code, 0, err)

    def test_push_and_merge_with_a_lesson_are_refused(self):
        sha = git(self.root, "rev-parse", "other").stdout.strip()
        self.refused("git push origin ck/lesson-x:main", "git push origin other:refs/heads/main",
                     f"git push origin {sha}:main",
                     f"git push {self.remote.as_posix()} other:main", "git push -o ci.skip origin other:heads/main",
                     "git merge --ff-only ck/lesson-x", "git merge --ff-only other > out.txt", "git merge --ff-only " + sha)
        git(self.root, "checkout", "-q", "other")
        self.refused("git push origin HEAD:main", "git push origin @:main")

    def test_main_after_a_local_merge_is_refused(self):
        git(self.root, "merge", "-q", "--ff-only", "ck/lesson-x")
        self.refused("git push", "git push origin", "git push origin main", "git push origin HEAD", "git push origin :",
                     "git push origin 'refs/heads/*:refs/heads/*'")

    def test_branch_that_tracks_main(self):
        git(self.root, "checkout", "-q", "other")
        git(self.root, "branch", "-q", "--set-upstream-to", "origin/main")
        git(self.root, "config", "push.default", "upstream")
        self.refused("git push")

    def test_lesson_removed_again_and_merge_commit_still_count(self):
        git(self.root, "checkout", "-q", "other")
        git(self.root, "rm", "-q", self.LESSON)
        git(self.root, "commit", "-qm", "remove")
        self.refused("git push origin other:main")

    def test_chained_commands(self):
        self.refused("git checkout main && git merge --ff-only ck/lesson-x && git push origin main",
                     "git merge --ff-only plain && git reset --hard other; git push origin main",
                     "git branch tmp other && git push origin main")
        self.refused("git branch tmp plain && git push origin tmp:main", why="cannot resolve tmp")
        git(self.root, "checkout", "-q", "other")
        self.refused("git checkout main && git merge --ff-only plain", "git checkout - && git merge --ff-only plain",
                     "npm test && git push origin main")
        self.passes("git push origin main | tail -3", "git push origin main 2>&1", "git checkout -b more && git push")

    def test_uncommitted_lesson_in_a_chained_command(self):
        chain = "git add -A && git commit -m x && git push origin main"
        self.passes(chain)
        self.refused(f"echo x > {self.LESSON} && {chain}")
        (self.root / self.LESSON).parent.mkdir(parents=True)
        (self.root / self.LESSON).write_text("x\n", encoding="utf-8")
        self.refused(chain, "git commit -am x && git push origin main")
        self.passes("git push origin main", "git add -A && git commit -m x && git push origin plain")

    def test_lessons_received_from_projects(self):
        """Sending lessons, requirement 11."""
        self.commit("lesson/x", "docs/ck/lessons/received/x.md")
        self.refused("git push origin lesson/x:main", "git push origin HEAD:main")
        git(self.root, "checkout", "-q", "main")
        self.refused("git merge --ff-only lesson/x")
        for command in ("resolve x --result done", "sent x --url https://example.com/1"):
            self.refused(f"python .ck-adlc/x/lessons.py {command} && git commit -am x && git push origin main")
        self.passes("python modules/module-gates/hooks/lessons.py resolve x --result done",
                    "python modules/module-gates/hooks/lessons.py received && git push origin main")

    def test_api_write_of_a_lesson_file(self):
        """Sending lessons, requirement 11: without a branch GitHub writes to the main branch."""
        url = "repos/o/r/contents/docs/ck/lessons/received/x.md"
        body = "-f message=m -f content=eA=="
        self.refused(f"gh api -X PUT {url} {body}", f"gh api -X PUT {url} {body} -f branch=main",
                     f"gh api {url} -XPUT {body} --raw-field branch=refs/heads/main",
                     f"gh api --method=PUT /{url} --input f.json",
                     f"gh api --method DELETE {url} -f sha=1", f"gh api {url} {body}",
                     f"gh api -X PUT {url} {body} -f branch=$B",
                     f"GH_TOKEN=x gh api -X PUT {url.replace('docs/ck', 'docs%2Fck')} {body}",
                     f"gh api {url} --field=branch=main",
                     f"gh api -X PUT '{url}?branch=main' {body}",
                     f"gh api -X PUT {url} {body} -F branch=lesson/x -F branch=main",
                     f"echo branch=lesson/x; gh api -X PUT {url} {body}", f"gh api -X PUT {url} \\\n {body}",
                     f"gh api -X PUT {url} -f content=\"$(base64 x | tr -d y)\"",
                     f"gh api -X PUT {url.replace('received/', '')} {body}")
        self.passes(f"gh api -X PUT {url} {body} -f branch=lesson/x", f"gh api -X PUT {url} -fbranch=lesson/x {body}",
                    f"gh api -X PUT {url} -f content=\"$(base64 x | tr -d y)\" --field branch=lesson/x",
                    f"gh api {url}", f"gh api '{url}?ref=main'", f"gh api -X GET {url} -f ref=main",
                    f"gh api -X PUT repos/o/r/contents/docs/a.md {body}",
                    f"gh api repos/o/r/pulls -f title=t -f head=lesson/x -f base=main -f body='adds {url}'")

    def test_gh_is_found_wherever_the_shell_runs_it(self):
        """Sending lessons, requirement 11, and the older rules for `gh pr merge` and `gh api … /merge`."""
        forms = ("r=$({})", "echo $({})", 'echo "$({})"', "echo `{}`", "({})", "{{ {}; }}", "if {}; then echo x; fi", "! {}",
                 "time {}", "timeout 9 {}", "env -i {}", "env X=1 {}", 'bash -c "{}"', "timeout 9 bash -lc '{}'",
                 "eval '{}'",
                 "echo x | xargs {}", "echo x | xargs -I{{}} sh -c '{}'", "bash <<'EOF'\n{}\nEOF", "cat <<EOF\n$({})\nEOF",
                 "echo \"it's\" && {}", "cat <<'EOF'\nit's\nEOF\n{}", "echo x # it's\n{}", "diff <({}) y", "2>/dev/null {}",
                 "/usr/bin/{}", "echo 'open; {}")
        write = "gh api -X PUT repos/o/r/contents/docs/ck/lessons/received/x.md -f message=m -f content=eA=="
        for command, why in ((write, "gh api writes a lesson file"), ("gh pr merge 5", "gh pr merge merges"),
                             ("gh api -X PUT repos/o/r/pulls/5/merge", "gh api merges")):
            self.refused(*(f.format(command) for f in forms), why=why)
        self.refused(write.replace("gh api", "gh -R o/r api"), write.replace("-X PUT", "2>&1 -X PUT"),
                     write.replace("-X PUT", "-iXPUT"), "echo repos/o/r/contents/docs/ck/lessons/x.md | xargs gh api -X PUT",
                     why="gh api writes a lesson file")
        self.refused("gh pr -R o/r merge 5", "gh -R o/r pr merge 5", why="gh pr merge merges")
        self.refused("gh api --method=PUT repos/o/r/pulls/5/merge", "gh api repos/o/r/merges -f base=main -f head=x",
                     why="gh api merges")
        self.refused("r=$(git push origin other:main)", 'bash -c "git push --all"', why="")

    def test_what_hides_the_next_line_from_the_reader(self):
        merge = "gh pr merge 5"
        self.refused(f"let a=1<<2\n{merge}", f"echo ${{x:-<<y}}\n{merge}", f"cat <<EOF\nx\n{merge}",       # not a heredoc
                     f"cat <<<EOF\n{merge}\nEOF", f"echo x # it's\n{merge} # it's",
                     f"echo $'a\\'b' && {merge} && echo 'x'", f"bash -c $'cd x\\n{merge}'", f"$'gh' {merge[3:]}",
                     why="gh pr merge merges")
        self.passes("echo $'it\\'s; gh pr merge 5'", "cat <<<'gh pr merge 5'", f"cat > x <<EOF\n{merge}\nEOF")

    def test_lesson_branch_is_one_that_the_feature_creates(self):
        write = "gh api -X PUT repos/o/r/contents/docs/ck/lessons/received/x.md -f message=m"
        self.refused(*(f"{write} -f branch={b}" for b in ("heads/main", "refs/heads/main", "develop", "' main'",
                                                          "heads/lesson/x",
                                                         "lesson/$X", "lesson/", "@file")),
                     f"{write} -f branch=lesson/x --input body.json", why="gh api writes a lesson file")
        self.passes(f"{write} -f branch=ck/lesson-x", f"r=$({write} -f branch=lesson/module-gates-scope-1a2b3c4d)",
                    f"{write} -f content=$(base64 x | tr -d y) -f branch=lesson/x")
        self.ok("config", "set", "gates.merge.branches", '["main", "lesson/x"]', "--project")     # a main branch
        self.refused(f"{write} -f branch=lesson/x", why="gh api writes a lesson file")

    def test_text_about_gh_is_not_a_command(self):
        write = "gh api -X PUT repos/o/r/contents/docs/ck/lessons/received/x.md"
        self.passes("gh pr view 5", "gh pr list && gh api repos/o/r/pulls/5/merge", f"git commit -m 'Use {write}'",
                    f"git commit -m 'gh pr merge; {write}'", f"git commit -m \"$(cat <<'EOF'\nDon't run\n{write}\nEOF\n)\"",
                    f"gh pr create --title t --body '{write}'", f"grep -rn '{write}' .",
                    "gh pr diff 5 | grep docs/ck/lessons",
                    f"r=$({write.replace('-X PUT ', '')} --jq .content | base64 -d)")

    def test_fetch_in_the_same_command(self):
        # known before the command, but the fetch in it can bring lesson commits
        git(self.root, "push", "-q", "origin", "plain:feature")
        git(self.root, "fetch", "-q", "origin", "feature")
        self.refused("git fetch origin ck/lesson-y && git merge --ff-only FETCH_HEAD && git push origin main",
                     "git fetch && git merge --ff-only origin/feature && git push origin main",
                     "git remote update; git push origin origin/feature:main",
                     "git fetch origin && git reset --hard origin/feature && git push origin main",
                     "git fetch origin ck/lesson-y:plain && git push origin plain:main",
                     "git pull origin feature", "git pull origin feature && git push origin main",
                     "git pull origin plain && git push origin HEAD:main",
                     why="run git fetch as a separate command")
        self.passes("git fetch && git merge --ff-only origin/main", "git fetch origin main && git push origin main",
                    "git fetch -q && git merge --ff-only plain && git push origin main", "git pull origin main",
                    "git pull --ff-only && git push origin main", "git merge --ff-only origin/feature",
                    "git fetch origin feature && git push origin plain")

    def test_line_continuation_and_push_after_a_switch(self):
        self.refused("git push \\\n  origin other:main", "git push origin \\\r\n other:main")
        git(self.root, "branch", "-q", "--set-upstream-to", "origin/main", "other")
        git(self.root, "config", "push.default", "upstream")
        self.refused("git checkout other && git push")

    def test_unknown_source_is_refused(self):
        self.refused("git push origin nothing:main", "git merge --ff-only nothing", why="cannot resolve nothing")

    def test_without_lessons_or_after_the_human_merged_it_works_as_before(self):
        self.passes("git push origin plain:main", "git merge --ff-only plain", "git push origin main", "git push",
                    "git checkout main && git merge --ff-only plain && git push origin main",
                    "git push -u origin ck/lesson-x", "git merge --ff-only origin/main", "git pull --ff-only")
        git(self.root, "push", "-q", "origin", "ck/lesson-x:main")      # the human
        git(self.root, "fetch", "-q")
        self.passes("git merge --ff-only origin/main", "git push origin ck/lesson-x:main",
                    "git checkout main && git merge --ff-only origin/main && git push origin main")

    def test_default_setting_refuses_too(self):
        self.ok("config", "set", "gates.merge.agent", "deny", "--project")
        self.assertEqual(self.run_pre("git push origin ck/lesson-x:main")[0], 2)
        git(self.root, "checkout", "-q", "plain")
        self.refused("git checkout main && git merge ck/lesson-x")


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
