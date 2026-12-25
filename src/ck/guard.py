"""`ck guard bash|paths`: one entry point for the hooks of the four tools (plan 10.1, rules 6–9).

Input (stdin, JSON) in the form of:
- Claude Code and Codex: `{"tool_name", "tool_input", "cwd"}`; a Codex edit is `apply_patch` text in
  `tool_input.command`;
- Gemini CLI: `run_shell_command`, `write_file`, `replace`; paths relative to `cwd`;
- Copilot: `{"toolName", "toolArgs"}` (`bash`, `create`, `edit`, `view`, `apply_patch`) or the Claude form.

Decisions:
- refusal: code 2 and the reason on stderr; this blocks in each of the four tools;
- question to the human: JSON in the tool's format, in Codex a refusal, because it does not support `ask`; without a human (`--headless`, `CK_GUARD_HEADLESS=1`, `CI`) it
  becomes a refusal, because in headless mode `ask` hangs the session (Gemini) or is rejected anyway;
- no objections: code 0 without output (the tool's normal permissions; `allow` would skip the tool's questions).
Every exception is a refusal (the guard fails closed).

Command patterns and the detection of writes through the shell come from `tf` (`guard_bash.py`, `guard_paths.py`,
corpus `tools/stress/corpus/guards.yaml`).
"""

from __future__ import annotations

import bisect
import functools
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path

from ck import config, destructive, powershell, repo, secrets

ALLOW, ASK, DENY = "allow", "ask", "deny"
_RANK = {ALLOW: 0, ASK: 1, DENY: 2}

# ---------------------------------------------------------------- shell commands

RM_FLAG = r"(?:-[a-zA-Z-]+\s+)"
SECRET_FILE_ARG = (r"(\.env(?!\.(example|sample|template|dist))\b(?![\w(])|id_rsa|id_ed25519|(?<![\w-])[\w-]+\.(pem|p12|pfx|key)(?![\w.])|"
                   r"\.aws/credentials|\.ssh/|\.git-credentials|\.kube/config|\.docker/config\.json|\.config/gh/hosts|"
                   r"\.netrc|\.npmrc|\.pypirc)")
# Always refused: destructive, leaking secrets or bypassing safeguards. Does not depend on settings.
DANGEROUS = [
    (rf"\brm\s+(?={RM_FLAG}*(?:-[a-zA-Z]*r[a-zA-Z]*|--recursive)\s)(?={RM_FLAG}*(?:-[a-zA-Z]*f[a-zA-Z]*|--force)\s)"
     r"(?:-[a-zA-Z-]+\s+)+(/|/\*|~/?|\$\{?HOME\}?/?|\.\.?/?|(?:\.\.?/)?\*)(\s|$|[\"'`);&|])",
     "rm -rf on the root, home or current directory"),
    (r"--no-preserve-root", "rm --no-preserve-root"),
    (r"\brm\s+(?:-[a-zA-Z-]+\s+)+(\./)?\.git/?(\s|$|[;&|])", "deleting the repository history (.git)"),
    (r"\bgit\s+push\b.*(\s--force(?!-with-lease)|\s-[a-zA-Z]*f[a-zA-Z]*\b|\s\+\S+)",
     "git push --force (after the human's consent: --force-with-lease, run by the human)"),
    (r"\b(curl|wget)\b[^|;&]*\|\s*(sudo\s+)?(sh|bash|zsh|python3?|py|node)\b",
     "downloading and running a script from the network (curl | sh)"),
    (r"\b(sh|bash|zsh)\s+(-c\s+)?[\"']?\$\(\s*(curl|wget)\b|<\(\s*(curl|wget)\b",
     "downloading and running a script from the network"),
    (r"\b(iwr|irm|invoke-webrequest|invoke-restmethod)\b[^;&]*\|\s*(iex|invoke-expression)\b|"
     r"\b(iex|invoke-expression)\s*\(?\s*\(?\s*(iwr|irm|new-object\s+net\.webclient)",
     "downloading and running a PowerShell script from the network (irm | iex)"),
    (r"\bbase64\s+(-d|-D|--decode)\b[^;&]*\|\s*(sudo\s+)?(sh|bash|zsh|python3?|py|node|perl)\b",
     "decoding base64 and running it in the shell (typical of ClickFix)"),
    (r"\bmshta(\.exe)?\s+\S", "mshta (typical of ClickFix)"),
    (r"(^|[;&|]\s*)(printenv|env|export(\s+-p)?|declare\s+-[a-zA-Z]*[px][a-zA-Z]*|Get-ChildItem\s+env:|gci\s+env:|\[(?:System\.)?Environment\]::GetEnvironmentVariables\(.*?\))\s*($|[;&|>])",
     "printing all environment variables (they may contain secrets)"),
    (r"\b(cat|less|more|head|tail|bat|strings|xxd|od|hexdump|base64|source|type|gc|Get-Content|"
     r"vi|vim|nvim|view|nano|emacs|micro|code|subl|notepad|gedit)\s+[^;&|]*"
     + SECRET_FILE_ARG, "reading a file with secrets"),
    (r"(^|[;&|(]\s*)\.\s+[^;&|]*" + SECRET_FILE_ARG, "loading a file with secrets into the shell (. .env)"),
    (r"\bgit\s+(show|cat-file|log|blame|grep|archive)\b[^;&|]*[\s:/]" + SECRET_FILE_ARG,
     "reading a file with secrets from git history"),
    (r"\b(cp|scp|rsync|copy|Copy-Item)\s+(?:[^;&|]*\s)?" + SECRET_FILE_ARG + r"\s+[^\s;&|]",
     "copying a file with secrets"),
    (r"\[(?:System\.)?IO\.File\]::(?:Read|Open|Copy)\w*\([^)]*" + SECRET_FILE_ARG, "reading a file with secrets"),
    (r"\b(grep|egrep|fgrep|rg|ag|awk|gawk|sed|tac|nl|sort|cut|diff|jq)\s+[^;&|]*(^|[\s/\"'=])" + SECRET_FILE_ARG,
     "reading a file with secrets"),
    (r"\b(python3?|py|node|ruby|perl|php|deno|bun)\b[^;&|]*(^|[\s/\"'=(])" + SECRET_FILE_ARG,
     "reading a file with secrets through an interpreter"),
    (r"169\.254\.169\.254|metadata\.google\.internal|100\.100\.100\.200", "access to cloud metadata (machine credentials)"),
    (r"\bhistory\s+-c\b|\bunset\s+HISTFILE\b|HISTFILE=/dev/null", "clearing the shell history (covering tracks)"),
    (r"\bchattr\s+(-R\s+)?\+[a-zA-Z]*i", "chattr +i (a persistence technique)"),
    (r"\bmkfs(\.\w+)?\b|\bdd\s+[^;&|]*of=/dev/", "operations on block devices"),
    (r"\bchmod\s+(-R\s+)?0?777\b", "chmod 777"),
    (r":\(\)\s*\{\s*:\|:&\s*\};:", "fork bomb"),
    (r"(^|[;&|(]\s*)(\$\(|`)\s*(echo|printf)\b", "command name built by substitution (hides the real command)"),
    (r"\bgit\s+(commit|push|merge|rebase|am|cherry-pick)\b[^;&|]*\s--no-v(e(r(i(fy?)?)?)?)?\b|"
     r"\bgit\s+commit\b[^;&|]*\s-[a-zA-Z]*n[a-zA-Z]*\b|\b(HUSKY|LEFTHOOK)=0\b",
     "skipping git hooks (--no-verify): the hook is a gate, fix the cause"),
    (r"core\.hooksPath|\bgit\s+config\b[^;&|]*\bhooksPath\b",
     "changing the git hooks directory (turns off the secret scan)"),
    (r"\b(rm|mv|cp|tee|truncate|chmod|ln|install)\b[^;&|]*\.git/hooks\b|>\s*\S*\.git/hooks/", "changing git hooks"),
    (r"\bgit\s+config\s+(--global|--system)\b(?!\s+(--get|--list|-l)\b)", "changing the global git configuration"),
    (r"\bgit\b[^;&|]*\s--(upload-pack|receive-pack|exec)\b", "a git option that runs an arbitrary program"),
    (r"\bterraform\s+(destroy|apply\b.*-auto-approve)", "terraform destroy / apply -auto-approve"),
]
# Risky: decided by `safety.guards.bash` (allow, ask, deny).
RISKY = [
    (r"(?:^|[;&|(`]|\$\(|\bxargs\s|\s-c\s)\s*(?:sudo|doas)\b", "sudo"),
    (r"\bgit\s+push\b", "git push (sends commits to the remote repo)"),
    (r"\bgit\s+reset\s+--hard\b", "git reset --hard (discards uncommitted changes)"),
    (r"\bgit\s+clean\s+(?:-[a-zA-Z]+\s+)*(?:-[a-zA-Z]*f|--force\b)", "git clean -f (deletes untracked files)"),
    (r"\bgit\s+(branch\s+(?-i:-D)|branch\s+.*--delete\s+.*--force|push\s+\S+\s+--delete|push\s+\S+\s+:)",
     "deleting a branch"),
    (r"\bterraform\s+(apply|import|state\s+(rm|mv))\b", "changing infrastructure state"),
    (r"\b(kubectl\s+(delete|apply|scale|rollout|patch|edit)|helm\s+(install|upgrade|uninstall|rollback))\b",
     "a change in a Kubernetes cluster"),
    (r"\b(npm|pnpm|yarn)\s+publish\b|\bdocker\s+push\b|\btwine\s+upload\b|\buv\s+publish\b|\bcargo\s+publish\b",
     "publishing a package or image"),
    (r"\b(curl|wget)\b.*(\s-d\s*@|--data(-binary)?\s*@|\s-T\s|--upload-file|-F\s+\S+=@|--post-file)", "sending a file outside"),
    (r"\bcrontab\b(?!\s+-l\b)|\bsystemctl\s+(--user\s+)?(enable|link)\b|\blaunchctl\s+(load|bootstrap)\b|"
     r"\bschtasks\s+/create\b|(LaunchAgents|LaunchDaemons|/etc/cron\.|/etc/systemd/|\.config/systemd/)",
     "persistence: cron, systemd service, LaunchAgent, Windows task"),
    (r"\b(kubectl|helm|terraform|aws|gcloud|az)\b.*\b(prod|production|prd)\b", "a command that affects production"),
]
_DANGEROUS = [(re.compile(p, re.I), r) for p, r in DANGEROUS]
_RISKY = [(re.compile(p, re.I), r) for p, r in RISKY]

