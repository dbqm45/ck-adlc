"""scripts/verify.py: running tests in parallel loses neither tests nor failures."""
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class VerifyTest(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("ck_verify", ROOT / "scripts" / "verify.py")
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        path, flag, names = list(sys.path), sys.dont_write_bytecode, set(sys.modules)
        self.addCleanup(lambda: [sys.modules.pop(n) for n in set(sys.modules) - names if n.startswith("vt_")])
        self.addCleanup(setattr, sys, "dont_write_bytecode", flag)
        self.addCleanup(sys.path.__setitem__, slice(None), path)

    def run_tests(self, **files: str) -> tuple[int, str]:
        for name, text in files.items():
            (self.dir / f"{name}.py").write_text(text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.mod.run_tests(sorted(files), self.dir)
        return code, out.getvalue()

    CASE = "import unittest\nclass {0}(unittest.TestCase):\n    def test_a(self): {1}\n    def test_b(self): pass\n"

    def test_all_pass(self):
        code, out = self.run_tests(vt_a=self.CASE.format("A", "pass") + self.CASE.format("B", "pass"),
                                   vt_b=self.CASE.format("A", "pass"))
        self.assertEqual(code, 0, out)
        self.assertIn("Tests: 6 of 6, classes: 3", out)

    def test_failure_is_reported(self):
        code, out = self.run_tests(vt_c=self.CASE.format("A", "self.fail('oops')"), vt_d=self.CASE.format("B", "pass"))
        self.assertEqual(code, 1)
        self.assertIn("oops", out)
        self.assertIn("Failed: vt_c.A", out)

    def test_import_error_and_lost_tests_fail(self):
        code, out = self.run_tests(vt_e="import no_such_module_here\n")
        self.assertEqual(code, 1)
        self.assertIn("no_such_module_here", out)
        code, out = self.run_tests(vt_f=self.CASE.format("A", "import os; os._exit(0)"))   # exit 0 but no result
        self.assertEqual(code, 1)
        self.assertIn("ran 0 of 2", out)

    def test_no_tests_is_an_error(self):
        self.assertEqual(self.run_tests(vt_g="")[0], 1)


if __name__ == "__main__":
    unittest.main()
