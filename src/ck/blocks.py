"""Blocks between markers in files that also belong to the human (AGENTS.md, .git/info/exclude).

`put` and `drop` are inverses: after a block is appended and removed, the file is byte for byte the same as before
(the condition for a clean `git status` after `ck uninstall`)."""

from __future__ import annotations

MD_BEGIN, MD_END = "<!-- ck-adlc:begin -->", "<!-- ck-adlc:end -->"
NOTE = "(managed by ck, do not edit)"
NOTE_OLD = "(zarządzane przez ck, nie edytuj)"      # up to 0.10.0: still recognised, replaced on the next update
EX_BEGIN, EX_END = f"# ck-adlc:begin {NOTE}", "# ck-adlc:end"


class BlockError(ValueError):
    """A begin marker without an end: we do not guess where the block ends, so as not to delete the human's content."""


def _written(text: str, begin: str) -> str:
    """The begin marker as it stands in the file: current, or the one written by an older ck."""
    old = begin.replace(NOTE, NOTE_OLD)
    return old if begin not in text and old in text else begin


def span(text: str, begin: str, end: str) -> tuple[int, int] | None:
    begin = _written(text, begin)
    start = text.find(begin)
    if start < 0:
        return None
    stop = text.find(end, start + len(begin))
    if stop < 0:
        raise BlockError(f"marker {begin!r} without {end!r}; fix the file by hand and run again")
    stop += len(end)
    for eol in ("\r\n", "\n"):
        if text.startswith(eol, stop):
            return start, stop + len(eol)
    return start, stop


def make(begin: str, end: str, body: str, eol: str = "\n") -> str:
    """A block with the file's line endings (`eol`), so as not to mix LF and CRLF in one file."""
    return eol.join([begin, *body.strip("\r\n").splitlines(), end]) + eol


def put(text: str, begin: str, end: str, body: str, eol: str = "\n") -> tuple[str, bool]:
    """Text with the block (appended at the end or replaced) and whether a missing newline had to be added
    at the end of the file (so that `drop` can remove it). Text outside the block stays byte for byte."""
    block = make(begin, end, body, eol)
    s = span(text, begin, end)
    if s:
        return text[:s[0]] + block + text[s[1]:], False
    if not text:
        return block, False
    added_newline = not text.endswith("\n")
    if added_newline:
        text += eol
    return text + eol + block, added_newline


def drop(text: str, begin: str, end: str, added_newline: bool = False, eol: str = "\n") -> str:
    s = span(text, begin, end)
    if not s:
        return text
    before, after = text[:s[0]], text[s[1]:]
    if not after:
        if before.endswith(eol + eol):
            before = before[:-len(eol)]
        if added_newline and before.endswith(eol):
            before = before[:-len(eol)]
        if before == eol:
            before = ""
    return before + after


def body(text: str, begin: str, end: str) -> str | None:
    s = span(text, begin, end)
    if not s:
        return None
    inner = text[s[0] + len(_written(text, begin)):s[1]].replace("\r\n", "\n")
    return inner[:inner.rfind(end)].strip("\n")
