"""module-paths: proofs that the harness makes itself (ADR-0022) and the old tests on the new code (ADR-0023).

Two versions of a task become git trees through a temporary index:

- the final version: the working tree with new files, without the task files, ignored files and new generated files;
- the old version: the commit the task started from with the test files of the final version.

The old tests run on a third one, the mixed version: the final version with the test files of the starting version. What
runs there and how is read from the starting version alone, see `OldTests`.

Every run has a fresh copy of its tree: a temporary `git worktree` outside the repo, removed after the run. The files, the
index and the branch of the user stay as they are.

This file is a library of `paths.py` and `feature.py`; it has no entry point of its own.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path, PurePosixPath

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths as P  # noqa: E402

DEP_DIRS = ("node_modules", ".venv", "venv")            # dependencies outside git: a copy gets links to them
PREPARE = "paths.proof.prepare"
OUTSIDE = (f"When a link to a dependency folder, an environment variable or a path in the command leads back to the "
           f"original code, the copy is not what runs: the setting `{PREPARE}` (a command such as `npm ci` in every copy) is a "
           "possible way out.")
# git variables of the caller (e.g. of a git hook), which would lead to another repo or index
GIT_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX", "GIT_OBJECT_DIRECTORY",
           "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_CEILING_DIRECTORIES")
AUTHOR = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER")
          for what, value in (("NAME", "ck"), ("EMAIL", "ck@localhost"), ("DATE", "2000-01-01T00:00:00+0000"))}


class ProofError(Exception):
    """The proof could not be made; the text is for the agent and the human."""


def clean_env(**more: str) -> dict[str, str]:
    return {**{k: v for k, v in os.environ.items() if k not in GIT_ENV}, **more}


def git(root: Path, *args: str, given: bytes = b"", env: dict | None = None) -> str:
    """Output of git. Names stay exact, also those that are not UTF-8; an error stops the proof."""
    r = subprocess.run(["git", "-C", str(root), "-c", "core.fsmonitor=false", "-c", "core.safecrlf=false",
                        "-c", "core.splitIndex=false", *args],
                       input=given, capture_output=True, env=env or clean_env())
    if r.returncode != 0:
        raise ProofError(f"`git {args[0]}` failed: {r.stderr.decode('utf-8', 'replace').strip()[-1500:]}")
    return r.stdout.decode("utf-8", "surrogateescape")


def names(files) -> bytes:
    return "".join(f"{f}\0" for f in files).encode("utf-8", "surrogateescape")


def entries(listing: str) -> dict[str, str]:
    """{file: line for `update-index --index-info`} from `ls-files -s -z` or `ls-tree -r -z`, the same for both."""
    out = {}
    for ln in filter(None, listing.split("\0")):
        about, file = ln.split("\t", 1)
        mode, first, second = about.split()
        out[file] = f"{mode} {second if first in ('blob', 'commit') else first} 0\t{file}"
    return out


# ---------------------------------------------------------------- versions


@contextlib.contextmanager
def index_with(root: Path, lines):
    """Environment of git with a temporary index that has these files."""
    with tempfile.TemporaryDirectory(prefix="ck-proof-") as tmp:
        env = clean_env(GIT_INDEX_FILE=str(Path(tmp) / "index"))
        git(root, "update-index", "-z", "--add", "--replace", "--index-info", given=names(lines), env=env)
        yield env


def write_tree(root: Path, lines) -> str:
    with index_with(root, lines) as env:
        return git(root, "write-tree", "--missing-ok", env=env).strip()


def base_files(root: Path, base: str, settings: dict) -> dict[str, str]:
    """The files of the commit the task started from, without the task files: so the two versions differ in the change."""
    return {f: ln for f, ln in entries(git(root, "ls-tree", "-r", "-z", base)).items() if not P.is_task_file(f, settings)}


def final_files(root: Path, base: str, settings: dict) -> dict[str, str]:
    """The working tree through a copy of the index. A mark that hides changes from git (`--assume-unchanged`) is removed
    in the copy. When the base is gone, HEAD says which generated files are not new."""
    index = Path(git(root, "rev-parse", "--git-path", "index").strip())
    with tempfile.TemporaryDirectory(prefix="ck-proof-") as tmp:
        env = clean_env(GIT_INDEX_FILE=str(Path(tmp) / "index"))
        if (root / index).exists():
            shutil.copy2(root / index, Path(tmp) / "index")          # with its time, by which git finds fresh changes
        marks = [ln.split(" ", 1) for ln in git(root, "ls-files", "-v", "-z", env=env).split("\0") if ln]
        hidden = [f for mark, f in marks if (mark.islower() or mark == "S") and os.path.lexists(root / f)]
        for option in ("--no-assume-unchanged", "--no-skip-worktree") if hidden else ():
            git(root, "update-index", option, "-z", "--stdin", given=names(hidden), env=env)
        git(root, "add", "-A", env=env)
        files = entries(git(root, "ls-files", "-s", "-z", env=env))
    generated = {f for f in files if P.GENERATED.search(f)}
    if generated:
        known = base if P.git(root, "cat-file", "-e", f"{base}^{{commit}}") is not None else "HEAD"
        generated -= set(entries(git(root, "ls-tree", "-r", "-z", known)))
    return {f: ln for f, ln in files.items() if f not in generated and not P.is_task_file(f, settings)}


def final_tree(root: Path, base: str, settings: dict) -> str:
    """The hash of the final version: a git tree, the same before and after a commit."""
    return write_tree(root, final_files(root, base, settings).values())


def ended(code: int) -> str:
    return "timed out" if code == P.TIMED_OUT else f"exit code {code}"


def named(file: str, names_) -> bool:
    return any(file == n or file.startswith(n.rstrip("/") + "/") for n in names_)


# ---------------------------------------------------------------- copies


def link(source: Path, target: Path) -> None:
    try:
        os.symlink(source, target, target_is_directory=True)
    except OSError:
        if os.name != "nt":
            raise
        import _winapi                               # a junction needs no extra rights
        _winapi.CreateJunction(str(source), str(target))


def link_dependencies(root: Path, copy: Path) -> list[Path]:
    links: list[Path] = []
    try:
        for folder, inside, _ in os.walk(copy):
            inside[:] = [d for d in inside if d not in (*DEP_DIRS, ".git")]
            source = root / os.path.relpath(folder, copy)
            for name in DEP_DIRS:
                target = Path(folder) / name
                if (source / name).is_dir() and not os.path.lexists(target):
                    link(Path(os.path.abspath(source / name)), target)
                    links.append(target)
    except OSError as e:
        unlink(links)
        raise ProofError(f"cannot link a dependency folder into the copy ({e}). Set `{PREPARE}`: a command that runs in "
                         "every copy instead of the links, e.g. `npm ci`") from e
    return links


def unlink(links: list[Path]) -> None:
    """Links first, so that removing the copy cannot reach what they lead to."""
    for target in links:
        with contextlib.suppress(OSError):
            os.unlink(target)


def delete(folder: Path) -> None:
    """Also with read-only files and folders, and on Windows with one that a stopped program holds for a moment."""
    for wait in (0, 0, 0.1, 0.2, 0.5, 1, 2):
        time.sleep(wait)
        try:
            return shutil.rmtree(folder)
        except OSError:
            for at, folders, files in os.walk(folder):
                # not into a junction of Windows, which `islink` does not know: it leads to the files of the user
                folders[:] = [n for n in folders if os.path.realpath(os.path.join(at, n)) == os.path.join(at, n)]
                # a file only on Windows: elsewhere the folder decides, and the file may be a hard link to a store
                for p in (os.path.join(at, n) for n in ("", *folders, *(files if os.name == "nt" else ()))):
                    if not os.path.islink(p):
                        with contextlib.suppress(OSError):
                            os.chmod(p, 0o700)


class Versions:
    """The final and the old version of one task, and the runs on them: the same command on the same version runs once.
    `named`: files from the lines `Test:`; `inside`: those of the form `tests inside the code`, which are code."""
    LIMIT = "paths.proof.timeout"                    # the setting that a timeout names

    def __init__(self, root: Path, base: str, settings: dict, named=(), inside=()):
        if P.git(root, "cat-file", "-e", f"{base}^{{commit}}") is None:
            raise ProofError(f"the commit the task started from ({base[:12]}) is not in this repo: fetch the whole history")
        self.root, self.base, self.settings = Path(os.path.abspath(root)), base, settings
        self.named, self.inside = list(named), list(inside)
        self.base_files, self.files = base_files(root, base, settings), final_files(root, base, settings)
        self.final = write_tree(root, self.files.values())
        limit = settings.get("proof.timeout")
        seconds = limit.get("seconds") if isinstance(limit, dict) else None
        self.timeout = seconds if isinstance(seconds, (int, float)) and seconds > 0 else P.RUN_TIMEOUT
        self.prepare = str(settings.get("proof.prepare") or "").strip()
        self.results: dict[tuple[str, str], tuple[int, str]] = {}
        self.last = self.root                        # the last copy, for the tests of this module

    def env(self, **more: str) -> dict[str, str]:
        return clean_env(**more)

    def is_test(self, file: str) -> bool:
        return not named(file, self.inside) and (bool(P.TEST_FILE.search(file)) or named(file, self.named))

    def tests(self) -> list[str]:
        """Test files that are new, changed or deleted in the final version."""
        return sorted(f for f in {**self.base_files, **self.files} if self.is_test(f)
                      and self.base_files.get(f) != self.files.get(f))

    def old(self, only=None, extra=()) -> str:
        """The old version with all test files of the final one, or `only` with the given ones; `extra` in both cases."""
        def taken(f: str) -> bool:
            return named(f, extra) or (self.is_test(f) if only is None else named(f, only))
        kept = [ln for f, ln in self.base_files.items() if not taken(f)]
        return write_tree(self.root, kept + [ln for f, ln in self.files.items() if taken(f)])

    def missing_check(self, cmd: str) -> list[str]:
        """New files outside the tests with which alone the command passes on the old version, when the command names one of them
        or no test file is a part of the change: then the check itself was missing there, not the change of the code. A command
        that names its test file has to name a new file in full; otherwise its name or a new folder on its path is enough."""
        def said(name: str) -> bool:
            return bool(re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", cmd))

        folders = {str(p) for f in self.base_files for p in PurePosixPath(f).parents}
        test = any(said(form) for f in self.files if self.is_test(f) for p in [PurePosixPath(f)]
                   for form in (f, p.name, str(p.with_suffix("")).replace("/", ".")) if form)
        new = sorted(f for f in self.files if f not in self.base_files and not self.is_test(f))
        in_command = []
        for f in new:
            p = PurePosixPath(f)
            parts = [d.name for d in p.parents if d.name and str(d) not in folders]
            if any(map(said, (f, p.name) if test else (p.name, p.stem, *parts))):
                in_command.append(f)
        if not new or not in_command and self.tests():
            return []
        return (in_command or new) if self.run(self.old(extra=new), cmd)[0] == 0 else []

    def broken(self, patch: str, kept=()) -> str:
        """The final version with a break; `kept`: files given with `--with`. A refusal is a ProofError."""
        if not patch.strip():
            raise ProofError("the break changes nothing")
        with index_with(self.root, self.files.values()) as env:
            error = None
            plain = patch.removeprefix("\ufeff").replace("\r\n", "\n")
            # a diff written by hand often has wrong line counts, or the line ends of another system
            for diff, *option in ((patch,), (patch, "--recount"), (plain, "--recount", "--ignore-whitespace")):
                try:
                    git(self.root, "apply", "--cached", "--whitespace=nowarn", *option,
                        given=diff.encode("utf-8", "surrogateescape"), env=env)
                    break
                except ProofError as e:
                    error = error or e
            else:
                raise ProofError(f"the break does not apply to the final version ({error}). It has to be a diff as `git "
                                 "diff` writes it, with a/ and b/ before the paths")
            tree = git(self.root, "write-tree", "--missing-ok", env=env).strip()
        files = git(self.root, "diff-tree", "-r", "-z", "--name-only", "--no-renames", self.final, tree).split("\0")[:-1]
        if not files:
            raise ProofError("the break changes nothing")
        for what, bad in (("a file given with `--with`", [f for f in files if f in kept]),
                          ("a test file", [f for f in files if self.is_test(f)]),
                          ("a dependency file or folder", [f for f in files if P.DEP_FILE.search(f)
                                                           or set(f.split("/")) & set(DEP_DIRS)]),
                          ("a task file", [f for f in files if P.is_task_file(f, self.settings)])):
            if bad:
                raise ProofError(f"the break touches {what} ({', '.join(bad[:5])}). It may change only the code that the "
                                 "test checks" + (". A requirement about this file itself is checked by hand: `Test: manual, …`, "
                                                  "after a new approval" if what.startswith("a dependency") else ""))
        return tree

    @contextlib.contextmanager
    def copy(self, tree: str, ready: bool = True):
        """`ready`: with the dependencies, so that a command can run there; without them only the files."""
        tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="ck-proof-")))
        at, links = tmp / (self.root.name or "copy"), []
        try:
            commit = git(self.root, "commit-tree", tree, "-p", self.base, "-m", "ck proof", env=clean_env(**AUTHOR)).strip()
            git(self.root, "-c", f"core.hooksPath={tmp / 'no-hooks'}", "-c", "core.longpaths=true", "worktree", "add",
                "--detach", "--quiet", str(at), commit)
            self.last = at
            if ready and self.prepare:
                code, out = P.run_cmd(self.prepare, at, self.timeout, self.env(CK_PROOF_SOURCE=str(self.root)), self.LIMIT)
                if code != 0:
                    raise ProofError(f"the command from `{PREPARE}` failed ({ended(code)}): {self.prepare}\n{P.excerpt(out)}")
            elif ready:
                links = link_dependencies(self.root, at)
            yield at
        finally:
            unlink(links)
            link = at / ".git"
            data = link.read_bytes() if link.is_file() else b""
            delete(tmp)
            if data and at.is_dir() and not link.exists():      # the folder is still in use: without this file git keeps its record
                with contextlib.suppress(OSError):
                    link.write_bytes(data)
            # not `prune`: it would also remove other worktrees of the user whose folder is away
            P.git(self.root, "worktree", "remove", "--force", "--force", str(at))

    def run(self, tree: str, cmd: str) -> tuple[int, str]:
        """(exit code, output with the path of the repo in place of the copy)."""
        if (tree, cmd) not in self.results:
            self.results[tree, cmd] = self.fresh(tree, cmd)
        return self.results[tree, cmd]

    def fresh(self, tree: str, cmd: str) -> tuple[int, str]:
        """The same past the stored results: a run made now."""
        with self.copy(tree) as at:
            code, out = P.run_cmd(cmd, at, self.timeout, self.env(), self.LIMIT)
        for form in dict.fromkeys((str(at), at.as_posix())):
            out = out.replace(form, str(self.root))
        return code, out

    def on_old(self, cmd: str, expect: str | None, own=(), extra=(), passing: str = "", load: bool = True):
        """The run on the old version that has to fail with `expect`, or to pass when it is None: (code, output, what is
        wrong, which test files counted). When all test files together do not give this, for example because another new one
        does not compile, a second run has only `own`. A run that passes against the expectation is final."""
        def one(tree: str) -> tuple[int, str, str]:
            code, out = self.run(tree, cmd)
            if expect is not None:
                return code, out, P.failing_run(code, out, expect, passing, load)
            wrong = P.failing_run(code, out, "")
            return code, out, "" if wrong == "passes" else wrong or "fails"

        every, alone = self.old(extra=extra), self.old(only=own, extra=extra) if own else ""
        first = one(every)
        if own and alone != every and first[2] not in ("", "passes", "timed out"):
            second = one(alone)
            if second[2] in ("", "passes"):
                return (*second, "only its own")
        return (*first, "all")


# ---------------------------------------------------------------- old tests on the new code (ADR-0023)

CONFIG = "adlc.config.json"
HOLD, FLAKY, BROKEN, CANNOT_TELL = "hold", "flaky", "broken", "cannot tell"
FAILED = "failed"                        # only in the kept file: a first run failed and nothing came after it
NOT_RUN = "not run"                      # no changed old test and no switch file
# Both the same as in `scope.py` of module-gates, which is another module (a test compares them)
GATES_TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs)/|(^|/)test_[^/]*\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$"
    r"|(Test|Tests|IT)\.(java|kt|cs|scala)$|_spec\.rb$|(^|/)conftest\.py$")
TEST_DEF = re.compile(r"^\s*(async\s+)?def test|^\s*(it|test)\s*\(|@Test\b|@ParameterizedTest\b|^\s*func Test"
                      r"|#\[test\]|\[(Fact|Theory|Test|TestMethod|TestCase)\b|^\s*it\s+['\"]")
TEST_DATA = re.compile(r"(^|/)(__snapshots__|__mocks__|testdata|fixtures|__fixtures__)/|\.(snap|golden)$")
# What a test runner loads by itself; the configurations are those of the test runners in `VERIFIER_FILE` of module-gates
SWITCH_FILE = re.compile(
    r"(^|/)(__mocks__/|(conftest\.py|__init__\.py|pytest\.ini|tox\.ini|setup\.cfg|jest\.config\.[cm]?[jt]s(on)?"
    r"|vitest\.(config|workspace)\.[cm]?[jt]s|\.mocharc(\.[a-z]+)?|karma\.conf\.[jt]s|phpunit\.xml(\.dist)?)$)")
ERROR_LINE = re.compile(r"^\s*(E\s|FAIL|ERROR|Traceback\b|--- FAIL|not ok\b|[\u25cf\u2715\u2717]\s)|\b\w*(Error|Exception)\b|\bpanicked\b|"
                        r"\bFAILED\b|\b[1-9]\d* (failed|failures?|errors?)\b")
NEXT_TASK = "a change of the setting works from the next task on, because this run is read from the version from the start"
KEPT_MAX = 200


def load_core() -> bool:
    """Makes the `ck` package importable, as `load_core` in `scope.py` of module-gates does: a script started by the agent
    runs in the system Python, and `ck info` says where the package is."""
    with contextlib.suppress(ImportError):
        from ck import facts  # noqa: F401
        return True
    ck = shutil.which("ck")
    if not ck:
        return False
    try:
        r = subprocess.run([ck, "info", "--offline", "--json"], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=60, stdin=subprocess.DEVNULL)
        package = json.loads(r.stdout).get("package")
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return False
    if not isinstance(package, str) or not (Path(package) / "ck").is_dir():
        return False
    sys.path.append(package)
    sys.modules.pop("ck", None)
    try:
        from ck import facts  # noqa: F401
        return True
    except (ImportError, SyntaxError):
        return False


class Start:
    """What the starting version says about the run of the old tests. Nobody who works on the task can change it."""

    def __init__(self, root: Path, base: str):
        self.data, self.unreadable = {}, False
        if entries(git(root, "ls-tree", "-z", base, "--", CONFIG)):
            try:
                text = git(root, "show", f"{base}:{CONFIG}")
                text.encode("utf-8")
                self.data = json.loads(text.removeprefix("\ufeff"))
            except (ValueError, RecursionError):
                self.data = None
            if not isinstance(self.data, dict):
                self.data, self.unreadable = {}, True
        limit = self.get("paths.proof.oldTestsTimeout", dict).get("seconds")
        self.patterns = self.get("paths.proof.testFiles", list)
        self.settings = {"dir": self.get("paths.dir", str), "proof.prepare": self.get("paths.proof.prepare", str),
                         "proof.timeout": {"seconds": limit if type(limit) in (int, float) and limit > 0 else
                                           P.DEFAULTS["proof.oldTestsTimeout"]["seconds"]}}

    def get(self, key: str, kind: type):
        """A value of another type is skipped, as `ck config` does."""
        found = self.given(key)
        return found if isinstance(found, kind) else kind()

    def given(self, key: str):
        value = self.data
        for part in key.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        return value

    def is_test(self, file: str) -> bool:
        return bool(P.TEST_FILE.search(file) or GATES_TEST_FILE.search(file) or TEST_DATA.search(file)
                    or P.glob_match(file, self.patterns))


class CannotTell(Exception):
    """(reason, output)"""


class OldTests(Versions):
    """The mixed version of a task and the run on it. `own`: the files of the task itself, wherever they are; `approved`: the
    lines of the section `Changed tests`."""
    LIMIT = "paths.proof.oldTestsTimeout"

    def __init__(self, root: Path, base: str, own=(), approved=()):
        self.start = Start(root, base)
        super().__init__(root, base, self.start.settings)
        for f in own:
            self.files.pop(f, None)
        self.final = write_tree(root, self.files.values())
        self.old_tests = {f: ln for f, ln in self.base_files.items() if self.is_test(f)}
        self.changed = sorted(f for f, ln in self.old_tests.items() if content(ln) != content(self.files.get(f)))
        self.switches = sorted(f for f in self.files if f not in self.base_files and self.is_switch(f))
        self.approved = [a for a in approved if self.as_approved(a)]
        self.not_approved = [a for a in approved if a not in self.approved]

    def env(self, **more: str) -> dict[str, str]:
        return {k: v for k, v in clean_env(**more).items() if k != "PYTEST_ADDOPTS"}

    def is_test(self, file: str) -> bool:
        return self.start.is_test(file)

    def is_switch(self, file: str) -> bool:
        return self.is_test(file) and bool(SWITCH_FILE.search(file))

    def as_approved(self, a: dict) -> bool:
        """Is the final state of the file the one that the human approved?"""
        there, new = a["file"] in self.files, a["new"]
        if a["form"] == "new":
            return there and a["file"] not in self.old_tests
        return a["file"] in self.old_tests and {
            "changed": there, "deleted": not there,
            "moved": not there and new in self.files and new not in self.old_tests}[a["form"]]

    def mixed(self) -> str:
        """The final version without its test files, with the old tests in their place; the approved files as approved."""
        old = dict(self.old_tests)
        for a in self.approved:
            if a["form"] in ("deleted", "moved"):
                old.pop(a["file"])
            if a["form"] != "deleted":
                old[a["new"] or a["file"]] = self.files[a["new"] or a["file"]]
        return write_tree(self.root, [ln for f, ln in self.files.items() if not self.is_test(f)] + list(old.values()))

    def command(self) -> str:
        """The test command of the starting version: from its settings, else what `ck init --facts` finds in its files."""
        if self.start.unreadable:
            raise CannotTell(f"`{CONFIG}` of the starting version cannot be read", "")
        for key in ("paths.proof.oldTests", "gates.verify.commands.test"):
            cmd = self.start.given(key)
            if isinstance(cmd, str):
                if not cmd.strip():
                    raise CannotTell(f"the command in `{key}` of the starting version is empty", "")
                return cmd
        if not load_core():
            raise CannotTell("the settings of the starting version have no test command, and the core of ck, which finds it in "
                             "the files, cannot be loaded", "")
        from ck import facts
        try:
            with self.copy(self.base + "^{tree}", ready=False) as at:
                return facts.detect(at)[1]["test"]["command"]
        except KeyError:
            raise CannotTell("the starting version has no test command, neither in the settings nor in its files", "") from None

    def one(self, tree: str, cmd: str, where: str) -> tuple[int, str]:
        """A run that says something: it started and ended by itself."""
        try:
            code, out = self.fresh(tree, cmd)
        except (ProofError, OSError) as e:
            why, _, out = str(e).partition("\n")
            raise CannotTell(f"no run on {where}: {why}", out) from e
        if code == P.TIMED_OUT:
            raise CannotTell(f"the run on {where} timed out after {self.timeout:g} s (the setting `{self.LIMIT}`)", error_part(out))
        if code in (126, 127, 9009):
            raise CannotTell(f"the command does not start on {where} (exit code {code})", error_part(out))
        return code, out

    def judge(self, tree: str, cmd: str, failed: dict | None, note) -> tuple[str, str, str]:
        """(result, reason, output). More runs only after a failure: the same again, then the final and the starting version.
        `note` keeps the first failure at once, and `failed` is one that an interrupted command left."""
        code, out = self.one(tree, cmd, "the new code")
        if code == 0 and failed:
            return FLAKY, f"{failed['reason']}, and it passes now on the same files", failed["output"]
        if code == 0:
            return HOLD, "the command passes on the new code with the old tests in place", P.excerpt(out)
        shown = error_part(out)
        note(FAILED, f"the command failed (exit code {code}) in a run at {P.now()} that was interrupted before the next one", shown)
        if self.one(tree, cmd, "the new code, made again,")[0] == 0:
            return FLAKY, f"the command failed (exit code {code}) and passed when it was made again on the same files", shown
        for other, where in ((self.final, "the final version"), (self.base + "^{tree}", "the starting version")):
            again, text = self.one(other, cmd, where)
            if again != 0:
                raise CannotTell(f"the command fails also on {where} (exit code {again}), so the failure does not have to come "
                                 "from the change of the tests", error_part(text))
        return BROKEN, (f"the command fails twice with the old tests (exit code {code}), and it passes on the final version and on "
                        "the starting version"), shown

    def result(self) -> dict:
        """What the old tests say about the new code. A bad result is kept for this mixed version and command."""
        import feature
        about = {"files": sorted({*self.changed, *self.switches}), "command": None, "output": ""}
        if not about["files"]:
            return {**about, "result": NOT_RUN, "reason": "the task changed no existing test file and added no file that can switch "
                                                          "old tests off"}
        try:
            cmd = about["command"] = self.command()
            sub = [f for f in about["files"] for ln in (self.old_tests.get(f), self.files.get(f)) if ln and ln.startswith("160000 ")]
            if sub:
                raise CannotTell(f"{feature.shown(sub[0])} is a submodule, and its files are not in the copy", "")
            tree = self.mixed()
            key = hashlib.sha256(f"{tree} {cmd}".encode("utf-8", "surrogateescape")).hexdigest()
            kept = load_kept(self.root)
            old = kept.pop(key, None)

            def keep(word: str, why: str, out: str) -> None:
                kept[key] = {"result": word, "reason": why, "output": out, "at": P.now()}
                save_kept(self.root, kept)

            if not old or old["result"] == FAILED:
                print(f"Running the old tests on the new code: {feature.shown(cmd)}", flush=True)
                try:
                    word, why, out = self.judge(tree, cmd, old, keep)
                except CannotTell:
                    if kept.pop(key, None):                                  # it is tried again
                        save_kept(self.root, kept)
                    raise
                if word in (FLAKY, BROKEN):
                    keep(word, why, out)
                return {**about, "result": word, "reason": why, "output": out}
            return {**about, "result": old["result"], "output": old["output"], "reason":
                    f"{old['reason']}. This is the result of the run at {old['at']}; for the same files the old tests do not run "
                    "again"}
        except (CannotTell, ProofError, OSError) as e:
            why, out = e.args if isinstance(e, CannotTell) else (str(e), "")
            return {**about, "result": CANNOT_TELL, "reason": why, "output": out}

    def removed(self) -> dict[str, int | None]:
        """{changed file: number of removed lines, None for a binary one} between the starting and the final version."""
        out = git(self.root, "diff-tree", "-r", "-z", "--numstat", "--no-renames", "--no-ext-diff", "--no-textconv", self.base,
                  self.final)
        rows = [row.split("\t", 2) for row in out.split("\0") if row]
        return {file: int(gone) if gone.isdigit() else None for _, gone, file in rows}

    def gone(self, a: dict, removed: dict) -> int | None:
        """The removed lines of an approved file; of a moved one those that the new file does not have."""
        if a["form"] != "moved":
            return removed.get(a["file"], 0)
        (kind, old), (_, new) = content(self.old_tests[a["file"]]), content(self.files[a["new"]])
        if kind == "160":                                                    # a submodule: its commits are not in this repo
            return None
        out = git(self.root, "diff", "--numstat", "--no-ext-diff", "--no-textconv", old, new).split("\t")
        return 0 if len(out) < 2 else int(out[1]) if out[1].isdigit() else None


def content(line: str | None) -> tuple[str, str] | None:
    """The kind of the entry and its content, without the permission to execute it."""
    return (line[:3], line.split(" ", 2)[1]) if line else None


def error_part(out: str) -> str:
    """The part of a failed run with the error: the end, and the first error when it is further up."""
    lines = out.strip().splitlines()
    first = next((i for i, ln in enumerate(lines) if ERROR_LINE.search(ln)), len(lines))
    if first >= len(lines) - P.EXCERPT_LINES:
        return P.excerpt(out)
    return P.excerpt("\n".join(lines[max(0, first - 2):first + 16])) + "\n(\u2026)\n" + P.excerpt("\n".join(lines[-10:]))


def kept_file(root: Path) -> Path:
    """Next to the state of the task, so `clear`, `start` and `resume` do not touch it."""
    return P.state_file(root).with_name("old-tests.json")


def save_kept(root: Path, kept: dict) -> None:
    kept_file(root).parent.mkdir(parents=True, exist_ok=True)
    P.write_text(kept_file(root), json.dumps(dict(list(kept.items())[-KEPT_MAX:]), indent=2) + "\n")


def load_kept(root: Path) -> dict:
    try:
        data = json.loads(kept_file(root).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, dict) and v.get("result") in (FLAKY, BROKEN, FAILED)
            and all(isinstance(v.get(x), str) for x in ("reason", "output", "at"))} if isinstance(data, dict) else {}