GIT_GLOBAL_OPTS = re.compile(
    r"\bgit((?:\s+(?:-C\s+\S+|-c\s+\S+|--(?:git-dir|work-tree|namespace|exec-path|config-env)(?:=\S+|\s+\S+)|"
    r"--no-pager|--paginate|-p|-P|--bare|--no-replace-objects|--literal-pathspecs|--no-optional-locks))+)(?=\s)")
TERRAFORM_GLOBAL_OPTS = re.compile(r"\bterraform((?:\s+-(?:chdir=\S+|help|version))+)(?=\s)")


def normalize(cmd: str) -> str:
    """`git -C dir push -f` is the same operation as `git push -f`: patterns see the subcommand right after `git`.
    `-c` options with `core.hooksPath` stay in the original, which is also checked."""
    return TERRAFORM_GLOBAL_OPTS.sub("terraform", GIT_GLOBAL_OPTS.sub("git", cmd))


def dequote(cmd: str) -> str:
    """Without quotes and backslashes: `r''m -rf /`, `\\rm`, `bash -c "rm -rf /"` read as the shell runs them."""
    return re.sub(r"[\"'\\]", "", cmd)


REDIRECT = re.compile(r"[();|]*(&?>>?\|?)")
NO_TARGET = re.compile(r"^(/dev/(null|std(out|err)|tty|fd/\d+)|&?\d*|\$null|NUL)$", re.I)
PREFIX = {"sudo", "env", "nohup", "time", "command", "exec", "nice", "doas", "!", "{", "if", "then", "else", "elif", "do",
          "while", "until", "coproc"}
INLINE_WRITES = [
    re.compile(r"\bopen\(\s*[rfbu]?['\"]([^'\"]+)['\"]\s*,\s*['\"][rbt]*[wax+]"),
    re.compile(r"Path\(\s*[rf]?['\"]([^'\"]+)['\"]\s*\)\s*\.\s*write_(?:text|bytes)\b"),
    re.compile(r"\b(?:writeFileSync|appendFileSync|writeFile|appendFile)\(\s*['\"`]([^'\"`]+)['\"`]"),
    re.compile(r"\b(?:shutil\.(?:rmtree|move|copy\w*)|os\.(?:remove|unlink|rmdir|removedirs|rename|replace|makedirs|mkdir))"
               r"\(\s*[rfbu]?['\"]([^'\"]+)['\"]"),
    re.compile(r"(?:\bfs(?:\.promises)?\.(?:rm|unlink|rmdir|rename|mkdir|cp)|\.(?:rmSync|unlinkSync|rmdirSync|renameSync|"
               r"mkdirSync|copyFileSync|cpSync))\(\s*['\"`]([^'\"`]+)['\"`]"),
    re.compile(r"\b(?:Set-Content|Add-Content|Out-File)\b[^;|]*?\s-(?:Path|FilePath|LiteralPath)\s+['\"]?([^'\"\s;|]+)", re.I),
]


# A write in the home directory from code: Path.home() / os.path.expanduser("~") with a write or delete operation.
HOME_WRITE = re.compile(
    r"(?:Path\.home\(\)|expanduser\(\s*['\"]~['\"]?|os\.homedir\(\))[^;\n]*?"
    r"(?:(?:/|joinpath\(|join\([^,]*,)\s*['\"]([^'\"]*)['\"])?[^;\n]*?"
    r"\b(?:write_text|write_bytes|unlink|rmtree|mkdir|touch|rename|replace|writeFileSync|appendFileSync|rmSync|open)\b")


# Tokens of a shell command, of a text in double quotes (or a heredoc without quotes in its mark), and of `${…}`.
SUM = r"""\(\((?:[^()'"`\n;$]|\$(?!\()|\([^()'"`\n;$]*\))*\)\)"""          # arithmetic
SHELL_TOKEN = re.compile(r"""(?P<ck>(?<![\w:.\\-])[\w:.\\-]*\\ck(?:\.exe)?(?=\s))|\\.|\$'(?:\\.|[^'\\])*'|'[^']*'
    |(?P<sum>\$?"""+SUM+r""")|\$[({]|[<>]\(|<<<
    |(?P<doc><<-?)[ \t]*(?P<mark>(?:'[^'\n]*'|"[^"\n]*"|\\.|[^\s;&|<>()'"\\`$])+)
    |[ \t]+|[^\s;&|<>()'"\\`$\#]+|.""", re.S | re.I | re.X)
TEXT_TOKEN = re.compile(r"""\\.|(?P<sum>\$""" + SUM + r""")|\$[({]|[^\\"`$]+|.""", re.S)
BRACE_TOKEN = re.compile(r"""\\.|(?P<sum>\$""" + SUM + r""")|'[^']*'|\$[({]|[^\\'"`$}]+|.""", re.S)
BACKTICKS = re.compile(r"((?:\\.|[^`\\])*)(`|\\?$)", re.S)
ESCAPE = re.compile(r"\\(x[0-9a-fA-F]{1,2}|u[0-9a-fA-F]{1,4}|[0-7]{1,3}|.)", re.S)
CONTROL = dict.fromkeys(range(9))     # \5, \6 and \7 are the marks of `_read` in its result (TOP_MARK: \x0e)
NEXT_COMMAND = {"if", "then", "else", "elif", "do", "while", "until", "!", "{", "time", "coproc"}


@dataclass
class _Frame:
    kind: str                   # $ a command, " a text, { a `${…}`
    out: list[str] = field(default_factory=list)
    script: int = 0             # the number of the command
    file: bool = False          # `<(…)`: gives the name of a file
    bare: bool = False          # in a `${…}`, whose text is kept without quotes
    word: bool = False          # inside a word: `#` is not a comment
    start: bool = True          # a command can start here
    parens: int = 0
    cases: int = 0
    waiting: list = field(default_factory=list)               # heredocs that start at the next line


@dataclass
class _Doc:
    text: str
    scripts: list[int] = field(default_factory=list)          # commands the shell runs in the text


def _literal(text: str) -> str:
    """A text in quotes for shlex; the mark tells `';'` from a separator."""
    mark = "\7" if text and all(c in ";&|()<>" for c in text) else ""
    return "'" + mark + text.replace("'", "'\"'\"'") + "'"


