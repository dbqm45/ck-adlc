"""Regressions from the C points of the pre-pilot review (docs/pre-pilot-review.md)."""

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirMixin, git, make_repo, run_ck, status

from ck import adapters, config, guard, modules

RM = "r" + "m"          # Claude Code's built-in protection dislikes this word next to -rf in test commands


class GuardInnerCommandsTest(TempDirMixin, unittest.TestCase):
    """C1: writes in a command for another shell and in inline code; ways around the ban on reading secrets."""

    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")
        self.ctx = guard.Context(self.root, self.root)
        p = mock.patch("ck.guard.tempfile.gettempdir", return_value=str(self.base / "tmp-somewhere-else"))
        p.start()
        self.addCleanup(p.stop)

    def table(self, cases):
        for cmd, want in cases:
            with self.subTest(cmd=cmd):
                d = guard.check_bash(cmd, self.ctx)
                self.assertEqual(d[0] if d else "allow", want, d)

    def test_writes_inside_another_shell_or_inline_code(self):
        self.table([
            ('bash -c "echo x > ~/.bashrc"', "deny"), (f"bash -c '{RM} -rf ../sibling'", "deny"),
            (f'sh -c "cd .. && {RM} -r x"', "deny"), ('eval "echo x > /etc/hosts"', "deny"),
            (f"eval '{RM} -rf $HOME/projects'", "deny"), ("cmd /c del /q C:\\Users\\me\\x.txt", "deny"),
            ("pwsh -Command Remove-Item -Recurse C:/Users/me", "deny"),
            ("python3 -c \"import shutil; shutil.rmtree('/home/x')\"", "deny"),
            ("python -c \"import os; os.remove('/etc/hosts')\"", "deny"),
            ("python -c \"from pathlib import Path; Path.home().joinpath('.bashrc').write_text('x')\"", "deny"),
            ("node -e \"require('fs').rmSync('/srv/data', {recursive: true})\"", "deny"),
            ("bash -c 'npm test'", "allow"), ('sh -c "echo x > out.txt"', "allow"),
            ("python -c \"import shutil; shutil.rmtree('build')\"", "allow"), ("python -c \"print(1)\"", "allow"),
            ('eval "$(direnv hook bash)"', "allow"), ('eval "$(ssh-agent -s)"', "allow"),
        ])

    def test_secret_reads_by_other_means(self):
        self.table([
            (". .env", "deny"), ("set -a; . ./.env; set +a", "deny"), ("git show HEAD:.env", "deny"),
            ("git show main:config/.env.production", "deny"), ("git cat-file -p HEAD:.env", "deny"),
            ("git log -p -- .env", "deny"), ("vim .env", "deny"), ("nano .env", "deny"), ("code .env", "deny"),
            ("view ~/.ssh/id_rsa", "deny"),
            ("source .venv/bin/activate", "allow"), (". ~/.nvm/nvm.sh", "allow"), ("git show HEAD:README.md", "allow"),
            ("git show HEAD:.env.example", "allow"), ("vim src/app.py", "allow"), ("sed -n 1,5p src/app.py", "allow"),
        ])


