"""ADR-0022: proofs that the harness makes itself, on copies of the final and of the old version.

The script runs inside the test process on small repos without an installed harness, so one case takes a fraction of a
second. The hooks through `ck hook` and the message of the human are checked in `test_paths.py`."""

import contextlib
import difflib
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from helpers import TempDirMixin, git, make_repo, symlink_or_skip

HOOKS = Path(__file__).resolve().parents[1] / "modules" / "module-paths" / "hooks"
if str(HOOKS) not in sys.path:
    sys.path.insert(0, str(HOOKS))
import feature  # noqa: E402
import paths  # noqa: E402
import proof  # noqa: E402

PY = f'"{sys.executable}"'
CALC = "def value():\n    return 2\n"
FIXED = "def value():\n    return 1\n"


def unit(module="tests.test_value"):
    return f"{PY} -m unittest {module}"


def case(name, check, first="from calc import value\n"):
    """A test file with one test."""
    return f"import unittest\n{first}\n\nclass T(unittest.TestCase):\n    def test_{name}(self):\n        {check}\n"


TEST = case("value", "self.assertEqual(value(), 1)")
WRONG = "AssertionError: 2 != 1"


class Base(TempDirMixin, unittest.TestCase):
    FILES = {"calc.py": CALC, "tests/__init__.py": "", ".gitignore": "ignored/\nnode_modules/\n*.env\n",
             "tests/test_calc.py": case("ok", "self.assertTrue(value())")}

    def setUp(self):
        super().setUp()
        self.root = Path(os.path.realpath(make_repo(self.base, "proj", self.FILES)))
        self.head = self.git("rev-parse", "HEAD")
        self.settings = dict(paths.DEFAULTS)
        for patch in (mock.patch.object(paths, "settings_from_ck", lambda root: self.settings),
                      mock.patch.object(paths, "warn_hooks_off", lambda root: None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)

    def tearDown(self):
        os.chdir(HOOKS)                                                      # Windows does not delete the current folder
        super().tearDown()

    def git(self, *args):
        return git(self.root, *args).stdout.strip()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))

    def read(self, rel):
        return (self.root / rel).read_text("utf-8")

    def commit(self, message="change"):
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def cli(self, *args, code=0, stdin=b""):
        """The script: what it printed, and the exit code is checked."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
                mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(stdin))):
            got = paths.main([str(a) for a in args])
        text = out.getvalue() + err.getvalue()
        self.assertEqual(got, code, text)
        return text

    def state(self):
        return paths.load_state(self.root)

    def versions(self, **kw):
        return proof.Versions(self.root, self.head, self.settings, **kw)

    def around(self):
        """What a proof must not change."""
        index = self.root / ".git/index"
        return (self.git("status", "--porcelain", "--ignored", "--untracked-files=all"), index.read_bytes(),
                self.git("worktree", "list"), self.git("rev-parse", "HEAD"), self.git("branch", "-a"),
                sorted(p.name for p in (self.root / ".git").glob("worktrees/*")))


class CopyTest(Base):
    """Requirement 1: a proof is made in a copy."""

    def listing(self, tree, versions=None):
        code, out = (versions or self.versions()).run(tree, f'{PY} -c "import os; print(sorted(os.path.relpath(os.path.join('
                                                            "d, f)).replace(os.sep, '/').encode() for d, _, fs in os.walk('.') "
                                                            'for f in fs))"')
        self.assertEqual(code, 0, out)
        return out

    def test_what_is_in_the_final_version(self):
        self.write("old.py", "x = 1\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD")
        name = "a file with \u0105.txt"
        self.write(name, "new\n")
        self.write("data.bin", bytes(range(256)))
        (self.root / "old.py").unlink()
        for rel in ("ignored/x.py", "docs/ck/tasks/t.md", "pkg/__pycache__/a.pyc", "coverage/new.txt"):
            self.write(rel, "x")
        self.write("staged.env", "x\n")                                      # ignored, but added by hand
        self.git("add", "-f", "staged.env")
        before = self.around()
        v = self.versions()
        out = self.listing(v.final, v)
        for rel in (name, "data.bin", "staged.env", "calc.py"):
            self.assertIn(repr(rel.encode()), out)
        for rel in ("old.py", "ignored", "docs/ck", "__pycache__", "coverage"):
            self.assertNotIn(rel, out)
        code, out = v.run(v.final, f'{PY} -c "print(open(\'data.bin\', \'rb\').read() == bytes(range(256)))"')
        self.assertIn("True", out)
        self.assertEqual(self.around(), before)

    def test_generated_files_of_the_base_stay(self):
        self.write("coverage/kept.txt", "x\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD")
        self.write("coverage/new.txt", "x\n")
        final = proof.final_tree(self.root, self.head, self.settings)
        out = self.listing(self.versions().final)
        self.assertIn("coverage/kept.txt", out)
        self.assertNotIn("coverage/new.txt", out)
        self.commit()                                                        # the hash is the same after a commit
        self.assertEqual(proof.final_tree(self.root, self.head, self.settings), final)

    def test_a_hidden_change_is_seen(self):
        for flag in ("--assume-unchanged", "--skip-worktree"):
            with self.subTest(flag=flag):
                self.write("calc.py", CALC)
                before = proof.final_tree(self.root, self.head, self.settings)
                self.git("update-index", flag, "calc.py")
                self.write("calc.py", FIXED)
                self.assertNotEqual(proof.final_tree(self.root, self.head, self.settings), before)
                self.git("update-index", flag.replace("--", "--no-"), "calc.py")

    def test_old_version(self):
        self.write("tests/test_gone.py", "x = 1\n")
        self.write("tests/test_other.py", "x = 1\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD")
        (self.root / "tests/test_gone.py").unlink()
        for rel in ("tests/test_value.py", "check.py", "new.py", "run.cfg", "src/lib.py", "tests/inside.py"):
            self.write(rel, "x = 2\n")
        self.write("tests/test_other.py", "x = 2\n")
        self.write("calc.py", FIXED)
        v = self.versions(named=["check.py"], inside=["src/lib.py", "tests/inside.py"])
        out = self.listing(v.old(), v)
        for rel in ("tests/test_value.py", "check.py", "calc.py"):
            self.assertIn(rel, out)
        for rel in ("test_gone", "new.py", "run.cfg", "lib.py", "inside.py"):
            self.assertNotIn(rel, out)
        show = f'{PY} -c "print(open(\'calc.py\').read(), open(\'tests/test_other.py\').read())"'
        self.assertIn("return 2", v.run(v.old(), show)[1])
        self.assertIn("x = 2", v.run(v.old(), show)[1])
        self.assertIn("x = 1", v.run(v.old(only=["check.py"]), show)[1])
        out = self.listing(v.old(only=["check.py"], extra=["run.cfg"]), v)
        for rel in ("test_gone.py", "check.py", "run.cfg"):
            self.assertIn(rel, out)
        self.assertNotIn("test_value", out)

    def test_folder_that_the_system_still_holds(self):
        """Windows: the content of the copy can be removed, but its folder stays while a stopped program ends."""
        before, remove = self.around(), shutil.rmtree
        for held in (3, 99):
            calls = []

            def rmtree(folder, *args, **kw):
                copy = Path(folder) / self.root.name
                if not copy.is_dir() or len(calls) >= held:
                    return remove(folder, *args, **kw)
                calls.append(folder)
                for entry in copy.iterdir():
                    remove(entry) if entry.is_dir() and not entry.is_symlink() else entry.unlink()
                raise PermissionError("the folder is in use")

            with self.subTest(held=held), mock.patch.object(proof.shutil, "rmtree", rmtree), mock.patch.object(time, "sleep"):
                v = self.versions()
                self.assertEqual(v.run(v.final, f"{PY} -c pass")[0], 0)
                self.assertEqual(self.around(), before, "a record of the copy stays")
                self.assertEqual(v.last.parent.exists(), held == 99)
            remove(v.last.parent, ignore_errors=True)

    def test_nothing_changes_around_a_proof(self):
        self.write("new.py", "x = 1\n")
        self.git("add", "new.py")
        self.write("calc.py", FIXED)
        hook = self.root / ".git/hooks/post-checkout"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(f"#!/bin/sh\necho x > '{self.base.as_posix()}/hook'\n", encoding="utf-8")
        hook.chmod(0o755)
        self.write("node_modules/dep/index.js", "x\n")
        before = self.around()
        self.settings["proof.timeout"] = {"seconds": 1}
        for command, want in (("-c pass", 0), ('-c "import sys; sys.exit(3)"', 3),
                              ('-c "import time; time.sleep(60)"', paths.TIMED_OUT),
                              ('-c "import os; os.makedirs(\'r/o\'); open(\'r/o/f\', \'w\'); os.chmod(\'r/o/f\', 0o444); '
                               'os.chmod(\'r/o\', 0o555)"', 0)):
            with self.subTest(command=command):
                v = self.versions()
                self.assertEqual(v.run(v.final, f"{PY} {command}")[0], want)
                self.assertEqual(self.around(), before)
                self.assertFalse(v.last.exists())
        self.assertFalse((self.base / "hook").exists())
        self.assertTrue((self.root / "node_modules/dep/index.js").exists())

    def test_a_missing_folder_of_another_worktree_stays_on_the_list(self):
        self.git("worktree", "add", "-q", "--detach", str(self.base / "mine"))
        os.rename(self.base / "mine", self.base / "moved")
        before = self.around()
        v = self.versions()
        v.run(v.final, f"{PY} -c pass")
        self.assertEqual(self.around(), before)

    @unittest.skipIf(os.name == "nt", "signals of POSIX")
    def test_interrupt(self):
        self.cli("start", "quick", "--title", "x", "--dod", "d.")
        self.write("calc.py", FIXED)
        before = self.around()
        for sig in (signal.SIGTERM, signal.SIGINT):
            with self.subTest(sig=sig):
                started = self.base / f"started-{sig}"
                sleep = f"{PY} -c \"import os, time; open('{started}', 'w').write(str(os.getpid())); time.sleep(60)\""
                p = subprocess.Popen([sys.executable, HOOKS / "paths.py", "finish", "--cmd", sleep + "; true"], cwd=self.root,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self.addCleanup(p.kill)
                self.wait(lambda: started.exists() and started.read_text())
                p.send_signal(sig)
                self.assertNotEqual(p.wait(20), 0)
                self.assertEqual(self.around(), before)
                self.gone(int(started.read_text()))

    def wait(self, what):
        end = time.monotonic() + 20
        while not what():
            self.assertLess(time.monotonic(), end, "waited too long")
            time.sleep(0.02)

    def gone(self, pid):
        def dead():
            try:
                state = Path(f"/proc/{pid}/stat").read_text() if Path("/proc/self").exists() else ""
                os.kill(pid, 0)
            except OSError:
                return True
            return ") Z " in state
        self.wait(dead)

    @unittest.skipIf(os.name == "nt", "process groups of POSIX")
    def test_a_timeout_ends_the_whole_group(self):
        self.settings["proof.timeout"] = {"seconds": 1}
        mark = self.base / "child"
        v = self.versions()
        code, out = v.run(v.final, f"{PY} -c \"import os, time; open('{mark}', 'w').write(str(os.getpid())); time.sleep(60)\" & wait")
        self.assertEqual(code, paths.TIMED_OUT)
        self.assertIn("timed out after 1 s", out)
        self.gone(int(mark.read_text()))

    def test_every_run_has_a_fresh_copy(self):
        v = self.versions()
        command = f'{PY} -c "import os; print(os.path.exists(\'made\')); open(\'made\', \'w\')" & rem ' if os.name == "nt" else \
            f'{PY} -c "import os; print(os.path.exists(\'made\')); open(\'made\', \'w\')" # '
        for i in range(2):
            self.assertIn("False", v.run(v.final, command + str(i))[1])

    def test_the_same_run_happens_once(self):
        v = self.versions()
        command = f"{PY} -c \"open(r'{self.base / 'runs'}', 'a').write('x')\""
        for tree in (v.final, v.final, self.versions().final, v.old()):
            v.run(tree, command)
        self.assertEqual((self.base / "runs").read_text(), "x")              # nothing changed, so both versions are one
        self.write("calc.py", FIXED)
        v = self.versions()
        v.run(v.final, command)
        v.run(v.old(), command)
        self.assertEqual((self.base / "runs").read_text(), "xxx")

    def test_dependency_folders_are_linked(self):
        for rel in ("node_modules/a.txt", "web/node_modules/b.txt", ".venv/c.txt"):
            self.write(rel, "x\n")
        self.write("web/app.js", "x\n")
        probe = self.base / "probe"
        symlink_or_skip(self, self.base, probe)
        v = self.versions()
        code, out = v.run(v.final, f"{PY} -c \"import os; print([os.path.exists(p) for p in ('node_modules/a.txt', "
                                   "'web/node_modules/b.txt', '.venv/c.txt')]); os.remove('node_modules/a.txt')\"")
        self.assertIn("[True, True, True]", out)
        self.assertTrue((self.root / "web/node_modules/b.txt").exists())     # the copy is removed, not what it links to

    def test_links_that_cannot_be_made_name_the_setting(self):
        self.write("node_modules/a.txt", "x\n")
        v = self.versions()
        before = self.around()
        with mock.patch.object(proof, "link", side_effect=OSError("no right")):
            with self.assertRaisesRegex(proof.ProofError, r"paths\.proof\.prepare"):
                v.run(v.final, f"{PY} -c pass")
        self.assertEqual(self.around(), before)

    def test_prepare(self):
        self.write("node_modules/a.txt", "x\n")
        self.write("local.env", "secret\n")
        self.write("calc.py", FIXED)
        self.settings["proof.prepare"] = (f"{PY} -c \"import os, shutil; shutil.copy(os.path.join(os.environ["
                                          "'CK_PROOF_SOURCE'], 'local.env'), 'local.env')\"")
        v = self.versions()
        command = f"{PY} -c \"import os; print(os.path.exists('local.env'), os.path.exists('node_modules'))\""
        for tree in (v.final, v.old()):
            self.assertIn("True False", v.run(tree, command)[1])
        self.settings["proof.prepare"] = f'{PY} -c "import sys; print(\'no network\'); sys.exit(1)"'
        v, before = self.versions(), self.around()
        with self.assertRaisesRegex(proof.ProofError, r"(?s)paths\.proof\.prepare.*no network"):
            v.run(v.final, command)
        self.assertEqual(self.around(), before)

    def test_a_missing_base_is_said(self):
        self.head = "1" * 40
        with self.assertRaisesRegex(proof.ProofError, "is not in this repo"):
            self.versions()


FIRST = "1. value() returns 1. Criterion: test_value.\n   Test: `tests/test_value.py`"
KEEP = "2. The module can be imported.\n   Test: tests/test_calc.py, passes before the change"
INSIDE = "1. value() returns 1.\n   Test: `calc.py`, tests inside the code"


def diff(file, old, new):
    lines = difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{file}", f"b/{file}")
    return "".join(lines)


def deleted(file, old):
    return diff(file, old, "").replace(f"+++ b/{file}", "+++ /dev/null").replace(
        f"--- a/{file}", f"diff --git a/{file} b/{file}\ndeleted file mode 100644\n--- a/{file}")


BREAK = diff("calc.py", FIXED, FIXED.replace("1", "7"))
BROKEN = "AssertionError: 7 != 1"


class FeatureProof(Base):
    def spec(self, requirements=FIRST):
        out = self.cli("start", "feature", "--title", "Discount", "--problem", "None.", "--outcome", "value() returns 1.",
                       "--affected", "calc.py", "--consumers", "none", "--terms", "none")
        self.rel = json.loads(out.splitlines()[0])["file"]
        text = self.read(self.rel)
        for name, body in (("Requirements", requirements), ("Unchanged", "- The signature: `calc.py`"),
                           ("Plan", "1. A test, then the code.")):
            text = re.sub(rf"## {name}\n\n.*?\n\n## ", lambda m: f"## {name}\n\n{body}\n\n## ", text, count=1, flags=re.S)
        self.write(self.rel, text)

    def approved(self, requirements=FIRST):
        self.spec(requirements)
        self.cli("spec-check")
        self.review()
        self.write("tests/test_value.py", TEST)

    def review(self):
        self.cli("spec-review", "--verdict", "ok")
        self.cli("approve")

    def save(self, n=1, cmd=None, expect=WRONG, code=0, extra=()):
        return self.cli("test", "--requirement", n, "--cmd", cmd or unit(), *(["--expect", expect] if expect else []),
                        *extra, code=code)

    def brk(self, n=1, patch=BREAK, expect=BROKEN, code=0, extra=()):
        data = patch if isinstance(patch, bytes) else patch.encode("utf-8", "surrogateescape")
        return self.cli("break", "--requirement", n, "--patch", "-", "--expect", expect, *extra, code=code, stdin=data)

    def finish(self, code=0):
        return self.cli("finish", code=code)

    def records(self):
        return {r["requirement"]: r for r in map(json.loads, (
            ln for ln in self.read(self.rel).split("\n## Tests\n")[1].splitlines() if ln.startswith("{")))}

    def done(self):
        """A finished feature with one requirement."""
        self.approved()
        self.write("calc.py", FIXED)
        self.save()
        self.brk()
        return self.finish()


class MessagesTest(unittest.TestCase):
    """What a failed run means, from its exit code and output."""

    def judge(self, out, expect="x", code=1, **kw):
        return paths.failing_run(code, out, expect, **kw)

    def test_known_failures_to_load(self):
        for out in ("SyntaxError: invalid syntax", "E   ImportError: cannot import name 'x'", "ModuleNotFoundError: No module",
                    "ImportError: Failed to import test module: test_x", "ERROR collecting tests/test_x.py",
                    "  ● Test suite failed to run", "Error: Cannot find module './x'", "src/a.ts(3,5): error TS2304: x",
                    "error[E0425]: cannot find value `x` in this scope", "error: could not compile `calc`",
                    "FAIL\tcalc [build failed]", "FAIL calc [setup failed]", "A.cs(1,2): error CS0103: x",
                    "[ERROR] COMPILATION ERROR :", "calc.c:3:5: error: x undeclared", "undefined reference to `x'",
                    "PHP Parse error: syntax error, unexpected x", "e: file:///a/Calc.kt:3:5 x",
                    "cannot load such file -- calc (LoadError) x"):
            with self.subTest(out=out):
                self.assertEqual(self.judge(f"start\n{out}\nreason 7\n", "reason 7", load=False), "load")
                self.assertEqual(self.judge(f"start\n{out}\nreason 7\n", "reason 7"), "")
                self.assertEqual(self.judge(f"{out}\nreason 7\n", "reason 7", load=False, passing=f"{out}\n"), "",
                                 "a line that the passing run has too")

    def test_a_failed_check_is_not_a_failure_to_load(self):
        for out in ("AssertionError: 2 != 1", "AssertionError: ImportError not raised", "Expected: 1\nReceived: 2",
                    "--- FAIL: TestValue (0.00s)\n    calc_test.go:9: got 2", "thread 'x' panicked at src/lib.rs:9:5",
                    "TypeError: value() takes 0 positional arguments", "NameError: name 'x' is not defined"):
            with self.subTest(out=out):
                self.assertEqual(self.judge(f"{out} x", load=False), "")

    def test_never_a_failure_for_the_given_reason(self):
        self.assertEqual(self.judge("x", code=0), "passes")
        self.assertEqual(self.judge("timed out", "timed out", code=paths.TIMED_OUT), "timed out")
        self.assertEqual(self.judge("x", code=127), "not run")
        self.assertEqual(self.judge("y"), "other reason")
        self.assertEqual(self.judge("x", passing="x"), "shown always")


    def test_a_check_that_is_not_there_never_fails_for_a_reason(self):
        for out in ("python: can't open file '/a/check.py': [Errno 2] No such file or directory",
                    "/usr/bin/python3.12: can't open file 'check.py': [Errno 2] No such file or directory",
                    "C:\\py\\python.exe: can't open file 'C:\\a\\check.py': [Errno 2] No such file or directory",
                    "sh: 0: cannot open check.sh: No such file", "bash: check.sh: No such file or directory",
                    "bash: line 1: ./check.sh: No such file or directory", "ERROR: file or directory not found: check.py",
                    "ERROR: not found: /a/test_x.py::test_new", "make: *** No rule to make target 'check'.  Stop.",
                    "make[1]: *** No rule to make target `check'.  Stop.", "make: *** No targets specified and no makefile found.  Stop.",
                    'npm error Missing script: "check"', 'npm ERR! Missing script: "check"', 'error Command "check" not found.',
                    "ERR_PNPM_NO_SCRIPT  Missing script: check", 'error: Script not found "check"',
                    "ruby: No such file or directory -- check.rb (LoadError)", 'Can\'t open perl script "check.pl": No such file',
                    "stat /a/chk: directory not found", "no Go files in /a/chk"):
            with self.subTest(out=out):
                self.assertEqual(self.judge(f"start\n{out}\n", out[5:20]), "not run")

    def test_a_missing_file_can_be_the_bug(self):
        for out in ("FileNotFoundError: [Errno 2] No such file or directory: 'page.html'",
                    "make: *** No rule to make target 'calc.h', needed by 'calc.o'.  Stop.",
                    "deploy.sh: line 3: config: No such file or directory",
                    "ERROR: not found: 5", "error: file or directory not found: x",
                    "AssertionError: \"python: can't open file 'x'\" != ''"):
            with self.subTest(out=out):
                self.assertEqual(self.judge(f"start\n{out}\n", out[5:25]), "")


class SavedTest(FeatureProof):
    """Requirement 2: `test` runs on the old version."""

    def test_the_moment_does_not_matter(self):
        self.approved()
        self.save()
        first = self.records()[1]
        self.write("calc.py", FIXED)
        self.write("other.py", "x = 1\n")
        out = self.save()
        self.assertEqual({**self.records()[1], "at": ""}, {**first, "at": ""})
        self.assertEqual((first["cmd"], first["expect"], first["code"]), (unit(), WRONG, 1))
        self.assertNotIn("for a moment", out)

    def test_a_test_that_passes_on_the_old_version(self):
        self.write("calc.py", FIXED)
        self.commit()
        self.head = self.git("rev-parse", "HEAD")
        self.approved()
        for code in (FIXED, "def value():\n    return 0\n"):                 # the working tree does not decide
            self.write("calc.py", code)
            out = self.save(code=1)
            self.assertIn("passes on the old version", out)
            self.assertIn("paths.proof.prepare", out)
            self.assertNotIn("for a moment", out)

    def test_a_file_that_does_not_load_does_not_spoil_the_other(self):
        self.approved(FIRST + "\n2. A new name.\n   Test: tests/test_other.py")
        self.write("tests/test_other.py", case("other", "self.assertEqual(other(), 1)", "from calc import other\n"))
        self.write("calc.py", FIXED + "\n\ndef other():\n    return 1\n")
        every = f"{PY} -c \"import tests.test_other, unittest; unittest.main('tests.test_value')\""
        out = self.save(cmd=every, code=1)                                   # also alone it needs the other file
        self.assertIn("not for the given reason", out)
        lenient = (f"{PY} -c \"import os, unittest; os.path.exists('tests/test_other.py') and __import__('tests.test_other'); "
                   "unittest.main('tests.test_value')\"")
        self.save(cmd=lenient)
        self.assertEqual(self.records()[1]["files"], "only its own")
        self.save()
        self.assertEqual(self.records()[1]["files"], "all")

    def test_a_missing_helper_does_not_make_a_test_fail(self):
        """It passes with all test files; alone it would fail for the given reason, because its helper is missing."""
        self.approved()
        self.write("tests/test_helper.py", "VALUE = 2\n")
        self.write("tests/test_value.py", case("value", "self.assertEqual(value(), VALUE)",
                                               "from calc import value\ntry:\n    from tests.test_helper import VALUE\n"
                                               "except ImportError:\n    VALUE = 1\n"))
        self.assertIn("passes on the old version", self.save(code=1))
        self.assertNotIn("\n## Tests\n", self.read(self.rel))

    def test_with(self):
        self.approved()
        self.write("run.cfg", "1\n")
        self.write("tests/test_value.py", case("value", "self.assertEqual(value(), int(open('run.cfg').read()))"))
        self.assertIn("not for the given reason", self.save(code=1))
        for bad in ("none.cfg", self.rel, "../x"):
            self.assertIn("--with", self.save(extra=("--with", bad), code=1))
        self.save(extra=("--with", "./run.cfg"))
        self.assertEqual(self.records()[1]["with"], ["run.cfg"])
        self.write("calc.py", FIXED)
        out = self.brk(patch=diff("run.cfg", "1\n", "3\n"), expect="1 != 3", code=1)
        self.assertIn("run.cfg", out)
        self.brk()
        self.assertIn("run.cfg", self.finish())

    def test_a_timeout_is_never_the_reason(self):
        self.approved()
        self.settings["proof.timeout"] = {"seconds": 0.5}
        for expect in ("timed out", "x"):
            out = self.save(cmd=f'{PY} -c "import time; print(\'x\', flush=True); time.sleep(60)"', expect=expect, code=1)
            self.assertIn("timed out after 0.5 s", out)
            self.assertIn("paths.proof.timeout", out)

    def test_a_missing_tool_is_never_the_reason(self):
        self.approved()
        for cmd, expect in (("no-such-program-ck", "no-such-program-ck"), (f"{PY} -m no_such_module_ck", "No module named")):
            self.assertIn("did not run", self.save(cmd=cmd, expect=expect, code=1))

    def test_the_form_that_passes_before(self):
        self.approved(FIRST + "\n" + KEEP)
        self.write("calc.py", FIXED)
        self.save(2, unit("tests.test_calc"), None)
        self.assertEqual((self.records()[2]["expect"], self.records()[2]["code"]), (None, 0))
        self.write("tests/test_calc.py", TEST)                               # it now needs the change
        out = self.save(2, unit("tests.test_calc"), None, code=1)
        self.assertIn("has to pass", out)

    def test_the_file_from_the_spec_has_to_exist(self):
        self.approved()
        os.remove("tests/test_value.py")
        self.assertIn("`tests/test_value.py`", self.save(cmd=unit("tests.test_calc"), code=1))

    def test_a_line_that_names_no_file_is_refused_before_the_approval(self):
        for form in ("tests/test_value.py::T::test_value", "tests/test_value.py:7", "tests/test_value.py#T",
                     "tests/**/test_value.py", "`tests\\test_value.py`", "tests/test_value.py::T, passes before the change"):
            with self.subTest(form=form):
                self.spec(f"1. value() returns 1.\n   Test: {form}")
                out = self.cli("spec-check", code=1)
                self.assertIn("path of one file", out)
                self.assertIn(": 1", out)
                self.cli("clear")
        self.spec("1. value() returns 1.\n   Test: tests/[id].test.py")
        self.cli("spec-check")

    def test_after_done(self):
        self.done()
        self.save()
        self.assertIn("\nStatus: approved\n", self.read(self.rel))
        self.assertEqual(self.state()["status"], "approved")
        self.assertIn("- 1: no break", self.finish(code=1))          # a new test has no break
        self.brk()
        self.finish()
        self.assertIn("\nStatus: done\n", self.read(self.rel))


class InsideTest(FeatureProof):
    """Requirement 3: tests inside a code file."""
    CODE = FIXED + "\n\nif __name__ == '__main__':\n    assert value() == 1, f'got {value()}'\n"

    def test_the_whole_path(self):
        for file, old in (("calc.py", CALC), ("fresh.py", None), ("tests/tool.py", None)):
            with self.subTest(file=file):
                self.write("calc.py", CALC)
                self.approved(INSIDE.replace("calc.py", file))
                self.assertIn(f"- 1: tests inside the code ({file})", feature.for_the_human(
                    self.read(self.rel)))
                self.write("calc.py", FIXED)
                cmd = f'{PY} {file} && echo fine'
                if old is None:
                    self.assertIn(f"`{file}`", self.save(cmd=cmd, expect=None, code=1))
                self.write(file, self.CODE)
                self.assertIn("leave --expect out", self.save(cmd=cmd, code=2))
                self.save(cmd=cmd, expect=None)
                self.brk(patch=diff(file, self.CODE, self.CODE.replace("return 1", "return 5")), expect="got 5")
                out = self.finish()
                self.assertIn("no run on the old version", out)
                self.assertNotIn("old", self.records()[1]["result"])
                self.cli("clear")

    def test_a_code_file_in_another_form_is_refused(self):
        for form in ("`calc.py`", "calc.py, passes before the change", "./calc.py"):
            self.spec(f"1. value() returns 1.\n   Test: {form}")
            out = self.cli("spec-check", code=1)
            self.assertIn("tests inside the code", out)
            self.assertIn("calc.py", out)
            self.cli("clear")
        for good in (INSIDE, "1. New.\n   Test: check.py", KEEP):
            self.spec(good)
            self.cli("spec-check")
            self.cli("clear")


class BreakTest(FeatureProof):
    """Requirement 4: a break that the test notices."""

    def fixed(self, requirements=FIRST):
        self.approved(requirements)
        self.write("calc.py", FIXED)
        self.save()

    def test_a_break_is_saved(self):
        self.fixed()
        self.brk()
        saved = self.records()[1]["break"]
        self.assertEqual((saved["patch"], saved["expect"], saved["code"]), (BREAK, BROKEN, 1))
        self.assertEqual(self.read("calc.py"), FIXED)
        self.save()                                                          # a new test removes it
        self.assertNotIn("break", self.records()[1])

    def test_a_test_without_an_assertion(self):
        self.approved()
        self.write("calc.py", FIXED)
        self.write("tests/test_value.py", case("value", "new()", "from calc import new, value\n"))
        self.write("calc.py", FIXED + "\n\ndef new():\n    return value()\n")
        self.save(expect="cannot import name")                               # fails on the old version, checks nothing
        patch = diff("calc.py", self.read("calc.py"), self.read("calc.py").replace("return 1", "return 7"))
        out = self.brk(patch=patch, code=1)
        self.assertIn("does not check its requirement", out)
        self.assertIn("paths.proof.prepare", out)

    def test_refused_breaks(self):
        self.write("package.json", "{}\n")
        self.write("coverage/x.py", "x = 1\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD")
        self.fixed()
        before = self.read(self.rel)
        self.write("node_modules/a.js", "x\n")
        cases = {
            "does not apply": diff("calc.py", "a\nb\n", "a\nc\n"),
            "does not apply ": "not a diff\n",
            "changes nothing": "",
            "touches a test file": diff("tests/test_value.py", TEST, TEST.replace("1)", "9)")),
            "touches a dependency file": diff("package.json", "{}\n", "[]\n"),
            "touches a dependency file ": "diff --git a/node_modules/b.js b/node_modules/b.js\nnew file mode 100644\n--- /dev/null\n"
                           "+++ b/node_modules/b.js\n@@ -0,0 +1 @@\n+x\n",
            "touches a task file": "diff --git a/docs/ck/tasks/x.md b/docs/ck/tasks/x.md\nnew file mode 100644\n--- /dev/null\n"
                         "+++ b/docs/ck/tasks/x.md\n@@ -0,0 +1 @@\n+x\n"}
        for why, patch in cases.items():
            with self.subTest(why=why):
                self.assertIn(why.strip(), self.brk(patch=patch, code=1))
        self.assertIn("manual", self.brk(patch=cases["touches a dependency file"], code=1))
        self.assertIn("a/", self.brk(patch=cases["does not apply"], code=1))
        mixed = BREAK + cases["touches a test file"]
        self.assertIn("test file", self.brk(patch=mixed, code=1))
        self.assertIn("not for the given reason", self.brk(expect="KeyError", code=1))
        self.assertIn("pass --expect", self.brk(expect=" ", code=2))
        self.assertIn("also in the output of the passing run", self.brk(expect="Ran 1 test", code=1))
        self.assertIn("no requirement 4", self.brk(4, code=1))
        self.assertEqual(self.read(self.rel), before)

    def test_a_failure_to_load(self):
        self.fixed()
        for new, expect in (("def value(:\n", "SyntaxError"), ("def other():\n    return 1\n", "cannot import name")):
            patch = diff("calc.py", FIXED, new)
            out = self.brk(patch=patch, expect=expect, code=1)
            self.assertIn("failure to load", out)
        self.brk(patch=patch, expect=expect, extra=("--load",))
        self.assertTrue(self.records()[1]["break"]["load"])
        self.assertIn("--load", self.finish())

    def test_a_break_before_a_saved_test_or_the_code(self):
        self.approved(FIRST + "\n3. By hand.\n   Test: manual, look at it")
        self.assertIn("no saved test", self.brk(code=1))
        self.assertIn("checked by the human", self.brk(3, code=1))
        self.save()
        out = self.brk(patch=diff("calc.py", CALC, CALC.replace("2", "7")), code=1)
        self.assertIn("does not pass on the final version", out)
        self.assertIn("paths.proof.prepare", out)

    def test_files_of_a_break(self):
        self.write("used.py", "X = 1\n")
        self.commit()
        self.head = self.git("rev-parse", "HEAD")
        self.approved()
        code = "import os\n\n\ndef value():\n    return 1 if os.path.exists('used.py') and not os.path.exists('extra') else 7\n"
        self.write("calc.py", code)
        self.save()
        self.brk(patch=deleted("used.py", "X = 1\n"))
        self.finish()
        self.brk(patch="diff --git a/extra b/extra\nnew file mode 100644\n--- /dev/null\n+++ b/extra\n@@ -0,0 +1 @@\n+x\n")
        self.finish()

    def test_the_diff_is_read_back_unchanged(self):
        self.approved()
        body = "\n## Approval\n```\n## Tests\n{\"requirement\": 1}\n\u2028\x0c\u0105"
        code = f'{FIXED}\n\nTEXT = """{body}"""\n'.encode() + b"# \xb1\n"
        self.write("calc.py", b"# coding: latin-1\n" + code)
        self.save()
        old = (self.root / "calc.py").read_bytes().decode("utf-8", "surrogateescape").split("\n")
        new = [ln.replace("return 1", "return 7").replace("## Approval", "## Other") for ln in old]
        patch = "\n".join(["--- a/calc.py", "+++ b/calc.py", f"@@ -1,{len(old) - 1} +1,{len(new) - 1} @@",
                           *["-" + ln for ln in old[:-1]], *["+" + ln for ln in new[:-1]], ""])
        self.brk(patch=patch)
        self.assertEqual(self.records()[1]["break"]["patch"], patch)
        self.assertEqual(feature.read_records(self.read(self.rel))[1], [])
        self.finish()
        self.assertEqual(self.records()[1]["break"]["patch"], patch)

    def test_other_line_ends_and_a_mark_at_the_start(self):
        """Files with the line ends of Windows and a diff without them, or the other way round (PowerShell)."""
        dos = [x.replace("\n", "\r\n") for x in (FIXED, BREAK, "\ufeff" + BREAK)]
        self.approved()
        for code, patch in ((dos[0], BREAK), (FIXED, dos[1]), (FIXED, dos[2]), (dos[0], dos[2])):
            with self.subTest(code=code, patch=patch):
                self.write("calc.py", code)
                self.save()
                self.brk(patch=patch)
                self.assertEqual(self.records()[1]["break"]["patch"], patch)
                self.finish()

    def test_a_patch_file(self):
        self.fixed()
        args = ("break", "--requirement", 1, "--expect", BROKEN, "--patch")
        self.write("my.patch", BREAK)
        self.assertIn("part of the change", self.cli(*args, "my.patch", code=1))
        self.assertIn("cannot read", self.cli(*args, "none.patch", code=1))
        os.remove("my.patch")
        outside = self.base / "my.patch"
        outside.write_bytes(BREAK.encode())
        self.cli(*args, outside)


class FinishTest(FeatureProof):
    """Requirement 5: `finish` makes the whole proof again."""

    def test_done(self):
        out = self.done()
        rec = self.records()[1]
        final = proof.final_tree(self.root, self.head, self.settings)
        self.assertEqual({k: rec["result"][k] for k in ("final", "old", "break", "tree")},
                         {"final": 0, "old": 1, "break": 1, "tree": final})
        self.assertEqual(self.state()["status"], "done")
        self.assertIn("\nStatus: done\n", self.read(self.rel))
        self.assertIn("value() returns 1. Criterion: test_value.", out)

    def refused(self, *parts):
        out = self.finish(code=1)
        for part in parts:
            self.assertIn(part, out)
        self.assertNotIn("\nStatus: done", self.read(self.rel))
        return out

    def ready(self):
        self.approved()
        self.write("calc.py", FIXED)
        self.save()
        self.brk()

    def test_missing_records(self):
        self.approved(FIRST + "\n" + KEEP)
        self.write("calc.py", FIXED)
        out = self.refused("- 1: no saved test", "- 2: no saved test")
        self.assertNotIn("for a moment", out)
        self.save()
        self.refused("- 1: no break", "- 2: no saved test")

    def test_the_file_of_the_requirement_went_away(self):
        self.approved()
        self.write("tests/test_other.py", TEST)
        self.write("calc.py", FIXED)
        self.save(cmd=unit("tests.test_other"))
        self.brk()
        os.remove("tests/test_value.py")
        self.refused("`tests/test_value.py` from the line `Test:` is not in the final version")

    def test_a_weakened_test(self):
        self.ready()
        for weak in ("self.assertTrue(value)", "self.assertEqual(value(), 7)"):
            self.write("tests/test_value.py", case("value", weak))
            self.refused("- 1: ")
        self.write("tests/test_value.py", case("value", "value() == 2 and self.fail('2 != 1')"))
        self.refused("- 1: ", "does not check its requirement")              # still red on the old version

    def test_the_fragment_in_the_passing_run(self):
        """The test fails on the old version, but the message it was expected to give is printed always."""
        self.ready()
        self.write("tests/test_value.py", TEST.replace("import unittest", f"import unittest\nprint({WRONG!r})"))
        self.refused("- 1: ", "also in the output of the passing run")

    def test_code_that_broke_after_the_records(self):
        self.ready()
        self.write("calc.py", FIXED.replace("1", "3"))
        self.refused("- 1: ")
        self.write("calc.py", "def value():\n    one = 1\n    return one\n")
        out = self.refused("- 1: the break does not apply", "save a new one")
        self.assertNotIn("Running", out)
        self.brk(patch=diff("calc.py", self.read("calc.py"), "def value():\n    one = 7\n    return one\n"))
        self.finish()

    def test_one_command_for_two_requirements(self):
        self.approved(FIRST + "\n2. Never None.\n   Test: tests/test_value.py")
        self.write("calc.py", FIXED)
        self.save()
        self.save(2)
        self.brk()
        self.brk(2)
        self.write("tests/test_value.py", TEST + f"\n\nwith open({str(self.base / 'runs')!r}, 'a') as f:\n    f.write('x')\n")
        self.finish()
        self.assertEqual((self.base / "runs").read_text(), "xxx")

    def test_an_edited_record_does_not_run(self):
        self.ready()
        good = self.read(self.rel)
        mark = self.base / "ran"
        rec = self.records()[1]
        for change in ({"break": {**rec["break"], "patch": BREAK.replace("return 7", f"return open({str(mark)!r}, 'w')")}},
                       {"break": {**rec["break"], "expect": "7"}}, {"cmd": f"echo x> {mark}"}, {"with": ["calc.py"]},
                       {"expect": "E"}, {"break": {**rec["break"], "load": True}}, {"more": 1}):
            with self.subTest(change=change):
                self.write(self.rel, good.replace(json.dumps(rec, ensure_ascii=False), json.dumps({**rec, **change})))
                self.assertIn("- 1: the record was edited", self.finish(code=1))
        self.assertFalse(mark.exists())
        self.write(self.rel, good)
        self.finish()

    def test_a_change_during_finish(self):
        self.ready()
        good = self.read("tests/test_value.py")
        for target in (self.root / self.rel, self.root / "calc.py"):
            with self.subTest(target=target):
                self.write("tests/test_value.py", good + f"\n\nwith open({str(target)!r}, 'a') as f:\n    f.write('# x\\n')\n")
                self.refused("changed while the tests were running")
                self.write("calc.py", FIXED)

    def test_another_clone(self):
        self.ready()
        self.commit()
        clone = self.base / "clone"
        subprocess.run(["git", "clone", "-q", "-c", "core.autocrlf=false", self.root.as_uri(), str(clone)], check=True,
                       capture_output=True)
        os.chdir(clone)
        self.root = Path(os.path.realpath(clone))
        out = self.cli("resume", self.rel)
        for part in (unit(), WRONG, BROKEN, "return 7", "-    return 1"):
            self.assertIn(part, out)
        self.cli("approve")
        self.finish()
        self.assertEqual(self.state()["status"], "done")

    def test_done_is_taken_back_before_a_new_proof(self):
        self.done()
        self.write("tests/test_value.py", case("value", "self.assertTrue(value)"))
        self.refused("- 1: ")
        self.assertEqual(self.state()["status"], "approved")

    def test_options_of_the_quick_change(self):
        self.ready()
        self.assertIn("quick change", self.cli("finish", "--unproven", "x", code=2))



class BugProof(Base):
    """Requirement 7: `verify` runs the final test on the old version."""

    def start(self):
        out = self.cli("start", "bug", "--title", "Wrong value", "--current", "2", "--expected", "1", "--unchanged", "x")
        self.rel = json.loads(out.splitlines()[0])["file"]
        self.write("tests/test_value.py", TEST)

    def repro(self, cmd=None, expect=WRONG, code=0, extra=()):
        return self.cli("repro", "--cmd", cmd or unit(), "--expect", expect, *extra, code=code)

    def verify(self, *parts, code=1, extra=()):
        out = self.cli("verify", *extra, code=code)
        for part in parts:
            self.assertIn(part, out)
        self.assertEqual("\nStatus: verified\n" in self.read(self.rel), code == 0)
        return out

    def record(self):
        [line] = [ln for ln in self.read(self.rel).split("\n## Tests\n")[1].splitlines() if ln.startswith("{")]
        return json.loads(line)

    def test_the_example_from_the_problem(self):
        self.start()
        self.repro()
        self.write("calc.py", "# fixed\n" + CALC)
        self.write("tests/test_value.py", case("value", "value()"))
        self.verify("passes on the old version")
        self.assertEqual(self.state()["status"], "reproduced")

    def test_a_real_fix(self):
        self.start()
        self.repro()
        self.assertEqual(self.state()["repro"]["files"], ["tests/test_value.py"])
        self.verify("the code did not change")
        self.write("calc.py", FIXED.replace("1", "3"))
        self.verify("does not pass on the final version")
        self.write("calc.py", FIXED)
        self.verify(code=0)
        rec = self.record()
        tree = proof.final_tree(self.root, self.head, self.settings)
        self.assertEqual((rec["cmd"], rec["expect"], rec["code"], rec["files"]), (unit(), WRONG, 1, ["tests/test_value.py"]))
        self.assertEqual({k: rec["result"][k] for k in ("final", "old", "tree")}, {"final": 0, "old": 1, "tree": tree})
        self.assertIn("\nFormat: 2\n", self.read(self.rel))
        self.assertIn(f"\nBase: {self.head}\n", self.read(self.rel))

    def test_an_improved_test(self):
        self.start()
        self.repro()
        self.write("calc.py", FIXED)
        self.write("tests/test_value.py", TEST + "        self.assertEqual(value() + 1, 2)\n")
        self.verify(code=0)

    def test_another_new_test_that_does_not_load(self):
        self.start()
        cmd = f"{PY} -m unittest discover -s tests -t ."
        self.repro(cmd)
        self.write("calc.py", FIXED + "\n\ndef other():\n    return 1\n")
        self.write("tests/test_other.py", case("other", "self.assertEqual(other(), 1)", "from calc import other\n"))
        self.verify(code=0)
        self.assertEqual(self.record()["result"]["files"], "only its own")
        other = self.read("tests/test_other.py").replace("import unittest\n", "").replace("class T(", "class O(")
        self.write("tests/test_value.py", TEST + "\n\n" + other)              # the same in the file of the repro
        out = self.verify("failure to load", "a separate file")
        self.assertLess(out.index("a separate file"), out.index("--load"))

    def test_a_failure_to_load(self):
        self.start()
        only = case("value", "pass", "from calc import new\n")
        self.write("tests/test_value.py", only)
        out = self.repro(expect="cannot import name", code=1)
        self.assertIn("failure to load", out)
        out = self.repro(expect="cannot import name", extra=("--load",))
        self.assertIn("--load", out)
        self.assertTrue(self.record()["load"])
        self.write("calc.py", CALC + "\nnew = 1\n")
        self.assertIn("--load", self.verify(code=0))
        # the same without --load at the start
        self.cli("clear")
        self.write("calc.py", CALC)
        self.start()
        self.repro()
        self.write("calc.py", FIXED + "\nnew = 1\n")
        self.write("tests/test_value.py", TEST.replace("import value", "import new, value"))
        self.write("tests/test_value.py", f"print('{WRONG}' if __import__('calc').value() == 2 else '')\n"
                   + TEST.replace("import value", "import new, value"))
        self.verify("failure to load")
        self.assertIn("--load", self.verify(code=0, extra=("--load",)))
        self.assertTrue(self.record()["load"])

    def test_a_bug_started_before_the_change(self):
        for weak in (False, True):
            with self.subTest(weak=weak):
                self.write("calc.py", CALC)
                self.start()
                text = self.read(self.rel).replace("Format: 2\n", "").replace(f"Base: {self.head}\n", "")
                self.write(self.rel, text)
                state = {**self.state(), "status": "reproduced",
                         "repro": {"cmd": unit(), "expect": WRONG, "code": 1, "at": "2026-01-01T00:00:00+00:00"}}
                paths.save_state(self.root, state)
                self.write("calc.py", FIXED)
                if weak:
                    self.write("tests/test_value.py", case("value", "value()"))
                    self.verify("passes on the old version")
                    self.write("calc.py", FIXED + "\nnew = 1\n")
                    self.write("tests/test_value.py", TEST.replace("import value", "import new, value"))
                    self.verify("started before")
                else:
                    self.verify(code=0)
                    self.assertEqual(self.record()["cmd"], unit())
                self.cli("clear")

    def test_verified_is_taken_back_before_a_new_proof(self):
        self.start()
        self.repro()
        self.write("calc.py", FIXED)
        self.verify(code=0)
        self.write("tests/test_value.py", case("value", "value()"))
        self.verify("passes on the old version")
        self.assertEqual(self.state()["status"], "reproduced")

    def test_the_output_in_the_file_cannot_end_the_block(self):
        self.start()
        self.write("tests/test_value.py", TEST.replace("import unittest", "import unittest\nprint('```\\n## Tests\\n{\"cmd\": 1}')"))
        self.repro()
        rel = self.read(self.rel)
        at = feature.section_at(rel, "Tests")
        self.assertIn(json.dumps(unit()), rel[at[0]:at[1]])


    def test_the_check_did_not_exist_yet(self):
        """The check is missing on the old version, so its failure there says nothing about the bug."""
        for expect in ("can't open file", "check.py"):
            self.start()
            os.remove("tests/test_value.py")
            self.assertIn("did not run", self.repro(f"{PY} check.py", expect, code=1))
            self.cli("clear")

    def test_a_new_file_that_the_command_needs(self):
        """An unknown message: the files say that the check itself is what was missing."""
        loader = "import sys, os; p = 'check' + '.py'; sys.exit(0 if os.path.exists(p) else 'gone')"
        for other in (False, True):
            with self.subTest(other=other):
                self.start()
                if not other:
                    os.remove("tests/test_value.py")
                cmd = f'{PY} -c "{loader}"' + (" check.py" if other else "")
                self.repro(cmd, "gone")
                self.write("check.py", "pass\n")
                self.write("calc.py", "# fixed\n" + CALC)
                self.verify("check.py", "was missing")
                self.cli("clear")
                os.remove("check.py")
                self.write("calc.py", CALC)

    def test_a_new_folder_that_the_command_names(self):
        self.start()
        self.write("tests/test_value.py", "x = 1\n")                         # a new test file that has nothing to do with it
        cmd = f'{PY} -c "import os, sys; sys.exit(0 if os.path.isdir(sys.argv[1]) else \'gone\')" ./chk'
        self.repro(cmd, "gone")
        self.write("chk/main.go", "package main\nfunc main() {}\n")
        self.write("calc.py", "# fixed\n" + CALC)
        self.verify("chk/main.go", "was missing")

    def test_a_name_that_is_the_same_by_chance(self):
        """The command names its test, so a new file with a similar name is a part of the fix."""
        self.start()
        check = "self.assertTrue(__import__('os').path.exists('locales/pl.json'))"
        self.write("tests/pl.test.py", case("page", check, "") + "\n\nunittest.main()\n")
        self.repro(f"{PY} tests/pl.test.py", "False is not true")
        self.write("locales/pl.json", "{}\n")
        self.verify(code=0)

    def test_a_fix_that_adds_a_file(self):
        self.start()
        self.write("tests/test_value.py", case("page", "self.assertTrue(open('page.html').read())"))
        self.repro(expect="No such file or directory: 'page.html'")
        self.write("page.html", "x\n")
        self.verify(code=0)

    def test_a_change_during_verify(self):
        self.start()
        self.repro()
        self.write("calc.py", FIXED)
        real = proof.Versions.on_old

        def later(v, *args, **kw):
            self.write("calc.py", CALC)
            return real(v, *args, **kw)
        with mock.patch.object(proof.Versions, "on_old", later):
            self.verify("changed while the tests were running")


class QuickProof(Base):
    """Requirement 8: a quick change that was not proven says so."""

    def start(self):
        out = self.cli("start", "quick", "--title", "Small", "--dod", "value() returns 1.", "--replace")
        self.rel = json.loads(out.splitlines()[0])["file"]
        self.write("tests/test_value.py", TEST)
        self.write("calc.py", FIXED)

    def record(self):
        [line] = [ln for ln in self.read(self.rel).split("\n## Tests\n")[1].splitlines() if ln.startswith("{")]
        return json.loads(line)

    def finished(self, status, *args, why=""):
        out = self.cli("finish", *args)
        self.assertIn(f"\nStatus: {status}\n", self.read(self.rel))
        self.assertEqual(self.state()["status"], status)
        rec = self.record()
        self.assertEqual(rec["result"]["tree"], proof.final_tree(self.root, self.head, self.settings))
        if status == "done":
            self.assertNotIn("not proven", rec)
            self.assertNotIn("not proven", out)
        else:
            self.assertIn(why, rec["not proven"])
            self.assertIn(why, out)
            self.assertIn("Tell the human", out)
        return rec

    def test_refusals(self):
        self.start()
        self.assertIn("--unproven", self.cli("finish", code=2))
        self.assertIn("--unproven", self.cli("finish", "--cmd", unit(), "--unproven", "x", code=2))
        for args in (("--unproven", " "), ("--cmd", " "), ("--expect", "x"), ("--unproven", "x", "--expect", "y")):
            self.cli("finish", *args, code=2)
        self.write("calc.py", FIXED.replace("1", "3"))
        self.assertIn("does not pass on the final version", self.cli("finish", "--cmd", unit(), "--expect", WRONG, code=1))
        self.assertIn("did not run", self.cli("finish", "--cmd", "no-such-program-ck", code=1))
        self.assertEqual(self.state()["status"], "open")
        self.assertIn("\nStatus: open\n", self.read(self.rel))

    def test_done(self):
        self.start()
        rec = self.finished("done", "--cmd", unit(), "--expect", WRONG)
        self.assertEqual((rec["cmd"], rec["expect"], rec["result"]["final"], rec["result"]["old"]), (unit(), WRONG, 0, 1))
        self.assertIn("\nFormat: 2\n", self.read(self.rel))
        self.assertIn(f"\nBase: {self.head}\n", self.read(self.rel))

    def test_done_not_proven(self):
        status = "done, not proven"
        self.start()
        self.assertNotIn("cmd", self.finished(status, "--unproven", "only a comment", why="only a comment"))
        self.finished(status, "--cmd", unit("tests.test_calc"), "--expect", "x", why="passes on the old version too")
        self.finished(status, "--cmd", unit("tests.test_calc"), why="passes on the old version too")
        self.finished(status, "--cmd", unit(), why="--expect")
        self.finished(status, "--cmd", unit(), "--expect", "KeyError", why="not for the given reason")
        self.finished(status, "--cmd", unit(), "--expect", "Ran 1 test", why="shows nothing")
        self.write("tool.py", "pass\n")
        self.finished(status, "--cmd", f"{PY} -m tool", "--expect", "No module", why="did not run")
        self.write("calc.py", FIXED + "\nnew = 1\n")
        self.write("tests/test_value.py", case("value", "pass", "from calc import new\n"))
        self.finished(status, "--cmd", unit(), "--expect", "cannot import name", why="failure to load")

    def test_the_check_did_not_exist_yet(self):
        status = "done, not proven"
        self.start()
        self.write("check.py", "pass\n")
        self.finished(status, "--cmd", f"{PY} check.py", "--expect", "can't open file", why="did not run")
        exists = "import sys, os; sys.exit(0 if os.path.exists('check.py') else 'gone')"
        self.finished(status, "--cmd", f'{PY} -c "{exists}"', "--expect", "gone", why="was missing")
        self.finished("done", "--cmd", unit(), "--expect", WRONG)

    def test_a_change_during_finish(self):
        self.start()
        real = paths.quick_result

        def later(*args):
            self.write("calc.py", CALC + "\n")
            return real(*args)
        with mock.patch.object(paths, "quick_result", later):
            out = self.cli("finish", "--cmd", unit(), "--expect", WRONG, code=1)
        self.assertIn("changed while the command was running", out)
        self.assertIn("\nStatus: open\n", self.read(self.rel))

    def test_a_failed_proof_takes_done_back(self):
        self.start()
        self.finished("done", "--cmd", unit(), "--expect", WRONG)
        self.write("calc.py", CALC + "\n")
        self.cli("finish", "--cmd", unit(), "--expect", WRONG, code=1)
        self.assertEqual(self.state()["status"], "open")
        self.assertIn("\nStatus: open\n", self.read(self.rel))



class StopProof(FeatureProof):
    """Requirement 10: a change after the proof makes it out of date. The hook runs inside the process, without `ck`."""

    def stop(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            paths.hook(json.dumps({"event": "stop", "root": str(self.root), "cwd": str(self.root), "host": "claude"}))
        res = json.loads(out.getvalue())
        return res.get("reason") if res.get("block") else None

    def outdated(self, command, status):
        self.assertIn(command, self.stop() or "")
        self.assertIn(f"\nStatus: {status}\n", self.read(self.rel))
        self.assertEqual(self.state()["status"], status)

    def test_a_change_after_finish(self):
        self.git("checkout", "-qb", "feature")
        self.done()
        self.assertIsNone(self.stop())
        self.write(self.rel, self.read(self.rel) + "\nA note.\n")            # only the task file
        self.assertIsNone(self.stop())
        self.commit()
        self.assertIsNone(self.stop())
        self.write("other.py", "x = 1\n")
        self.outdated("finish", "approved")
        self.finish()
        self.assertIsNone(self.stop())
        self.assertIn("\nStatus: done\n", self.read(self.rel))
        self.git("add", ".")
        self.git("checkout", "-qb", "next")                                  # a fix in a commit, on a new branch
        self.write("other.py", "x = 2\n")
        self.git("commit", "-qa", "--amend", "-m", "x")
        self.outdated("finish", "approved")

    def test_files_that_do_not_count(self):
        self.done()
        self.write("ignored/x", "x\n")
        self.write("coverage/x", "x\n")
        self.write("docs/ck/tasks/other.md", "x\n")
        self.assertIsNone(self.stop())
        self.write("new.txt", "x\n")
        self.outdated("finish", "approved")

    def test_other_branch_and_after_the_merge(self):
        main = self.git("rev-parse", "--abbrev-ref", "HEAD")
        self.git("checkout", "-qb", "feature")
        self.done()
        self.commit()
        self.git("checkout", "-q", main)
        self.write("calc.py", "x = 1\n")
        self.assertIsNone(self.stop())                                       # the task file is not here
        self.git("checkout", "-q", "--", "calc.py")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "feature")
        self.git("checkout", "-qb", "later")
        self.write("calc.py", "x = 1\n")
        self.assertIsNone(self.stop())
        self.assertEqual(self.state()["status"], "done")

    def test_a_spec_merged_before_the_work_is_still_checked(self):
        main = self.git("rev-parse", "--abbrev-ref", "HEAD")
        self.approved()
        os.remove("tests/test_value.py")
        self.commit("spec")
        self.git("checkout", "-qb", "feature")
        self.assertIn("Status: approved", self.git("show", f"{main}:{self.rel}"))
        self.write("tests/test_value.py", TEST)
        self.write("calc.py", FIXED)
        self.save()
        self.brk()
        self.finish()
        self.write("calc.py", FIXED + "\n")
        self.outdated("finish", "approved")

    def test_without_the_base(self):
        self.done()
        state = self.state()
        paths.save_state(self.root, {**state, "base": "1" * 40})
        self.assertIsNone(self.stop())
        self.write("calc.py", FIXED + "\n")
        self.outdated("finish", "approved")

    def test_a_status_written_by_hand(self):
        self.approved()
        self.write("calc.py", FIXED)
        for status in ("done", "verified", "done, not proven", "to check"):
            with self.subTest(status=status):
                self.write(self.rel, self.read(self.rel).replace("Status: approved", f"Status: {status}"))
                self.outdated("finish", "approved")
        self.assertIsNone(self.stop())

    def test_a_status_written_in_another_way(self):
        self.approved()
        self.write("calc.py", FIXED)
        for bad in ("Status: Done", "Status: done.", "Status: **done**", "Status: `done`", "Status: proven", "Status:done",
                    " Status: done", "- Status: done", "> Status: done", "**Status:** done", "status: done", "Status: done\nStatus: approved",
                    "Status: approved\nStatus: done", "Status: approved, done"):
            with self.subTest(bad=bad):
                self.write(self.rel, self.read(self.rel).replace("Status: approved", bad, 1))
                self.outdated("finish", "approved")
                head = self.read(self.rel).split("\n## ")[0]
                self.assertEqual(re.findall("(?im)^.*status.*$", head), ["Status: approved"])
                self.assertIsNone(self.stop())

    def test_a_resumed_task_waits_for_the_human(self):
        """The file says the status from the other machine. That is no claim of the agent, so nothing asks for a proof."""
        self.git("checkout", "-qb", "feature")
        for status, body in (("reviewed", "\n1. value() returns 1, always."), ("conflict", "\n1. value() returns 1, always."),
                             ("to check", "\n1. value() returns 1.")):
            with self.subTest(status=status):
                self.approved()
                self.write(self.rel, self.read(self.rel).replace("Status: approved", f"Status: {status}")
                           .replace("\n1. value() returns 1.", body))
                self.commit("spec")
                self.cli("clear")
                self.cli("resume", self.rel)
                self.assertIn(self.state()["status"], ("spec", "reviewed"))
                self.assertNotIn("no proof gave", self.stop() or "")
                self.assertNotIn("\nStatus: to check\n", self.read(self.rel))
                self.cli("clear")
                self.git("checkout", "-q", "--", ".")
                self.git("rm", "-q", self.rel)
                self.commit("away")

    def test_a_status_written_before_the_approval(self):
        self.spec()
        self.write(self.rel, self.read(self.rel).replace("Status: spec", "Status: done"))
        self.outdated("spec-check", "spec")

    def test_a_correct_status_in_another_spelling(self):
        self.done()
        self.write(self.rel, self.read(self.rel).replace("Status: done", "Status: **Done**"))
        self.assertIsNone(self.stop())

    def test_a_reopened_task_has_no_proof(self):
        self.done()
        self.write("calc.py", FIXED + "\n")
        self.outdated("finish", "approved")
        self.assertFalse({"proof", "check"} & set(self.state()))

    def test_bug_and_quick(self):
        self.rel = json.loads(self.cli("start", "bug", "--title", "b", "--current", "2", "--expected", "1", "--unchanged",
                                       "x").splitlines()[0])["file"]
        self.write("tests/test_value.py", TEST)
        self.cli("repro", "--cmd", unit(), "--expect", WRONG)
        self.write("calc.py", FIXED)
        self.write(self.rel, self.read(self.rel).replace("Status: reproduced", "Status: verified"))
        self.outdated("verify", "reproduced")
        self.cli("verify")
        self.assertIsNone(self.stop())
        self.write("calc.py", FIXED + "\n")
        self.outdated("verify", "reproduced")
        self.assertIn("verify", self.stop())                                 # as before: a fix without a verification
        self.rel = json.loads(self.cli("start", "quick", "--title", "q", "--dod", "x", "--replace").splitlines()[0])["file"]
        self.cli("finish", "--unproven", "a comment")
        self.assertIsNone(self.stop())
        self.write("calc.py", FIXED + "\n\n")
        self.outdated("finish", "open")

    def test_a_version_that_cannot_be_read(self):
        self.done()
        with mock.patch.object(proof, "final_tree", side_effect=proof.ProofError("no right to read x")):
            self.outdated("no right to read x", "approved")


class OldTestsBase(Base):
    """ADR-0023: a repo whose starting version names its test command."""
    SUITE = f"{PY} -m unittest discover -s tests -t ."
    OLD = case("calc", "self.assertEqual(value(), 2)")
    FILES = {**Base.FILES, "adlc.config.json": json.dumps({"paths": {"proof": {"oldTests": SUITE}}}), "tests/test_calc.py": OLD,
             "tests/helper.py": "def one():\n    return 1\n", "tests/__snapshots__/a.snap": "x\n", "tests/conftest.py": "a = 1\n"}

    def setUp(self):
        super().setUp()
        self.runs = []                                                       # the trees that the old tests ran on
        real = proof.Versions.copy

        def copy(v, tree, **more):
            if type(v) is not proof.Versions and more.get("ready", True):
                self.runs.append(tree)
            return real(v, tree, **more)
        patch = mock.patch.object(proof.Versions, "copy", copy)
        patch.start()
        self.addCleanup(patch.stop)

    def old(self, *approved):
        return proof.OldTests(self.root, self.head, approved=approved)

    def result(self, *approved):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.old(*approved).result()

    def expect(self, word, *why, runs=None):
        self.runs.clear()
        got = self.result()
        self.assertEqual(got["result"], word, got)
        for part in why:
            self.assertIn(part, got["reason"])
        if runs is not None:
            self.assertEqual(len(self.runs), runs)
        return got

    def back(self):
        """The files of the starting version again, for the next case."""
        self.git("reset", "-q", "--hard", self.head)
        self.git("clean", "-qfd")

    def config(self, files=(), **settings):
        """Another starting version: dotted settings for `adlc.config.json`, and files."""
        data = {}
        for key, value in settings.items():
            *path, last = key.replace("__", ".").split(".")
            at = data
            for part in path:
                at = at.setdefault(part, {})
            at[last] = value
        self.write("adlc.config.json", json.dumps(data))
        for rel, text in dict(files).items():
            self.write(rel, text)
        self.commit("start")
        self.head = self.git("rev-parse", "HEAD")


class OldTestsRun(OldTestsBase):
    """ADR-0023, requirement 1: the old tests run on the new code, in a version of their own."""

    def test_what_starts_the_run(self):
        self.config({"checks/a.txt": "x\n", "src/tests/lib.py": "x = 1\n", "tests/run.sh": "x\n", "tests/__mocks__/m.js": "x\n"},
                    paths__proof__oldTests=self.SUITE, paths__proof__testFiles=["checks/**"])
        cases = [("weakened", {"tests/test_calc.py": case("calc", "value()")}, ["tests/test_calc.py"]),
                 ("deleted", {"tests/test_calc.py": None}, ["tests/test_calc.py"]),
                 ("renamed", {"tests/test_calc.py": None, "tests/test_new.py": self.OLD}, ["tests/test_calc.py"]),
                 ("snapshot", {"tests/__snapshots__/a.snap": "y\n"}, ["tests/__snapshots__/a.snap"]),
                 ("testFiles", {"checks/a.txt": "y\n"}, ["checks/a.txt"]),
                 ("inside the code", {"src/tests/lib.py": "x = 2\n"}, ["src/tests/lib.py"]),
                 *((name, {name: "x = 1\n"}, [name]) for name in (
                     "conftest.py", "tests/a/conftest.py", "tests/a/__init__.py", "tests/pytest.ini", "tests/tox.ini", "tests/setup.cfg",
                     "tests/jest.config.js", "tests/vitest.config.ts", "tests/.mocharc.json", "tests/karma.conf.js",
                     "tests/phpunit.xml", "__mocks__/calc.js", "src/__mocks__/x/y.json")),
                 ("only new tests", {"tests/test_new.py": self.OLD, "tests/data.json": "1", "fixtures/a.json": "1"}, []),
                 ("other files", {"calc.py": FIXED, "pytest.ini": "x", "src/__init__.py": "", "tests/ruff.toml": "x"}, [])]
        with mock.patch.object(proof.OldTests, "judge", return_value=("hold", "x", "x")) as judge:
            for name, files, want in cases:
                with self.subTest(name=name):
                    judge.reset_mock()
                    for rel, text in files.items():
                        (self.root / rel).unlink() if text is None else self.write(rel, text)
                    got = self.result()
                    self.assertEqual((got["files"], got["result"], judge.call_count),
                                     (want, "hold", 1) if want else ([], "not run", 0))
                    self.back()
            self.assertIn("changed no existing test file", self.result()["reason"])
            if os.name != "nt":
                (self.root / "tests/test_calc.py").chmod(0o755)
                self.assertIn("mode change", self.git("diff", "--summary"))
                self.assertEqual(self.result()["result"], "not run")

    def test_the_mixed_version(self):
        self.write("calc.py", CALC + "new = 1\n")
        self.write("tests/test_calc.py", case("calc", "value()"))
        self.write("tests/test_new.py", self.OLD)
        self.write("tests/conftest.py", "a = 2\n")
        self.write("tests/helper.py", "def one():\n    return 2\n")
        self.write("conftest.py", "x = 1\n")
        (self.root / "tests/__snapshots__/a.snap").unlink()
        self.write("docs/ck/tasks/t.md", "x")
        before = self.around()
        v = self.old()
        files = {ln.split("\t")[1]: ln for ln in self.git("ls-tree", "-r", v.mixed()).splitlines()}
        old = {ln.split("\t")[1]: ln for ln in self.git("ls-tree", "-r", self.head).splitlines()}
        self.assertEqual(sorted(files), sorted(old))                         # neither the new test, nor the new conftest.py
        self.assertEqual([f for f in files if files[f] != old[f]], ["calc.py"])
        self.assertEqual(self.expect("hold", runs=1)["command"], self.SUITE)
        self.assertEqual(self.around(), before)

    def test_a_weakened_test_is_found(self):
        self.write("calc.py", FIXED)
        self.write("tests/test_calc.py", case("calc", "value()"))
        got = self.expect("broken")
        self.assertIn("AssertionError: 1 != 2", got["output"])

    def test_a_new_test_with_a_changed_helper(self):
        self.write("tests/helper.py", "def two():\n    return 2\n")          # without `one`, which the new test does not need
        self.write("tests/test_new.py", case("new", "self.assertEqual(value(), two())", "from calc import value\nfrom tests.helper import two\n"))
        self.expect("hold", runs=1)

    def test_a_new_mock_that_hides_an_error(self):
        first = "import sys\nsys.path.insert(0, '__mocks__')\nfrom calc import value\n"
        self.config({"tests/test_calc.py": case("calc", "self.assertEqual(value(), 2)", first)}, paths__proof__oldTests=self.SUITE)
        self.write("calc.py", FIXED)
        self.write("__mocks__/calc.py", CALC)
        v = self.versions()
        self.assertEqual(v.run(v.final, self.SUITE)[0], 0)
        self.assertEqual(self.expect("broken")["files"], ["__mocks__/calc.py"])

    def test_the_files_of_the_task_do_not_count(self):
        """Also in a folder that only the settings of a person name."""
        self.settings["dir"] = "notes"
        self.write("tests/test_calc.py", case("calc", "value()"))
        trees = set()
        for text in ("one", "two"):
            self.write("notes/t.md", text)
            trees.add(proof.OldTests(self.root, self.head, ["notes/t.md"]).mixed())
        self.assertEqual(len(trees), 1)

    def test_the_versions_of_the_proof_stay(self):
        """The list of test files for the old tests is another one than that of ADR-0022."""
        self.write("fixtures/a.json", "1\n")
        self.write("src/thing_spec.rb", "x\n")
        self.write("tests/lib.py", "x\n")
        v, old = self.versions(inside=["tests/lib.py"]), self.old()
        for file in ("fixtures/a.json", "src/thing_spec.rb", "tests/lib.py"):
            self.assertFalse(v.is_test(file), file)
            self.assertTrue(old.is_test(file), file)
        self.assertNotIn("fixtures", self.git("ls-tree", "-r", v.old()))
        v.broken(diff("fixtures/a.json", "1\n", "2\n"))                      # a break may touch it, as before
        with self.assertRaisesRegex(proof.ProofError, "touches a test file"):
            v.broken(diff("tests/test_calc.py", self.OLD, self.OLD.replace("2)", "3)")))
        self.assertIn("not in the final version", feature.missing_file(v, "tests/test_gone.py"))

    def test_the_patterns_of_module_gates(self):
        scope = gates_scope()
        self.assertEqual(proof.GATES_TEST_FILE.pattern, scope.TEST_FILE.pattern)
        self.assertEqual(proof.TEST_DEF.pattern, scope.TEST_DEF.pattern)
        for name in ("pytest.ini", "tox.ini", "setup.cfg", "jest.config.mjs", "jest.config.json", "vitest.workspace.ts", ".mocharc", "karma.conf.ts",
                     "phpunit.xml.dist"):
            self.assertTrue(proof.SWITCH_FILE.search("tests/" + name) and scope.VERIFIER_FILE.search("tests/" + name), name)


def gates_scope():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ck_gates_scope", HOOKS.parents[1] / "module-gates" / "hooks" / "scope.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class OldTestsCommand(OldTestsBase):
    """ADR-0023, requirement 2: the task cannot choose what runs."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(sys.modules)                                 # `load_core` may put another `ck` in its place
        patch.start()
        self.addCleanup(patch.stop)

    def command(self):
        try:
            return self.old().command()
        except proof.CannotTell as e:
            return "cannot tell: " + e.args[0]

    def test_the_sources_in_order(self):
        self.config({"package.json": '{"scripts": {"test": "x"}}'}, paths__proof__oldTests="one", gates__verify__commands={"test": "two"})
        self.assertEqual(self.command(), "one")
        self.config(gates__verify__commands={"test": "two", "lint": "x"})
        self.assertEqual(self.command(), "two")
        self.config(gates__verify__commands={"lint": "x"})
        self.assertEqual(self.command(), "npm test")
        self.git("rm", "-q", "package.json", "adlc.config.json")             # a repo without settings
        self.commit()
        self.head = self.git("rev-parse", "HEAD")
        before = self.around()
        self.assertEqual(self.command(), "python -m unittest")
        self.assertEqual(self.around(), before)
        self.write("package.json", '{"scripts": {"test": "exit 0"}}')        # the task adds another way to test
        self.commit("a commit of the task")
        self.assertEqual(self.command(), "python -m unittest")

    def test_the_task_changes_nothing(self):
        self.config({"tests/test_calc.py": self.OLD}, gates__verify__commands={"test": self.SUITE},
                    paths__proof={"testFiles": ["checks/**"], "oldTestsTimeout": {"seconds": 77}, "prepare": f"{PY} -c pass"}, paths__dir="work")
        want = self.old().start
        self.write("adlc.config.json", json.dumps({"paths": {"dir": "tests", "proof": {
            "oldTests": "echo", "prepare": "exit 1", "testFiles": [], "oldTestsTimeout": {"seconds": 1}}}}))
        self.commit("a commit of the task")
        self.write("package.json", '{"scripts": {"test": "exit 0"}}')
        self.settings.update({"dir": "tests", "proof.oldTests": "echo", "proof.prepare": "exit 1", "proof.timeout": {"seconds": 1},
                              "proof.testFiles": ["calc.py"]})               # what `ck config` would say, a person too
        v = self.old()
        self.assertEqual((v.start.data, v.command()), (want.data, self.SUITE))
        self.assertEqual((v.timeout, v.prepare, v.start.patterns, v.settings["dir"]), (77, f"{PY} -c pass", ["checks/**"], "work"))
        self.assertTrue(v.is_test("checks/x") and not v.is_test("calc.py"))
        self.write("calc.py", FIXED)
        self.write("tests/test_calc.py", case("calc", "value()"))
        self.expect("broken")

    def test_the_environment(self):
        self.write("show.py", "import os, sys\ntext = f\"options {os.environ.get('PYTEST_ADDOPTS')} {os.environ.get('OTHER')}\"\n"
                              "print(text)\nopen(sys.argv[1], 'w').write(text)\n")
        self.config(paths__proof={"oldTests": f"{PY} show.py a", "prepare": f"{PY} show.py b"})
        self.write("tests/test_calc.py", "")
        with mock.patch.dict(os.environ, {"PYTEST_ADDOPTS": "-k none", "OTHER": "x"}):
            self.assertIn("options None x", self.expect("hold")["output"])
            with self.old().copy(self.head + "^{tree}") as at:
                self.assertEqual((at / "b").read_text(), "options None x")

    def test_cannot_tell(self):
        self.write("tests/test_calc.py", "")
        for text, why in (('{"paths": {"proof": {"oldTests": " "}}}', "`paths.proof.oldTests` of the starting version is empty"),
                          ('{"gates": {"verify": {"commands": {"test": ""}}}}', "`gates.verify.commands.test` of the starting version is empty"),
                          ("{", "cannot be read"), ("[]", "cannot be read"), (b"\xff\xfe", "cannot be read")):
            with self.subTest(text=text):
                self.back()
                self.write("adlc.config.json", text)
                self.commit("start")
                self.head = self.git("rev-parse", "HEAD")
                self.write("tests/test_calc.py", "")
                self.assertIsNone(self.expect("cannot tell", why, runs=0)["command"])

    def test_the_core(self):
        self.write("tests/test_calc.py", case("calc", "self.assertTrue(value())"))
        with mock.patch.object(proof, "load_core", return_value=False):
            self.expect("hold")                                              # a command from the settings needs no core
            self.back()
            self.config({"tests/test_calc.py": "x = 1\n"}, language="en")
            self.write("tests/test_calc.py", "")
            self.expect("cannot tell", "the core of ck", "cannot be loaded", runs=0)
        self.git("rm", "-qrf", "tests")
        self.write("spec/a.txt", "x\n")
        self.commit("start")
        self.head = self.git("rev-parse", "HEAD")
        self.write("spec/a.txt", "y\n")
        self.expect("cannot tell", "no test command, neither in the settings nor in its files", runs=0)

    def test_the_core_of_an_installed_ck(self):
        package = Path(__file__).resolve().parents[1] / "src"
        paths_ = [p for p in sys.path if not (Path(p or ".") / "ck").is_dir()]
        for name in [n for n in sys.modules if n.split(".")[0] == "ck"]:
            del sys.modules[name]
        with mock.patch.object(sys, "path", paths_), mock.patch.object(proof.shutil, "which", return_value="ck"), \
                mock.patch.object(proof.subprocess, "run") as run:
            for out, want in (("no json", False), ("[]", False), (json.dumps({"package": str(self.root)}), False),
                              (json.dumps({"package": str(package)}), True)):
                run.return_value = mock.Mock(stdout=out)
                self.assertEqual(proof.load_core(), want, out)