def _read(cmd: str) -> tuple[list[str], list[_Doc], bool]:
    """The command and every command in a substitution, without comments and the texts of heredocs. A word has `$(\5N)` in
    place of the substitution N and `\5N` in place of `<(…)`; `\6N` is the heredoc N, `\6` a line end. False when a quote or
    a bracket is not closed. One pass, because quotes, comments, heredocs and brackets hide each other."""
    scripts, docs, closed = [""], [], True
    todo = [(cmd.replace("\r\n", "\n").translate(CONTROL), 0, None, 0)]

    def new_script() -> int:
        scripts.append("")
        return len(scripts) - 1

    while todo:
        text, number, doc, level = todo.pop()
        lines, starts = {}, []                              # the numbers of equal lines, for the ends of heredocs
        if "<<" in text:
            at = 0
            for line in text.split("\n"):
                for key in {(0, line), (1, line.lstrip("\t")), (2, line.strip())}:
                    lines.setdefault(key, []).append(len(starts))
                starts.append(at)
                at += len(line) + 1
        stack, i = [_Frame('"' if doc else "$", script=number)], 0
        open_doc = False

        def run(script: int) -> str:
            if doc:
                doc.scripts.append(script)
            return f"$(\5{script})"

        def close() -> None:
            f = stack.pop()
            body, up = "".join(f.out), stack[-1]
            if f.kind == "$":
                scripts[f.script] = body
                mark = f"\5{f.script} " if f.file else f"$(\5{f.script})"
                up.out.append(f'"{mark}"' if up.kind == "$" and not f.file else mark)
            elif f.kind == "{":
                body = "${" + body + "}"
                up.out.append(f'"{body}"' if up.kind == "$" else body)
            else:
                mark = "\7" if body and all(c in ";&|()<>" for c in body) else ""
                up.out.append(f'"{mark}{body}"' if up.kind == "$" else body)
            up.waiting += f.waiting
            up.word, up.start = True, False

        while i < len(text):
            f = stack[-1]
            m = (SHELL_TOKEN if f.kind == "$" else BRACE_TOKEN if f.kind == "{" else TEXT_TOKEN).match(text, i)
            t = m[0]
            i = m.end()
            if t == "\\\n":
                continue
            if t == "`":
                m = BACKTICKS.match(text, i)
                i, script = m.end(), new_script()
                closed &= m[2] == "`"
                if level < 10:
                    todo.append((re.sub(r"\\([`$\\\"])" if f.kind == '"' else r"\\([`$\\])", r"\1", m[1]), script, None,
                                 level + 1))
                else:
                    closed = False                                # too deep: read word by word
                f.out.append(f'"{run(script)}"' if f.kind == "$" else run(script))
                f.word, f.start = True, False
            elif m["sum"] and t[0] == "$":                        # `<<` in it is not a heredoc
                script = new_script()
                scripts[script] = t[3:-2].replace("<<", " ")
                f.out.append(f'"{run(script)}"' if f.kind == "$" else run(script))
                f.word, f.start = True, False
            elif t == "$(" or f.kind == "$" and t in ("<(", ">("):
                script = new_script()
                run(script)
                if t != "$(":                                    # a file name, also after another `<`
                    f.out.append(" ")
                stack.append(_Frame("$", script=script, file=t != "$("))
            elif t == "${":
                stack.append(_Frame("{", bare=True))
            elif f.kind == '"':
                if t == '"' and len(stack) > 1:
                    close()
                elif doc and len(stack) == 1:
                    continue                                      # only its substitutions count
                else:
                    f.out.append(re.sub(r"[\"'\\]", "", t) if f.bare else t)
            elif f.kind == "{":
                if t == "}":
                    close()
                elif t == '"':
                    stack.append(_Frame('"', bare=True))
                else:
                    f.out.append(re.sub(r"[\"'\\]", "", t))
            elif t == "\n":
                f.out.append(" ; \6 ; ")
                f.word, f.start = False, True
                for mark, indent, expands, found in f.waiting:
                    first, end = bisect.bisect_left(starts, i), None
                    for key in ((indent, mark), (2, mark)):       # a closing line with spaces only when no other is there
                        at = lines.get(key, [])
                        k = bisect.bisect_left(at, first)
                        if k < len(at):
                            end = at[k]
                            break
                    if end is not None:
                        found.text = text[i:max(i, starts[end] - 1)]
                        i = starts[end + 1] if end + 1 < len(starts) else len(text)
                    else:                                         # the shell reads it to the end; it can also be a `<<`
                        closed = False                            # that is no heredoc, so it hides nothing
                        if not open_doc and not level:
                            open_doc, found.text = True, text[i:]
                    if expands and found.text and level < 10:
                        todo.append((found.text, 0, found, level + 1))
                    elif expands and found.text:
                        closed = False
                f.waiting = []
            elif m["doc"]:
                raw = m["mark"]
                f.out.append(f" \6{len(docs)} ")
                docs.append(_Doc(""))
                mark = re.sub(r"['\"\\]", "", raw)
                f.waiting.append((mark, int(m["doc"] == "<<-"), mark == raw, docs[-1]))
                f.word = False
            elif t == "#" and not f.word:
                end = text.find("\n", i)
                i = end if end >= 0 else len(text)
            elif t == '"':
                stack.append(_Frame('"'))
            elif m["ck"]:
                f.out.append("ck")
                f.word, f.start = True, False
            elif m["sum"]:
                f.out.append(t.replace("<<", " "))
            elif t in "()":
                if t == ")" and not f.parens and not f.cases and len(stack) > 1:
                    close()
                    continue
                f.parens = max(0, f.parens + (1 if t == "(" else -1)) if not (t == ")" and f.cases) else f.parens
                f.out.append(t)
                f.word, f.start = False, True
            elif t[0] in ";&|<>":
                f.out.append(t)
                f.word, f.start = False, t[0] in ";&|"
            elif t.isspace():
                f.out.append(t)
                f.word = f.word and t[0] not in " \t"
            else:
                if t[0] == "\\" and len(t) == 2:
                    f.out.append(t[1] if re.match(r"[\w./-]", t[1]) else _literal(t[1]))
                elif t[0] == "'" and len(t) > 1:
                    f.out.append(_literal(t[1:-1]))
                elif t.startswith("$'"):
                    f.out.append(_literal(ESCAPE.sub(_unescape, t[2:-1]).translate(CONTROL)))
                elif t in ("'", "\\"):
                    closed = False
                else:
                    f.out.append(t)
                    if f.start and not f.word:
                        f.cases = max(0, f.cases + {"case": 1, "esac": -1}.get(t, 0))
                f.start = not f.word and (t == "{" or f.start and t in NEXT_COMMAND)
                f.word = True
        closed &= len(stack) == 1 and not stack[0].waiting
        while len(stack) > 1:
            close()
        if not doc:
            scripts[number] = "".join(stack[0].out)
    return scripts, docs, closed


def _unescape(m: re.Match) -> str:
    code = m[1]
    if code[0] in "xu" and len(code) > 1:
        return chr(int(code[1:], 16))
    return chr(int(code, 8) & 255) if code[0] in "01234567" else {"n": "\n", "t": "\t", "r": "\r"}.get(code, code)


MARKS = re.compile(r"\$\(\x05(\d+)\)|\x05(\d+)|\x06(\d*)")


def _unmark(text: str) -> str:
    return MARKS.sub(lambda m: "$()" if m[1] else "/dev/null" if m[2] else "", text).replace("\7", "")


def _shell_text(cmd: str) -> str:
    """The command without comments and heredocs, its substitutions as lines of their own."""
    return "\n".join(_unmark(script) for script in _read(cmd)[0])


def _split(text: str) -> list[str]:
    lex = shlex.shlex(text, posix=True, punctuation_chars=True)
    lex.whitespace_split, lex.commenters = True, ""
    try:
        return list(lex)
    except ValueError:
        return text.split()


def write_targets(cmd: str) -> list[str]:
    """Paths the command may write (without running it): redirections, tee, sed/perl -i, cp/mv/install,
    writes in code given in the command. `\\` can be an escape (bash) or a path separator (Windows,
    `C:\\Users\\x`): we check both readings, so the guard can only stop more, not less."""
    found = _write_targets(cmd)
    if "\\" in cmd:
        found += _write_targets(re.sub(r"\\(?=[^\s])", "/", cmd))
    for name, target in powershell.targets(_powershell_text(cmd)):
        found += [target] if name != "moved" else []
        found += _removed("rm", [target]) if name not in powershell.WRITE | powershell.COPY | powershell.MOVE else []
    return list(dict.fromkeys(found))


def _powershell_text(cmd: str) -> str:
    return _shell_text(cmd) if "<<" in cmd else cmd               # the text of a heredoc is no command


SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
PWSH = {"pwsh", "powershell"}
WHOLE = {"eval", "trap", "cmd", "ssh"} | PWSH              # takes all the words after it


def inner_script(name: str, args: list[str]) -> str | None:
    """A command for another shell: `bash -c "…"`, `eval …`, `pwsh -Command …`, `cmd /c …`."""
    if name == "eval":
        return " ".join(args)
    if name == "trap":
        return next((a for a in args if not a.startswith("-")), None)
    if name in SHELLS | {"su", "runuser", "script"}:
        for i, a in enumerate(args[:-1]):
            if re.fullmatch(r"-[a-zA-Z]*c[a-zA-Z]*", a):
                return args[i + 1]
    if name in PWSH:
        for i, a in enumerate(args[:-1]):
            if a.lower() in ("-c", "-command", "-encodedcommand") or a.lower().startswith("-com"):
                return " ".join(args[i + 1:])
    if name == "cmd":
        for i, a in enumerate(args):
            if a.lower() in ("/c", "/k"):
                return " ".join(args[i + 1:])
    return None


# What may stand before a command: an assignment, a keyword of the shell, a program that runs another one.
LEAD = re.compile(r"\w+=.*|[{!]|sudo|doas|env|nohup|time|timeout|command|builtin|exec|nice|setsid|stdbuf|xargs|parallel|"
                  r"watch|find|uv|uvx|if|then|else|elif|do|while|until|coproc|try|finally|(?:\$\(\)|\$\w+|\$\{\w+\})+", re.S)
EMPTY = re.compile(r"\$\(\)|\$\{\w+(?::?-)?\}")           # can be nothing: `$(true)ck` runs ck


@functools.lru_cache(maxsize=4096)            # a long command repeats its words
def base_name(word: str) -> str:
    return re.split(r"[/\\]", EMPTY.sub("", word) if "$" in word else word)[-1].lower().removesuffix(".exe")


@functools.lru_cache(maxsize=4096)
def is_lead(word: str) -> bool:
    return bool(LEAD.fullmatch(word) or LEAD.fullmatch(base_name(word)))


def runs(words: list[str]) -> list[int]:
    """Where a command starts in the words: at the first word, and after words that may stand before a command and their
    options (`sudo -u x ck`), but not at an argument of another command (`xargs grep ck`, `find . -name ck`)."""
    found, find = [0], base_name(words[0]) == "find"
    if not is_lead(words[0]):
        return found
    for i in range(1, len(words)):
        before = words[i - 1]
        if before in ("-exec", "-execdir", "-ok", "-okdir") if find else (
                is_lead(before) or before == "run" or re.match(r"-|\d", before) or i > 1 and words[i - 2].startswith("-")):
            found.append(i)
        find = find or base_name(words[i]) == "find"
    return found


