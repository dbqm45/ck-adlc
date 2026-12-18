"""Bloki między znacznikami w plikach, które należą też do człowieka (AGENTS.md, .git/info/exclude).

`put` i `drop` są swoją odwrotnością: po dopisaniu i usunięciu bloku plik jest bajt w bajt taki jak przedtem
(warunek czystego `git status` po `ck uninstall`)."""

from __future__ import annotations

MD_BEGIN, MD_END = "<!-- ck-adlc:begin -->", "<!-- ck-adlc:end -->"
EX_BEGIN, EX_END = "# ck-adlc:begin (zarządzane przez ck, nie edytuj)", "# ck-adlc:end"


class BlockError(ValueError):
    """Znacznik początku bez końca: nie zgadujemy, gdzie blok się kończy, żeby nie skasować treści człowieka."""


def span(text: str, begin: str, end: str) -> tuple[int, int] | None:
    start = text.find(begin)
    if start < 0:
        return None
    stop = text.find(end, start + len(begin))
    if stop < 0:
        raise BlockError(f"znacznik {begin!r} bez {end!r}; popraw plik ręcznie i uruchom ponownie")
    stop += len(end)
    for eol in ("\r\n", "\n"):
        if text.startswith(eol, stop):
            return start, stop + len(eol)
    return start, stop


def make(begin: str, end: str, body: str, eol: str = "\n") -> str:
    """Blok w końcach linii pliku (`eol`), żeby nie mieszać LF i CRLF w jednym pliku."""
    return eol.join([begin, *body.strip("\r\n").splitlines(), end]) + eol


def put(text: str, begin: str, end: str, body: str, eol: str = "\n") -> tuple[str, bool]:
    """Tekst z blokiem (dopisanym na końcu albo podmienionym) i informacja, czy trzeba było dodać brakujący
    znak nowej linii na końcu pliku (żeby `drop` mógł go zdjąć). Tekst poza blokiem zostaje bajt w bajt."""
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
    inner = text[s[0] + len(begin):s[1]].replace("\r\n", "\n")
    return inner[:inner.rfind(end)].strip("\n")
