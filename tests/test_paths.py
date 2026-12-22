"""module-paths (plan działania 3.1–3.3, ADR-0010, ADR-0012): router, szybka zmiana, bug.

Moduły z `modules/module-gates` i `modules/module-paths` są kopiowane do repo testowego i dodawane ścieżką.
Weryfikatory `module-gates` dostają komendę, która zawsze przechodzi, żeby testy widziały odpowiedzi
`module-paths` (pierwsza blokada wygrywa)."""

import importlib.util
import json
import os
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
        self.assertEqual(sorted(mod.commands), ["bug", "quick", "work"])
        self.assertEqual(sorted(mod.path_skills), ["ck-path-bug", "ck-path-quick"])   # poza listą skilli
        self.assertEqual([h["event"] for h in mod.hooks], ["stop", "pre-tool"])

    def test_commands_point_to_path_skills_and_script(self):
        for name in ("work", "quick", "bug"):
            text = (PATHS / "commands" / f"{name}.md").read_text("utf-8")
            if name != "work":
                self.assertIn(f".ck-adlc/modules/module-paths/skills/ck-path-{name}/SKILL.md", text)
        self.assertIn(SCRIPT + " route", (PATHS / "commands" / "work.md").read_text("utf-8"))
        for skill in ("ck-path-quick", "ck-path-bug"):
            self.assertIn(SCRIPT, (PATHS / "skills" / skill / "SKILL.md").read_text("utf-8"))


# Tabela routingu (3.1): rodzaj, niejasność, wyrocznia, pliki, linie → ścieżka
ROUTES = [
    ("bug", False, True, ["calc.py"], 5, "bug"),
    ("bug", False, True, ["calc.py", "tests/test_calc.py"], 30, "bug"),
    ("bug", False, False, ["calc.py"], 5, "plan"),                       # nie da się odtworzyć testem
    ("bug", True, True, ["calc.py"], 5, "ask"),
    ("bug", False, True, ["src/auth/login.py"], 3, "plan"),              # zasięg: auth
    ("bug", False, True, ["db/migrations/0002.sql"], 3, "plan"),         # zasięg: migracja
    ("story", False, True, ["calc.py"], 20, "quick"),                    # etykieta story, ale jasne i małe
    ("task", False, True, ["README.md"], 2, "quick"),
    ("task", False, False, ["docs/a.md"], 10, "quick"),                  # dokumentacja bez testów
    ("feature", False, True, ["a.py", "b.py", "c.py"], 60, "quick"),
    ("feature", False, True, ["a.py", "b.py", "c.py", "d.py", "e.py", "f.py"], 60, "plan"),   # 6 plików
    ("feature", False, True, ["a.py"], 250, "plan"),                     # 250 linii
    ("task", True, True, ["a.py"], 5, "ask"),
    ("task", False, True, ["requirements.txt"], 1, "plan"),              # zależność nigdy nie jest szybka
    ("task", False, True, ["web/package.json"], 1, "plan"),
    ("task", False, True, [".github/workflows/ci.yml"], 4, "plan"),      # CI
    ("task", False, True, ["infra/main.tf"], 4, "plan"),
    ("epic", False, True, ["a.py"], 5, "human"),
    ("spike", False, False, [], 0, "human"),
    ("story", False, True, ["src/billing.py"], 10, "plan"),              # ścieżka chroniona w projekcie
]