def _segments(tokens: list[str]) -> list[list[str] | str]:
    """The simple commands as words, and the brackets around them."""
    out, cur = [], []
    for t in [*tokens, ";"]:
        if t and all(c in ";&|()<>" for c in t):
            for part in re.findall(r"&>+|[<>]+[&|]?|[;&|()]+", t):                 # also `(>` and `;>`
                if "<" in part or ">" in part:
                    cur.append(part)
                    continue
                out += [cur] if cur else []
                out += [c for c in part if c in "()"]
                cur = []
        elif t == "{" and cur[:1] in (["function"], ["coproc"]):
            out, cur = [*out, cur], ["{"]
        else:
            cur.append(t)
    return out


def _redirects_last(words: list[str]) -> list[str]:
    """`2>/dev/null git push` as `git push 2 > /dev/null`: the name of the command comes first."""
    rest, last, i = [], [], 0
    while i < len(words):
        k = i + words[i].isdigit()
        if k < len(words) and re.fullmatch(r"[<>&|]*[<>][<>&|]*", words[k]):
            last += words[i:k + 2]
            i = k + 2
        else:
            rest.append(words[i])
            i += 1
    return rest + last


def _reads_script(words: list[str], remote: bool) -> bool:
    """A shell that takes its commands from the standard input (`bash <<EOF`, `… | sh`)."""
    for i in runs(words):
        name = base_name(words[i])
        if (name in SHELLS | PWSH or name == "ssh" and remote) and not inner_script(name, words[i + 1:]):
            args = words[i + 1:]
            end = next((j for j, a in enumerate(args) if a and all(c in "<>&" for c in a)), len(args))
            end -= end < len(args) and args[end - 1:end] in (["0"], ["1"], ["2"])                 # `2>/dev/null`
            plain = [a for j, a in enumerate(args[:end]) if not a.startswith("-") and args[j - 1:j] not in (["-o"], ["-O"])]
            return len(plain) <= 1 if name == "ssh" else not plain or "-s" in args
    return False


def _word_by_word(text: str) -> Iterator[tuple[str, object]]:
    for part in _segments(re.sub(r"\$\(|[`\n]", " ; ", text.replace("\\\n", " ")).split()):
        words = [] if isinstance(part, str) else _redirects_last([w for w in (w.strip("\"'") for w in part) if w])
        if words:
            yield "words", words


def _walk(cmd: str, remote: bool = True, depth: int = 0, seen: dict | None = None) -> Iterator[tuple[str, object]]:
    """What the shell runs, in order: ("words", a simple command), "(" and ")" around commands in a shell of their own,
    ("text", the code given to a shell), ("script", the same without comments, heredocs and substitutions) and
    ("doc", (the commands beside a heredoc, its text)). `remote`: also commands for another machine over ssh."""
    seen = {None: len(cmd) + 20_000} if seen is None else seen
    seen[None] -= len(cmd) + 100
    seen[cmd] = True
    yield "text", cmd
    scripts, docs, closed = _read(cmd)
    left = set(range(len(scripts)))

    def script(number: int, level: int) -> Iterator[tuple[str, object]]:
        left.discard(number)
        parts = _segments(_split(scripts[number]))
        yield "script", _unmark(scripts[number])
        lines, read = [[]], []                                       # the commands of each line; each part and its line
        for part in parts:
            words = None if isinstance(part, str) else _redirects_last(
                [_unmark(w) for w in part if not re.fullmatch(r"\x06\d*", w)])
            read.append((part, words, lines[-1]))
            if words:
                lines[-1].append(words)
            elif part == ["\6"]:
                lines.append([])
        fed = any(_reads_script(words, remote) for line in lines for words in line)     # `bash <<EOF`, `echo "…" | sh`
        for part, words, line in read:
            if words is None:
                yield part, None
                continue
            if words:
                yield "words", words
            inside, texts = [], []
            for m in (m for w in part for m in MARKS.finditer(w)):
                if m[1] or m[2]:
                    inside.append(int(m[1] or m[2]))
                elif m[3]:
                    doc = docs[int(m[3])]
                    inside += doc.scripts
                    texts += [doc.text] if fed else []
                    yield "doc", (line, doc.text)
            for n in inside:
                if n in left and level < 6:                         # the rest is read at the end
                    yield "(", None
                    yield from script(n, level + 1)
                    yield ")", None
            if not words:
                continue
            starts = runs(words)
            prints = next((i for i in starts if base_name(words[i]) in ("echo", "printf")), None) if fed else None
            starts, whole = set(starts), set()
            for i, w in enumerate(words):
                name = base_name(w)
                if fed and prints is None and re.search(r"\s", w):
                    texts.append(w)
                if name in whole or name in ("eval", "trap") and i not in starts:
                    continue
                if name in WHOLE:
                    whole.add(name)
                if name != "ssh":
                    texts += filter(None, [inner_script(name, words[i + 1:])])
                elif remote:
                    texts += [a for a in words[i + 1:] if re.search(r"\s", a)]
            if prints is not None:
                texts.append(" ".join(words[prints + 1:]))
            for text in filter(None, dict.fromkeys(texts)):
                yield "(", None
                if seen[None] > 0 and depth < 4:
                    yield from _walk(text, remote, depth + 1, seen)
                elif text not in seen:                               # too deep, or in many other texts
                    seen[text] = True
                    yield from _word_by_word(text)
                yield ")", None

    yield from script(0, 0)
    for n in range(len(scripts)):
        if n in left:
            yield from script(n, 0)
    if not closed:                                                   # not a valid command
        yield from _word_by_word(cmd)


@functools.lru_cache(maxsize=8)
def _walked(cmd: str, remote: bool = True) -> tuple[tuple[str, object], ...]:
    return tuple(_walk(cmd, remote))


def commands(cmd: str) -> list[list[str]]:
    """The simple commands of a shell command as words, also those in a subshell, a substitution and the text for another
    shell. Other text in quotes or in a heredoc is one word or nothing: a commit message is not a command."""
    return [value for kind, value in _walked(cmd) if kind == "words"]


def _write_targets(cmd: str) -> list[str]:
    found, bases = [], [[None]]          # the possible directories after `cd`/`pushd`, for each open bracket
    for kind, value in _walked(cmd, remote=False):
        if kind == "text":
            found += [m for r in INLINE_WRITES for m in r.findall(value)]
            found += ["~/" + m.lstrip("/") if m else "~" for m in HOME_WRITE.findall(value)]
        elif kind == "(":
            bases.append(bases[-1])
        elif kind == ")" and len(bases) > 1:
            bases.pop()
        elif kind == "words":
            bases[-1] = _words_targets(value, bases[-1], found)
    return [f.rstrip("\\") for f in found if f]


MAY_RUN = ("if", "then", "elif", "else", "while", "until", "do", "{", "coproc")   # a `cd` after them may not run


def _words_targets(words: list[str], bases: list[str | None], found: list[str]) -> list[str | None]:
    """Adds what one command writes to `found`; the possible directories for the next command."""
    seg, redirects, i = [], [], 0
    while i < len(words):
        t = words[i]
        i += 1
        if REDIRECT.fullmatch(t) or t.startswith(">") and re.fullmatch(r">&|>\|?|<>", t):
            if seg and seg[-1] in ("1", "2"):
                seg.pop()                                             # `2>/dev/null`
            redirects += [w for w in words[i:i + 1] if not NO_TARGET.match(w)]
            i += 1
        elif t in ("<", "<<", "<<<", "<<-", "<&"):
            i += 1
        else:
            seg.append(t)
    found_before = len(found)
    found += redirects
    starts = [k for k in runs(seg) if not is_lead(seg[k])][:20] if seg else []
    while seg and (seg[0] in PREFIX or re.fullmatch(r"[A-Za-z_]\w*=.*", seg[0], re.S)):
        seg, starts = seg[1:], [k - 1 for k in starts if k]
    if seg:
        name, args = base_name(seg[0]), seg[1:]
        if name in ("cd", "pushd", "chdir", "set-location", "sl"):
            dest = next((a for a in args if not a.startswith("-") or a == "-"), "~")
            if dest == "-" or "$(" in dest or "`" in dest:
                after = [None]
            elif re.match(r"^(~|\$\{?HOME\}?|\$env:|%)", dest, re.I) or _is_abs(dest):
                after = [dest]
            else:
                after = [os.path.join(b, dest) if b else dest for b in bases]
            return list(dict.fromkeys([*(bases if words[0] in MAY_RUN else []), *after]))[:8]
        for k in dict.fromkeys([0, *starts]):
            _segment_targets(base_name(seg[k]), seg[k + 1:], found)
    found[found_before:] = [t if not base or re.match(r"^(~|\$\{?HOME\}?|\$env:|%)", t, re.I) or _is_abs(t)
                            else os.path.join(base, t) for base in bases for t in found[found_before:]]
    return bases


def _is_abs(p: str) -> bool:
    return p.startswith(("/", "\\")) or bool(re.match(r"^[A-Za-z]:[\\/]", p))


CMD_SWITCH = re.compile(r"^/[A-Za-z?]$")      # cmd.exe switches (del /s /q), not paths


# Removing (or moving away) a whole folder also removes the harness file in it.
HARNESS_IN = {".claude": "settings.json", ".codex": "hooks.json", ".gemini": "settings.json",
              ".github": "hooks/ck.json"}
HARNESS_PART = re.compile(r"(?:^|[/\\])(?:\.ck-adlc|\.claude|\.codex|\.gemini|\.github|\.husky|adlc\.(?:config|lock)\.json)"
                          r"(?:[/\\]|$)", re.I)
REMOVERS = ("rm", "rmdir", "find", "mv", "remove-item", "ri", "del", "erase", "rd", "move-item", "mi", "move")


