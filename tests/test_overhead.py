"""ADR-0024: the free measurement of the harness on an example project (`scripts/overhead.py`)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import overhead
from helpers import TempDirMixin

ROOT = Path(__file__).resolve().parents[1]
COMMANDS = {"quick": ["start", "finish"], "bug": ["start", "repro", "verify"],
            "feature": ["start", "spec-check", "spec-review", "approve", "handoff", "test", "break", "finish"]}


def files(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


class OverheadTest(TempDirMixin, unittest.TestCase):
    def output(self, data, *args):
        out = io.StringIO()
        with mock.patch.object(overhead, "measure", return_value=data) as measure, contextlib.redirect_stdout(out):
            self.assertEqual(overhead.main(list(args)), 0)
        return out.getvalue(), measure.call_args.args[0]

    def test_one_run(self):
        """The script as a process, from a copy of the repo, with a home and a temporary folder that show every change."""
        home, tmp, repo = self.base / "person", self.base / "tmp", self.base / "repo"
        for rel in (".claude/settings.json", ".codex/config.toml", ".ck-adlc/config.json", ".gitconfig", ".config/git/config"):
            (home / rel).parent.mkdir(parents=True, exist_ok=True)
            (home / rel).write_text("mine", encoding="utf-8")
        for name in ("src", "scripts", "modules"):
            shutil.copytree(ROOT / name, repo / name, ignore=shutil.ignore_patterns("__pycache__"))
        tmp.mkdir()
        env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "CK_HOME": str(home / ".ck-adlc"), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
               "XDG_CONFIG_HOME": str(home / ".config"), "TMPDIR": str(tmp), "TEMP": str(tmp), "TMP": str(tmp), "GIT_CONFIG_GLOBAL": os.devnull}
        for name in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"):      # bytecode in the repo would be a change too
            env.pop(name, None)
        before = files(home), files(repo)
        r = subprocess.run([sys.executable, str(repo / "scripts" / "overhead.py"), "--runs", "1", "--json"], cwd=self.base, env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(files(home), before[0])
        self.assertEqual(sorted(files(repo)), sorted(before[1]))
        self.assertEqual(files(repo), before[1])
        self.assertEqual(list(tmp.iterdir()), [])
        data = json.loads(r.stdout)
        self.assertEqual({k: v["status"] for k, v in data["paths"].items()}, {"quick": "done", "bug": "verified", "feature": "done"})
        self.assertEqual({k: list(v["commands"]) for k, v in data["paths"].items()}, COMMANDS)
        numbers = [data["hooks"][k] for k in (overhead.GUARD, overhead.BEFORE, overhead.END)]
        for path in data["paths"].values():
            for x in (*path["commands"].values(), path["all"]):
                numbers.append(x)
                self.assertLess(x["runs"]["median"], x["median"])
        for x in numbers:
            self.assertTrue(0 < x["median"] <= x["max"], x)
        self.assertGreater(data["paths"]["quick"]["commands"]["finish"]["runs"]["median"], 0)
        self.assertEqual(json.loads(self.output(data, "--json")[0]), data)
        text = self.output(data)[0]                                          # the same numbers in both forms
        for x in numbers:
            self.assertIn(f"| {x['median']} | {x['max']} |", text)

    def test_the_number_of_runs(self):
        data = {"date": "", "system": "", "python": "", "cores": 1, "runs": 5, "hooks": {}, "paths": {}}
        self.assertEqual((self.output(data)[1], self.output(data, "--runs", "2")[1]), (5, 2))
        self.assertEqual(overhead.summary([1, 9, 2.4]), {"median": 2, "max": 9})
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            overhead.main(["--runs", "0"])

    def test_the_folder_goes_after_an_error(self):
        tmp = self.base / "tmp"
        tmp.mkdir()

        def fails(project, approve):
            raise OSError("no space")

        with mock.patch.object(tempfile, "tempdir", str(tmp)), \
                mock.patch.object(overhead, "example", side_effect=lambda base, env: (base / "example").mkdir() or base / "example"):
            for steps, error in ((fails, OSError), (lambda p, _approve: mock.patch.object(p, "state", return_value={"status": "open"}).start(), SystemExit)):
                with mock.patch.dict(overhead.PATHS, quick=(steps, "done")), self.assertRaises(error):
                    overhead.measure(1)
                self.assertEqual(list(tmp.iterdir()), [])

    def test_no_approval_outside_the_folder(self):
        """The message of the example's human is for the example only, also for a link or a git folder that leads outside."""
        outside, inner = self.base / "outside" / "project", self.base / "outside" / "inner"
        (outside / ".git" / "ck-adlc" / "paths").mkdir(parents=True)
        (outside / ".git" / "ck-adlc" / "paths" / "task.json").write_text('{"path": "feature", "review": {"hash": "abc"}}', encoding="utf-8")
        inner.mkdir()
        (inner / ".git").write_text(f"gitdir: {outside / '.git'}\n", encoding="utf-8")
        before, refused = files(self.base), []

        def steps(project, approve):
            roots = [outside, inner, project.root / ".." / ".." / ".." / "outside" / "project", project.root]
            shutil.copy(inner / ".git", project.root / ".git")               # inside the folder, with the state of the project outside
            for root in roots:
                with mock.patch.object(overhead.Project, "measure", side_effect=AssertionError("a command")), \
                        self.assertRaisesRegex(SystemExit, "only the human approves there"):
                    approve(overhead.Project(root, project.env))
                refused.append(root)
            raise OSError("enough")

        with mock.patch.object(tempfile, "tempdir", str(self.base)), mock.patch.dict(overhead.PATHS, quick=(steps, "done")), \
                mock.patch.object(overhead, "example", side_effect=lambda base, env: (base / "example").mkdir() or base / "example"), \
                self.assertRaisesRegex(OSError, "enough"):
            overhead.measure(1)
        self.assertEqual(len(refused), 4)
        self.assertEqual(files(self.base), before)
        self.assertFalse(hasattr(overhead, "approve"))


if __name__ == "__main__":
    unittest.main()
