"""module-gates: scope control and test protection (action plan 2.3 and 2.4, ADR-0009).

`pre-tool` (write and shell): refuses a write in `scope.protectedPaths` and outside `scope.allowedPaths`,
adding a marker that disables a test (`skip`, `xfail`, `@Disabled`…) to an existing test file, and
a merge or a push to the main branch (action plan 2.7: the human closes the task).

`stop`: the same for the whole change (working tree and commits not on the tracked branch):
- a file out of scope: straight to the human (the agent does not extend the scope itself);
- a change to the verifier configuration (scripts in package.json, [tool.pytest] and similar sections in
  pyproject.toml, pytest.ini, jest.config, Makefile…): straight to the human;
- fewer tests in total in the change or a new marker that disables a test: a block with a way out;
  after the round limit `ck hook` refers the matter to the human.
A merge or a push to the main branch that brings lesson files (`docs/ck/lessons/`) is always refused, also with
`merge.agent = "ff-only"`: a human merges lessons (ADR-0017, ADR-0019). So is a `gh api` write of a lesson file that does
not name a branch of a lesson. Blocks carry `subjects` (what they were about) for the hook log, from which `lessons.py` finds
repeated mistakes.
A matter once referred to the human does not come back in later turns until the set of problems changes
(`.git/ck-adlc/gates/ack.json`).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import unquote

TEST_FILE = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs)/|(^|/)test_[^/]*\.py$|_test\.(py|go)$|\.(test|spec)\.[cm]?[jt]sx?$"
    r"|(Test|Tests|IT)\.(java|kt|cs|scala)$|_spec\.rb$|(^|/)conftest\.py$")
DISABLE = [
    r"@pytest\.mark\.(skip|skipif|xfail)\b", r"\bpytest\.(skip|xfail)\(", r"@unittest\.(skip|skipIf|skipUnless|"
    r"expectedFailure)\b", r"\.skipTest\(", r"\b(it|test|describe|context)\.(skip|todo|only)\(",
    r"\bx(it|test|describe)\(", r"\bf(it|describe)\(", r"@(Disabled|Ignore)\b", r"\[(Ignore|Explicit)\b",
    r"\bSkip\s*=", r"\bt\.Skip(Now|f)?\(", r"#\[ignore\]", r"(?m)^\s*skip\b\s*(['\"(]|$)",
]
TEST_DEF = re.compile(r"^\s*(async\s+)?def test|^\s*(it|test)\s*\(|@Test\b|@ParameterizedTest\b|^\s*func Test"
                      r"|#\[test\]|\[(Fact|Theory|Test|TestMethod|TestCase)\b|^\s*it\s+['\"]")
EXIT_TESTS = ("Restore the tests to their previous form. If a test is really wrong or unnecessary, do not change "
              "it yourself: end the turn with a report for the human that gives the reasons.")
EXIT_VERIFIERS = ("The agent does not change what its work is checked with. Revert the change or end the turn with "
                  "a report for the human on why it is needed.")
EXIT_DEPS = ("A new or changed dependency requires the human's consent. Do not revert it on your own: end the turn "
             "with a report on which dependency, what for and whether there is an alternative without it.")
EXIT_SECRETS = ("Remove the secret from the file (environment variable, secret manager, .env outside git) and end the "
                "turn again. If this is a false positive, do not work around the scan: end the turn with a report; "
                "an exception (safety.secretAllow) is added by the human.")
EXIT_SCOPE = ("The change goes beyond the task scope. Do not extend it yourself: revert the change in these files or "
              "end the turn with a report for the human on why they are needed.")


def git(root: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", "-c", "core.quotePath=false", *args], cwd=root, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def clean(text: str) -> str:
    """One safe word for the log, as `ck hook` cleans subjects."""
    return re.sub(r"[^\w./-]", "_", text)[:120]


def load_core() -> bool:
    """Makes the `ck` package importable. Hooks run in its interpreter; a script started by the agent runs in the
    system Python, which does not see a `ck` installed as a tool, so `ck info` says where the package is."""
    try:
        from ck import secrets  # noqa: F401
        return True
    except ImportError:
        pass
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
        from ck import secrets  # noqa: F401
        return True
    except (ImportError, SyntaxError):
        return False


def glob_re(pattern: str) -> re.Pattern:
    out, i = "", 0
    # only a leading `./` or `/` goes away: the dot of `.github/**` is part of the name
    p = re.sub(r"^(?:\./|/)+", "", pattern.strip().replace("\\", "/"))
    while i < len(p):
        if p.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif p.startswith("**", i):
            out, i = out + ".*", i + 2
        elif p[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif p[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(p[i]), i + 1
    if p.endswith("/"):
        out += ".*"
    return re.compile(f"^{out}$")


def matches(rel: str, patterns: list[str]) -> bool:
    return any(glob_re(p).match(rel) for p in patterns if isinstance(p, str) and p.strip())


def relative(root: Path, raw: str, cwd: str) -> str | None:
    p = Path(os.path.expanduser(raw))
    if not p.is_absolute():
        p = Path(cwd) / p
    # the same path may be written differently: links (/var and /private/var on macOS), 8.3 short names and letter
    # case on Windows; compare both by normpath and by realpath
    for norm in (os.path.normpath, os.path.realpath):
        a, b = os.path.normcase(norm(str(p))), os.path.normcase(norm(str(root)))
        try:
            rel = os.path.relpath(a, b)
        except ValueError:                          # another drive on Windows
            continue
        if rel != os.pardir and not rel.startswith(os.pardir + os.sep) and not os.path.isabs(rel):
            # letter case from the original path (normcase changes it on Windows)
            orig = norm(str(p))
            return Path(orig[len(orig) - len(rel):] if rel != "." else ".").as_posix()
    return None                                     # outside the repo: a matter for the guard, not the scope


def disable_markers(settings: dict) -> list[re.Pattern]:
    extra = [m for m in settings.get("tests.markers") or [] if isinstance(m, str)]
    out = []
    for m in DISABLE + extra:
        try:
            out.append(re.compile(m))
        except re.error:
            continue
    return out


def markers_in(text: str, markers: list[re.Pattern]) -> int:
    return sum(len(m.findall(text)) for m in markers)


def scope_problem(rel: str, settings: dict) -> str | None:
    protected = settings.get("scope.protectedPaths") or []
    allowed = settings.get("scope.allowedPaths") or ["**"]
    if matches(rel, protected):
        return f"{rel} is protected (gates.scope.protectedPaths)"
    if not matches(rel, allowed):
        return f"{rel} is outside the allowed paths (gates.scope.allowedPaths)"
    return None


# ---------------------------------------------------------------- merge (2.7)

SEGMENT = re.compile(r"&&|\|\||[;|\n&]")
EXIT_MERGE = ("Merges and changes on the main branch are done by the human. Push the change to your own branch and end "
              "the turn with a report with the verifier results.")


def main_branches(root: Path, settings: dict) -> set[str]:
    out = {b for b in settings.get("merge.branches") or ["main", "master"] if isinstance(b, str)}
    head = (git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    if head.startswith("origin/"):
        out.add(head[len("origin/"):])
    return out


def _words(segment: str) -> list[str]:
    try:
        return shlex.split(segment)
    except ValueError:
        return segment.split()


def _git_args(words: list[str]) -> list[str] | None:
    """Arguments after `git` without global options (`-C directory`, `-c key=value`)."""
    while words and ("=" in words[0] and not words[0].startswith("-") or words[0] in ("sudo", "command", "env")):
        words = words[1:]
    if not words or Path(words[0]).name not in ("git", "git.exe"):
        return None
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        rest = rest[2:] if rest[0] in ("-C", "-c", "--git-dir", "--work-tree") else rest[1:]
    return rest


FORCE = {"-f", "--force", "--force-with-lease", "--force-if-includes", "--mirror", "--all", "--delete", "-d"}


def merge_problem(command: str, root: Path, settings: dict) -> str | None:
    """deny (default): the agent does not merge or push to the main branch. ff-only (project exception): only
    `git merge --ff-only` and push without force; `gh pr merge`, a regular merge and rewriting history still not."""
    ff_only = settings.get("merge.agent") == "ff-only"
    branches = main_branches(root, settings)
    current = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    command = re.sub(r"\\\r?\n", "", command or "")            # a line continued with a backslash is one command
    found = _commands(command)
    problem = gh_problem(found, command, branches)
    if problem:
        return problem
    for words in [*map(_words, SEGMENT.split(command)), *found]:
        args = _git_args(words)
        if not args:
            continue
        if args[0] == "merge" and current in branches and not {"--abort", "--quit"} & set(args) \
                and not (ff_only and "--ff-only" in args):
            return f"git merge on branch {current}"
        if args[0] != "push":
            continue
        opts = [a for a in args[1:] if a.startswith("-")]
        if {"--all", "--mirror", "--branches"} & set(opts):
            return "git push --all/--mirror also pushes the main branch"
        pos = [a for a in args[1:] if not a.startswith("-")]
        specs = pos[1:]
        if ff_only and not (FORCE & set(opts)) and not any(s.startswith("+") or s.startswith(":") for s in specs) \
                and not any(o.startswith("--force") for o in opts):
            continue
        if not specs and current in branches:
            return f"git push from branch {current}"
        for spec in specs:
            dst = spec.lstrip("+").split(":")[-1]
            dst = dst[len("refs/heads/"):] if dst.startswith("refs/heads/") else dst
            if dst == "HEAD":
                dst = current
            if dst in branches:
                return f"git push to branch {dst}"
    return lesson_problem(command, root, branches, current)


# Lessons (ADR-0017): only a human merges them. What counts is the commits that are new for the main branch on the
# remote, not the name of the branch.
LESSONS = "docs/ck/lessons"
LESSON_SPEC = f":(top,icase){LESSONS}"
LESSON_TEXT = re.compile(r"docs[\\/]+ck[\\/]+lessons|lessons\.py['\"]?\s+(propose|reject|rule|keep|retire|resolve|sent)", re.I)
REDIRECT = re.compile(r"^(\d*|&)[<>]")
VALUE_OPTS = {                               # options whose value is the next word
    "push": {"-o", "--push-option", "--repo", "--receive-pack", "--exec"},
    "merge": {"-m", "--message", "-F", "--file", "-s", "--strategy", "-X", "--strategy-option", "--into-name",
              "--cleanup"},
    "pull": {"-s", "--strategy", "-X", "--strategy-option", "-o", "--server-option", "--upload-pack", "--depth",
             "--deepen", "--shallow-since", "--shallow-exclude", "-j", "--jobs", "--refmap", "--cleanup"},
}


LESSON_API = re.compile(rf"^[^\s=]*/contents/+(\./+)*{LESSONS.replace('/', '/+')}(/|$|\?)", re.I)
LESSON_BRANCH = re.compile(r"(ck/lesson-|lesson/)\w[\w.-]*", re.A)              # the branches `/ck:lessons` creates
KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "coproc"}
WRAPPERS = {"sudo", "doas", "command", "builtin", "exec", "env", "nohup", "nice", "ionice", "time", "timeout", "gtimeout",
            "stdbuf", "setsid", "xargs", "parallel", "find", "watch", "winpty", "wsl"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish", "eval", "pwsh", "powershell", "cmd"}
ANSI_QUOTE = re.compile(r"\$'((?:[^'\\]|\\.)*)'", re.S)                          # $'it\'s'
HEREDOC = re.compile(r"<<-?[ \t]*(['\"\\]?)([\w.-]+)['\"]?")


def _name(word: str) -> str:
    return re.split(r"[/\\]", word)[-1].lower().removesuffix(".exe")


class _Reader:
    """The simple commands of a shell command as lists of words, also those in `$(…)`, backticks, `(…)`, `<(…)`, a heredoc
    and `bash -c "…"`. Quoted text and comments are not commands. It is a reader for a gate, not a shell: on
    an open quote or heredoc the caller adds the parts split at every separator."""

    def __init__(self, text: str, depth: int = 0):
        self.text, self.depth, self.found = text, depth, []

    def nested(self, text: str) -> None:
        if self.depth < 5:
            self.found += _commands(text, self.depth + 1)

    def add(self, words: list[str]) -> None:
        """A command without what stands before its name: keywords, variables, redirections, `timeout 9`."""
        while words and (words[0] in KEYWORDS or re.match(r"\w+\+?=", words[0]) or REDIRECT.match(words[0])):
            words = words[2:] if REDIRECT.match(words[0]) and words[0][-1] in "<>" else words[1:]
        if words and _name(words[0]) in WRAPPERS:
            words = words[next((i for i, w in enumerate(words) if _name(w) in SHELLS | {"gh", "git"}), 0):]
        if not words:
            return
        self.found.append(words)
        if _name(words[0]) in SHELLS:
            for w in words[1:]:
                if re.search(r"\s", w):
                    self.nested(w)
            self.nested(" ".join(w for w in words[1:] if not re.match(r"[-/]\w+$", w)))

    def substitution(self, i: int) -> int | None:
        """The end of the `$(…)`, `<(…)` or backticks that start at `i`; None when there are none."""
        text = self.text
        if text[i] == "`":
            end = re.compile(r"(?:[^`\\]|\\.)*`", re.S).match(text, i + 1)
            if not end:
                raise ValueError("open backtick")
            self.nested(re.sub(r"\\([`$\\])", r"\1", text[i + 1:end.end() - 1]))
            return end.end()
        return self.read(i + 2, ")") if text[i] in "$<>" and text[i + 1:i + 2] == "(" else None

    def quoted(self, i: int) -> int:
        """The end of a text in double quotes that starts after `i`."""
        while i < len(self.text):
            if self.text[i] == '"':
                return i + 1
            i = i + 2 if self.text[i] == "\\" else self.substitution(i) or i + 1 if self.text[i] in "$`" else i + 1
        raise ValueError("open quote")

    def heredocs(self, i: int, waiting: list[tuple[str, str]], line: list[str]) -> int:
        """Skips the texts that start at the line `i`; a shell runs its text, and one without quotes runs its `$(…)`."""
        for quote, end in waiting:
            body = []
            while i < len(self.text):
                row, _, _ = self.text[i:].partition("\n")
                i += len(row) + 1
                if row.strip() == end:
                    break
                body.append(row)
            else:                                    # not a heredoc, as in `let a=1<<2`
                raise ValueError("open heredoc")
            text = "\n".join(body)
            if any(_name(w) in SHELLS for w in line):
                self.nested(text)
            elif not quote and re.search(r"\$\(|`", text):
                self.nested('"' + re.sub(r'(?<!\\)"', r'\\"', text) + '"')
        return i

    def read(self, i: int = 0, close: str = "") -> int:
        text, words, line, waiting, word = self.text, [], [], [], None

        def end_word():
            nonlocal word
            if word is not None:
                words.append(word)
                line.append(word)
            word = None

        def end_part():
            nonlocal words
            end_word()
            self.add(words)
            words = []

        while i < len(text):
            c = text[i]
            after = self.substitution(i) if c in "$`<>" else None
            if after:
                word, i = (word or "") + text[i:after], after
            elif m := ANSI_QUOTE.match(text, i):
                word = (word or "") + re.sub(r"\\(.)", lambda e: {"n": "\n", "t": "\t"}.get(e[1], e[1]), m[1], flags=re.S)
                i = m.end()
            elif c == "'":
                end = text.find("'", i + 1)
                if end < 0:
                    raise ValueError("open quote")
                word, i = (word or "") + text[i + 1:end], end + 1
            elif c == '"':
                end = self.quoted(i + 1)
                word, i = (word or "") + re.sub(r'\\(["$`\\])', r"\1", text[i + 1:end - 1]), end
            elif c == "\\":
                word, i = (word or "") + text[i + 1:i + 2], i + 2
            elif c == "#" and word is None:
                i = text.find("\n", i) if "\n" in text[i:] else len(text)
            elif text.startswith("<<<", i):
                word, i = (word or "") + "<<<", i + 3
            elif text.startswith("<<", i) and (m := HEREDOC.match(text, i)):
                waiting.append((m.group(1), m.group(2)))
                i = m.end()
            elif c == "\n":
                end_part()
                i, waiting, line = self.heredocs(i + 1, waiting, line), [], []
            elif c in ";|" or c == "&" and text[i - 1:i] not in ("<", ">") and text[i + 1:i + 2] != ">":
                end_part()
                i += 1
            elif c == "(":
                end_part()
                i = self.read(i + 1, ")")
            elif c == ")":
                end_part()
                i += 1
                if close:
                    return i
            elif c.isspace():
                end_word()
                i += 1
            else:
                word, i = (word or "") + c, i + 1
        end_part()
        if close:
            raise ValueError("open bracket")
        return i


def _commands(command: str, depth: int = 0) -> list[list[str]]:
    reader = _Reader(command, depth)
    try:
        reader.read()
    except ValueError:
        for segment in SEGMENT.split(command):
            reader.add(_words(segment))
    return reader.found


GH_VALUES = {"-X", "--method", "-f", "-F", "--field", "--raw-field", "--input", "-H", "--header", "-q", "--jq", "-t",
             "--template", "-p", "--preview", "--cache", "--hostname"}      # options of `gh api` with a value


def _gh_api(args: list[str]) -> tuple[bool, list[str], list[str], bool]:
    """(whether `gh api` with these arguments writes, endpoints, fields, whether the body comes from `--input`)."""
    method, ends, fields, given, i = "", [], [], False, 0
    while i < len(args):
        w, i = args[i], i + 1
        m = re.fullmatch(r"(--[\w-]+)(?:=(.*))?|-i*([XfFHqtp])(.*)", w, re.S)
        if not m:
            ends += [unquote(w)] if not w.startswith("-") else []
            continue
        opt, value = m.group(1) or f"-{m.group(3)}", m.group(2) if m.group(1) else m.group(4) or None
        if value is None and opt in GH_VALUES:
            value, i = "".join(args[i:i + 1]), i + 1
        if opt in ("-X", "--method"):
            method = value.lstrip("=").upper()
        elif opt in ("-f", "-F", "--field", "--raw-field"):
            fields.append(value)
        given = given or opt == "--input"
    return method not in ("GET", "HEAD") and bool(method or fields or given), ends, fields, given


def gh_problem(commands: list[list[str]], command: str, branches: set[str]) -> str | None:
    """`gh` that merges, or that writes a lesson file: without a branch GitHub commits to the main branch, so only a branch
    that `/ck:lessons` creates counts, named literally in the command."""
    for words in commands:
        if _name(words[0]) != "gh":
            continue
        args, head = words[1:], []
        while args and len(head) < 2 and head != ["api"]:
            w, args = args[0], args[1:]
            if w in ("-R", "--repo", "--hostname"):
                args = args[1:]
            elif not w.startswith("-"):
                head.append(w)
        if head == ["pr", "merge"]:
            return "gh pr merge merges a pull request"
        if head != ["api"]:
            continue
        writes, ends, fields, given = _gh_api(args)
        if not writes:
            continue
        if any(re.search(r"^[^\s=]*/merges?/*($|\?)", e) for e in ends):
            return "gh api merges branches or a pull request"
        if not any(LESSON_API.search(e) for e in ends) and (ends or not LESSON_TEXT.search(command)):
            continue                                 # without an endpoint `xargs` adds it: the whole command counts
        named = [f[len("branch="):] for f in fields if f.startswith("branch=")]
        named += [b for e in ends for b in re.findall(r"[?&]branch=([^&]*)", e)]
        if given or not named or not all(LESSON_BRANCH.fullmatch(b) and b not in branches for b in named):
            return (f"gh api writes a lesson file ({LESSONS}/) and the command does not name a branch lesson/… or "
                    "ck/lesson-… for it (without --input); a human merges lessons")
    return None


def _no_redirects(words: list[str]) -> list[str]:
    out, skip = [], False
    for w in words:
        if skip:
            skip = False
        elif REDIRECT.match(w):
            skip = w[-1] in "<>"                     # `> file`; `2>file` has the target in the same word
        else:
            out.append(w)
    return out


def _positional(args: list[str]) -> list[str]:
    takes, out, skip = VALUE_OPTS.get(args[0], set()), [], False
    for a in args[1:]:
        if skip:
            skip = False
        elif a in takes:
            skip = True
        elif not a.startswith("-"):
            out.append(a)
    return out


def _resolve(root: Path, names: list[str]) -> dict[str, str]:
    """Commits the names point to, in one git process; a name that is not a commit is left out."""
    names = [n for n in dict.fromkeys(names) if n and not re.search(r"\s", n)]
    try:
        r = subprocess.run(["git", "cat-file", "--batch-check=%(objectname)"], cwd=root, capture_output=True, timeout=60,
                           input="".join(n + "^{commit}\n" for n in names).encode("utf-8", "replace"))
    except (OSError, subprocess.TimeoutExpired):
        return {}
    lines = r.stdout.decode("utf-8", "replace").split("\n")
    return {n: ln for n, ln in zip(names, lines) if re.fullmatch(r"[0-9a-f]{40,64}", ln)}


def _switched(root: Path, args: list[str], cur: str, branches: set[str]) -> str:
    """The branch after `git checkout` or `git switch`; a target that is not a known branch changes nothing."""
    rest = args[1:]
    for flag, name in zip(rest, rest[1:]):
        if flag in ("-b", "-B", "-c", "-C", "--orphan"):
            return name
    names = [a for a in rest if a == "-" or not a.startswith("-")]
    if "--" in rest or len(names) != 1:
        return cur
    if names[0] in ("-", "@{-1}"):
        return (git(root, "rev-parse", "--abbrev-ref", "@{-1}") or "").strip() or cur
    known = names[0] in branches or git(root, "show-ref", "--verify", f"refs/heads/{names[0]}") is not None
    return names[0] if known else cur


def _push_targets(root: Path, pos: list[str], cur: str, moved: bool, branches: set[str]) -> list[tuple[str, str]]:
    """(main branch, source) pairs that `git push` with these arguments updates."""
    local = [b for b in sorted(branches) if git(root, "show-ref", "--verify", f"refs/heads/{b}") is not None]
    here = cur if moved else "HEAD"
    if not pos[1:]:
        if (git(root, "config", "push.default") or "").strip() == "matching":
            return [(b, b) for b in local]
        if cur in branches:
            return [(cur, here)]
        push = f"{cur if moved else ''}@{{push}}"
        up = (git(root, "rev-parse", "--abbrev-ref", push) or "").strip().partition("/")[2]
        return [(up, here)] if up in branches else []
    out = []
    for spec in pos[1:]:
        spec = spec.lstrip("+")
        src, colon, dst = spec.partition(":")
        if spec == ":":
            out += [(b, b) for b in local]
            continue
        if not src:
            continue                                 # deleting a branch: refused above
        dst = re.sub(r"^(refs/)?heads/", "", dst if colon else src)
        if "*" in dst:
            out += [(b, b) for b in local if fnmatchcase(b, dst)]
            continue
        dst = cur if dst in ("HEAD", "@") else dst
        if dst in branches:
            out.append((dst, here if src in ("HEAD", "@") else src))
    return out


def _fetched(root: Path, args: list[str], branches: set[str], fetched: set[str]) -> set[str]:
    """Refs that git changes with this command, so their commits are not known yet: `FETCH_HEAD`, the remote branches
    other than the main one (its new commits are already on the remote) and the targets of a refspec."""
    out = {"FETCH_HEAD"}
    pos = _positional(args)
    out |= {re.sub(r"^refs/heads/", "", s.partition(":")[2]) for s in pos[1:] if ":" in s}
    if args[0] == "pull" and any(re.sub(r"^\+?(refs/heads/)?", "", s).partition(":")[0] not in branches for s in pos[1:]):
        out.add("HEAD")                              # it also merges what it fetched
    refs = (git(root, "for-each-ref", "--format=%(refname:short)", "refs/remotes") or "").split()
    out |= {r for r in refs if r.partition("/")[2] not in branches | {"", "HEAD"}}
    return fetched | out


def _main_updates(command: str, root: Path, branches: set[str], current: str
                  ) -> list[tuple[str, str, list, bool, set[str]]]:
    """Merges into a main branch and pushes to it: (branch, remote or "", sources, whether a part came before, refs that
    the command fetches)."""
    out, cur, earlier, fetched = [], current, False, set()
    parts = [_no_redirects(_words(segment)) for segment in SEGMENT.split(command)]
    known = [_git_args(p) for p in parts]
    for words in map(_no_redirects, _commands(command)):         # those the split does not see, as in `$(git push …)`
        args = _git_args(words)
        if args and args[0] in ("push", "merge", "pull") and args not in known:
            parts.append(words)
    for words in parts:
        if not words:
            continue
        args = _git_args(words)
        op = args[0] if args else ""
        if op in ("fetch", "pull") or args and args[:2] == ["remote", "update"]:
            fetched = _fetched(root, args, branches, fetched)
        if op in ("checkout", "switch"):
            cur = _switched(root, args, cur, branches)
        elif op == "push":
            pos = _positional(args)
            for dst, src in _push_targets(root, pos, cur, cur != current, branches):
                out.append((dst, pos[0] if pos else "", [src], earlier, fetched))
        elif op == "merge" and cur in branches and not {"--abort", "--quit"} & set(args):
            srcs = ["MERGE_HEAD"] if "--continue" in args else _positional(args) or [f"{cur}@{{upstream}}"]
            out.append((cur, "", srcs, earlier, fetched))
        elif op == "pull" and cur in branches:
            pos = _positional(args)
            srcs = [s.lstrip("+").partition(":")[0] for s in pos[1:]]
            if srcs:
                out.append((cur, pos[0], srcs, earlier, fetched))
        earlier = True
    return out


def lesson_problem(command: str, root: Path, branches: set[str], current: str) -> str | None:
    """A merge into the main branch or a push to it that brings lesson files. After an earlier part of the command, which
    may change the branch or commit, every ref the command names, the current branch and uncommitted files count."""
    updates = _main_updates(command, root, branches, current)
    if not updates:
        return None
    remotes = (git(root, "remote") or "").split()
    for branch, remote, sources, chained, fetched in updates:
        what = f"a change of branch {branch} with lesson files ({LESSONS}/); a human merges lessons"
        if remote not in remotes:
            own = (git(root, "config", f"branch.{branch}.remote") or "").strip()
            remote = own if own in remotes else "origin" if "origin" in remotes else (remotes or [""])[0]
        named = {re.sub(r"^refs/(remotes|heads)/", "", w) for w in
                 [*sources, *(re.split(r"[\s:='\"`()<>|;&,~^+]+", command) if fetched else [])]}
        unknown = sorted(named & (fetched - {"HEAD"})) or (["HEAD"] if "HEAD" in fetched else [])
        if unknown:
            return (f"the command fetches {unknown[0]} and uses it for branch {branch}, so ck cannot check whether it brings "
                    "lesson files; run git fetch as a separate command first")
        words = [w.lstrip("+") for w in re.split(r"[\s:='\"`()<>|;&,]+", command)] + ["HEAD"] if chained else []
        words += [f"{r}/{w}" for r in remotes for w in words]
        base = f"refs/remotes/{remote}/{branch}" if remotes else f"refs/heads/{branch}"
        found = _resolve(root, [base, *sources, *(f"{remote}/{s}" for s in sources), *words])
        lost = [s for s in sources if s not in found and f"{remote}/{s}" not in found]
        # without a remote an unknown source goes nowhere: git itself fails
        if lost and (remotes or re.search(r"\bremote\s+add\b", command)):
            return f"cannot resolve {lost[0]}, so ck cannot check whether it brings lesson files to branch {branch}"
        since = found.pop(base, None)
        commits = sorted(set(found.values()))
        if commits:
            new = git(root, "rev-list", "--full-history", "-n", "1", *commits, *(["--not", since] if since else []),
                      "--", LESSON_SPEC)
            if new is None or new.strip():
                return what
        if chained and (LESSON_TEXT.search(command) or
                        git(root, "status", "--porcelain", "--untracked-files=all", "--", LESSON_SPEC) != ""):
            return what
    return None


# ---------------------------------------------------------------- pre-tool


def pre_tool(data: dict, root: Path, settings: dict) -> dict:
    cwd = data.get("cwd") or str(root)
    if data.get("tool") == "shell":
        merge = merge_problem(data.get("command") or "", root, settings)
        if merge:
            return {"block": True, "kind": "merge", "subjects": ["main-branch"], "reason": f"{merge}. " + EXIT_MERGE}
    problems, outside = [], []
    for raw in data.get("paths") or []:
        rel = relative(root, raw, cwd)
        if rel is not None and scope_problem(rel, settings):
            problems.append(scope_problem(rel, settings))
            outside.append(rel)
    if problems:
        return {"block": True, "kind": "scope", "subjects": outside, "reason": "; ".join(problems) + ". " + EXIT_SCOPE}
    markers = disable_markers(settings)
    for raw, text in data.get("contents") or []:
        rel = relative(root, raw, cwd)
        if rel is None or not TEST_FILE.search(rel) or not (root / rel).is_file():
            continue
        try:
            old = (root / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        new = [m.pattern for m in markers if m.search(text) and not m.search(old)]
        if new:
            return {"block": True, "kind": "tests", "subjects": [rel],
                    "reason": f"{rel}: the change disables a test (marker {new[0]!r}). " + EXIT_TESTS}
    return {}


# ---------------------------------------------------------------- stop


def base_ref(root: Path) -> str:
    """Change base: the tracked branch, or without it the default branch (as in stop.py); without either, HEAD."""
    up = (git(root, "merge-base", "HEAD", "@{upstream}") or "").strip()
    if up:
        return up
    current = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    origin = (git(root, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD") or "").strip()
    for ref in dict.fromkeys(r for r in (origin, "origin/main", "origin/master", "main", "master") if r):
        if ref == current:
            continue
        mb = (git(root, "merge-base", "HEAD", ref) or "").strip()
        if mb:
            return mb
    return "HEAD"


def changed(root: Path, base: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(status, path) of the changes against the base, and the untracked files."""
    out = []
    for line in (git(root, "diff", "--name-status", "--no-renames", base) or "").splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            out.append((parts[0][:1], parts[-1]))
    untracked = (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines()
    return out, [u for u in untracked if u]


def _defs(text: str) -> int:
    return sum(1 for ln in text.splitlines() if TEST_DEF.search(ln))


def test_problems(root: Path, base: str, files: list[tuple[str, str]], untracked: list[str],
                  settings: dict) -> tuple[list[str], list[str]]:
    """Fewer tests (in total across all files, so moving a test is not a problem) or an added marker
    that disables a test in an existing file: (problems, files)."""
    markers = disable_markers(settings)
    found, net, lost_in, marked = [], 0, [], []
    for status, rel in files:
        if not TEST_FILE.search(rel):
            continue
        if status == "D":
            gone = _defs(git(root, "show", f"{base}:{rel}") or "")
            net -= gone
            if gone:
                lost_in.append(rel)
            continue
        diff = git(root, "diff", "-U0", "--no-color", base, "--", rel) or ""
        added = [ln[1:] for ln in diff.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
        removed = [ln[1:] for ln in diff.splitlines() if ln.startswith("-") and not ln.startswith("---")]
        delta = _defs("\n".join(added)) - _defs("\n".join(removed))
        net += delta
        if delta < 0:
            lost_in.append(rel)
        new = markers_in("\n".join(added), markers) - markers_in("\n".join(removed), markers)
        if new > 0:
            found.append(f"{rel}: added marker that disables a test ({new})")
            marked.append(rel)
    for rel in untracked:
        if TEST_FILE.search(rel):
            try:
                net += _defs((root / rel).read_text(encoding="utf-8", errors="replace"))
            except OSError:
                pass
    if net < 0:
        found.insert(0, f"fewer tests ({-net}): {', '.join(lost_in)}")
        marked = lost_in + [f for f in marked if f not in lost_in]
    return found, marked


# ---------------------------------------------------------------- verifier configuration

# Files that decide what the verifiers check and how: every change goes to the human.
VERIFIER_FILE = re.compile(
    r"(^|/)(pytest\.ini|tox\.ini|setup\.cfg|\.coveragerc|jest\.config\.[cm]?[jt]s(on)?|vitest\.(config|workspace)"
    r"\.[cm]?[jt]s|\.mocharc(\.[a-z]+)?|karma\.conf\.[jt]s|phpunit\.xml(\.dist)?|\.eslintrc(\.[a-z]+)?"
    r"|eslint\.config\.[cm]?[jt]s|\.golangci\.ya?ml|\.?ruff\.toml|mypy\.ini|\.flake8|pyrightconfig\.json|biome\.json"
    r"|\.rubocop\.yml|Makefile|justfile|Taskfile\.ya?ml)$|^conftest\.py$"
    # CI runs the verifiers on the server side
    r"|^\.github/workflows/|^\.gitlab-ci\.ya?ml$|^\.circleci/|^Jenkinsfile$|^azure-pipelines\.ya?ml$|^\.buildkite/"
    r"|^bitbucket-pipelines\.ya?ml$|^\.travis\.ya?ml$|^\.drone\.ya?ml$")
PYPROJECT_TOOLS = re.compile(r"^\[tool\.(pytest|ruff|mypy|pyright|coverage|flake8)\b")
PACKAGE_KEYS = ("scripts", "jest", "eslintConfig", "mocha")


def _pyproject_part(text: str) -> str:
    out, keep = [], False
    for line in text.splitlines():
        if line.startswith("["):
            keep = bool(PYPROJECT_TOOLS.match(line))
        if keep:
            out.append(line)
    return "\n".join(out)


def _package_part(text: str) -> str:
    try:
        data = json.loads(text) if text.strip() else {}      # no file on the base: empty manifest
    except ValueError:
        return text
    return json.dumps({k: data.get(k) for k in PACKAGE_KEYS} if isinstance(data, dict) else data, sort_keys=True)


def verifier_problems(root: Path, base: str, files: list[tuple[str, str]], untracked: list[str]) -> list[str]:
    found = []
    for rel in [r for _, r in files] + untracked:
        name = rel.rsplit("/", 1)[-1]
        if VERIFIER_FILE.search(rel):
            found.append(rel)
        elif name in ("package.json", "pyproject.toml"):
            part = _package_part if name == "package.json" else _pyproject_part
            before = git(root, "show", f"{base}:{rel}") or ""
            try:
                now = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                now = ""
            if part(before) != part(now):
                found.append(f"{rel} ({'scripts' if name == 'package.json' else 'verifier [tool.*]'})")
    return found


# Dependencies: lockfiles and files that only list them, changed as a whole; package.json and pyproject.toml only
# in the dependency sections. The data covers many stacks, not one project.
DEP_FILE = re.compile(
    r"(^|/)(package-lock\.json|npm-shrinkwrap\.json|yarn\.lock|pnpm-lock\.yaml|bun\.lockb?|poetry\.lock|uv\.lock"
    r"|Pipfile(\.lock)?|pdm\.lock|requirements[\w.-]*\.(txt|in)|go\.(mod|sum)|Cargo\.(toml|lock)|Gemfile(\.lock)?"
    r"|composer\.(json|lock)|pom\.xml|build\.gradle(\.kts)?|gradle\.lockfile|libs\.versions\.toml"
    r"|packages\.lock\.json|Directory\.Packages\.props|[^/]+\.csproj|Package\.(swift|resolved)|pubspec\.(yaml|lock)"
    r"|mix\.(exs|lock)|conanfile\.(txt|py)|vcpkg\.json)$")
PACKAGE_DEPS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies", "overrides",
                "resolutions")
PYPROJECT_DEPS = re.compile(r"^\[(project|project\.optional-dependencies|dependency-groups"
                            r"|tool\.poetry(\.group\.[^\]]+)?\.dependencies|tool\.uv)\]")


def _pyproject_deps(text: str) -> str:
    """Dependency sections; from `[project]` only the `dependencies` key (project name and version do not count)."""
    out, section, in_key = [], "", False
    for line in text.splitlines():
        if line.startswith("["):
            section = line.strip() if PYPROJECT_DEPS.match(line) else ""
            in_key = False
            continue
        if not section:
            continue
        if section != "[project]":
            out.append(line)
            continue
        key = re.match(r"^([A-Za-z][\w-]*)\s*=", line)
        if key:
            in_key = key.group(1) == "dependencies"
        if in_key:
            out.append(line)
    return "\n".join(out)


def _package_deps(text: str) -> str:
    try:
        data = json.loads(text) if text.strip() else {}      # no file on the base: empty manifest
    except ValueError:
        return text
    return json.dumps({k: data.get(k) for k in PACKAGE_DEPS} if isinstance(data, dict) else data, sort_keys=True)


def dependency_problems(root: Path, base: str, files: list[tuple[str, str]], untracked: list[str]) -> list[str]:
    found = []
    for rel in [r for _, r in files] + untracked:
        name = rel.rsplit("/", 1)[-1]
        if DEP_FILE.search(rel):
            found.append(rel)
        elif name in ("package.json", "pyproject.toml"):
            part = _package_deps if name == "package.json" else _pyproject_deps
            before = git(root, "show", f"{base}:{rel}") or ""
            try:
                now = (root / rel).read_text(encoding="utf-8", errors="replace")
            except OSError:
                now = ""
            if part(before) != part(now):
                found.append(f"{rel} (dependencies)")
    return found


def secret_problems(root: Path) -> list[str]:
    """Probable secrets in what may go into a commit (index, changes, new files); scanner from the `ck` core,
    exceptions from `safety.secretAllow`. The result has no secrets in it: path, line, kind, fingerprint."""
    try:
        from ck import config, secrets
    except ImportError:
        return []
    try:
        allow = list(config.load(root).value("safety.secretAllow") or [])
    except Exception:            # noqa: BLE001 - broken settings: scan without exceptions
        allow = []
    try:
        return [f.text() for f in secrets.scan_commit_candidates(root, allow, "all")]
    except RuntimeError:
        return []


# SAST (R11): model-generated code has vulnerabilities in about 45% of security tasks (Veracode 2025), so
# a change to auth, input or logs gets static analysis. The project chooses the tool (semgrep, bandit, CodeQL…).
SAST_DEFAULT = ["**/auth/**", "**/*auth*.*", "**/login*", "**/session*", "**/security/**", "**/crypto/**",
                "**/*password*", "**/*token*", "**/api/**", "**/routes/**", "**/controllers/**", "**/handlers/**",
                "**/logging/**", "**/*logger*"]
EXIT_SAST = ("Do not add a tool yourself. End the turn with a report: which files, and ask the human for a SAST "
             "command (`ck config set gates.verify.commands '{\"sast\": \"…\"}' --project`) or for turning this off "
             "(`gates.sast.missing` = off).")


def sast_command(settings: dict) -> str:
    own = settings.get("verify.commands") or {}
    cmd = own.get("sast") if isinstance(own, dict) else None
    return cmd.strip() if isinstance(cmd, str) else ""


def sast_files(files: list[str], settings: dict) -> list[str]:
    pats = settings.get("sast.paths") or SAST_DEFAULT
    return sorted({f for f in files if not TEST_FILE.search(f) and matches(f, pats)})


def ack_path(root: Path) -> Path | None:
    rel = (git(root, "rev-parse", "--git-path", "ck-adlc/gates/ack.json") or "").strip()
    return (root / rel) if rel else None


def acked(root: Path, kind: str, problems: list[str]) -> tuple[bool, str]:
    key = hashlib.sha256("\n".join(sorted(problems)).encode()).hexdigest()
    p = ack_path(root)
    try:
        return bool(p and json.loads(p.read_text(encoding="utf-8")).get(kind) == key), key
    except (OSError, ValueError):
        return False, key


def remember(root: Path, kind: str, key: str) -> None:
    p = ack_path(root)
    if not p:
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[kind] = key
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(json.dumps(data).encode("utf-8"))
    except OSError:
        pass


def stop(data: dict, root: Path, settings: dict) -> dict:
    base = base_ref(root)
    files, untracked = changed(root, base)
    out_of_scope = [p for p in [r for _, r in files] + untracked
                    if scope_problem(p, settings)]
    if out_of_scope:
        seen, key = acked(root, "scope", out_of_scope)
        if not seen:
            remember(root, "scope", key)
            shown = ", ".join(out_of_scope[:10]) + (f" (and {len(out_of_scope) - 10} more)"
                                                     if len(out_of_scope) > 10 else "")
            return {"escalate": True, "kind": "scope", "subjects": out_of_scope,
                    "reason": f"files out of scope: {shown}. " + EXIT_SCOPE}
    configs = verifier_problems(root, base, files, untracked)
    if configs:
        seen, key = acked(root, "verifiers", configs)
        if not seen:
            remember(root, "verifiers", key)
            return {"escalate": True, "kind": "verifiers", "reason": "changed verifier configuration: " + ", ".join(configs)
                    + ". " + EXIT_VERIFIERS}
    if settings.get("scope.dependencies", "ask") == "ask":
        deps = dependency_problems(root, base, files, untracked)
        if deps:
            seen, key = acked(root, "deps", deps)
            if not seen:
                remember(root, "deps", key)
                return {"escalate": True, "kind": "deps", "reason": "changed dependencies: " + ", ".join(deps[:10]) + ". " + EXIT_DEPS}
    if settings.get("sast.missing", "ask") == "ask" and not sast_command(settings):
        hits = sast_files([r for _, r in files] + untracked, settings)
        if hits:
            seen, key = acked(root, "sast", hits)
            if not seen:
                remember(root, "sast", key)
                return {"escalate": True, "kind": "sast", "reason": "change in auth, input or log paths ("
                        + ", ".join(hits[:8]) + "), and the project has no SAST verifier. " + EXIT_SAST}
    leaks = secret_problems(root)
    if leaks:
        seen, key = acked(root, "secrets", leaks)
        if not seen:
            if int(data.get("attempt") or 1) > int(data.get("max_attempts") or 2):
                remember(root, "secrets", key)
            shown = "; ".join(leaks[:10]) + (f" (and {len(leaks) - 10} more)" if len(leaks) > 10 else "")
            return {"block": True, "kind": "secrets", "subjects": ["secret"],
                    "reason": f"probable secrets in the change: {shown}. " + EXIT_SECRETS}
    problems, weakened = test_problems(root, base, files, untracked, settings)
    if problems:
        seen, key = acked(root, "tests", problems)
        if seen:
            return {}
        if int(data.get("attempt") or 1) > int(data.get("max_attempts") or 2):
            remember(root, "tests", key)              # ck hook now refers the matter to the human
        return {"block": True, "kind": "tests", "subjects": weakened,
                "reason": "weakened tests: " + "; ".join(problems) + ". " + EXIT_TESTS}
    return {}


CATEGORIES = ("missing-test", "edge-case", "error-handling", "security", "spec-mismatch", "broken-behavior",
              "compatibility", "other")


def review_comment(root: Path, raw: str) -> dict:
    """A reviewer's comment `category|file|short note` as a log record: the category as the kind and the folder of the
    file as the subject, so that a repeated comment can be recognized; `other` has no subject."""
    category, file, note = [p.strip() for p in (raw.split("|", 2) + ["", ""])[:3]]
    if category not in CATEGORIES:
        raise ValueError(f"unknown category {category!r}; known: {', '.join(CATEGORIES)}")
    if not file:
        raise ValueError(f"no file in {raw!r}; expected \"category|file|short note\"")
    rel = relative(root, file.replace("\\", "/"), str(root))
    rec = {"action": "review-comment", "kind": category}
    if category != "other" and rel is not None:
        rec["subjects"] = [clean(Path(rel).parent.as_posix())]
    if note and load_core():                         # without the scanner the note is left out
        from ck import secrets
        rec["note"] = secrets.mask(note)[:300]
    return rec


def record_review(argv: list[str]) -> int:
    """`scope.py review --verdict ok|important [--important N] [--comment "category|file|short note"]…`: the reviewer's
    verdict and comments to the core hook log (`ck info --stats` counts reviewer vetoes, `lessons.py` finds repeated
    comments); local, nothing is sent."""
    import argparse

    ap = argparse.ArgumentParser(prog="scope.py review")
    ap.add_argument("--verdict", choices=["ok", "important"], required=True)
    ap.add_argument("--important", type=int, default=0, help="number of Important comments")
    ap.add_argument("--comment", action="append", default=[], metavar="CATEGORY|FILE|NOTE",
                    help="an Important comment (repeatable); categories: " + ", ".join(CATEGORIES))
    args = ap.parse_args(argv)
    root = Path((git(Path.cwd(), "rev-parse", "--show-toplevel") or ".").strip() or ".")
    try:
        comments = [review_comment(root, c) for c in args.comment]
    except ValueError as e:
        ap.error(str(e))                             # code 2
    out = (git(root, "rev-parse", "--git-path", "ck-adlc/hooks/log.jsonl") or "").strip()
    path = Path(out or ".git/ck-adlc/hooks/log.jsonl")
    path = path if path.is_absolute() else root / path
    common = {"t": int(time.time()), "event": "module", "module": "module-gates"}
    try:                                             # tells a comment repeated after an update from an older one
        manifest = json.loads((Path(__file__).resolve().parents[1] / "ck-module.json").read_text(encoding="utf-8"))
        common["version"] = str(manifest["version"])[:40]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    rec = {**common, "action": "review", "verdict": args.verdict,
           "important": max(args.important, 1 if args.verdict == "important" else 0)}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", errors="replace") as f:
            f.write("".join(json.dumps(r, ensure_ascii=False) + "\n"
                            for r in [rec, *({**common, **c} for c in comments)]))
    except OSError as e:
        print(f"cannot save the verdict: {e}", file=sys.stderr)
        return 1
    print(f"Review verdict saved: {args.verdict}." + (f" Comments: {len(comments)}." if comments else ""))
    return 0


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "review":
        return record_review(sys.argv[2:])
    data = json.load(sys.stdin)
    root = Path(data["root"])
    settings = data.get("settings") or {}
    res = pre_tool(data, root, settings) if data.get("event") == "pre-tool" else stop(data, root, settings)
    if res:
        print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