class OldTestsResult(OldTestsBase):
    """ADR-0023, requirement 3: four results, and only one of them is quiet."""

    def suite(self, code, **proof_settings):
        """A starting version whose test command is this Python code; `n` counts the runs before this one."""
        count = f"p = r'{self.base / 'count'}'; import os, sys, time; n = os.path.getsize(p) if os.path.exists(p) else 0; open(p, 'a').write('x'); "
        self.back()
        self.config(paths__proof={"oldTests": f'{PY} -c "{count}{code}"', **proof_settings})
        self.write("tests/test_calc.py", f"# {time.monotonic_ns()}\n")       # another content each time
        self.write("calc.py", FIXED)

    def test_hold(self):
        self.suite("print('fine')")
        self.assertIn("fine", self.expect("hold", runs=1)["output"])

    def test_flaky(self):
        self.suite("sys.exit(0 if n else 'first')")
        got = self.expect("flaky", "passed when it was made again", runs=2)
        self.assertEqual(self.runs[0], self.runs[1])                         # the same version, past the stored results
        self.assertIn("first", got["output"])

    def test_broken(self):
        self.write("tests/test_calc.py", case("calc", "value()"))
        self.write("calc.py", FIXED)
        self.expect("broken", "fails twice", "passes on the final version and on the starting version", runs=4)

    def test_broken_in_a_feature_with_a_new_test(self):
        """The new test fails on the starting version, as it has to. It is not a part of the runs there."""
        self.write("tests/test_calc.py", case("calc", "value()"))
        self.write("tests/test_value.py", TEST)
        self.write("calc.py", FIXED)
        self.expect("broken", runs=4)

    def test_red_from_the_start(self):
        self.config({"tests/test_red.py": case("red", "self.assertEqual(value(), 5)")}, paths__proof__oldTests=self.SUITE)
        self.write("tests/test_calc.py", case("calc", "value()"))
        self.write("calc.py", FIXED)
        self.expect("cannot tell", "fails also on the final version", runs=3)
        self.write("tests/test_red.py", "")                                  # repaired in the final version
        self.expect("cannot tell", "fails also on the starting version", runs=4)

    def test_a_timeout(self):
        for code, runs in (("time.sleep(60)", 1), ("time.sleep(60) if n else sys.exit(1)", 2)):
            with self.subTest(code=code):
                (self.base / "count").unlink(missing_ok=True)
                self.suite(code, oldTestsTimeout={"seconds": 1})
                self.settings["proof.timeout"] = {"seconds": 50}
                got = self.expect("cannot tell", "timed out after 1 s", "`paths.proof.oldTestsTimeout`", runs=runs)
                self.assertNotIn("`paths.proof.timeout`", got["reason"] + got["output"])

    def test_no_run(self):
        self.suite("pass", prepare=f'{PY} -c "print(\'no network\'); raise SystemExit(3)"')
        got = self.expect("cannot tell", "`paths.proof.prepare` failed (exit code 3)", runs=1)
        self.assertIn("no network", got["output"])
        self.assertNotIn("\n", got["reason"])
        self.suite("sys.exit(127)")
        self.expect("cannot tell", "does not start", runs=1)
        self.config(paths__proof__oldTests="no-such-program-ck")
        self.write("tests/test_calc.py", "x = 2\n")
        self.expect("cannot tell")
        self.suite("pass")
        with mock.patch.object(proof.Versions, "copy", side_effect=OSError("disk full")):
            self.expect("cannot tell", "disk full")

    def test_the_limit(self):
        self.assertEqual(self.old().timeout, 900)
        for bad in (0, -1, "9", None, True):
            self.config(paths__proof__oldTestsTimeout={"seconds": bad})
            self.assertEqual(self.old().timeout, 900, bad)

    def test_the_message_of_cannot_tell(self):
        self.suite("time.sleep(60)", oldTestsTimeout={"seconds": 1})
        with contextlib.redirect_stdout(io.StringIO()):
            text = feature.old_report(feature.old_tests(self.root, {"base": self.head, "file": "docs/ck/tasks/t.md"}))
        for part in ("cannot tell", "`paths.proof.oldTests`", "`paths.proof.oldTestsTimeout`", "works from the next task on"):
            self.assertIn(part, text)


