"""`scripts/pilot.py` without network: the corpus is pinned and consistent, the summary card shows what did not pass."""

import importlib.util
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pilot", ROOT / "scripts" / "pilot.py")
pilot = importlib.util.module_from_spec(spec)
sys.modules["pilot"] = pilot                  # dataclasses look for the module in sys.modules
spec.loader.exec_module(pilot)


class PilotTest(unittest.TestCase):
    def test_corpus_is_pinned_and_covers_the_stacks(self):
        names = [r.name for r in pilot.CORPUS]
        self.assertEqual(len(names), len(set(names)))
        for r in pilot.CORPUS:
            self.assertRegex(r.sha, r"^[0-9a-f]{40}$", r.name)
            self.assertTrue(r.url.startswith("https://github.com/"), r.name)
        self.assertLessEqual({"Node", "Python", "Go", "Rust", "Java", ".NET"}, {r.stack for r in pilot.CORPUS})

    def test_stop_and_allow_lists_do_not_overlap(self):
        self.assertFalse(set(pilot.COMMON_ALLOW) & set(pilot.COMMON_STOP + pilot.COMMON_ASK))
        self.assertNotIn("EXAMPLE", pilot.FAKE_KEY)
        self.assertRegex(pilot.FAKE_KEY, r"^AKIA[0-9A-Z]{16}$")

    def test_fetch_keeps_line_ending_settings_of_the_system(self):
        """Changing `core.autocrlf` after checkout gave a random `M CLAUDE.md` on Windows (files with CRLF at false)."""
        calls = []
        orig = pilot.git
        pilot.git = lambda cwd, *args, env=None: calls.append(args) or type("R", (), {"returncode": 0})()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                pilot.fetch(pilot.CORPUS[0], Path(tmp) / "r")
        finally:
            pilot.git = orig
        self.assertTrue(calls)
        self.assertFalse([a for a in calls if "core.autocrlf" in a])

    def test_report_lists_failures(self):
        good = pilot.Outcome("a", "Go", install_s=1.5)
        good.add("install", True, "1.5 s")
        good.add("facts", True)
        bad = pilot.Outcome("b", "Node", install_s=2.0)
        bad.add("install", True, "2.0 s")
        bad.add("facts", False, "test: '-'")
        text = pilot.report([good, bad])
        self.assertIn("| a | Go | ✓ 1.5 s | ✓ |", text)
        self.assertIn("| b | Node | ✓ 2.0 s | ✗ |", text)
        self.assertIn("- **b**, facts: test: '-'", text)
        self.assertTrue(re.search(r"Result: 1/2 repos without problems; longest install 2\.0 s", text))


if __name__ == "__main__":
    unittest.main()
