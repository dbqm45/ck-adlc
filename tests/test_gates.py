"""module-gates (plan działania 2.1–2.2, ADR-0009): weryfikatory w hooku `stop`, limit rund, eskalacja.

Moduł z `modules/module-gates` jest kopiowany do repo testowego i dodawany ścieżką. Projekt testowy to
pakiet Pythona z testem unittest, więc `ck init --facts` wykrywa komendę testów sam."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from helpers import SRC, TempDirMixin, git, make_repo

from ck import modules

GATES = Path(__file__).resolve().parents[1] / "modules" / "module-gates"
TEST = """import unittest
from pathlib import Path


class T(unittest.TestCase):
    def test_value(self):
        with open(Path(__file__).parent.parent / ".git" / "runs.txt", "a") as f:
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


class GatesBase(TempDirMixin, unittest.TestCase):
    """Repo z module-gates; bez testów."""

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

    def ok(self, *args):
        r = self.ck(self.root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def hook(self, event, data):
        env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=str(self.home))
        payload = {"cwd": str(self.root), "session_id": "s1", **data}
        return subprocess.run([sys.executable, "-m", "ck", "hook", event, "--host", "claude"], cwd=self.root,
                              env=env, input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8")

    def stop(self, active=False):
        r = self.hook("stop", {"stop_hook_active": active, "last_assistant_message": "gotowe"})
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["reason"] if r.stdout.strip() else None

    def pre(self, tool, tool_input):
        """Kod wyjścia i stderr hooka pre-tool (2 = odmowa)."""
        r = self.hook("pre-tool", {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input})
        return r.returncode, r.stderr

    def runs(self) -> int:
        p = self.root / ".git" / "runs.txt"
        return len(p.read_text()) if p.exists() else 0

    def break_code(self):
        (self.root / "calc.py").write_text("def value():\n    return 2\n", encoding="utf-8")



class VerifierTest(GatesBase):
    """2.1–2.2: weryfikatory, rundy, eskalacja."""

    def test_clean_tree_runs_nothing(self):
        self.assertIsNone(self.stop())
        self.assertEqual(self.runs(), 0)

    def test_red_blocks_with_output_and_exit_route(self):
        self.break_code()
        reason = self.stop()
        self.assertIn("module-gates: weryfikatory nie przechodzą", reason)
        self.assertIn("python -m unittest discover -s tests", reason)
        self.assertIn("AssertionError: 2 != 1", reason)
        self.assertIn("Nie usuwaj, nie wyłączaj", reason)
        self.assertIn("runda 1 z 2", reason)

    def test_rounds_escalation_then_pass(self):
        self.break_code()
        out = [self.stop(active=i > 0) for i in range(4)]
        self.assertIn("runda 1 z 2", out[0])
        self.assertIn("runda 2 z 2", out[1])
        self.assertIn("Limit rund wyczerpany", out[2])
        self.assertIsNone(out[3])
        self.assertEqual(self.runs(), 3)

    def test_fix_passes_and_green_is_remembered(self):
        self.break_code()
        self.assertIsNotNone(self.stop())
        (self.root / "calc.py").write_text("def value():\n    return 1  # poprawka\n", encoding="utf-8")
        self.assertIsNone(self.stop(active=True))
        runs = self.runs()
        self.assertIsNone(self.stop())                   # ten sam stan: bez ponownego uruchomienia
        self.assertEqual(self.runs(), runs)
        (self.root / "nowy.txt").write_text("x", encoding="utf-8")
        self.assertIsNone(self.stop())                   # nowy stan: testy jeszcze raz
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
        git(self.root, "commit", "-qam", "zepsute")
        self.assertIn("weryfikatory nie przechodzą", self.stop())

    def test_own_command_from_settings(self):
        self.ok("config", "set", "gates.verify.commands", json.dumps({"lint": "python -c \"raise SystemExit(3)\""}),
                "--project")
        (self.root / "nowy.txt").write_text("x", encoding="utf-8")
        reason = self.stop()
        self.assertIn("lint: `python -c", reason)
        self.assertIn("kodem 3", reason)

    def test_missing_tool_escalates(self):
        self.ok("config", "set", "gates.verify.commands", json.dumps({"test": "ck-nie-ma-takiej-komendy"}),
                "--project")
        (self.root / "nowy.txt").write_text("x", encoding="utf-8")
        reason = self.stop()
        self.assertIn("Moduł zgłasza sprawę do człowieka", reason)
        self.assertIn("weryfikator nie uruchomił się", reason)
        self.assertIsNone(self.stop(active=True))

    def test_kinds_select_verifiers(self):
        self.ok("config", "set", "gates.verify.commands", json.dumps({"build": "python -c \"raise SystemExit(4)\""}),
                "--project")
        (self.root / "nowy.txt").write_text("x", encoding="utf-8")
        self.assertIsNone(self.stop())                   # build nie jest w domyślnych rodzajach
        self.ok("config", "set", "gates.verify.kinds", json.dumps(["lint", "typecheck", "test", "build"]),
                "--project")
        self.assertIn("build: `python -c", self.stop())


class ScopeTest(GatesBase):
    """2.3: ścieżki chronione i dozwolone."""

    def test_protected_path_blocks_write_and_shell(self):
        self.ok("config", "set", "gates.scope.protectedPaths", json.dumps(["ci/**"]), "--project")
        code, err = self.pre("Write", {"file_path": str(self.root / "ci" / "a.yml"), "content": "x"})
        self.assertEqual(code, 2)
        self.assertIn("ci/a.yml jest chroniony", err)
        self.assertIn("Nie rozszerzaj go sam", err)
        self.assertEqual(self.pre("Bash", {"command": "echo x > ci/b.yml"})[0], 2)
        self.assertEqual(self.pre("Write", {"file_path": str(self.root / "calc.py"), "content": "x"})[0], 0)
        self.assertEqual(self.pre("Bash", {"command": "cat ci/a.yml"})[0], 0)

    def test_allowed_paths(self):
        self.ok("config", "set", "gates.scope.allowedPaths", json.dumps(["calc.py", "tests/**"]), "--project")
        self.assertEqual(self.pre("Write", {"file_path": str(self.root / "tests" / "t.py"), "content": "x"})[0], 0)
        code, err = self.pre("Write", {"file_path": "README.md", "content": "x"})
        self.assertEqual(code, 2)
        self.assertIn("poza dozwolonymi ścieżkami", err)

    def test_stop_escalates_once_per_change(self):
        self.ok("config", "set", "gates.scope.protectedPaths", json.dumps(["ci/**"]), "--project")
        (self.root / "ci").mkdir()
        (self.root / "ci" / "a.yml").write_text("x", encoding="utf-8")
        reason = self.stop()
        self.assertIn("Moduł zgłasza sprawę do człowieka", reason)
        self.assertIn("pliki poza zakresem: ci/a.yml", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())                    # ta sama sprawa: człowiek już wie
        (self.root / "ci" / "b.yml").write_text("x", encoding="utf-8")
        self.assertIn("ci/a.yml, ci/b.yml", self.stop())


class TestProtectionTest(GatesBase):
    """2.4: wyłączanie, usuwanie i ubywanie testów."""

    TEST_FILE = "tests/test_calc.py"

    def edit_test(self, old, new):
        p = self.root / self.TEST_FILE
        p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")

    def test_pre_tool_blocks_skip_in_existing_test(self):
        path = str(self.root / self.TEST_FILE)
        code, err = self.pre("Edit", {"file_path": path, "old_string": "    def test_value",
                                      "new_string": "    @unittest.skip('później')\n    def test_value"})
        self.assertEqual(code, 2)
        self.assertIn("zmiana wyłącza test", err)
        self.assertIn("raportem dla człowieka", err)
        new_file = str(self.root / "tests" / "test_new.py")
        self.assertEqual(self.pre("Write", {"file_path": new_file, "content": "@unittest.skip('x')"})[0], 0)
        self.assertEqual(self.pre("Edit", {"file_path": path, "old_string": "1)", "new_string": "1, 'opis')"})[0], 0)

    def test_stop_blocks_skip_then_escalates_once(self):
        self.edit_test("    def test_value", "    @unittest.skip('później')\n    def test_value")
        out = [self.stop(active=i > 0) for i in range(4)]
        self.assertIn("osłabione testy: tests/test_calc.py: dodany znacznik wyłączający test (1)", out[0])
        self.assertIn("runda 1 z 2", out[0])
        self.assertIn("Limit rund wyczerpany", out[2])
        self.assertIsNone(out[3])
        self.assertIsNone(self.stop())                    # przekazane człowiekowi: kolejna tura przechodzi

    def test_deleted_test_file(self):
        (self.root / self.TEST_FILE).unlink()
        self.assertIn("tests/test_calc.py: plik testów usunięty", self.stop())

    def test_removed_test_function(self):
        self.edit_test("    def test_value(self):", "    def helper(self):")
        self.assertIn("ubyło testów (1)", self.stop())

    def test_renamed_and_added_tests_pass(self):
        self.edit_test("    def test_value(self):", "    def test_value_is_one(self):")
        self.assertIsNone(self.stop())


if __name__ == "__main__":
    unittest.main()