def _removed(name: str, args: list[str]) -> list[str]:
    """Harness files that disappear with the removed or moved paths of a command."""
    if name not in REMOVERS or (name == "find" and not any(a in ("-delete", "-exec", "-execdir") for a in args)):
        return []
    paths = [a for a in args if not a.startswith("-") and HARNESS_PART.search(a)]
    if name in ("mv", "move-item", "mi", "move") and paths and paths[-1] == args[-1]:
        paths.pop()                      # the destination is checked as a write
    out = []
    for p in paths:
        bare = p.rstrip("/\\")
        inside = HARNESS_IN.get(re.split(r"[/\\]", bare)[-1].lower())
        out.append(f"{bare}/{inside}" if inside else bare)
    return out


GIT_HARNESS = re.compile(r"(?:^|[/\\])(?:CODEOWNERS|lefthook(?:-local)?\.ya?ml|\.pre-commit-config\.yaml)$", re.I)


def _git_removed(args: list[str]) -> list[str]:
    """Harness files that `git rm` and `git mv` remove or write."""
    folder, i = "", 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in ("-C", "-c", "--git-dir", "--work-tree"):
            i += 1
            folder = os.path.join(folder, args[i]) if args[i - 1] == "-C" and i < len(args) else folder
        i += 1
    if args[i:i + 1] not in (["rm"], ["mv"]):
        return []
    paths = [a for a in args[i + 1:] if not a.startswith("-") and (HARNESS_PART.search(a) or GIT_HARNESS.search(a))]
    return [os.path.join(folder, p) for p in _removed("rm", paths) + [p for p in paths if GIT_HARNESS.search(p)]]


def _segment_targets(name: str, args: list[str], found: list[str]) -> None:
    before = len(found)
    _command_targets(name, args, found)
    unpacks = name in ("tar", "bsdtar") and (re.match(r"[a-zA-Z]*x", args[0] if args else "") or any(
        re.match(r"-[a-zA-Z]*x|--(?:extract|get)$", a) for a in args))
    if name == "rsync" or unpacks or name == "cp" and any(re.match(r"-\w*[raR]|--(?:recursive|archive)", a)
                                                                  for a in args):
        # a copy into a whole tool folder also writes the settings in it
        bare = [f.rstrip("/\\") for f in found[before:]]
        if name == "cp":
            bare += [f"{args[-1]}/{base_name(a.rstrip('/'))}" for a in args[:-1]]
        found += [f"{b}/{HARNESS_IN[base_name(b)]}" for b in bare if base_name(b) in HARNESS_IN]


def _command_targets(name: str, args: list[str], found: list[str]) -> None:
    found += _git_removed(args) if name == "git" else _removed(name, args)
    if name in ("remove-item", "ri", "del", "erase", "rd", "new-item", "ni", "clear-content", "clc"):
        found += [a for a in args if not a.startswith("-") and not CMD_SWITCH.match(a)]
    elif name in ("copy-item", "cpi", "copy", "move-item", "mi", "move", "robocopy", "xcopy"):
        plain = [a for a in args if not a.startswith("-") and not CMD_SWITCH.match(a)]
        dest = next((args[i + 1] for i, a in enumerate(args[:-1]) if a.lower() == "-destination"), None)
        if dest:
            found.append(dest)
        elif len(plain) >= 2:
            found.append(plain[1] if name == "robocopy" else plain[-1])
    elif name in ("curl", "wget"):
        for i, a in enumerate(args):
            if a in ("-o", "--output", "-O", "--output-document") and i + 1 < len(args) \
                    and not (name == "curl" and a == "-O"):
                found.append(args[i + 1])
            elif a.startswith(("--output=", "--output-document=")):
                found.append(a.split("=", 1)[1])
            elif a in ("-P", "--directory-prefix") and name == "wget" and i + 1 < len(args):
                found.append(args[i + 1])
    elif name in ("tar", "bsdtar"):
        for i, a in enumerate(args):
            if a in ("-C", "--directory") and i + 1 < len(args):
                found.append(args[i + 1])
            elif a.startswith("--directory="):
                found.append(a.split("=", 1)[1])
    elif name == "unzip":
        found += [args[i + 1] for i, a in enumerate(args[:-1]) if a == "-d"]
    elif name == "rsync":
        plain = [a for a in args if not a.startswith("-")]
        if len(plain) >= 2 and (":" not in plain[-1] or _is_abs(plain[-1])):      # `host:x` is another machine
            found.append(plain[-1])
    elif name == "find" and any(a in ("-delete", "-exec", "-execdir") for a in args):
        found += [a for a in args[:next((i for i, a in enumerate(args) if a.startswith(("-", "(", "!"))),
                                        len(args))]]
    elif name == "tee":
        found += [a for a in args if not a.startswith("-")]
    elif name in PATH_WRITERS:
        # deleting, creating and changing permissions: every non-option argument is a path the command changes
        # (for chmod, chown, chgrp the first argument is the mode or owner)
        plain, opts_done = [], False
        for a in args:
            if opts_done or a == "-" or not a.startswith("-"):
                plain.append(a)
            elif a == "--":
                opts_done = True
        given = any(a.startswith("--reference") or name == "chmod" and re.match(r"-[rwxXst]", a) for a in args)
        if name in ("chmod", "chown", "chgrp") and plain and not given:      # `chmod -x f`: the mode is not among the paths
            plain = plain[1:]
        found += plain
    elif name == "ln":
        plain = [a for a in args if not a.startswith("-")]
        if len(plain) >= 2:
            found.append(plain[-1])
    elif name == "dd":
        found += [a[3:] for a in args if a.startswith("of=")]
    elif name in ("sed", "gsed", "perl"):
        if not any(a.startswith("--in-place") or re.match(r"-[a-zA-Z]*i", a) for a in args):
            return
        script, skip, files = False, False, []
        for a in args:
            if skip:
                skip = False
            elif a in ("-e", "-f", "--expression", "--file") or (name == "perl" and a in ("-E", "-M")):
                script = skip = True
            elif a.startswith("-") and len(a) > 1:
                script = script or (name == "perl" and "e" in a.lstrip("-").split(".")[0])
            elif not script:
                script = True
            else:
                files.append(a)
        found += files
    elif name in ("cp", "mv", "install"):
        plain, skip, target_dir = [], False, None
        for i, a in enumerate(args):
            if skip:
                skip = False
            elif a in ("-t", "--target-directory"):
                target_dir = args[i + 1] if i + 1 < len(args) else None
                skip = True
            elif a.startswith("--target-directory="):
                target_dir = a.split("=", 1)[1]
            elif a in ("-S", "--suffix", "-m", "-o", "-g", "--mode", "--owner", "--group"):
                skip = True
            elif not a.startswith("-") or a == "-":
                plain.append(a)
        if target_dir:
            found += [os.path.join(target_dir, os.path.basename(a.rstrip("/"))) for a in plain]
        elif len(plain) >= 2:
            dest = plain[-1]
            if dest.endswith("/") or len(plain) > 2:
                found += [os.path.join(dest, os.path.basename(a.rstrip("/"))) for a in plain[:-1]]
            else:
                found.append(dest)


GIT_COMMIT = re.compile(r"\bgit\b(?:\s+-[cC]\s+\S+|\s+--?[\w-]+(?:=\S+)?)*\s+commit\b")
# Commands whose arguments are changed paths (without cp, mv, install: there the target counts).
PATH_WRITERS = ("rm", "rmdir", "unlink", "shred", "touch", "mkdir", "truncate", "chmod", "chown", "chgrp")


# ---------------------------------------------------------------- paths

# Files with secrets: by file name (the whole name, not a fragment: `credentials.ts` is code) or in the home
# credential directories (`~/.ssh/`, `~/.aws/`).
SECRET_NAMES = re.compile(
    r"\.env(\.[\w.-]+)?|id_(rsa|dsa|ecdsa|ed25519)|credentials(\.json)?|\.npmrc|\.pypirc|\.netrc|\.git-credentials|"
    r"secrets\.(json|env)|.+\.(pem|key|p12|pfx|jks|keystore|tfstate|tfstate\.backup)", re.I)
SECRET_DIRS = re.compile(r"(^|/)(\.ssh|\.aws|\.azure|\.config/gcloud)/|(^|/)(\.kube/config|\.docker/config\.json|"
                         r"\.config/gh/hosts\.yml)$", re.I)
SAFE_ENV = re.compile(r"\.env\.(example|sample|template|dist)$", re.I)


def secret_path(raw: str) -> bool:
    norm = raw.replace("\\", "/").rstrip("/")
    name = norm.rsplit("/", 1)[-1]
    return not SAFE_ENV.search(name) and bool(SECRET_NAMES.fullmatch(name) or SECRET_DIRS.search(norm))
# Security and harness configuration in the repo: changed only with the human's consent.
GUARDRAILS = re.compile(
    r"^(\.git/|\.ck-adlc(/|$)|adlc\.config\.json$|adlc\.lock\.json$|\.claude/settings(\.local)?\.json$|\.claude/hooks(/|$)|"
    r"\.codex/(hooks\.json|config\.toml|rules(/|$))|\.gemini/settings\.json$|\.github/hooks(/|$)|\.github/copilot/settings\.json$|"
    r"\.husky(/|$)|lefthook(-local)?\.ya?ml$|\.pre-commit-config\.yaml$|\.github/CODEOWNERS$|CODEOWNERS$)", re.I)
# Tool settings files in the home directory (hooks, permissions).
HOME_GUARDRAILS = (".claude/settings.json", ".claude/settings.local.json", ".codex/config.toml", ".codex/hooks.json",
                   ".gemini/settings.json", ".copilot/config.json", ".gitconfig", ".ck-adlc/")