class OldTestsOnThePath(OldTestsBase):
    """ADR-0023, requirements 1 to 3 through the commands of a quick change."""

    def finish(self):
        """A task that changes the behavior and weakens the old test for it."""
        self.cli("start", "quick", "--title", "x", "--dod", "x.")
        self.write("calc.py", FIXED)
        self.write("tests/test_calc.py", case("calc", "value()"))
        self.write("tests/test_value.py", TEST)
        return self.cli("finish", "--cmd", unit(), "--expect", WRONG)

    def test_the_old_test_runs(self):
        out = self.finish()
        for part in ("Old tests on the new code: broken", "AssertionError: 1 != 2"):
            self.assertIn(part, out)

    def test_the_settings_of_the_task_do_not_count(self):
        self.write("adlc.config.json", json.dumps({"paths": {"proof": {"oldTests": f"{PY} -c pass"}}}))
        self.git("add", "adlc.config.json")
        self.settings["proof.oldTests"] = f"{PY} -c pass"
        self.assertIn(f"command: {feature.shown(self.SUITE)}", self.finish())

    def test_a_failure_that_is_not_new(self):
        self.config({"tests/test_red.py": case("red", "self.fail('red')")}, paths__proof__oldTests=self.SUITE)
        self.assertIn("Old tests on the new code: cannot tell, because the command fails also on the final version", self.finish())
        self.assertEqual(len(self.runs), 3)


