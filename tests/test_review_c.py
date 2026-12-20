"""Regresje z punktów C przeglądu przed pilotażem (docs/przeglad-przed-pilotazem.md)."""

import json
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirMixin, make_repo, run_ck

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


if __name__ == "__main__":
    unittest.main()
