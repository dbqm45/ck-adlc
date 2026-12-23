"""Edge cases taken over from the `tf` tests (reference version 25.48.0) that proved useful there in real
use: `tests/test_install_edges.py` (IE-*) and `tests/test_windows_paths.py`. The number in a test name is the case
in `tf`; the behavior is adapted to ck (e.g. ck refuses a damaged manifest with instructions instead of guessing)."""

import json
import re
import stat
import subprocess
import unittest
from pathlib import Path

from helpers import TempDirMixin, git, leftovers, make_repo, run_ck, status

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ("install", "--yes", "--private", "--adapter", "claude,codex")
MANIFEST = ".ck-adlc/manifest.json"


class InstallEdgesTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def ck(self, *args, cwd=None):
        r = run_ck(*args, cwd=cwd or self.root, home=self.home)
        r.out = r.stdout + r.stderr
        self.assertNotIn("Traceback", r.out)
        return r

    def ok(self, *args, cwd=None):
        r = self.ck(*args, cwd=cwd)
        self.assertEqual(r.returncode, 0, r.out)
        return r

    def touch_managed(self, text="change\n"):
        (self.root / ".claude" / "commands" / "ck.md").write_text(text, encoding="utf-8")

    # IE-1 and IE-9: a manifest cut off by an interrupted update, or missing after an interrupted install. ck refuses
    # with instructions; without the manifest `install` recognizes its files by content: `uninstall` leaves nothing.
    def test_ie1_cut_off_manifest_is_refused_and_reinstall_recognises_own_files(self):
        self.ok(*INSTALL)
        m = self.root / MANIFEST
        m.write_text(m.read_text(encoding="utf-8")[:40], encoding="utf-8")
        r = self.ck("update")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ck install", r.out)
        m.unlink()
        r = self.ok(*INSTALL)
        self.assertEqual(json.loads(m.read_text(encoding="utf-8"))["adopted"], {})
        self.ok("uninstall")
        self.assertEqual(leftovers(self.root), "")

    def test_ie9_interrupted_install_converges(self):
        self.ok(*INSTALL)
        (self.root / MANIFEST).unlink()
        self.assertIn("no changes", self.ok(*INSTALL).out)
        self.ok("uninstall")
        self.assertEqual(leftovers(self.root), "")

    def test_ie9_committed_identical_file_is_still_the_teams(self):
        """Recognition by content covers only files outside git: a committed team file stays (A3)."""
        self.ok(*INSTALL)
        skill = ".claude/skills/ck-harness/SKILL.md"
        data = (self.root / skill).read_bytes()
        self.ok("uninstall")
        (self.root / skill).parent.mkdir(parents=True)
        (self.root / skill).write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "team skill")
        self.ok(*INSTALL)
        (self.root / MANIFEST).unlink()
        self.ok(*INSTALL)
        self.ok("uninstall")
        self.assertEqual((self.root / skill).read_bytes(), data)
        self.assertEqual(leftovers(self.root), "")

    # IE-1b: an empty manifest ({}) does not pass for an install without files.
    def test_ie1b_empty_manifest_is_refused(self):
        self.ok(*INSTALL)
        (self.root / MANIFEST).write_text("{}", encoding="utf-8")
        for cmd in (("update",), INSTALL):
            r = self.ck(*cmd)
            self.assertEqual(r.returncode, 1, r.out)
            self.assertIn("incomplete", r.out)

    # IE-2: a lock with a merge conflict: the message says what happened and what to do, and `info` does not point to
    # `update`, which would refuse as well.
    def test_ie2_lock_with_merge_conflict(self):
        self.ok("install", "--yes", "--shared", "--adapter", "claude")
        lock = self.root / "adlc.lock.json"
        lock.write_text("<<<<<<< HEAD\n" + lock.read_text(encoding="utf-8") + "=======\n{}\n>>>>>>> other\n",
                        encoding="utf-8")
        for cmd in (("update",), ("info",)):
            r = self.ck(*cmd)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("merge conflict", r.out)
            self.assertIn("git checkout -- adlc.lock.json", r.out)
            self.assertNotIn("run ck update", r.out)

    # IE-3: a read-only file (install from a read-only share, chmod by hand): `update --force` replaces it.
    def test_ie3_read_only_managed_file_is_replaced(self):
        self.ok(*INSTALL)
        p = self.root / ".claude" / "commands" / "ck.md"
        want = p.read_bytes()
        p.write_text("mine\n", encoding="utf-8")
        p.chmod(0o444)
        self.ok("update", "--force")
        self.assertEqual(p.read_bytes(), want)
        self.assertTrue(p.stat().st_mode & stat.S_IWUSR)

    # IE-4: a path with spaces and Polish letters (deliberately non-ASCII).
    def test_ie4_path_with_spaces_and_polish_letters(self):
        root = make_repo(self.base / "Mój katalog", "aplikacja ąę")
        self.ok(*INSTALL, cwd=root)
        self.assertIn("no problems", self.ok("info", cwd=root).out)
        self.ok("uninstall", cwd=root)
        self.assertEqual(leftovers(root), "")

    # IE-10: a second rollback does not go back further than the backup and says there is no backup.
    def test_ie10_second_rollback_without_backup_says_so(self):
        self.ok(*INSTALL)
        self.touch_managed()
        self.ok("update", "--force")
        self.ok("update", "--rollback")
        self.assertEqual((self.root / ".claude/commands/ck.md").read_text(encoding="utf-8"), "change\n")
        r = self.ck("update", "--rollback")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no backup", r.out)

    # IE-11: the last backup is damaged: a refusal with no changes instead of silently going back to an older backup.
    def test_ie11_damaged_last_backup_is_refused(self):
        self.ok(*INSTALL)
        for i in range(2):
            self.touch_managed(f"change {i}\n")
            self.ok("update", "--force")
        newest = sorted((self.root / ".ck-adlc" / "backup").iterdir())[-1]
        (newest / "backup.json").write_text("{bad", encoding="utf-8")
        before = (self.root / ".claude/commands/ck.md").read_bytes()
        r = self.ck("update", "--rollback")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is damaged", r.out)
        self.assertIn(newest.name, r.out)
        self.assertEqual((self.root / ".claude/commands/ck.md").read_bytes(), before)

    # IE-12: a stray file and a foreign directory in .ck-adlc/backup/ do not break the backup or the rollback.
    def test_ie12_stray_entries_in_backup_dir(self):
        self.ok(*INSTALL)
        backup = self.root / ".ck-adlc" / "backup"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / "note.txt").write_text("x", encoding="utf-8")
        (backup / "old").mkdir()
        self.touch_managed()
        self.ok("update", "--force")
        self.ok("update", "--rollback")
        self.ok("uninstall")

    # IE-15: ck in a project subdirectory works on the repo root and does not install a second copy in the subdirectory.
    def test_ie15_subdirectory_uses_repo_root(self):
        sub = self.root / "src"
        sub.mkdir()
        self.ok(*INSTALL)
        line = next(ln for ln in self.ok("info", cwd=sub).out.splitlines() if ln.startswith("repo:"))
        # compared after resolving: Windows gives the temp directory in the short 8.3 form (RUNNER~1)
        self.assertEqual(Path(line.split(":", 1)[1].strip()).resolve(), self.root.resolve())
        self.ok(*INSTALL, cwd=sub)
        self.assertEqual(list(sub.iterdir()), [])

    # Tool settings without state recorded in the manifest: ck entries taken out, a file created by ck removed.
    def test_tool_settings_recognised_without_manifest(self):
        settings = self.root / ".claude" / "settings.local.json"
        settings.parent.mkdir(parents=True)
        settings.write_text(json.dumps({"permissions": {"allow": ["Bash(ls)"]}}), encoding="utf-8")
        self.ok(*INSTALL)
        (self.root / MANIFEST).unlink()
        self.ok(*INSTALL)
        self.ok("uninstall")
        self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), {"permissions": {"allow": ["Bash(ls)"]}})
        self.assertFalse((self.root / ".codex" / "hooks.json").exists())

    # test_install_update C-1..C-4: a clone of a repo with a shared install (no manifest, no hidden files) installs
    # the same adapters, does not ask to commit files that are in git; `uninstall` there leaves the team's files alone.
    def test_c1_team_clone_gets_the_same_tools(self):
        self.ok("install", "--yes", "--shared", "--adapter", "claude,codex")
        self.assertEqual(json.loads((self.root / "adlc.config.json").read_text(encoding="utf-8"))["adapters"],
                         ["claude", "codex"])
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "ck")
        clone = self.base / "clone"
        subprocess.run(["git", "clone", "-q", str(self.root), str(clone)], check=True)
        r = self.ok("install", "--yes", cwd=clone)
        self.assertIn("adapters: claude, codex", r.out)
        self.assertNotIn("Shared mode: add", r.out)
        self.assertTrue((clone / ".codex" / "hooks.json").is_file())
        self.assertEqual(status(clone), "")
        self.ok("uninstall", cwd=clone)
        self.assertEqual(leftovers(clone), "")

    # test_install_update U-6: a missing ck file (deleted, antivirus) is reported by `info` and restored by `update`.
    def test_u6_missing_file_is_reported_and_restored(self):
        self.ok(*INSTALL)
        p = self.root / ".claude" / "commands" / "ck.md"
        p.unlink()
        self.assertIn("missing: .claude/commands/ck.md", self.ck("info").out)
        self.ok("update")
        self.assertTrue(p.is_file())

    # test_uninstall UN-11: `uninstall` without an install ends with an error code and an explanation.
    def test_un11_uninstall_without_install(self):
        r = self.ck("uninstall")
        self.assertEqual(r.returncode, 1)
        self.assertIn("is not installed", r.out)


    def test_crlf_checkout_with_autocrlf_stays_clean_after_shared_cycle(self):
        """Windows: `core.autocrlf=true`, a tracked CLAUDE.md with CRLF in the tree. The ck block uses CRLF, and after
        uninstall the file comes back byte for byte (a regression from the pilot on nx-examples)."""
        root = make_repo(self.base, "crlf", {"CLAUDE.md": "# team\n\nRules.\n", ".claude/settings.json": "{}\n"})
        git(root, "config", "core.autocrlf", "true")
        (root / "CLAUDE.md").unlink()
        (root / ".claude" / "settings.json").unlink()
        git(root, "checkout", "--", ".")
        original = (root / "CLAUDE.md").read_bytes()
        self.assertIn(b"\r\n", original)
        r = run_ck("install", "--shared", "--adapter", "claude,codex,gemini,copilot", "--yes", cwd=root, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        text = (root / "CLAUDE.md").read_bytes()
        self.assertNotIn(b"\n", text.replace(b"\r\n", b""), "mixed line endings")
        r = run_ck("uninstall", cwd=root, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((root / "CLAUDE.md").read_bytes(), original)
        self.assertEqual(leftovers(root), "")


class PortabilityTest(unittest.TestCase):
    """`tf` test_windows_paths: paths in POSIX form, writing bytes instead of text mode (CRLF on Windows),
    no POSIX-only signals, symbolic links in tests through `symlink_or_skip`."""

    def sources(self, folder):
        return {p: p.read_text(encoding="utf-8") for p in sorted((ROOT / folder).rglob("*.py"))
                if "_vendor" not in p.parts}

    def test_paths_are_not_stringified_with_native_separators(self):
        bad = re.compile(r"\bstr\(\s*[\w.()\[\]]*\.relative_to\(")
        self.assertEqual([p.name for p, t in self.sources("src/ck").items() if bad.search(t)], [])

    def test_repo_files_are_written_as_bytes(self):
        # Exceptions: the lock file in the git directory and the release cache in ~/.ck-adlc (not in the repo).
        allowed = {"lifecycle.py": 1, "selfver.py": 1}
        text_writes = re.compile(r"\.write_text\(|open\([^)]*[\"']w[\"']|fdopen\([^)]*[\"']w[\"']")
        found = {p.name: len(text_writes.findall(t)) for p, t in self.sources("src/ck").items()}
        self.assertEqual({k: v for k, v in found.items() if v and v != allowed.get(k)}, {})

    def test_no_posix_only_signals(self):
        posix = re.compile(r"\bsignal\.SIG(?:KILL|HUP|PIPE|ALRM|USR1|USR2|CHLD|QUIT|STOP|CONT|TSTP)\b")
        found = [p.name for folder in ("src/ck", "scripts") for p, t in self.sources(folder).items() if posix.search(t)]
        self.assertEqual(found, [])

    def test_tests_link_through_symlink_or_skip(self):
        raw = re.compile(r"\.symlink_to\(|\bos\.symlink\(")
        found = [p.name for p, t in self.sources("tests").items() if raw.search(t) and p.name != "helpers.py"]
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
