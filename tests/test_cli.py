import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


HOME = tempfile.mkdtemp(prefix="ck-home-")      # warstwa osoby z dala od prawdziwego ~/.ck-adlc


def run_ck(*args, cwd=None):
    env = dict(os.environ, PYTHONPATH=str(SRC), PYTHONIOENCODING="utf-8", CK_HOME=HOME)
    return subprocess.run([sys.executable, "-m", "ck", *args], cwd=cwd, env=env,
                          capture_output=True, text=True, encoding="utf-8")


class CliTest(unittest.TestCase):
    def test_version(self):
        r = run_ck("--version")
        self.assertEqual(r.returncode, 0)
        self.assertIn("ck-adlc", r.stdout)

    def test_no_command_is_usage_error(self):
        self.assertEqual(run_ck().returncode, 2)

    def test_info_json_outside_repo(self):
        with tempfile.TemporaryDirectory() as d:
            r = run_ck("info", "--json", cwd=d)
            self.assertEqual(r.returncode, 0, r.stderr)
            data = json.loads(r.stdout)
            self.assertIn(data["system"]["os"], {"linux", "macos", "windows"})
            self.assertIsNone(data["repo"])
            self.assertFalse(data["installed"])

    def test_info_json_in_repo(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            data = json.loads(run_ck("info", "--json", cwd=d).stdout)
            self.assertEqual(Path(data["repo"]).resolve(), Path(d).resolve())

    def test_unimplemented_commands_fail_with_usage_code(self):
        r = run_ck("module", "list")
        self.assertEqual(r.returncode, 2)
        self.assertIn("niezaimplementowane", r.stderr)

    def test_guard_without_hook_input_denies(self):
        r = run_ck("guard", "bash")                      # stdin pusty: guard zamyka się, nie przepuszcza
        self.assertEqual(r.returncode, 2)
        self.assertIn("odmowa", r.stderr)

    def test_install_modes_are_exclusive(self):
        self.assertEqual(run_ck("install", "--private", "--shared").returncode, 2)


if __name__ == "__main__":
    unittest.main()
