"""Zapis i odczyt plików niezależnie od systemu: zawsze UTF-8, końce linii zachowane, sumy SHA-256."""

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
    """Plik JSON nie daje się odczytać; komunikat zawiera ścieżkę."""


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha(path: Path) -> str | None:
    try:
        return sha256(path.read_bytes())
    except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
        return None


CONFLICT = re.compile(r"^<{7} .*$[\s\S]*^>{7} ", re.M)


def read_json(path: Path, default=None):
    """Zawartość pliku JSON; `default`, gdy pliku nie ma. Uszkodzony plik to JsonError (nie zgadujemy)."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return default
    except UnicodeDecodeError as e:
        raise JsonError(f"{path}: plik nie jest w UTF-8 ({e.reason})") from None
    if CONFLICT.search(text):
        raise JsonError(f"{path}: konflikt merge'a w pliku (znaczniki <<<<<<< i >>>>>>>); rozwiąż go w gicie albo "
                        f"przywróć wersję z gita (git checkout -- {path.name})")
    try:
        return json.loads(text)
    except ValueError as e:
        raise JsonError(f"{path}: niepoprawny JSON ({e})") from None


def dump_json(data) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_bytes(path: Path, data: bytes) -> None:
    """Zapis atomowy: plik tymczasowy obok i `os.replace`, więc przerwany zapis nie zostawia połowy pliku.
    Plik tymczasowy powstaje przez `open`, więc dostaje uprawnienia według umask (jak zwykły zapis);
    istniejący plik zachowuje swoje. Link symboliczny zostaje: zapis idzie do pliku, na który wskazuje."""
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
    """Czy ścieżka po rozwinięciu linków symbolicznych zostaje w katalogu `root`."""
    real, base = os.path.realpath(path), os.path.realpath(root)
    return real == base or real.startswith(base.rstrip(os.sep) + os.sep)


def write_json(path: Path, data) -> None:
    write_bytes(path, dump_json(data))


class TextError(ValueError):
    """Plik tekstowy nie jest w UTF-8; nie zgadujemy kodowania, żeby nie zepsuć treści człowieka."""


@dataclass
class Text:
    """Treść pliku bez zmian (końce linii jak w pliku) oraz to, co trzeba odtworzyć przy zapisie."""
    text: str
    bom: bool = False
    eol: str = "\n"           # koniec linii pierwszego wiersza: nim piszemy własne wiersze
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
        raise TextError(f"{path}: plik nie jest w UTF-8 ({e.reason} na bajcie {e.start}); "
                        "zapisz go w UTF-8 i uruchom ponownie") from None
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
