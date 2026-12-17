"""Odczyt formatów spoza biblioteki standardowej 3.10 (ADR-0005): frontmatter YAML i TOML.

Jedyny moduł, który importuje `ck._vendor`. YAML tylko przez `safe_load` (bez tworzenia obiektów Pythona).
"""

from __future__ import annotations

import sys
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib as _toml
else:  # pragma: no cover - zależne od wersji Pythona
    from ck._vendor import tomli as _toml

from ck._vendor import yaml as _yaml

__all__ = ["FormatError", "load_yaml", "split_frontmatter", "load_toml"]


class FormatError(ValueError):
    """Błąd składni pliku; komunikat nadaje się do pokazania człowiekowi."""


def load_yaml(text: str) -> Any:
    try:
        return _yaml.safe_load(text)
    except _yaml.YAMLError as e:
        raise FormatError(f"niepoprawny YAML: {e}") from e


def split_frontmatter(text: str) -> tuple[dict, str]:
    """Dzieli dokument Markdown na frontmatter (słownik) i treść.

    Frontmatter to blok YAML między liniami `---` na samym początku pliku. Brak bloku → ({}, cały tekst).
    Frontmatter, który nie jest mapowaniem, to błąd.
    """
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return {}, text
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), None)
    if end is None:
        raise FormatError("frontmatter bez zamykającej linii ---")
    data = load_yaml("\n".join(lines[1:end]))
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise FormatError("frontmatter musi być mapowaniem klucz: wartość")
    return data, "\n".join(lines[end + 1:])


def load_toml(text: str) -> dict:
    try:
        return _toml.loads(text)
    except _toml.TOMLDecodeError as e:
        raise FormatError(f"niepoprawny TOML: {e}") from e
