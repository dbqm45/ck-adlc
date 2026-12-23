"""Writing and reading files independently of the system: always UTF-8, line endings preserved, SHA-256 sums."""

from __future__ import annotations

import codecs
import hashlib
import json
import os
import re
import shutil
import stat
import sys
from dataclasses import dataclass
from pathlib import Path


class JsonError(ValueError):
    """A JSON file cannot be read; the message contains the path."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str | None:
    try:
        return sha256(path.read_bytes())
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return None


CONFLICT = re.compile(r"^<{7} .*$[\s\S]*^>{7} ", re.M)


def read_json(path: Path, default=None):
    """Content of a JSON file; `default` when there is no file. A damaged file is a JsonError (we do not guess)."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return default
    except UnicodeDecodeError as e:
        raise JsonError(f"{path}: the file is not in UTF-8 ({e.reason})") from None
    if CONFLICT.search(text):
        raise JsonError(f"{path}: merge conflict in the file (markers <<<<<<< and >>>>>>>); resolve it in git or "
                        f"restore the version from git (git checkout -- {path.name})")
    try:
        return json.loads(text)
    except ValueError as e:
        raise JsonError(f"{path}: invalid JSON ({e})") from None


def dump_json(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_bytes(path: Path, data: bytes) -> None:
    """Atomic write: a temporary file next to it and `os.replace`, so an interrupted write does not leave half a file.
    The temporary file is created with `open`, so it gets permissions according to umask (like a regular write);
    an existing file keeps its own. A symbolic link stays: the write goes to the file it points to."""
    if path.is_symlink():
        path = Path(os.path.realpath(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.ck-tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
        if path.exists():
            _writable(path)
            os.chmod(tmp, stat.S_IMODE(path.stat().st_mode) | stat.S_IWUSR)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def inside(root: Path, path: Path) -> bool:
    """Whether the path stays in the `root` directory after symbolic links are resolved."""
    real, base = os.path.realpath(path), os.path.realpath(root)
    return real == base or real.startswith(base.rstrip(os.sep) + os.sep)


def write_json(path: Path, data) -> None:
    write_bytes(path, dump_json(data))


class TextError(ValueError):
    """A text file is not in UTF-8; we do not guess the encoding, so as not to damage the human's content."""


@dataclass
class Text:
    """File content unchanged (line endings as in the file) and what has to be restored on write."""
    text: str
    bom: bool = False
    eol: str = "\n"           # line ending of the first line: we write our own lines with it
    exists: bool = False

    def encode(self, text: str) -> bytes:
        return (codecs.BOM_UTF8 if self.bom else b"") + text.encode("utf-8")


def read_text(path: Path) -> Text:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return Text("")
    bom = raw.startswith(codecs.BOM_UTF8)
    try:
        text = raw[len(codecs.BOM_UTF8):].decode("utf-8") if bom else raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise TextError(f"{path}: the file is not in UTF-8 ({e.reason} at byte {e.start}); "
                        "save it in UTF-8 and run again") from None
    nl = text.find("\n")
    eol = "\r\n" if nl > 0 and text[nl - 1] == "\r" else "\n"
    return Text(text, bom, eol, True)


def _writable(path: Path) -> None:
    try:
        mode = path.stat().st_mode
        if not mode & stat.S_IWUSR:
            os.chmod(path, mode | stat.S_IWUSR)
    except OSError:
        pass


def remove_tree(path: Path) -> None:
    """Removes a directory, including read-only files (Windows)."""
    def retry(func, p, _exc):
        _writable(Path(p))
        func(p)
    if path.is_dir():
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=retry)
        else:
            shutil.rmtree(path, onerror=retry)


def prune_empty(root: Path, start: Path) -> None:
    """Removes empty directories from `start` upwards, but never `root` itself."""
    root = root.resolve()
    p = start.resolve()
    while p != root and root in p.parents:
        try:
            p.rmdir()
        except OSError:
            return
        p = p.parent
