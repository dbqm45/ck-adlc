"""Dokumentacja ustawień nadąża za schematem: każdy klucz rdzenia ma wiersz w docs/org-settings.md."""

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
        self.assertEqual(missing, [], "dopisz klucze do tabeli w docs/org-settings.md, sekcja 5")

    def test_every_rule_is_documented(self):
        text = DOC.read_text(encoding="utf-8")
        rules = {r for spec in config.schema().values() for r in ("fixed", "narrow", "tighten", "grow", "projectOnly")
                 if spec.get(r)}
        self.assertEqual([r for r in sorted(rules) if f"| `{r}` |" not in text], [])

    def test_cli_flags_and_problem_kinds_are_documented(self):
        text = DOC.read_text(encoding="utf-8")
        for needle in ("--verify-org", "--require-org", "--detach-org", "org-detached"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
