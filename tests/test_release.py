"""Release tooling (docs/RELEASING.md): Conventional Commits → SemVer → CHANGELOG entry, release notes and a full run of
scripts/release.py in a temporary git repository. Adapted from tf 25.48.0 tests/test_release.py (transfer register T13)."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


def load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cc = load(SCRIPTS / "conventional.py", "conventional")
GIT_ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", check=True,
                          env=GIT_ENV).stdout


def run(cwd: Path, script: str, *args: str) -> subprocess.CompletedProcess:
    env = {**GIT_ENV, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, str(SCRIPTS / script), *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", timeout=60, env=env)


class LintTest(unittest.TestCase):
    def test_valid_messages(self):
        for ok in ["feat(install): ask for the installation mode", "fix: odrzuć pustą odpowiedź",
                   "feat(config)!: drop the legacy settings format", "chore(release): 0.1.0",
                   "fix(guard): handle apply_patch\n\nCodex sends a patch.\n\nRefs: #20",
                   "refactor(core): rename\n\nBREAKING CHANGE: removed", "Merge branch 'main' into feature",
                   "# comment\nfeat(web): zoom\n# ignored"]:
            with self.subTest(ok=ok):
                self.assertEqual(cc.lint_message(ok), [])

    def test_invalid_messages(self):
        for bad, why in [("Czytelniejszy graf", "<type>"), ("feature(web): zoom", "unknown type “feature”"),
                         ("feat(Web): zoom", "scope “Web”"), ("fix: dodaj rzecz.", "period"),
                         (f"feat: {'x' * 73}", "73 characters"), ("fix: a\nbody", "blank line"),
                         ("fix: a\n\nbreaking change: lower", "capital letters"), ("", "empty")]:
            with self.subTest(bad=bad):
                self.assertIn(why, "\n".join(cc.lint_message(bad)))


class SemverTest(unittest.TestCase):
    def test_bump_kind(self):
        self.assertIsNone(cc.bump_kind(["docs: readme", "test: more"]))
        self.assertEqual(cc.bump_kind(["fix: a", "perf: b"]), "patch")
        self.assertEqual(cc.bump_kind(["fix: a", "feat: b"]), "minor")
        self.assertEqual(cc.bump_kind(["feat: b", "fix(x)!: a"]), "major")
        self.assertEqual(cc.bump_kind(["refactor: a\n\nBREAKING CHANGE: gone"]), "major")

    def test_next_version(self):
        self.assertEqual(cc.next_version("1.4.2", "major"), "2.0.0")
        self.assertEqual(cc.next_version("1.4.2", "minor"), "1.5.0")
        self.assertEqual(cc.next_version("0.1.0", "major"), "0.2.0")
        self.assertEqual(cc.next_version("0.1.0", "minor"), "0.1.1")
        self.assertEqual(cc.next_version("0.9.3", "major"), "0.10.0")

    def test_changelog_entry_and_notes(self):
        entry = cc.changelog_entry("0.2.0", "2026-12-17", ["feat(install): mode question (#3)", "fix: y",
                                                           "feat(config)!: drop old format", "docs: x"])
        self.assertEqual(entry, "\n".join(["## [0.2.0] — 2026-12-17", "### Breaking", "- **config:** drop old format",
                                           "### Added", "- **install:** mode question (#3)", "### Fixed", "- y", ""]))
        log = "# Changelog\n\nIntro.\n\n" + entry + "\n## [0.1.0] — d\n### Added\n- a\n"
        self.assertTrue(cc.release_notes(log, "0.2.0").startswith("### Breaking"))
        self.assertIsNone(cc.release_notes(log, "9.9.9"))


class ReleaseScriptTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / "src" / "ck").mkdir(parents=True)
        self.version_file = self.repo / "src" / "ck" / "__init__.py"
        self.version_file.write_text('"""x"""\n\n__version__ = "0.1.0"\n', encoding="utf-8")
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-qm", "feat: start")

    def tearDown(self):
        self._tmp.cleanup()

    def version(self):
        return cc_version(self.version_file)

    def test_first_release_without_tag(self):
        r = run(self.repo, "release.py", "--ci")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("first release is v0.1.0", r.stdout)
        log = (self.repo / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertTrue(log.startswith("# Changelog"))
        self.assertIn("## [0.1.0]", log)
        self.assertEqual(self.version(), "0.1.0")

    def test_flow_after_tag(self):
        git(self.repo, "tag", "-a", "v0.1.0", "-m", "Release 0.1.0")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "docs: readme")
        r = run(self.repo, "release.py", "--ci")
        self.assertEqual(r.returncode, 0)
        self.assertIn("nothing to release", r.stdout)
        self.assertEqual(run(self.repo, "release.py").returncode, 1)

        git(self.repo, "commit", "-q", "--allow-empty", "-m", "feat(install): nowa flaga (#5)")
        r = run(self.repo, "release.py", "--dry-run")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("0.1.1", r.stdout)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

        (self.repo / "brudny.txt").write_text("x", encoding="utf-8")
        r = run(self.repo, "release.py", "--ci")
        self.assertEqual(r.returncode, 1)
        self.assertIn("uncommitted", r.stderr)
        (self.repo / "brudny.txt").unlink()

        task = self.repo / "docs/ck/zadania/release.md"            # a ck task file does not block the release
        task.parent.mkdir(parents=True)
        task.write_text("x", encoding="utf-8")
        r = run(self.repo, "release.py", "--ci")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.version(), "0.1.1")
        self.assertIn("- **install:** nowa flaga (#5)", (self.repo / "CHANGELOG.md").read_text(encoding="utf-8"))
        r = run(self.repo, "release_notes.py", "0.1.1")
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.startswith("### Added"))
        self.assertEqual(run(self.repo, "release_notes.py", "9.9.9").returncode, 1)

        git(self.repo, "commit", "-qam", "chore(release): 0.1.1")
        r = run(self.repo, "release.py", "--dry-run")
        self.assertEqual(r.returncode, 1)
        self.assertIn("release v0.1.1 first", r.stderr)
        git(self.repo, "tag", "-a", "v0.1.1", "-m", "Release 0.1.1")
        git(self.repo, "commit", "-q", "--allow-empty", "-m", "fix: z")
        self.assertIn("1.0.0", run(self.repo, "release.py", "--dry-run", "major").stdout)
        self.assertIn("is not newer", run(self.repo, "release.py", "--dry-run", "0.1.1").stderr)

    def test_check_commit_message(self):
        self.assertEqual(run(self.repo, "check_commit_message.py", "feat(install): x").returncode, 0)
        r = run(self.repo, "check_commit_message.py", "Zmiany")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Example", r.stderr)


def cc_version(path: Path) -> str:
    import re
    return re.search(r'__version__ = "([^"]+)"', path.read_text(encoding="utf-8")).group(1)


if __name__ == "__main__":
    unittest.main()