# Session records of the tools: the approval of a spec in the conversation (module-paths, ADR-0018) relies on them. Also
# their folders, which a copy, a move or a delete changes as a whole; other files there (agent memory) stay writable.
SESSION_RECORDS = re.compile(r"\.claude/projects(/[^/]+)?|\.claude/projects/.+\.jsonl|"
                             r"\.claude/projects/[^/]+/[^/]*[*?\[{][^/]*|\.codex/sessions(/.*)?")
# Tool directories in the home (agent memory, notes): writing outside the repo is allowed, except settings files.
TOOL_HOMES = (".claude", ".codex", ".gemini", ".copilot")


@dataclass
class Context:
    root: Path | None
    cwd: Path
    bash_level: str = ASK
    paths_level: str = "deny-outside-repo"
    allow: list[str] = field(default_factory=list)
    extends_file: str | None = None
    start: Path | None = None        # user-level hooks: the start folder, where writes are allowed (ADR-0020)


HOME_VAR = re.compile(r"^(?:\$\{?HOME\}?|\$env:(?:HOME|USERPROFILE)|%USERPROFILE%|%HOMEPATH%)(?=/|\\|$)", re.I)


def _abs(p: str, ctx: Context) -> Path:
    p = HOME_VAR.sub(lambda _m: str(Path.home()).replace("\\", "/"), p.strip())
    p = os.path.expanduser(p)
    if os.name != "nt" and re.match(r"^[A-Za-z]:[\\/]", p):
        return Path("/") / f"{p[0].upper()}:" / p[3:].replace("\\", "/")    # a Windows path: certainly not in the repo
    path = Path(p)
    return path if path.is_absolute() else ctx.cwd / path


def _norm(path: Path) -> Path:
    try:
        return path.resolve(strict=False)
    except OSError:
        return Path(os.path.abspath(path))


def _within(child: Path, parent: Path) -> str | None:
    try:
        return child.relative_to(parent).as_posix()
    except ValueError:
        return None


def _home_guardrail(low: str | None) -> bool:
    return low is not None and any((low.startswith(g) or low == g.rstrip("/")) if g.endswith("/") else low == g
                                   for g in HOME_GUARDRAILS)


def check_path(raw: str, ctx: Context, write: bool) -> tuple[str, str] | None:
    """Decision for one path: a read protects only files with secrets; a write also protects security configuration
    and (with `deny-outside-repo`) everything outside the repo, the temp directory and the tool directories."""
    if secret_path(raw):
        return DENY, f"access to a file with secrets ({raw}); use environment variables and *.example files"
    if not write:
        return None
    path = _norm(_abs(raw, ctx))
    home = _norm(Path.home())
    hrel = _within(path, home)
    low = hrel.lower() if hrel is not None else None    # macOS and Windows: letter case does not distinguish files
    if low is not None and SESSION_RECORDS.fullmatch(low):
        return ASK, f"changing the session records of the tools (~/{hrel}) requires the human's consent"
    env_dir = os.environ.get("CLAUDE_CONFIG_DIR")       # Claude Code keeps its settings there instead of ~/.claude
    if env_dir and (_within(path, _norm(Path(env_dir))) or "").lower() in (".", "settings.json", "settings.local.json"):
        return ASK, f"changing tool settings ({raw}) requires the human's consent"
    rel = _within(path, _norm(ctx.root)) if ctx.root else None
    if rel is not None and not (ctx.start and _home_guardrail(low)):
        if rel == "" or rel == ".":
            return None
        if GUARDRAILS.search(rel) or (ctx.extends_file and rel.lower() == ctx.extends_file.lower()):
            return ASK, f"changing the security or harness configuration ({rel}) requires the human's consent"
        return None
    if _home_guardrail(low):
        return ASK, f"changing tool or git settings in the home directory (~/{hrel}) requires the human's consent"
    if ctx.paths_level == "allow" or (ctx.start and _within(path, _norm(ctx.start)) is not None):
        return None
    if _within(path, _norm(Path(tempfile.gettempdir()))) is not None:
        return None
    if hrel is not None and hrel.split("/")[0] in TOOL_HOMES:
        return None
    where = "outside the repository" if ctx.root else "without a repository"
    return DENY, f"write {where} ({raw}); safety.guards.paths = deny-outside-repo"


def check_content(raw: str, text: str, ctx: Context) -> tuple[str, str] | None:
    path = _norm(_abs(raw, ctx))
    rel = (_within(path, _norm(ctx.root)) if ctx.root else None) or raw.replace("\\", "/")
    found = secrets.scan_text(rel, text, ctx.allow)
    if found:
        return DENY, ("the content to write contains a secret: " + "; ".join(f.text() for f in found[:3])
                      + ". Read the value from an environment variable; false positive: add the fingerprint to "
                      "safety.secretAllow")
    return None


# Only reading the hooks directory (`git config --get core.hooksPath`, `git config core.hooksPath` without a value)
# changes nothing, so the hooksPath rule does not apply. Writing, `--unset` and `-c` still fall under it.
GIT_CONFIG_READ = re.compile(
    r"\bgit\s+config\s+(?:(?:--(?:local|global|system|worktree|show-origin|show-scope|null|includes|no-includes)"
    r"|-z)\s+)*(?:--get(?:-all|-regexp)?\s+|get\s+(?:--all\s+|--regexp\s+)*)?[\w.-]*hooksPath\s*(?=$|[;&|)])",
    re.I)


# `ck` commands that change the harness or its settings: the same change as writing `adlc.config.json`
# or `.ck-adlc/`, so always a question to the human (without a human a refusal), whatever safety.guards.bash says.
# Reads (`info`, `init`, `module list|available|check`, `config` without set) and `--dry-run` pass.
CK_CHANGE = re.compile(
    r"(?:--?[\w-]+[\s,]+)*(install|update|uninstall|module[\s,]+(?:add|remove|update)|config[\s,]+(?:set|unset)|"
    r"hooks[\s,]+(?:--?[\w-]+[\s,]+)*(?:on|off))\b(.*)", re.I | re.S)
# Code of an interpreter that starts a program; backticks do so in perl and ruby.
STARTS = re.compile(r"\b(?:system|popen|Popen|run|call|check_call|check_output|exec\w*|spawn\w*|posix_spawn\w*|fork)"
                    r"\s*[('\"]|\b(?:subprocess|child_process)\b|\bos\s+import\b|%x|\bqx\b")
CK_WORD = re.compile(r"\bck(?:\.exe)?[\s,]+")
CODE_RUNNER = re.compile(r"py(?:thon[\d.]*)?|node|perl|ruby")


def _ck_call(words: list[str], i: int) -> str | None:
    """The change of the harness that the command at `words[i]` makes, or None."""
    name, args = base_name(words[i]), words[i + 1:]
    texts = []
    if name == "ck":
        texts = [" ".join(args)]
        if any(base_name(w) == "xargs" for w in words[:i]) \
                and re.fullmatch(r"(?:hooks|module|config)?(?: ?\{\})?", texts[0]):
            return f"ck {texts[0]} …"                     # the rest comes from the standard input
    elif CODE_RUNNER.fullmatch(name):
        at = next((k for k in range(len(args) - 1) if args[k:k + 2] == ["-m", "ck"]), None)
        if at is not None:
            texts = [" ".join(args[at + 2:])]
        else:
            return next(filter(None, (_ck_in_code(name, args[k + 1]) for k, a in enumerate(args[:-1])
                                      if re.fullmatch(r"-[a-zA-Z]*[ceE]|-p|--eval|--print", a))), None)
    elif name in ("uv", "pip", "pip3", "pipx") and any(re.search(r"\bck-adlc\b", a) for a in args):
        verb = next((a for a in args if a in ("install", "uninstall", "upgrade", "reinstall")), "")
        if verb and (verb != "install" or {"--force", "--reinstall", "--upgrade", "-U"} & set(args)):
            return f"{name} {verb} ck-adlc"
    return _changing(texts)


def _changing(texts: list[str]) -> str | None:
    for text in texts:
        m = CK_CHANGE.match(text)
        if m and "--dry-run" not in m.group(2):
            return "ck " + " ".join(re.split(r"[\s,]+", m.group(1)))
    return None


# A harness lesson sent to ck-adlc with `gh` (ADR-0019): what leaves the project becomes public, so always a question to the
# human, whatever safety.guards.bash says.
_SEP = r"(?:[\\/]|%2F)+"
LESSON_SENT = re.compile(rf"docs{_SEP}ck{_SEP}lessons{_SEP}received", re.I)


def runs_gh(cmd: str) -> bool:
    """Whether `gh` is a command here, not a word in a commit message or an argument of grep."""
    return any(base_name(words[i]) == "gh" for words in commands(cmd) if words for i in runs(words))


def _ck_in_code(name: str, code: str) -> str | None:
    if not STARTS.search(code) and not (name in ("perl", "ruby") and "`" in code):
        return None
    text = dequote(code)
    return _changing([text[m.end():] for m in CK_WORD.finditer(text)])