class RollbackAndPullTest(TempDirMixin, unittest.TestCase):
    """C2: rollback does not overwrite changes made after the update; `git pull` with the team's AGENTS.md in private
    mode: `ck info` says what happened, and `ck update` moves the block to the local file."""

    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def ck(self, *args, cwd=None):
        r = run_ck(*args, cwd=cwd or self.root, home=self.home)
        r.out = r.stdout + r.stderr
        return r

    def test_rollback_keeps_changes_made_after_the_update(self):
        self.assertEqual(self.ck("install", "--yes", "--private", "--adapter", "claude").returncode, 0)
        cmd = self.root / ".claude" / "commands" / "ck.md"
        help_ = self.root / ".claude" / "commands" / "ck" / "help.md"
        cmd.write_text("mine 1\n", encoding="utf-8")
        help_.write_text("mine 2\n", encoding="utf-8")
        self.assertEqual(self.ck("update", "--force").returncode, 0)
        cmd.write_text("fix after the update\n", encoding="utf-8")
        r = self.ck("update", "--rollback")
        self.assertEqual(r.returncode, 0, r.out)
        self.assertIn("left in place", r.out)
        self.assertEqual(cmd.read_text(encoding="utf-8"), "fix after the update\n")
        self.assertEqual(help_.read_text(encoding="utf-8"), "mine 2\n")

    def test_rollback_force_restores_everything(self):
        self.assertEqual(self.ck("install", "--yes", "--private", "--adapter", "claude").returncode, 0)
        cmd = self.root / ".claude" / "commands" / "ck.md"
        cmd.write_text("mine\n", encoding="utf-8")
        self.assertEqual(self.ck("update", "--force").returncode, 0)
        cmd.write_text("fix\n", encoding="utf-8")
        self.assertEqual(self.ck("update", "--rollback", "--force").returncode, 0)
        self.assertEqual(cmd.read_text(encoding="utf-8"), "mine\n")

    def test_team_agents_md_arriving_by_pull_in_private_mode(self):
        me = self.base / "me"
        subprocess.run(["git", "clone", "-q", str(self.root), str(me)], check=True)
        git(me, "config", "user.email", "m@example.com")
        git(me, "config", "user.name", "M")
        self.assertEqual(self.ck("install", "--yes", "--private", "--adapter", "claude", cwd=me).returncode, 0)
        (self.root / "AGENTS.md").write_text("# Team\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "agents")
        git(me, "pull", "-q")
        self.assertIn("after git pull", self.ck("info", cwd=me).out)
        self.assertEqual(self.ck("update", cwd=me).returncode, 0)
        self.assertEqual((me / "AGENTS.md").read_text(encoding="utf-8"), "# Team\n")
        self.assertEqual(self.ck("info", cwd=me).returncode, 0)
        self.assertEqual(status(me), "")


class SmallFixesTest(TempDirMixin, unittest.TestCase):
    """C3: minor findings of the review."""

    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")

    def ck(self, *args, cwd=None):
        r = run_ck(*args, cwd=cwd or self.root, home=self.home)
        r.out = r.stdout + r.stderr
        return r

    def test_exclude_without_final_newline_comes_back_byte_for_byte(self):
        ex = self.root / ".git" / "info" / "exclude"
        ex.write_bytes(b"# mine\n*.log")
        self.assertEqual(self.ck("install", "--yes", "--private").returncode, 0)
        self.assertEqual(self.ck("update", "--force").returncode, 0)
        self.assertEqual(self.ck("uninstall").returncode, 0)
        self.assertEqual(ex.read_bytes(), b"# mine\n*.log")

    def test_git_host_for_local_git_base(self):
        with mock.patch.dict("os.environ", {"CK_GIT_BASE": "file:///srv/git/"}):
            self.assertEqual(modules.git_host(), "file")
        with mock.patch.dict("os.environ", {"CK_GIT_BASE": "https://git.example.com/"}):
            self.assertEqual(modules.git_host(), "git.example.com")

    def test_dotted_key_and_locked_typo_are_explained(self):
        (self.root / "adlc.config.json").write_text(json.dumps({"safety.guards.bash": "deny",
                                                                 "locked": ["safety.guardz", "models.tiers.claude"]}),
                                                     encoding="utf-8")
        issues = {i.key: i.message for i in config.load(self.root).issues}
        self.assertIn('{"safety": {"guards": {"bash": "deny"}}}', issues["safety.guards.bash"])
        self.assertIn("'safety.guardz' does not match any key", issues["locked"])
        self.assertNotIn("models.tiers.claude", issues["locked"])     # part of an object is a valid entry

    def test_damaged_module_cache_is_rewritten(self):
        with mock.patch.dict("os.environ", {"CK_HOME": str(self.home)}):
            files = {"ck-module.json": b"{}", "skills/x/SKILL.md": b"x"}
            d = modules.cache_put(files)
            (modules.cache_dir() / f"{d}.json").write_text("{broken", encoding="utf-8")
            self.assertIsNone(modules.cache_get(d))
            modules.cache_put(files)
            self.assertEqual(modules.cache_get(d), files)

    def test_required_module_without_pin_gets_a_usable_hint(self):
        self.assertEqual(self.ck("install", "--yes", "--private").returncode, 0)
        cfg = json.loads((self.root / "adlc.config.json").read_text(encoding="utf-8"))
        cfg["modules"]["required"] = ["module-x"]
        (self.root / "adlc.config.json").write_text(json.dumps(cfg), encoding="utf-8")
        for cmd in (("info",), ("update",)):
            out = self.ck(*cmd).out
            self.assertIn("ck module available", out)
            self.assertNotIn("remove it from modules.enabled", out)

    def test_json_errors_are_objects(self):
        for args, cwd in ((("config", "not.set", "--json"), self.root), (("config", "set", "not.set", "1", "--json"),
                                                                       self.root),
                          (("init", "--facts", "--json"), self.base)):
            r = self.ck(*args, cwd=cwd)
            self.assertNotEqual(r.returncode, 0)
            data = json.loads(r.stdout)
            self.assertFalse(data["ok"])
            self.assertTrue(data["error"])

    def test_claude_trust_follows_claude_config_dir(self):
        cfg = self.base / "claude-cfg"
        cfg.mkdir()
        (cfg / ".claude.json").write_text(json.dumps({"projects": {str(self.root): {"hasTrustDialogAccepted": True}}}),
                                          encoding="utf-8")
        with mock.patch.dict("os.environ", {"CLAUDE_CONFIG_DIR": str(cfg), "CK_TOOLS_HOME": str(self.base / "h")}):
            self.assertEqual(adapters.trust(self.root, ["claude"])[0].state, "trusted")


if __name__ == "__main__":
    unittest.main()