class RouterTest(unittest.TestCase):
    def test_routing_table(self):
        mod = load_paths_module()
        self.assertEqual(len(ROUTES), 20)
        for kind, unclear, oracle, paths, lines, want in ROUTES:
            with self.subTest(kind=kind, paths=paths, lines=lines):
                got = mod.route(kind, unclear, oracle, paths, lines, dict(mod.DEFAULTS), ["src/billing.py"])
                self.assertEqual(got["path"], want, got["reason"])

    def test_limits_from_settings(self):
        mod = load_paths_module()
        settings = {**mod.DEFAULTS, "quick.limits": {"lines": 20, "files": 2}}
        self.assertEqual(mod.route("task", False, True, ["a.py"], 30, settings, [])["path"], "plan")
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
        git(self.root, "commit", "-qm", "moduły")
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
        # bez .pyc: plik testu zmieniony w tej samej sekundzie i o tym samym rozmiarze dałby stary bajtkod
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
        r = self.hook("stop", {"stop_hook_active": active, "last_assistant_message": "gotowe"})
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
        r = self.task("start", "quick", "--title", "Opis funkcji", "--dod", "value() ma docstring.")
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout.splitlines()[0])["file"]

    def test_quick_requires_dod(self):
        r = self.task("start", "quick", "--title", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("DoD w jednym zdaniu", r.stderr)

    def test_small_change_passes_and_task_file_is_written(self):
        rel = self.start()
        self.assertTrue(rel.startswith("docs/ck/zadania/") and rel.endswith("-opis-funkcji.md"))
        self.assertIn("value() ma docstring.", (self.root / rel).read_text("utf-8"))
        self.write("calc.py", 'def value():\n    """Wartość."""\n    return 2\n')
        self.assertIsNone(self.stop())

    def test_over_limit_escalates_once(self):
        self.start()
        self.write("big.py", "".join(f"x{i} = {i}\n" for i in range(150)))
        reason = self.stop()
        self.assertIn("Moduł zgłasza sprawę do człowieka", reason)
        self.assertIn("przekroczyła szybką ścieżkę: 150 zmienionych linii (limit 100)", reason)
        self.assertIsNone(self.stop(active=True))
        self.assertIsNone(self.stop())                       # status escalated: nie wraca
        self.assertEqual(json.loads(self.task("status").stdout)["status"], "escalated")

    def test_too_many_files_and_risk_paths(self):
        self.start()
        for i in range(6):
            self.write(f"m{i}.py", "a = 1\n")
        self.assertIn("6 plików (limit 5)", self.stop())

    def test_risk_path_escalates(self):
        self.start()
        self.write("app/auth/token.py", "TTL = 5\n")
        self.assertIn("ścieżki wymagające planu: app/auth/token.py", self.stop())

    def test_dependency_escalates(self):
        self.ok("config", "set", "gates.scope.dependencies", '"off"', "--project")
        self.start()
        self.write("requirements.txt", "requests==2.32.0\n")
        self.assertIn("zależności: requirements.txt", self.stop())

    def test_no_task_means_no_path_checks(self):
        self.write("big.py", "".join(f"x{i} = {i}\n" for i in range(150)))
        self.assertIsNone(self.stop())


class BugTest(PathsBase):
    REPRO = "python -m unittest tests.test_value"
    TEST = ("import unittest\nfrom calc import value\n\n\nclass V(unittest.TestCase):\n    def test_value(self):\n"
            "        self.assertEqual(value(), 1)\n")

    def start(self):
        r = self.task("start", "bug", "--title", "Zła wartość", "--current", "value() zwraca 2.",
                      "--expected", "value() zwraca 1.", "--unchanged", "Sygnatura value().")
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
        self.assertIn("przed testem repro", err)
        self.assertEqual(self.pre_write("tests/test_value.py", self.TEST)[0], 0)      # test wolno
        self.assertEqual(self.pre_write("docs/ck/zadania/notatka.md")[0], 0)        # plik zadania wolno

    def test_fix_without_repro_blocks_stop(self):
        self.start()
        self.write("calc.py", "def value():\n    return 1\n")          # z pominięciem hooka (np. sed -i)
        self.assertIn("bez testu repro", self.stop())

    def test_repro_refuses_changed_code_and_passing_test(self):
        self.start()
        self.write("tests/test_value.py", self.TEST.replace("value(), 1", "value(), 2"))
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError")
        self.assertEqual(r.returncode, 1)
        self.assertIn("nie odtwarza błędu", r.stderr)
        self.write("tests/test_value.py", self.TEST)
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "KeyError")
        self.assertIn("nie z podanego powodu", r.stderr)
        self.write("calc.py", "def value():\n    return 1\n")
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError")
        self.assertIn("Kod zmieniono przed testem repro: calc.py", r.stderr)

    def test_full_bug_path(self):
        rel = self.start()
        self.write("tests/test_value.py", self.TEST)
        r = self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError: 2 != 1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pre_write("calc.py", "def value():\n    return 1\n")[0], 0)   # po repro wolno
        self.write("calc.py", "def value():\n    return 1\n")
        self.assertIn("poprawka bez weryfikacji", self.stop())
        r = self.task("verify")
        self.assertEqual(r.returncode, 0, r.stderr)
        text = (self.root / rel).read_text("utf-8")
        self.assertIn("Status: verified", text)
        self.assertIn("AssertionError: 2 != 1", text)                 # przed poprawką
        self.assertIn("kod wyjścia 0", text)                          # po poprawce
        self.assertIsNone(self.stop(active=True))
        # commit bez pliku zadania i testu: artefakty muszą trafić do repo
        git(self.root, "add", "calc.py")
        git(self.root, "commit", "-qm", "fix: value")
        reason = self.stop()
        self.assertIn(f"plik zadania {rel}", reason)
        self.assertIn("test repro", reason)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "test i plik zadania")
        self.assertIsNone(self.stop(active=True))

    def test_verify_requires_code_change(self):
        self.start()
        self.write("tests/test_value.py", self.TEST)
        self.assertEqual(self.task("repro", "--cmd", self.REPRO, "--expect", "AssertionError").returncode, 0)
        self.write("tests/test_value.py", self.TEST.replace("value(), 1", "value(), 2"))   # „poprawka” testu
        r = self.task("verify")
        self.assertEqual(r.returncode, 1)
        self.assertIn("kod się nie zmienił", r.stderr)

    def test_analysis_only_turn_passes(self):
        self.start()
        self.assertIsNone(self.stop())                       # pytanie do człowieka bez zmian w kodzie

    def test_active_task_blocks_new_start(self):
        self.start()
        r = self.task("start", "quick", "--title", "inne", "--dod", "x.")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Aktywne zadanie", r.stderr)


if __name__ == "__main__":
    unittest.main()