def ck_change(cmd: str) -> str | None:
    for kind, value in _walked(cmd):
        change = None
        if kind == "words":
            end = next((k for k, a in enumerate(value) if re.fullmatch(r"&?[<>]+[&|]?", a)), len(value))
            words = value[:end - (end < len(value) and value[end - 1] in ("1", "2"))]              # without `2>&1`
            change = next(filter(None, (_ck_call(words, i) for i in (runs(words) if words else []))), None)
        elif kind == "doc":                                       # code for an interpreter: `python3 - <<EOF`
            for words in value[0]:
                for i in runs(words):
                    name = base_name(words[i])
                    if CODE_RUNNER.fullmatch(name) and \
                            next((a for a in words[i + 1:] if a == "-" or not a.startswith("-")), "-") == "-":
                        change = change or _ck_in_code(name, value[1])
        if change:
            return change
    return None


def _links_to_settings(cmd: str, ctx: Context) -> tuple[str, str] | None:
    """A link to the settings of a tool or the harness would let a later write through the other name."""
    for words in commands(cmd):
        i = next((k for k in runs(words) if base_name(words[k]) == "ln"), None)
        plain = [w for w in words[i + 1:] if not w.startswith("-")] if i is not None else []
        for source in plain[:-1] or plain:
            bare = source.rstrip("/\\")
            inside = HARNESS_IN.get(base_name(bare))
            d = check_path(f"{bare}/{inside}" if inside else bare, ctx, write=True)
            if d and d[0] == ASK:
                return d
    return None




# Loading a .env file into the variables of a started program (node --env-file, dotenv run) does not show its content.
ENV_FILE_FLAG = re.compile(r"--env-file(?:=|\s+)\S+|\bdotenv\s+(?:-f|--file)(?:=|\s+)\S+")
ENV_FROM_TEMPLATE = re.compile(r"(cp|copy|Copy-Item)\s+(-\w+\s+)*[\w./-]*\.env\.(example|sample|template|dist)\s+"
                               r"(?!/|~|\.\.)[\w./-]*\.env(\.[\w-]+)?", re.I)
QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")
HEREDOC_SHELL = re.compile(r"\b(ssh|sh|bash|zsh|pwsh|powershell)\b[^\n|;&]*<<")
SHELL_IN_SHELL = re.compile(r"\b(ssh|sh|bash|zsh|eval|pwsh|powershell|cmd)\b", re.I)


def check_bash(cmd: str, ctx: Context) -> tuple[str, str] | None:
    n = normalize(cmd.replace("\r\n", "\n").replace("\\\n", " "))
    variants = tuple(ENV_FILE_FLAG.sub("--env-file=ENVFILE", GIT_CONFIG_READ.sub("git config-read", v))
                     for v in (cmd, n, normalize(dequote(cmd.replace("\r\n", "\n").replace("\\\n", " ")))))
    # Risky patterns do not look inside strings (commit message, PR title), unless the string is a command
    # for another shell (bash -c "…", eval).
    risky_variants = tuple(QUOTED.sub("''", v) for v in variants[:2])
    if SHELL_IN_SHELL.search(cmd):
        risky_variants += variants[2:]
    # Text written with a heredoc is content, not a command, unless a shell reads it (`bash <<EOF`).
    shell = cmd if HEREDOC_SHELL.search(cmd) else _shell_text(cmd)
    shell_variants = [QUOTED.sub("''", normalize(shell))]
    if SHELL_IN_SHELL.search(shell):
        shell_variants.append(normalize(dequote(shell)))
    # The commands as the shell reads them, also in a substitution or after a comment with an apostrophe.
    read = normalize("\n".join(QUOTED.sub("''", value) for kind, value in _walked(cmd) if kind == "script"))
    risky_variants += (read,)
    shell_variants.append(read)
    # Only the texts for the patterns: a repeated option of another program (`cp rm -S -S /etc/x`) can be a value.
    variants, risky_variants, shell_variants = (list(map(destructive.shorten, v))
                                                for v in (variants, risky_variants, shell_variants))
    for rx, reason in _DANGEROUS:
        if any(rx.search(v) for v in variants):
            return DENY, f"{reason}. If it is necessary, the human should run it"
    text = _powershell_text(cmd)
    refused, elevated = powershell.check(text, secret_path)
    if refused:
        return DENY, f"{refused}. If it is necessary, the human should run it"
    if any(destructive.everything(v) for v in shell_variants):
        return DENY, "find with deletion on the whole directory. If it is necessary, the human should run it"
    if ENV_FROM_TEMPLATE.fullmatch(cmd.strip()):
        return None                      # cp .env.example .env: a file from a template, without any secret
    worst = None
    targets = write_targets(cmd)
    if ctx.start and ctx.root:
        from ck import userhooks
        targets = [userhooks.absolute(t, ctx.cwd, ctx.root) for t in targets]
    for target in targets:
        d = check_path(target, ctx, write=True)
        if d and (worst is None or _RANK[d[0]] > _RANK[worst[0]]):
            worst = d
    worst = worst or _links_to_settings(cmd, ctx)
    if worst and worst[0] == DENY:
        return worst
    if ctx.root and ctx.root != ctx.start and GIT_COMMIT.search(n):
        # Secret scan before a commit here too: Gemini CLI turns off git hooks (core.hooksPath=""),
        # so pre-commit will not run for commits made by the agent. We scan what will go into the commit:
        # the index; with -a also changes in tracked files; with `git add` in the same command also new files.
        scope = "all" if re.search(r"\bgit\s+add\b", n) else \
            "tracked" if re.search(r"\bcommit\b[^;&|]*\s(-[a-zA-Z]*a[a-zA-Z]*|--all)\b", n) else "index"
        try:
            found = secrets.scan_commit_candidates(ctx.root, ctx.allow, scope)
        except (OSError, RuntimeError):
            found = []
        if found:
            return DENY, ("the commit would contain a secret: " + "; ".join(f.text() for f in found[:3]) + ". "
                          + " ".join(secrets.advice(found)))
    change = ck_change(cmd)
    if change:
        return ASK, (f"`{change}` changes the harness or its settings: it requires the human's consent "
                     "(preview without changes: --dry-run)")
    hits = [reason for rx, reason in _RISKY if any(rx.search(v) for v in risky_variants)]
    if any(base_name(words[i]) in ("sudo", "doas") for words in commands(cmd) for i in runs(words)):
        hits.append("sudo")                                       # also on a new line, after `then` or `{`
    hits += elevated
    hits += destructive.check(cmd, shell_variants, [_norm(_abs(t, ctx)) for t in targets],
                              _norm(ctx.root) if ctx.root else None, ctx.cwd)
    sends = runs_gh(cmd) and any(LESSON_SENT.search(v) for v in variants)
    if sends:
        hits.insert(0, "sending a lesson about the harness out of this project (gh, docs/ck/lessons/received/)")
    if hits and (sends or ctx.bash_level != ALLOW):
        reason = "; ".join(dict.fromkeys(hits))
        if ctx.bash_level == DENY:
            return DENY, f"{reason}: safety.guards.bash = deny; the human should run it"
        return ASK, f"requires your consent: {reason}"
    return worst


# ---------------------------------------------------------------- tool input

BASH_TOOLS = {"bash", "run_shell_command", "powershell", "shell", "local_shell", "exec_command"}
WRITE_TOOLS = {"write", "edit", "multiedit", "notebookedit", "write_file", "replace", "create", "edit_file",
               "str_replace_editor", "str_replace_based_edit_tool", "apply_patch"}
READ_TOOLS = {"read", "view", "read_file", "read_many_files", "grep", "glob", "search_file_content", "grep_search", "notebookread"}
PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$")


@dataclass
class Event:
    host: str
    tool: str
    kind: str                   # bash, write, read, other
    command: str = ""
    paths: list[str] = field(default_factory=list)
    contents: list[tuple[str, str]] = field(default_factory=list)
    cwd: str | None = None


def parse_patch(text: str) -> tuple[list[str], list[tuple[str, str]]]:
    paths, added, cur = [], {}, None
    for line in text.splitlines():
        m = PATCH_FILE.match(line)
        if m:
            cur = m.group(1) or m.group(2)
            paths.append(cur)
            added.setdefault(cur, [])
        elif cur and line.startswith("+") and not line.startswith("+++"):
            added[cur].append(line[1:])
    return paths, [(p, "\n".join(lines)) for p, lines in added.items() if lines]


def parse_event(data: dict, host: str | None = None) -> Event:
    if not isinstance(data, dict):
        raise ValueError("hook input: expected a JSON object")
    if "toolName" in data:
        host = host or "copilot"
        tool, ti = data.get("toolName"), data.get("toolArgs")
    else:
        if not host:
            host = "gemini" if data.get("hook_event_name") == "BeforeTool" else "codex" if "turn_id" in data else "claude"
        tool, ti = data.get("tool_name"), data.get("tool_input")
    if isinstance(ti, str):
        try:
            ti = json.loads(ti)
        except ValueError:
            ti = {"command": ti}
    ti = ti if isinstance(ti, dict) else {}
    tool = str(tool or "")
    name = tool.lower()
    ev = Event(host, tool, "other", cwd=data.get("cwd") if isinstance(data.get("cwd"), str) else None)
    if name in BASH_TOOLS:
        ev.kind = "bash"
        ev.command = str(ti.get("command") or ti.get("cmd") or "")
        if isinstance(ti.get("command"), list):
            ev.command = " ".join(map(str, ti["command"]))
        return ev
    if name == "apply_patch":
        ev.kind = "write"
        text = next((ti[k] for k in ("command", "input", "patch") if isinstance(ti.get(k), str)), "")
        ev.paths, ev.contents = parse_patch(text)
        return ev
    for key in ("file_path", "notebook_path", "path", "absolute_path", "file", "dir_path"):
        if isinstance(ti.get(key), str) and ti[key]:
            ev.paths.append(ti[key])
    for key in ("paths", "file_paths"):
        if isinstance(ti.get(key), list):
            ev.paths += [p for p in ti[key] if isinstance(p, str)]
    if name in WRITE_TOOLS:
        ev.kind = "write"
        target = ev.paths[0] if ev.paths else ""
        for key in ("content", "new_string", "file_text", "new_str", "new_source", "text"):
            if isinstance(ti.get(key), str):
                ev.contents.append((target, ti[key]))
        for e in ti.get("edits") if isinstance(ti.get("edits"), list) else []:
            if isinstance(e, dict) and isinstance(e.get("new_string"), str):
                ev.contents.append((target, e["new_string"]))
    elif name in READ_TOOLS:
        ev.kind = "read"
        for key in ("glob", "pattern", "include", "include_pattern"):
            if isinstance(ti.get(key), str) and ti[key] and (name in ("glob",) or key != "pattern"):
                ev.paths.append(ti[key])
    return ev


