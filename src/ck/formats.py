"""Reading formats missing from the 3.10 standard library (ADR-0005): YAML frontmatter and TOML.

The only module that imports `ck._vendor`. YAML only through `safe_load` (no Python object creation).
"""

from __future__ import annotations

import sys
from typing import Any

if sys.version_info >= (3, 11):
    import tomllib as _toml
else:  # pragma: no cover - depends on the Python version
    from ck._vendor import tomli as _toml

from ck._vendor import yaml as _yaml

__all__ = ["FormatError", "load_yaml", "split_frontmatter", "load_toml"]


class FormatError(ValueError):
    """File syntax error; the message is fit to show to the human."""


def load_yaml(text: str) -> Any:
    try:
        return _yaml.safe_load(text)
    except _yaml.YAMLError as e:
        raise FormatError(f"invalid YAML: {e}") from e


def split_frontmatter(text: str) -> tuple[dict, str]:
    """Splits a Markdown document into frontmatter (a dict) and body.

    Frontmatter is a YAML block between `---` lines at the very start of the file. No block → ({}, the whole text).
    Frontmatter that is not a mapping is an error.
    """
    text = text.lstrip("\ufeff").replace("\r\n", "\n")
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return {}, text
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), None)
    if end is None:
        raise FormatError("frontmatter without a closing --- line")
    data = load_yaml("\n".join(lines[1:end]))
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise FormatError("frontmatter must be a key: value mapping")
    return data, "\n".join(lines[end + 1:])


def load_toml(text: str) -> dict:
    try:
        return _toml.loads(text)
    except _toml.TOMLDecodeError as e:
        raise FormatError(f"invalid TOML: {e}") from e
