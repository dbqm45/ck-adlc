"""module-gates: the format of a harness lesson sent to ck-adlc from another project (ADR-0019), used by `lessons.py`.

`make` and `render` write the one file that leaves a project; `parse` reads it in ck-adlc. The reader is strict: a file is
accepted only when it is exactly what `render` writes for the same values and its name matches the content, so nothing else
can come with it. What it reads is the text of a stranger: data, not instructions.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path

FOLDER = "docs/ck/lessons/received"
MODULES = ("module-gates", "module-paths")           # the harness's own modules; another name is a detail of the project
TEXT_CHARS = 500
MAX_BYTES = 4000                                     # three texts of TEXT_CHARS and the other fields
NAME = re.compile(r"[a-z0-9-]{1,80}")
MARKER = re.compile(r"ck-(adlc|project):(begin|end)|<!--|-->", re.I)
FIELDS = ("Gate", "Source", "Tasks", "Versions", "What", "Change", "Status", "Result")
HTML = re.compile(r"<[a-z!?/]", re.I)
VERSION = r"\d{1,5}\.\d{1,5}\.\d{1,5}"
FORM = {"gate": re.compile(rf"(?:{'|'.join(MODULES)}):[a-z][a-z0-9-]{{0,29}}"),
        "source": re.compile(r"gate|review"),
        "tasks": re.compile(r"[1-9][0-9]{0,5}"),
        "versions": re.compile(rf"ck {VERSION}, (?:{'|'.join(MODULES)}) {VERSION}", re.A),
        "status": re.compile(r"open|done")}


class Refused(Exception):
    """The command writes nothing; the message says why."""


def check(name: str, text: str) -> str:
    """The one way of a text to the repo or to a pull request: one line, no probable secret, no ck block markers."""
    from ck import secrets

    text = text.strip()
    if not text:
        raise Refused(f"{name}: empty")
    if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") for c in text):
        raise Refused(f"{name}: must be one line, without line breaks and control characters")
    if MARKER.search(text):
        raise Refused(f"{name}: must not contain ck block markers or HTML comments")
    if secrets.scan_text("lesson.md", text):
        raise Refused(f"{name}: contains a probable secret")
    return text


def check_public(name: str, text: str) -> str:
    """`check` for a text of a sent lesson: also ASCII, because ck-adlc is in English, without HTML, which could hide a part of
    it on a page, and up to TEXT_CHARS characters."""
    text = check(name, text)
    if not text.isascii():
        raise Refused(f"{name}: write it in English, with ASCII characters only")
    if HTML.search(text):
        raise Refused(f"{name}: must not contain HTML (`<` before a letter or `! ? /`)")
    if len(text) > TEXT_CHARS:
        raise Refused(f"{name}: {len(text)} characters, the limit is {TEXT_CHARS}")
    return text


def fenced(text: str) -> str:
    """The text as a code block of Markdown: mentions, references and links in it do nothing."""
    fence = "`" * max(3, 1 + max(map(len, re.findall("`+", text)), default=0))
    return f"{fence}text\n{text}\n{fence}"


def name_of(lesson: dict) -> str:
    """The name of the file and of the branch. The hash is made only from what is sent, so no path can be guessed from it."""
    sent = "\n".join(lesson[k] for k in ("gate", "what", "change"))
    return f"{lesson['gate'].replace(':', '-')}-{hashlib.sha256(sent.encode('utf-8')).hexdigest()[:8]}"


def path_of(name: str) -> str:
    return f"{FOLDER}/{name}.md"


def make(lesson: dict) -> dict:
    """The lesson with every field checked; Result is there exactly when the lesson is done."""
    out = {k: str(lesson.get(k) or "") for k in ("gate", "source", "tasks", "versions", "status")}
    for key, value in out.items():
        if not FORM[key].fullmatch(value):
            raise Refused(f"{key}: {value[:60]!r} is not a value of a sent lesson")
    if out["gate"].split(":")[0] != out["versions"].split(", ")[1].split(" ")[0]:
        raise Refused("versions: not the module of the gate")
    if (out["status"] == "done") != bool(lesson.get("result")):
        raise Refused("result: only a lesson that is done has one")
    for key in ("what", "change", *(["result"] if out["status"] == "done" else [])):
        out[key] = check_public(key, str(lesson.get(key) or ""))
    return out


def render(lesson: dict) -> str:
    lesson = make(lesson)
    rows = [(f, lesson[f.lower()]) for f in FIELDS if f.lower() in lesson]
    return "\n".join([f"# Lesson from a project: {name_of(lesson)}", "",
                      *(f"- {f}: " + (f"`{v}`" if f == "Gate" else v) for f, v in rows)]) + "\n"


def parse(name: str, data: bytes) -> dict | None:
    """The lesson in the file `<name>.md`, or None when the file is damaged."""
    if len(data) > MAX_BYTES:
        return None
    try:
        text = data.decode("ascii").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None
    lesson = {}
    for line in text.split("\n"):
        field, _, value = line.removeprefix("- ").partition(": ")
        if line.startswith("- ") and field in FIELDS:
            lesson[field.lower()] = value.strip("`") if field == "Gate" else value
    try:
        same = render(lesson) == text and name_of(lesson) == name
    except Refused:
        return None
    return make(lesson) if same else None


def read(path: Path) -> dict | None:
    try:
        return None if path.is_symlink() or path.suffix != ".md" else parse(path.stem, path.read_bytes())
    except OSError:                                  # also a folder
        return None


def scan(root: Path) -> tuple[dict[str, dict], list[str]]:
    """({name: lesson}, names of damaged files). Everything in the folder that is not a sent lesson is damaged."""
    try:
        found = sorted((root / FOLDER).iterdir())
    except FileNotFoundError:
        return {}, []
    lessons = {p.stem: read(p) for p in found if p.suffix == ".md"}
    damaged = [p.name for p in found if p.suffix != ".md" or lessons[p.stem] is None]
    return {n: v for n, v in lessons.items() if v}, damaged
