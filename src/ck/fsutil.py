"""Zapis i odczyt plików niezależnie od systemu: zawsze UTF-8, końce linii zachowane, sumy SHA-256."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import sys
from pathlib import Path


class JsonError(ValueError):
    """Plik JSON nie daje się odczytać; komunikat zawiera ścieżkę."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str | None:
    try:
        return sha256(path.read_bytes())
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return None


def read_json(path: Path, default=None):
    """Zawartość pliku JSON; `default`, gdy pliku nie ma. Uszkodzony plik to JsonError (nie zgadujemy)."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return default
    try:
        return json.loads(text)
    except ValueError as e:
        raise JsonError(f"{path}: niepoprawny JSON ({e})") from None


def dump_json(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _writable(path)
    path.write_bytes(data)


def write_json(path: Path, data) -> None:
    write_bytes(path, dump_json(data))


def read_text(path: Path) -> tuple[str, bool]:
    """Tekst z końcami linii LF i informacja, czy plik miał CRLF (żeby zapisać go tak samo)."""
    raw = path.read_bytes().decode("utf-8-sig") if path.exists() else ""
    return raw.replace("\r\n", "\n"), "\r\n" in raw


def text_bytes(text: str, crlf: bool) -> bytes:
    return (text.replace("\n", "\r\n") if crlf else text).encode("utf-8")


def _writable(path: Path) -> None:
    try:
        mode = path.stat().st_mode
        if not mode & stat.S_IWUSR:
            os.chmod(path, mode | stat.S_IWUSR)
    except OSError:
        pass


def remove_tree(path: Path) -> None:
    """Usuwa katalog także z plikami tylko do odczytu (Windows)."""
    def retry(func, p, _exc):
        _writable(Path(p))
        func(p)
    if path.is_dir():
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=retry)
        else:
            shutil.rmtree(path, onerror=retry)


def prune_empty(root: Path, start: Path) -> None:
    """Usuwa puste katalogi od `start` w górę, ale nigdy samego `root`."""
    root = root.resolve()
    p = start.resolve()
    while p != root and root in p.parents:
        try:
            p.rmdir()
        except OSError:
            return
        p = p.parent