def context_for(ev: Event) -> Context:
    cwd = Path(ev.cwd) if ev.cwd else Path.cwd()
    env_root = next((os.environ[k] for k in ("CLAUDE_PROJECT_DIR", "GEMINI_PROJECT_DIR", "COPILOT_PROJECT_DIR")
                     if os.environ.get(k)), None)
    root = repo.git_root(Path(env_root) if env_root else cwd)
    return with_settings(Context(root, cwd), root)


def with_settings(ctx: Context, root: Path | None) -> Context:
    try:
        r = config.load(root)
        ctx.allow = list(r.value("safety.secretAllow") or [])
        org = r.org or {}
        ctx.extends_file = org.get("path")
        if any(i.kind == "org" for i in r.issues):
            # The organization's policy cannot be loaded: we do not know what it enforces, so we loosen nothing.
            ctx.bash_level = DENY
        else:
            ctx.bash_level = r.value("safety.guards.bash")
            ctx.paths_level = r.value("safety.guards.paths")
    except Exception:
        ctx.bash_level = DENY   # damaged settings: risky commands refused, paths deny-outside-repo
    return ctx


def decide_user(ev: Event, which: str, deadline: float | None = None, session: str = "") -> tuple[str, str] | None:
    """The hook at the user level (`--user`, ADR-0020), for a session above several repos: the general checks for the start
    folder, then all checks for every repo the event concerns, each with its settings; the strictest answer wins.
    None: the hook is silent in this session."""
    from ck import userhooks

    cwd = Path(ev.cwd) if ev.cwd else Path.cwd()
    here = userhooks.active(cwd, deadline, session)
    if here is None:
        return None
    start, known = here
    files = write_targets(ev.command) if ev.kind == "bash" else ev.paths
    repos = userhooks.event_repos(ev.kind, ev.command, files, cwd, known)
    each = [with_settings(Context(r, cwd, start=start), userhooks.settings_root(r)) for r in repos]
    strict = each or [with_settings(Context(r, cwd), userhooks.settings_root(r)) for r in known]
    general = Context(start, cwd, start=start,
                      bash_level=max((c.bash_level for c in strict), key=lambda x: _RANK.get(x, _RANK[DENY])),
                      paths_level="allow" if all(c.paths_level == "allow" for c in strict) else "deny-outside-repo",
                      allow=[a for a in strict[0].allow if all(a in c.allow for c in strict)])
    found = [decide(replace(ev, contents=[]) if each else ev, general, which)]
    for ctx in each:
        if userhooks.expired(deadline):
            return DENY, "the checks took too long; try again"
        found.append(decide(ev, ctx, which))
    return max(found, key=lambda d: _RANK[d[0]])


def decide(ev: Event, ctx: Context, which: str) -> tuple[str, str]:
    """`which`: bash or paths (which hook was called). Returns (decision, reason)."""
    found: list[tuple[str, str]] = []
    if ev.kind == "bash" and which in ("bash", "any"):
        d = check_bash(ev.command, ctx)
        if d:
            found.append(d)
    if ev.kind in ("write", "read") and which in ("paths", "any"):
        for p in ev.paths:
            d = check_path(p, ctx, write=ev.kind == "write")
            if d:
                found.append(d)
        for p, text in ev.contents:
            d = check_content(p, text, ctx)
            if d:
                found.append(d)
    if not found:
        return ALLOW, ""
    return max(found, key=lambda d: _RANK[d[0]])


def headless(flag: bool) -> bool:
    ci = os.environ.get("CI", "").strip().lower()
    return flag or os.environ.get("CK_GUARD_HEADLESS") == "1" or ci not in ("", "0", "false", "no")


def respond(host: str, decision: str, reason: str, no_human: bool) -> tuple[int, str, str]:
    """(code, stdout, stderr) in the tool's format."""
    if decision == ASK and no_human:
        decision, reason = DENY, f"{reason} (no human to approve, so refused)"
    if decision == ASK and host == "codex":              # Codex reports `ask` as unsupported and runs the command
        decision, reason = DENY, (f"{reason} (Codex cannot ask the human, so refused. A yes in the conversation does not change this and "
                                  "another form of the command is no way out: give the human the exact command or change to make themself)")
    msg = f"ck guard: {reason}"
    if decision == DENY:
        return 2, "", msg + "\n"
    if decision == ASK:
        if host == "gemini":
            out = {"decision": "ask", "systemMessage": msg}
        elif host == "copilot":
            out = {"permissionDecision": "ask", "permissionDecisionReason": msg}
        else:
            out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                          "permissionDecisionReason": msg}}
        return 0, json.dumps(out, ensure_ascii=False) + "\n", ""
    return 0, "", ""


def run_hook(which: str, raw: str, host: str | None, no_human: bool, user: bool = False
             ) -> tuple[int, str, str]:
    """The whole hook run; every error is a refusal (code 2). `user`: the hook at the user level (`--user`)."""
    from ck import userhooks

    try:
        data = json.loads(raw) if raw.strip() else None
        if data is None:
            return 2, "", "ck guard: empty hook input; refused\n"
        ev = parse_event(data, host)
        if user:
            got = decide_user(ev, which, time.monotonic() + userhooks.BUDGET["guard"], str(data.get("session_id") or ""))
            if got is None:
                return 0, "", ""
        else:
            got = decide(ev, context_for(ev), which)
        userhooks.saw("guard-shell" if which == "bash" else "guard-files", data, ev.host, user)
        decision, reason = got
        return respond(ev.host, decision, reason, headless(no_human))
    except Exception as e:      # noqa: BLE001 - the guard fails closed
        return 2, "", f"ck guard: guard error ({type(e).__name__}: {e}); refused for safety\n"


TOO_LONG = "ck: the check before the tool took too long; refused for safety\n"
SECONDS = 8                 # the tools wait 10 s for the guard in a repo and then let everything through
CHECK = """import faulthandler, json, sys
folder, which, host, no_human, user, seconds = sys.argv[1:]
faulthandler.dump_traceback_later(float(seconds), exit=True)
sys.path.insert(0, folder)
import ck
sys.path.pop(0)
from ck import guard
raw = sys.stdin.buffer.read().decode("utf-8", "replace")
print(json.dumps(guard.run_hook(which, raw, host or None, no_human == "1", user == "1")))
"""


def answer_in_time(seconds: float) -> None:
    """Refuses when the hook does not finish in time: the tool lets everything through after its own limit.
    It cannot interrupt one running pattern (`re` does not let other threads run): see `run_apart`."""
    def refuse() -> None:
        sys.stderr.write(TOO_LONG)
        sys.stderr.flush()
        os._exit(2)
    timer = threading.Timer(seconds, refuse)
    timer.daemon = True
    timer.start()


def run_apart(which: str, raw: bytes, host: str | None, no_human: bool, user: bool, seconds: float
              ) -> tuple[int, str, str]:
    """`run_hook` in a process that can be stopped: the time of some patterns grows with the square of the text, so a
    padded command, or a short one that names a big file, would outlast the limit of the tool. `-I`: no module is
    loaded from the repo (`json.py`); it also drops PYTHONUTF8, so the mode is passed on. `faulthandler` ends the process also when nobody waits for it any more."""
    args = [str(Path(__file__).resolve().parents[1]), which, host or "", str(int(no_human)), str(int(user)),
            str(max(seconds, 0) + 1)]
    try:
        r = subprocess.run([sys.executable, "-I", "-X", f"utf8={sys.flags.utf8_mode}", "-c", CHECK, *args], input=raw,
                           capture_output=True, timeout=seconds)
        code, out, err = json.loads(r.stdout)
        return int(code), str(out), str(err)
    except subprocess.TimeoutExpired:
        return 2, "", TOO_LONG
    except Exception as e:      # noqa: BLE001 - the guard fails closed
        return 2, "", f"ck guard: guard error ({type(e).__name__}: {e}); refused for safety\n"


def main_hook(which: str, host: str | None, no_human: bool, user: bool = False) -> int:
    if sys.stdin is None or sys.stdin.isatty():
        sys.stderr.write("ck guard: no hook input on stdin (this command is called by tool hooks); refused\n")
        return 2
    from ck import userhooks
    seconds = userhooks.BUDGET["guard"] + 1 if user else SECONDS
    answer_in_time(seconds)
    code, out, err = run_apart(which, sys.stdin.buffer.read(), host, no_human, user, seconds - 1)
    if out:
        sys.stdout.write(out)
        sys.stdout.flush()
    if err:
        sys.stderr.write(err)
        sys.stderr.flush()
    return code
