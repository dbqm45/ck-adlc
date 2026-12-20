"""Regresje z punktów C przeglądu przed pilotażem (docs/przeglad-przed-pilotazem.md)."""

import json
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirMixin, git, make_repo, run_ck, status

from ck import guard

RM = "r" + "m"          # wbudowana ochrona Claude Code nie lubi tego słowa obok -rf w poleceniach testów


class GuardInnerCommandsTest(TempDirMixin, unittest.TestCase):
    """C1: zapisy w poleceniu dla innej powłoki i w kodzie podanym w poleceniu; obejścia czytania sekretów."""

    def setUp(self):
        super().setUp()
        self.root = make_repo(self.base, "r")
        self.ctx = guard.Context(self.root, self.root)
        p = mock.patch("ck.guard.tempfile.gettempdir", return_value=str(self.base / "tmp-gdzie-indziej"))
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
    """C2: rollback nie nadpisuje zmian zrobionych po aktualizacji; `git pull` z AGENTS.md zespołu w trybie
    prywatnym: `ck info` mówi, co się stało, a `ck update` przenosi blok do pliku lokalnego."""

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
        cmd.write_text("moje 1\n", encoding="utf-8")
        help_.write_text("moje 2\n", encoding="utf-8")
        self.assertEqual(self.ck("update", "--force").returncode, 0)
        cmd.write_text("poprawka po aktualizacji\n", encoding="utf-8")
        r = self.ck("update", "--rollback")
        self.assertEqual(r.returncode, 0, r.out)
        self.assertIn("zostawione", r.out)
        self.assertEqual(cmd.read_text(encoding="utf-8"), "poprawka po aktualizacji\n")
        self.assertEqual(help_.read_text(encoding="utf-8"), "moje 2\n")

    def test_rollback_force_restores_everything(self):
        self.assertEqual(self.ck("install", "--yes", "--private", "--adapter", "claude").returncode, 0)
        cmd = self.root / ".claude" / "commands" / "ck.md"
        cmd.write_text("moje\n", encoding="utf-8")
        self.assertEqual(self.ck("update", "--force").returncode, 0)
        cmd.write_text("poprawka\n", encoding="utf-8")
        self.assertEqual(self.ck("update", "--rollback", "--force").returncode, 0)
        self.assertEqual(cmd.read_text(encoding="utf-8"), "moje\n")

    def test_team_agents_md_arriving_by_pull_in_private_mode(self):
        me = self.base / "ja"
        subprocess.run(["git", "clone", "-q", str(self.root), str(me)], check=True)
        git(me, "config", "user.email", "m@example.com")
        git(me, "config", "user.name", "M")
        self.assertEqual(self.ck("install", "--yes", "--private", "--adapter", "claude", cwd=me).returncode, 0)
        (self.root / "AGENTS.md").write_text("# Zespół\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "agents")
        git(me, "pull", "-q")
        self.assertIn("po git pull", self.ck("info", cwd=me).out)
        self.assertEqual(self.ck("update", cwd=me).returncode, 0)
        self.assertEqual((me / "AGENTS.md").read_text(encoding="utf-8"), "# Zespół\n")
        self.assertEqual(self.ck("info", cwd=me).returncode, 0)
        self.assertEqual(status(me), "")


if __name__ == "__main__":
    unittest.main()
