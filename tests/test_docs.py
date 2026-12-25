"""The settings docs keep up with the schema: every core key has a row in docs/org-settings.md."""

import hashlib
import re
import subprocess
import unittest
from pathlib import Path

from ck import config

DOC = Path(__file__).resolve().parents[1] / "docs" / "org-settings.md"


class SettingsDocTest(unittest.TestCase):
    def test_every_schema_key_is_documented(self):
        text = DOC.read_text(encoding="utf-8")
        rows = {line.split("|")[1].strip().strip("`") for line in text.splitlines()
                if line.startswith("| `")}
        missing = [k for k in config.schema() if k not in rows]
        self.assertEqual(missing, [], "add the keys to the table in docs/org-settings.md, section 5")

    def test_every_rule_is_documented(self):
        text = DOC.read_text(encoding="utf-8")
        rules = {r for spec in config.schema().values() for r in ("fixed", "narrow", "tighten", "grow", "projectOnly")
                 if spec.get(r)}
        self.assertEqual([r for r in sorted(rules) if f"| `{r}` |" not in text], [])

    def test_cli_flags_and_problem_kinds_are_documented(self):
        text = DOC.read_text(encoding="utf-8")
        for needle in ("--verify-org", "--require-org", "--detach-org", "org-detached"):
            self.assertIn(needle, text)


class PinnedDocsTest(unittest.TestCase):
    """What the docs pin is pinned completely, and the sum of the install script is right."""
    ROOT = DOC.parents[1]

    def test_the_pinned_installation(self):
        text = (self.ROOT / "docs" / "installation.md").read_text(encoding="utf-8")
        commits = re.findall(r"ck-adlc[@/]([0-9a-f]{40})\b", text)
        self.assertGreaterEqual(len(commits), 3, "no pinned installation in the docs")
        self.assertEqual(len(set(commits)), 1)
        want = re.search(r"\b([0-9a-f]{64})  install\.sh", text)
        self.assertTrue(want, "no sum of install.sh")
        got = subprocess.run(["git", "show", f"{commits[0]}:install.sh"], cwd=self.ROOT, capture_output=True)
        if got.returncode:
            self.skipTest("a shallow clone without this commit")
        self.assertEqual(hashlib.sha256(got.stdout).hexdigest(), want.group(1))

    def test_blocks_per_tool_and_the_second_scanner(self):
        text = (self.ROOT / "docs" / "security.md").read_text(encoding="utf-8")
        table = text.partition("### What is a hard block and what is only a request")[2].partition("\n### ")[0]
        self.assertIn("| Rule | Claude Code | Codex | Gemini CLI | Copilot |", table, "no table of the tools")
        self.assertEqual({line.count("|") for line in table.splitlines() if line.startswith("|")}, {6})
        self.assertRegex(text, r"ghcr\.io/gitleaks/gitleaks:v[\d.]+@sha256:[0-9a-f]{64}")


if __name__ == "__main__":
    unittest.main()
