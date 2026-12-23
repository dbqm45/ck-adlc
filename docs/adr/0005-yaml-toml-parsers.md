# ADR-0005: YAML and TOML parsers for Python 3.10

Status: accepted, 17 Dec 2026.

## Context

The core has no runtime dependencies (ADR-0002), but it has to read two formats that the Python 3.10 standard library does not support:

- YAML frontmatter in `SKILL.md` and in agent files (name, description, `disable-model-invocation`, nested `metadata`): skill audit and visibility;
- TOML of the Codex user configuration (`~/.codex/config.toml`: project trust, hook approvals) for `ck info`.

Considered: (a) our own small parsers, (b) bundled copies of pure-Python libraries, (c) dependencies from PyPI, (d) Python 3.11+ (`tomllib`).

## Decision

(b): bundled copies in `src/ck/_vendor/`, unedited, with licenses and an entry in `VENDOR.md`:

- **PyYAML 6.0.3** (MIT), the same copy as in `tf`, without the C extension; used only through `safe_load`.
- **tomli 2.2.1** (MIT), pure Python; used only on Python < 3.11, from 3.11 on `tomllib` (the same code in the standard library).

The only place that imports them is `ck.formats` (`split_frontmatter`, `load_yaml`, `load_toml`, `FormatError`).

## Consequences

- Frontmatter of skills written by people and other tools (multi-line descriptions, lists, nesting) is read correctly; our own parser would fail here.
- No dependencies to install and no compilation problems on Windows.
- About 260 KB of third-party code in the repo; an update means replacing the directory (checked by the tests in `tests/test_formats.py`).
- `safe_load` does not create Python objects from YAML (test for `!!python/object`).
- (a) rejected: risk of errors on unusual YAML; (c) rejected: breaks ADR-0002; (d) rejected: R2 (Python 3.10).
