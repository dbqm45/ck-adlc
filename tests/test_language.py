"""The language of the repo is English (AGENTS.md): code, messages, file names and docs. The exceptions are listed here
with a reason; a new Polish text outside the list fails the test."""
import json
import re
import subprocess
import unittest
from fnmatch import fnmatch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LETTERS = re.compile(r"[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ„]")
# Polish words without Polish letters that are not English words, tool names or code
WORDS = re.compile(r"(?<![\w/.-])(albo|brak|czy|dla|gdy|jako|komenda|komendy|moduly|nie|oraz|plik|pliki|pliku|polecenie|"
                   r"przed|przez|przy|raport|tylko|ustawienia|warstwa|wersja|wszystkie|wynik|wyniki|zadania|zadanie|"
                   r"zmiana|zmiany)(?![\w/])", re.I)
# whole files: glob -> reason
FILES = {
    "docs/plan.md": "plan with progress checklists, kept in Polish by decision (ADR-0016)",
    "docs/plan-dzialania.md": "plan with progress checklists, kept in Polish by decision (ADR-0016)",
    "docs/pomiary-plan.md": "plan with progress checklists, kept in Polish by decision (ADR-0016)",
    "docs/moduly-szkic.md": "plan with progress checklists, kept in Polish by decision (ADR-0016)",
    "docs/evals/*/*.jsonl": "raw results: what the models answered",
    "docs/evals/*/*.json": "raw results",
    "docs/evals/live-*/report.md": "quotes of model answers",
    "evals/p0/set/diffs/*.diff": "slices of historic code",
    "evals/p0/set/rating-form.html": "embeds slices of historic code",
    "tests/*": "tests use Polish letters as data (encodings, paths, patterns)",
}
# single lines: file -> fragments that may be there
LINES: dict[str, tuple[str, ...]] = {
    "CHANGELOG.md": ('the Polish "ł"',),
    "docs/telemetry.md": ("pomiary-plan.md#",),                            # links to the Polish plans
    "docs/transfer-register.md": ("plan.md#",),
    "modules/module-paths/hooks/paths.py": ('.replace("ł", "l")',),        # letter without a decomposition in Unicode
    "scripts/live.py": ("zł", "format_price"),                             # currency: non-ASCII text in the task
    "scripts/semver.py": ("Niezgodne", "Usunięte"),                        # changelogs written by ck up to 0.10.0
    "src/ck/blocks.py": ("NOTE_OLD =",),                                   # marker written by ck up to 0.10.0
    "src/ck/facts.py": ("docs/słownik*.md",),                              # detection of Polish domain documents
    "src/ck/modules.py": ("zignoruj", "użytkownik", "jesteś"),             # injection patterns in Polish
    "src/ck/secrets.py": ("haslo|hasło",),                                 # secret names in Polish
}


def tracked() -> list[str]:
    out = subprocess.run(["git", "-c", "core.quotePath=false", "ls-files", "-z", "--cached", "--others",
                          "--exclude-standard"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
    return [f for f in out.split("\0") if f and (ROOT / f).is_file()]


class LanguageTest(unittest.TestCase):
    def test_answers_follow_the_human_not_the_files(self):
        assets = ROOT / "src" / "ck"
        self.assertIn("in the language they write in", (assets / "assets" / "agents-block.md").read_text("utf-8"))
        self.assertEqual(json.loads((assets / "schema.json").read_text("utf-8"))["language"]["default"], "auto")

    def test_repo_is_in_english(self):
        found = []
        for f in tracked():
            if any(fnmatch(f, g) for g in FILES):
                continue
            if LETTERS.search(f):
                found.append(f"{f}: file name")
            try:
                text = (ROOT / f).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue                                                   # images, archives
            for n, line in enumerate(text.splitlines(), 1):
                m = LETTERS.search(line) or WORDS.search(line)
                if m and not any(x in line for x in LINES.get(f, ())):
                    found.append(f"{f}:{n}: {m.group(0)!r} in {line.strip()[:100]!r}")
        self.assertEqual(found, [], "\n".join(["Polish text:", *found[:40]]))


if __name__ == "__main__":
    unittest.main()
