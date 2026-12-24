"""scripts/verify.py: running tests in parallel loses neither tests nor failures."""
import contextlib
import importlib.util
import io
import re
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

    def run_tests(self, part=(1, 1), **files: str) -> tuple[int, str]:
        self.write(**files)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = self.mod.run_tests(sorted(files), self.dir, part)
        return code, out.getvalue()

    def write(self, **files: str) -> Path:
        for name, text in files.items():
            (self.dir / f"{name}.py").write_text(text, encoding="utf-8")
        return self.dir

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

    def test_parts_lose_no_class_and_repeat_none(self):
        classes = "".join(self.CASE.format(f"C{i}", "print('ran', __class__.__name__)") for i in range(5))
        found = self.mod.collect(["vt_h"], [self.write(vt_h=classes)])
        parts = [self.mod.in_part(found, (k, 3)) for k in (1, 2, 3)]
        self.assertEqual(sorted(n for p in parts for n in p), sorted(found))
        self.assertEqual(sorted(map(len, parts)), [1, 2, 2])
        code, out = self.run_tests(part=(2, 3), vt_h=classes)
        self.assertEqual(code, 0, out)
        self.assertIn("Part 2 of 3", out)
        self.assertIn("Tests: 4 of 4, classes: 2", out)
        self.assertEqual(self.run_tests(part=(7, 7), vt_h=classes)[0], 1)    # an empty part is not a pass

    def test_part_from_the_command_line(self):
        self.assertEqual(self.mod.part_of([]), (1, 1))
        self.assertEqual(self.mod.part_of(["--part", "2/3"]), (2, 3))
        for bad in (["--part"], ["--part", "0/2"], ["--part", "3/2"], ["--part", "x"], ["2/3"], ["--part", "1/2", "x"]):
            with self.subTest(bad=bad):
                self.assertIsNone(self.mod.part_of(bad))
                self.assertEqual(self.mod.main(["test", *bad]), 2)

    def test_ci_runs_every_part(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")
        self.assertIn("python scripts/verify.py test --part ${{ matrix.part }}", ci)
        parts = {}
        for system, version, part in re.findall(r"os: ([\w-]+), python: \"([\d.]+)\", part: (\d+/\d+)", ci):
            parts.setdefault((system, version), []).append(part)
        self.assertEqual(set(parts), {(s, v) for s in ("ubuntu-latest", "macos-latest", "windows-latest") for v in ("3.10", "3.13")})
        for key, got in parts.items():
            with self.subTest(key=key):
                self.assertEqual(got, [f"{k}/{len(got)}" for k in range(1, len(got) + 1)])

    def test_no_tests_is_an_error(self):
        self.assertEqual(self.run_tests(vt_g="")[0], 1)


if __name__ == "__main__":
    unittest.main()
