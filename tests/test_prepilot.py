"""Regresje z przeglądu przed pilotażem (docs/przeglad-przed-pilotazem.md); numery A*/B* jak w dokumencie."""

import json
import os
import unittest

from helpers import TempDirMixin, git, leftovers, make_repo, run_ck, status

from ck import modules

MOD = {
    "ck-module.json": json.dumps({"name": "module-sec", "version": "0.1.0", "type": "example",
                                  "provides": {"skills": ["skills/*"]}}),
    "skills/ck-sec/SKILL.md": "---\nname: ck-sec\ndescription: Użyj, gdy test.\n---\n\nTreść.\n",
}


def write_tree(base, files):
    for rel, text in files.items():
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


class FileWriteTest(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def ck(self, *args):
        return run_ck(*args, cwd=self.root, home=self.home)

    def test_a1_module_file_names_cannot_leave_their_directory(self):
        good = {k: v.encode("utf-8") for k, v in MOD.items()}
        for bad in ("../../ESCAPED.txt", "skills/../../x", "/etc/x", "..\\..\\WIN.txt", "C:/x", "skills//x", "./x"):
            with self.subTest(bad=bad):
                with self.assertRaisesRegex(modules.ModuleError, "niedozwolone nazwy"):
                    modules.validate({**good, bad: b"x"})
        self.assertIsNone(modules.cache_get(modules.digest({**good, "../x": b"x"})))

    def test_a1_install_refuses_to_write_through_a_link_leaving_the_repo(self):
        write_tree(self.base / "mods" / "module-sec", MOD)
        self.assertEqual(self.ck("install", "--private", "--adapter", "codex", "--yes").returncode, 0)
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / ".agents" / "skills").mkdir(parents=True, exist_ok=True)
        os.symlink(outside, self.root / ".agents" / "skills" / "ck-sec")
        r = self.ck("module", "add", str(self.base / "mods" / "module-sec"), "--yes")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("poza repo", r.stdout + r.stderr)
        self.assertEqual(list(outside.iterdir()), [])

    def test_a4_symlinked_claude_md_is_left_alone(self):
        (self.root / "AGENTS.md").write_text("# zespół\n", encoding="utf-8")
        os.symlink("AGENTS.md", self.root / "CLAUDE.md")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "link")
        r = self.ck("install", "--shared", "--adapter", "claude", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())
        self.assertNotIn("Instrukcje projektu i harnessu", (self.root / "AGENTS.md").read_text(encoding="utf-8"))
        self.assertEqual(self.ck("uninstall").returncode, 0)
        self.assertTrue((self.root / "CLAUDE.md").is_symlink())
        self.assertEqual(status(self.root), "")


    def test_a2_force_over_own_file_then_uninstall_restores_it(self):
        own = self.root / ".claude" / "commands" / "ck.md"
        own.parent.mkdir(parents=True)
        own.write_text("MOJE\n", encoding="utf-8")
        before = status(self.root)
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--force", "--yes").returncode, 0)
        self.assertNotEqual(own.read_text(encoding="utf-8"), "MOJE\n")
        r = self.ck("uninstall")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(own.read_text(encoding="utf-8"), "MOJE\n")
        self.assertEqual(status(self.root), before)

    def test_a3_uninstall_keeps_files_that_were_in_the_repo_before(self):
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--yes").returncode, 0)
        skill = ".claude/skills/ck-harness/SKILL.md"
        data = (self.root / skill).read_bytes()
        self.assertEqual(self.ck("uninstall").returncode, 0)
        (self.root / skill).parent.mkdir(parents=True)
        (self.root / skill).write_bytes(data)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "skill zespołu")
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--yes").returncode, 0)
        self.assertEqual(self.ck("uninstall").returncode, 0)
        self.assertTrue((self.root / skill).is_file())
        self.assertEqual(leftovers(self.root), "")


    def test_a5_worktrees_keep_their_own_exclude_and_shared_hook(self):
        wt = self.base / "wt-b"
        git(self.root, "worktree", "add", "-q", str(wt))
        self.assertEqual(self.ck("install", "--private", "--adapter", "claude", "--yes").returncode, 0)
        r = run_ck("install", "--private", "--adapter", "codex", "--yes", cwd=wt, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(status(self.root), "")
        self.assertEqual(status(wt), "")
        r = run_ck("uninstall", cwd=wt, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(status(self.root), "")
        hook = (self.root / ".git" / "hooks" / "pre-commit").read_text(encoding="utf-8")
        self.assertIn("ck guard secrets --staged", hook)
        self.assertEqual(self.ck("uninstall").returncode, 0)
        self.assertEqual(leftovers(self.root), "")
        self.assertFalse((self.root / ".git" / "hooks" / "pre-commit").exists())

    def test_a5_global_hooks_path_is_not_touched(self):
        shared = self.base / "githooks"
        shared.mkdir()
        git(self.root, "config", "core.hooksPath", str(shared))
        r = self.ck("install", "--private", "--adapter", "claude", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(list(shared.iterdir()), [])
        self.assertIn("wspólnym dla wielu repo", r.stdout)

    def test_b8_without_git_nothing_changes(self):
        env_path = os.environ["PATH"]
        try:
            os.environ["PATH"] = str(self.base / "brak")
            r = run_ck("install", "--private", "--adapter", "claude", "--yes", cwd=self.root, home=self.home)
        finally:
            os.environ["PATH"] = env_path
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("nie mogę uruchomić gita", r.stdout + r.stderr)
        self.assertEqual(status(self.root), "")

    def test_b8_crlf_checkout_is_not_a_conflict(self):
        self.assertEqual(self.ck("install", "--shared", "--adapter", "copilot", "--yes").returncode, 0)
        git(self.root, "add", "-A")
        git(self.root, "add", "-f", ".github/hooks/ck.json")
        git(self.root, "commit", "-qm", "harness")
        clone = self.base / "klon"
        git(self.base, "-c", "core.autocrlf=true", "clone", "-q", str(self.root), str(clone))
        self.assertIn(b"\r\n", (clone / ".github" / "hooks" / "ck.json").read_bytes())
        r = run_ck("install", "--shared", "--adapter", "copilot", "--yes", cwd=clone, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("konflikt", r.stdout)

if __name__ == "__main__":
    unittest.main()