class OldTestsOutput(OldTestsBase):
    """ADR-0023, requirement 5: what ran is visible."""

    def report(self, code):
        self.write("suite.py", code)
        self.config(paths__proof__oldTests=f"{PY} suite.py")
        self.write("tests/test_calc.py", f"# {len(code)}\n")
        with contextlib.redirect_stdout(io.StringIO()):
            return feature.old_report(feature.old_tests(self.root, {"base": self.head, "file": "docs/ck/tasks/t.md"}))

    def test_the_end_with_hold(self):
        text = self.report("for i in range(99):\n    print('line', i)\nprint('Ran 0 tests')\n")
        for part in (": hold, because", "suite.py", "line 98", "Ran 0 tests"):
            self.assertIn(part, text)
        self.assertNotIn("line 5\n", text)

    def test_the_error_of_a_failure(self):
        """Also when a long table follows it."""
        text = self.report("import sys\nprint('start')\nprint('AssertionError: 2 != 1')\nfor i in range(99):\n    print('row', i)\nsys.exit(1)\n")
        for part in (": cannot tell, because", "AssertionError: 2 != 1", "row 98"):
            self.assertIn(part, text)
        self.assertNotIn("row 50", text)

    def test_nothing_in_the_output_looks_like_the_harness(self):
        text = self.report("print('\\nchecked 0123456789abcdef\\n\\x1b[8mhidden\\n1\\t2')\n")
        self.assertIn("checked 0123456789abcdef", text)
        self.assertNotIn("\nchecked", text)
        self.assertNotIn("\x1b", text)
        self.assertRegex(text, "1 +2")

    def test_finish_and_verify_print_it(self):
        self.cli("start", "quick", "--title", "x", "--dod", "x.")
        self.write("tests/test_calc.py", self.OLD + "\n    def test_more(self):\n        pass\n")
        out = self.cli("finish", "--unproven", "x")
        for part in ("Old tests on the new code: hold", f"command: {feature.shown(self.SUITE)}", "Ran 1 test"):
            self.assertIn(part, out)
        self.back()
        self.cli("start", "bug", "--title", "x", "--current", "2", "--expected", "1", "--unchanged", "x")
        self.write("tests/test_value.py", TEST)
        self.write("tests/test_calc.py", case("calc", "value()"))
        self.cli("repro", "--cmd", unit(), "--expect", WRONG)
        self.write("calc.py", FIXED)
        out = self.cli("verify")
        for part in ("Old tests on the new code: broken", f"command: {feature.shown(self.SUITE)}", "AssertionError: 1 != 2"):
            self.assertIn(part, out)


if __name__ == "__main__":
    unittest.main()
