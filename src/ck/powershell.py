"""Commands of PowerShell and cmd for the guard (docs/security.md, section 2).

A small reader of its own: there a backslash separates folders, a backtick escapes, and a command also starts in a block
(`try { … }`). It judges the name of a command and its arguments, not a word anywhere in the text: `git checkout -b new-service`
and `grep del -r .` are ordinary commands. A variable, a function or an alias of the user can hide a command; it is no sandbox."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

REMOVE = {"remove-item", "ri", "rd", "rmdir", "del", "erase"}
CHANGE = {"clear-content", "clc", "new-item", "ni", "rename-item", "rni", "ren", "move-item", "mi", "move"}
WRITE = {"set-content", "sc", "add-content", "ac", "out-file", "tee-object"}
COPY = {"copy-item", "cpi", "copy"}
MOVE = {"move-item", "mi", "move"}
RENAME = {"rename-item", "rni", "ren"}
LIST = {"get-childitem", "gci", "dir", "ls", "get-item", "gi"}
SEARCH = {"select-string", "sls"}
GO = {"set-location", "sl", "cd", "chdir", "push-location", "pushd"}
START = {"start-process", "saps", "start"}
SHELLS = {"powershell", "pwsh"}
RISKY = {"set-executionpolicy": "changing which PowerShell scripts may run",
         "register-scheduledtask": "persistence: a Windows task", "new-service": "persistence: a Windows service"}

TOKEN = re.compile(r"""(?P<space>[ \t\r]+)|(?P<join>`\r?\n)|(?P<to>(?:\d|\*)?(?:>>?|<)(?:&\d)?)|(?P<end>\|\||&&|[;\n|&(){}])|"""
                   r"""(?P<word>(?:@'\r?\n.*?\n'@|@"\r?\n.*?\n"@|'(?:''|[^'])*'|"(?:`.|""|[^"`])*"|`.|[^\s'"`;|&(){}<>]|['"`])+)""", re.S)
PART = re.compile(r"""@(?P<here>['"])\r?\n(?P<text>.*?)\n(?P=here)@|'((?:''|[^'])*)'|"((?:`.|""|[^"`])*)"|`(.)|([^'"`]+|['"`])""", re.S)
KEYWORDS = {"try", "finally", "else", "do", "return", "begin", "process", "end", ".", "throw", "exit"}
ASSIGNED = re.compile(r"\$[\w:.]+(?:[+*/-]?=(.*))?", re.S)

VALUED = ("path", "literalpath", "pspath", "filepath", "destination", "pattern", "value", "encoding", "filter", "include", "exclude",
          "itemtype", "name", "newname", "delimiter", "width", "inputobject", "stream", "context", "credential", "verb",
          "argumentlist", "depth", "attributes", "variable", "totalcount", "tail", "erroraction", "errorvariable", "warningaction",
          "warningvariable", "informationaction", "outvariable", "outbuffer", "pipelinevariable")
SHORT = {"ea": "erroraction", "ev": "errorvariable", "wa": "warningaction", "wv": "warningvariable", "infa": "informationaction",
         "ov": "outvariable", "ob": "outbuffer", "pv": "pipelinevariable"}
FILTERS = {"filter", "include", "exclude"}
SHELL_VALUED = re.compile(r"-(?:ex\w*|ep|v\w*|w\w*|o\w*|in\w*|config\w*|ps\w*)", re.I)
WHOLE = re.compile(r"(?:[A-Za-z]:|\$env:(?:SystemDrive|HOME|USERPROFILE)|\$\{?(?:HOME|PWD)\}?|%(?:SystemDrive|USERPROFILE)%|~|\.\.?|(?=[\\/*]))"
                   r"[\\/]*\*?", re.I)
ANCHORED = re.compile(r"[\\/~$%]|[A-Za-z]:")
HERE = re.compile(r"\.?[\\/]?\*|\.[\\/]?")
GIT = re.compile(r"(?:\.[\\/])?\.git[\\/]*", re.I)
ENV = re.compile(r"env:[\\/]*\*?", re.I)
ENCODED = re.compile(r"[A-Za-z0-9+/=]{8,}")


@dataclass
class Call:
    name: str
    args: list[str]
    before: Call | None = None                                    # the command whose output it reads
    named: dict[str, str] = field(default_factory=dict)
    flags: set[str] = field(default_factory=set)
    plain: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        words = iter(self.args)
        for a in words:
            m = re.fullmatch(r"-([A-Za-z]+)(?::(.*))?", a, re.S)
            if not m:
                (self.flags.add(a.lower()) if re.fullmatch(r"/[A-Za-z?]", a) else self.plain.append(a))
                continue
            key = m[1].lower()
            full = None if key == "file" else SHORT.get(key) or next((v for v in VALUED if v.startswith(key)), None)
            if full:
                self.named[full] = m[2] if m[2] else next(words, "")
            else:
                self.flags.add(key)

    def has(self, option: str, least: int) -> bool:
        return any(len(f) >= least and option.startswith(f) for f in self.flags)

    @property
    def recursive(self) -> bool:
        return self.has("recurse", 1) or "/s" in self.flags

    @property
    def paths(self) -> list[str]:
        found = [self.named[k] for k in ("path", "literalpath", "pspath", "filepath") if k in self.named] or self.plain
        return [p for f in found for p in f.split(",") if p]


def _plain(word: str) -> str:
    def text(m: re.Match) -> str:
        if m["here"]:
            return m["text"]
        single, double = m[3], m[4]
        if single is not None:
            return single.replace("''", "'")
        return re.sub(r"`(.)|\"(\")", r"\1\2", double, flags=re.S) if double is not None else m[5] or m[6] or ""
    return PART.sub(text, word)


def calls(text: str, depth: int = 0) -> list[Call]:
    """The commands in the order of the text, also in blocks and in `powershell -Command …` or `cmd /c …`."""
    out: list[Call] = []
    words: list[str] = []
    before, skip = None, False

    def close(end: str) -> Call | None:
        nonlocal words, before
        while words:
            m = ASSIGNED.fullmatch(words[0])
            if words[0].lower() in KEYWORDS:
                words = words[1:]
            elif m and m[1]:
                words = [m[1], *words[1:]]
            elif m and (m[1] == "" or words[1:2] and re.fullmatch(r"[+*/-]?=", words[1])):
                words = words[1 if m[1] == "" else 2:]
            else:
                break
        call = None
        if words:
            name = re.split(r"[/\\]", words[0])[-1].lower().removesuffix(".exe")
            call = Call(name, words[1:], before)
            out.append(call)
            inner = _inner(call) if depth < 4 else None
            out.extend(calls(inner, depth + 1) if inner else [])
        words = []
        return call if end == "|" else None

    for m in TOKEN.finditer(text):
        if m["end"]:
            before, skip = close(m["end"]), False
        elif m["to"]:
            skip = "&" not in m["to"]                             # the file of a redirection is no argument
        elif m["word"]:
            if skip:
                skip = False
            else:
                words.append(_plain(m["word"]))
    close("")
    return out


def _inner(call: Call) -> str | None:
    if call.name == "cmd":
        at = next((i for i, a in enumerate(call.args) if a.lower() in ("/c", "/k")), None)
        return None if at is None else " ".join(call.args[at + 1:])
    if call.name not in SHELLS:
        return None
    i = 0
    while i < len(call.args):
        low = call.args[i].lower()
        if not low.startswith("-"):
            return " ".join(call.args[i:])                        # Windows PowerShell: the rest is the command
        if low.startswith("-f"):
            return None
        if len(low) > 1 and "-command".startswith(low):
            return " ".join(call.args[i + 1:])
        i += 2 if SHELL_VALUED.fullmatch(low) else 1
    return None


def _encoded(args: list[str]) -> bool:
    for a, value in zip(args, args[1:]):
        low = a.lower()
        if low.startswith(("-f", "-c")):                          # -File, -Command: the rest belongs to the script
            return False
        if (low == "-ec" or len(low) > 1 and "-encodedcommand".startswith(low)) and ENCODED.fullmatch(value):
            return True
    return False


def _removes(call: Call) -> bool:
    return call.name in REMOVE or call.name == "rm" and call.has("force", 2)


def _refused(call: Call, secret: Callable[[str], bool]) -> str | None:
    if _removes(call):
        if any(GIT.fullmatch(p) for p in call.paths):
            return "deleting the repository history (.git)"
        part = FILTERS & set(call.named)                          # `Remove-Item .\\* -Recurse -Include *.pyc`
        if call.recursive and any(WHOLE.fullmatch(p) and not (part and HERE.fullmatch(p)) for p in call.paths):
            return "deleting a drive, the home or the current directory"
    source = call.before
    if source and source.name in LIST and not call.paths and (_removes(call) or call.name == "rm") and (
            call.recursive or source.recursive) and not FILTERS & set(source.named) \
            and all(WHOLE.fullmatch(p) for p in source.paths):
        return "deleting everything in a drive, the home or the current directory"
    if call.name in SHELLS and _encoded(call.args):
        return "an encoded command (hides the real command)"
    if call.name in LIST and any(ENV.fullmatch(p) for p in call.paths):
        return "printing all environment variables (they may contain secrets)"
    if call.name in SEARCH:
        files = call.paths if call.paths != call.plain or "pattern" in call.named else call.plain[1:]
        if any(secret(p) for f in files for p in f.split(",")):
            return "reading a file with secrets"
    if call.name in COPY and any(secret(p) for p in _sources(call)):
        return "copying a file with secrets"
    return None


def _sources(call: Call) -> list[str]:
    if {"path", "literalpath"} & set(call.named):
        return call.paths
    return call.plain if "destination" in call.named else call.plain[:-1] or call.plain


def _targets(call: Call) -> list[str]:
    """The files the command writes, removes or renames."""
    if call.name in WRITE:
        return [] if call.name == "ac" and "-f" in call.args else call.paths[:1] if call.paths == call.plain else call.paths
    if call.name in COPY | MOVE:
        return [call.named["destination"]] if "destination" in call.named else call.plain[-1:] if len(call.plain) > 1 else []
    if call.name in RENAME:
        return call.paths[:1] if call.paths == call.plain else call.paths
    if call.name == "rmdir":                                      # also a program of bash: the guard reads it there
        return []
    return call.paths if _removes(call) or call.name in CHANGE else []


def targets(cmd: str) -> list[tuple[str, str]]:
    """The name of a command and a file it changes, "moved" for one that only leaves its place; it follows a `cd` before it."""
    out, base = [], ""
    for call in calls(cmd):
        if call.name in GO and call.paths:
            base = call.paths[0] if ANCHORED.match(call.paths[0]) else f"{base}{call.paths[0]}"
            base = base.replace("\\", "/").rstrip("/") + "/"
            base = "" if base == "-/" or base.endswith("/-/") else base
        elif call.name in ("pop-location", "popd"):
            base = ""
        found = [(call.name, t) for t in _targets(call)] + [("moved", t) for t in _sources(call) if call.name in MOVE]
        out += [(name, t if ANCHORED.match(t) else base + t) for name, t in found]
    return [(name, t.replace("\\", "/")) for name, t in out]


def check(cmd: str, secret: Callable[[str], bool]) -> tuple[str | None, list[str]]:
    """The reason to refuse whatever the settings say, and the reasons to ask (by `safety.guards.bash`)."""
    asks = []
    for call in calls(cmd):
        why = _refused(call, secret)
        if why:
            return why, []
        if call.name in START and call.named.get("verb", "").lower() == "runas":
            asks.append("running as the administrator")
        elif call.name in RISKY:
            asks.append(RISKY[call.name])
    return None, asks
