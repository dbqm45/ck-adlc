import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"


HOME = tempfile.mkdtemp(prefix="ck-home-")      # person layer away from the real ~/.ck-adlc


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

    def test_info_says_where_the_package_is(self):
        with tempfile.TemporaryDirectory() as d:       # module scripts run by the agent import `ck` from there
            data = json.loads(run_ck("info", "--json", "--offline", cwd=d).stdout)
            self.assertEqual(Path(data["package"]).resolve(), SRC)

    def test_info_has_no_lessons_line_without_module_gates(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["git", "init", "-q", d], check=True)
            log = Path(d) / ".git/ck-adlc/hooks/log.jsonl"
            log.parent.mkdir(parents=True)
            log.write_text("".join(json.dumps({"t": t, "event": "pre-tool", "session": str(t), "result": "block",
                                               "module": "module-gates", "kind": "scope", "subjects": ["a"]}) + "\n"
                                   for t in (1, 2)), encoding="utf-8")
            self.assertEqual(run_ck("install", "--yes", "--adapter", "claude", cwd=d).returncode, 0)
            self.assertNotIn("repeated mistake", run_ck("info", "--offline", cwd=d).stdout)
            self.assertNotIn("lessons", json.loads(run_ck("info", "--offline", "--json", cwd=d).stdout))

    def test_module_usage_errors(self):
        r = run_ck("module", "unknown")
        self.assertEqual(r.returncode, 2)
        self.assertIn("usage: ck module", r.stderr)

    def test_guard_without_hook_input_denies(self):
        r = run_ck("guard", "bash")                      # empty stdin: the guard fails closed, it does not let through
        self.assertEqual(r.returncode, 2)
        self.assertIn("refused", r.stderr)

    def test_install_modes_are_exclusive(self):
        self.assertEqual(run_ck("install", "--private", "--shared").returncode, 2)


if __name__ == "__main__":
    unittest.main()
