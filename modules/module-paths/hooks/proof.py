"""module-paths: proofs that the harness makes itself (ADR-0022).

Two versions of a task become git trees through a temporary index:

- the final version: the working tree with new files, without the task files, ignored files and new generated files;
- the old version: the commit the task started from with the test files of the final version.

Every run has a fresh copy of its tree: a temporary `git worktree` outside the repo, removed after the run. The files, the
index and the branch of the user stay as they are.

This file is a library of `paths.py` and `feature.py`; it has no entry point of its own.
"""

from __future__ import annotations

import contextlib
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
    def copy(self, tree: str):
        tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="ck-proof-")))
        at, links = tmp / (self.root.name or "copy"), []
        try:
            commit = git(self.root, "commit-tree", tree, "-p", self.base, "-m", "ck proof", env=clean_env(**AUTHOR)).strip()
            git(self.root, "-c", f"core.hooksPath={tmp / 'no-hooks'}", "-c", "core.longpaths=true", "worktree", "add",
                "--detach", "--quiet", str(at), commit)
            self.last = at
            if self.prepare:
                code, out = P.run_cmd(self.prepare, at, self.timeout, clean_env(CK_PROOF_SOURCE=str(self.root)))
                if code != 0:
                    raise ProofError(f"the command from `{PREPARE}` failed (code {code}), so there is no proof: "
                                     f"{self.prepare}\n{P.excerpt(out)}")
            else:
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
            with self.copy(tree) as at:
                code, out = P.run_cmd(cmd, at, self.timeout, clean_env())
            for form in dict.fromkeys((str(at), at.as_posix())):
                out = out.replace(form, str(self.root))
            self.results[tree, cmd] = code, out
        return self.results[tree, cmd]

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
