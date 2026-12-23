"""`ck install`, `update`, `uninstall`, `info`. Phase 1 criterion (plan, section 12): install → update → uninstall
on three sample repos leaves a clean `git status`, and a change made by hand survives `update`."""

import json
import unittest

from helpers import TempDirMixin, commit_as, git, leftovers, make_repo, status

from ck import blocks, lifecycle, migrations, system

SAMPLES = {
    "nx": {"package.json": '{"name": "ws", "private": true}\n', "nx.json": "{}\n",
           "apps/web/src/main.ts": "console.log(1);\n", "AGENTS.md": "# Team rules\n\nTest.\n"},
    "maven": {"pom.xml": "<project/>\n", "src/main/java/App.java": "class App {}\n", "README.md": "# app"},
    "empty": {".gitkeep": ""},
}
SKILL = ".agents/skills/ck-harness/SKILL.md"


class LifecycleTest(TempDirMixin, unittest.TestCase):
    def repo(self, name="empty", files=None):
        return make_repo(self.base, name, files if files is not None else SAMPLES.get(name))

    def ok(self, root, *args):
        r = self.ck(root, *args)
        self.assertEqual(r.returncode, 0, f"ck {' '.join(args)}\n{r.stdout}\n{r.stderr}")
        return r

    def manifest(self, root):
        return json.loads((root / lifecycle.MANIFEST).read_text("utf-8"))

    # --------------------------------------------------------------- Phase 1 criterion

    def test_phase1_criterion_on_three_repos(self):
        for name in SAMPLES:
            with self.subTest(repo=name):
                root = self.repo(name)
                before = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                          if p.is_file() and ".git" not in p.relative_to(root).parts}
                self.ok(root, "install", "--yes")
                self.assertEqual(status(root), "")      # nx: AGENTS.md in git, the block goes to the local file
                self.assertTrue((root / SKILL).is_file())
                self.ok(root, "info")
                (root / SKILL).write_text("my change\n", encoding="utf-8")
                r = self.ok(root, "update")
                self.assertIn("changed by hand", r.stdout)
                self.assertEqual((root / SKILL).read_text("utf-8"), "my change\n")
                (root / SKILL).unlink()                       # back to the installed state
                self.ok(root, "update")
                self.ok(root, "uninstall")
                self.assertEqual(leftovers(root), "")
                self.assertEqual(git(root, "diff").stdout, "")
                after = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")
                         if p.is_file() and ".git" not in p.relative_to(root).parts}
                self.assertEqual(after, before)
                exclude = (root / ".git" / "info" / "exclude").read_text("utf-8")
                self.assertNotIn("ck-adlc", exclude)

    # --------------------------------------------------------------- install

    def test_install_is_idempotent_and_dry_run_writes_nothing(self):
        root = self.repo()
        r = self.ok(root, "install", "--yes", "--dry-run")
        self.assertIn(SKILL, r.stdout)
        self.assertFalse((root / ".ck-adlc").exists())
        self.assertNotIn("ck-adlc", (root / ".git" / "info" / "exclude").read_text("utf-8"))
        self.ok(root, "install", "--yes")
        first = self.manifest(root)
        r = self.ok(root, "install", "--yes")
        self.assertIn("no changes", r.stdout)
        second = self.manifest(root)
        self.assertEqual(first["files"], second["files"])
        self.assertEqual(first["installedAt"], second["installedAt"])
        self.assertFalse((root / lifecycle.BACKUP_DIR).exists())

    def test_manifest_records_system_mode_and_hashes(self):
        root = self.repo()
        self.ok(root, "install", "--yes", "--adapter", "codex,gemini")
        m = self.manifest(root)
        self.assertEqual(m["os"], system.detect().os)
        self.assertEqual(m["mode"], "private")
        self.assertEqual(m["adapters"], ["codex", "gemini"])
        self.assertEqual(len(m["files"][SKILL]), 64)
        self.assertEqual(self.ck(root, "install", "--yes", "--adapter", "vim").returncode, 2)

    def test_not_a_repo(self):
        r = self.ck(self.base, "install", "--yes")
        self.assertEqual(r.returncode, 1)
        self.assertIn("git repository", r.stderr)

    def test_existing_agents_md_keeps_human_text(self):
        root = self.repo("r", {"AGENTS.md": "# Our\r\nrules\r\n"})   # CRLF and no blank line at the end
        self.ok(root, "install", "--yes", "--shared")
        raw = (root / "AGENTS.md").read_bytes()
        self.assertTrue(raw.startswith(b"# Our\r\nrules\r\n"))
        self.assertIn(blocks.MD_BEGIN.encode(), raw)
        self.assertNotIn(b"\n\n", raw.replace(b"\r\n", b"\r"))         # the whole file is still CRLF
        self.ok(root, "uninstall")
        self.assertEqual((root / "AGENTS.md").read_bytes(), b"# Our\r\nrules\r\n")

    def test_conflicting_foreign_file_is_not_overwritten(self):
        root = self.repo("r", {SKILL: "foreign skill\n"})
        r = self.ck(root, "install", "--yes")
        self.assertEqual(r.returncode, 1)
        self.assertIn("conflict", r.stdout)
        self.assertEqual((root / SKILL).read_text("utf-8"), "foreign skill\n")
        self.assertNotIn(SKILL, self.manifest(root)["files"])
        self.ok(root, "uninstall")
        self.assertEqual((root / SKILL).read_text("utf-8"), "foreign skill\n")
        r = self.ok(root, "install", "--yes", "--force")
        self.assertIn("Backup:", r.stdout)
        self.assertNotEqual((root / SKILL).read_text("utf-8"), "foreign skill\n")

    # --------------------------------------------------------------- modes

    def test_recommendation_follows_repo_state(self):
        root = self.repo()
        self.assertEqual(lifecycle.recommend_mode(root)[0], "private")
        commit_as(root, "b@example.com", "x.txt", "x")
        self.assertEqual(lifecycle.recommend_mode(root)[0], "private")
        commit_as(root, "b@example.com", "adlc.config.json", "{}\n")
        self.assertEqual(lifecycle.recommend_mode(root)[0], "shared")
        r = self.ok(root, "install", "--yes")
        self.assertIn("shared", r.stdout)
        self.assertEqual(self.manifest(root)["mode"], "shared")

    def test_question_lists_recommendation_first(self):
        text, order = lifecycle.mode_question("shared", "reason")
        self.assertEqual(order, ["shared", "private"])
        self.assertLess(text.index("shared (recommended)"), text.index("private"))
        answers, said = iter(["x", "2"]), []
        mode = lifecycle.ask_mode("private", "reason", lambda _p: next(answers), said.append)
        self.assertEqual(mode, "shared")
        self.assertIn("Enter 1 or 2.", said)
        self.assertEqual(lifecycle.ask_mode("private", "p", lambda _p: "", said.append), "private")

    def test_shared_mode_leaves_team_files_for_commit(self):
        root = self.repo()
        r = self.ok(root, "install", "--shared")
        self.assertIn("Shared mode: add", r.stdout)
        self.assertEqual(sorted(status(root).split()), ["??", "??", "??", "AGENTS.md", "adlc.config.json",
                                                         "adlc.lock.json"])
        info = json.loads(self.ck(root, "info", "--json").stdout)
        self.assertTrue(any("is not in git yet" in w for w in info["warnings"]))
        git(root, "add", "-A")
        git(root, "commit", "-qm", "ck-adlc for the team")
        self.ok(root, "update")
        self.assertEqual(status(root), "")
        r = self.ok(root, "uninstall")
        self.assertIn("in the team's commit", r.stdout)
        self.assertEqual(leftovers(root), "")       # team files stay, local ones disappear

    def test_switch_private_to_shared_and_back(self):
        root = self.repo()
        self.ok(root, "install", "--yes")
        self.assertEqual(status(root), "")
        self.ok(root, "install", "--shared")
        self.assertIn("adlc.config.json", status(root))
        self.assertTrue((root / "adlc.lock.json").is_file())
        self.ok(root, "install", "--private")
        self.assertEqual(status(root), "")
        self.ok(root, "uninstall")
        self.assertEqual(leftovers(root), "")

    def test_private_mode_with_tracked_agents_md_writes_local_block(self):
        root = self.repo("nx")
        r = self.ok(root, "install", "--private")
        self.assertIn(".ck-adlc/AGENTS.md", r.stdout)
        self.assertEqual(status(root), "")
        self.assertNotIn("ck-adlc", (root / "AGENTS.md").read_text("utf-8"))
        local = (root / lifecycle.LOCAL_AGENTS).read_text("utf-8")
        self.assertIn(blocks.MD_BEGIN, local)
        self.ok(root, "info")
        self.ok(root, "uninstall")
        self.assertEqual(leftovers(root), "")

    # --------------------------------------------------------------- update

    def test_update_force_backup_rollback_keeps_three(self):
        root = self.repo()
        self.ok(root, "install", "--yes")
        original = (root / SKILL).read_text("utf-8")
        for i in range(4):
            (root / SKILL).write_text(f"change {i}\n", encoding="utf-8")
            r = self.ok(root, "update", "--force")
            self.assertIn("Backup:", r.stdout)
            self.assertEqual((root / SKILL).read_text("utf-8"), original)
        self.assertEqual(len(lifecycle.backups(root)), lifecycle.BACKUP_KEEP)
        r = self.ok(root, "update", "--rollback")
        self.assertIn(SKILL, r.stdout)
        self.assertEqual((root / SKILL).read_text("utf-8"), "change 3\n")
        self.assertEqual(len(lifecycle.backups(root)), lifecycle.BACKUP_KEEP - 1)
        self.ok(root, "update", "--rollback")
        self.assertEqual((root / SKILL).read_text("utf-8"), "change 2\n")

    def test_rollback_without_backup_fails(self):
        root = self.repo()
        self.ok(root, "install", "--yes")
        r = self.ck(root, "update", "--rollback")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no backup", r.stderr)

    def test_update_restores_removed_block_and_reports_os_change(self):
        root = self.repo()
        self.ok(root, "install", "--yes")
        (root / "AGENTS.md").write_text("# only mine\n", encoding="utf-8")
        data = json.loads(self.ck(root, "info", "--json").stdout)
        self.assertTrue(any("no ck-adlc block" in p for p in data["problems"]))
        self.assertEqual(self.ck(root, "info").returncode, 1)
        m = self.manifest(root)
        m["os"] = "windows" if system.detect().os != "windows" else "linux"
        (root / lifecycle.MANIFEST).write_text(json.dumps(m), encoding="utf-8")
        data = json.loads(self.ck(root, "info", "--json").stdout)
        self.assertTrue(any("system changed" in w for w in data["warnings"]))
        r = self.ok(root, "update")
        self.assertIn("System changed", r.stdout)
        self.assertIn(blocks.MD_BEGIN, (root / "AGENTS.md").read_text("utf-8"))
        self.assertEqual(self.manifest(root)["os"], system.detect().os)
        self.ok(root, "info")

    def test_update_requires_install_and_dry_run(self):
        root = self.repo()
        self.assertEqual(self.ck(root, "update").returncode, 1)
        self.ok(root, "install", "--yes")
        (root / SKILL).unlink()
        self.ok(root, "update", "--dry-run")
        self.assertFalse((root / SKILL).exists())

    def test_migrations_window(self):
        reg = [("0.1.0", "a", lambda r, d: ["x"]), ("0.2.0", "b", lambda r, d: []), ("1.0.0", "c", lambda r, d: [])]
        self.assertEqual([m[0] for m in migrations.pending("0.1.0", "0.2.5", reg)], ["0.2.0"])
        self.assertEqual(migrations.run(None, "0.0.1", "0.1.0", True, reg), ["migration 0.1.0: a", "  x"])

    # --------------------------------------------------------------- info and uninstall

    def test_info_reports_drift_and_required_modules(self):
        root = self.repo()
        self.ok(root, "install", "--yes")
        (root / SKILL).write_text("x\n", encoding="utf-8")
        data = json.loads(self.ck(root, "info", "--json").stdout)
        self.assertEqual(data["files"]["modified"], [SKILL])
        self.assertEqual(data["problems"], [])                 # in private mode drift is a warning
        (root / "adlc.config.json").write_text('{"modules": {"required": ["module-x"]}}', encoding="utf-8")
        r = self.ck(root, "info")
        self.assertEqual(r.returncode, 1)
        self.assertIn("module-x", r.stdout)

    def test_info_reports_locked_violation(self):
        root = self.repo()
        self.ok(root, "install", "--yes")
        (root / "adlc.config.json").write_text('{"locked": ["language"]}', encoding="utf-8")
        (root / ".ck-adlc" / "me.json").write_text('{"language": "de"}', encoding="utf-8")
        r = self.ck(root, "info")
        self.assertEqual(r.returncode, 1)
        self.assertIn("locked by the project", r.stdout)

    def test_uninstall_keep_config(self):
        root = self.repo()
        self.ok(root, "install", "--yes")
        self.ok(root, "config", "set", "language", "en", "--me")
        self.ok(root, "uninstall", "--keep-config")
        self.assertTrue((root / "adlc.config.json").is_file())
        self.assertTrue((root / ".ck-adlc" / "me.json").is_file())
        self.assertFalse((root / lifecycle.MANIFEST).exists())
        self.assertFalse((root / SKILL).exists())
        self.assertEqual(leftovers(root).count("!!"), 2)          # files left in place are still outside git
        self.assertEqual(self.ck(root, "uninstall").returncode, 1)

    def test_broken_marker_stops_before_any_change(self):
        root = self.repo("r", {"AGENTS.md": f"# x\n{blocks.MD_BEGIN}\nthe human writes on\n"})
        r = self.ck(root, "install", "--shared")
        self.assertEqual(r.returncode, 1)
        self.assertIn("without", r.stderr)
        self.assertFalse((root / ".ck-adlc").exists())


if __name__ == "__main__":
    unittest.main()
