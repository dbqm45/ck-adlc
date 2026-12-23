# Vendored libraries

The core has no runtime dependencies (ADR-0002). Formats that the Python 3.10 standard library cannot read are handled by vendored pure Python copies (ADR-0005). They must not be edited; an update means replacing the whole directory and the entry below.

| Library | Version | License | Source | Purpose | Use |
| --- | --- | --- | --- | --- | --- |
| PyYAML | 6.0.3 | MIT (`yaml/LICENSE`) | copy from `tf` `core/factory/_vendor/yaml` (without the C extension) | frontmatter of `SKILL.md` and agent files | only `yaml.safe_load` through `ck.formats` |
| tomli | 2.2.1 | MIT (`tomli/LICENSE`) | sdist from PyPI, directory `src/tomli` | reading the Codex configuration (`~/.codex/config.toml`) | only on Python < 3.11; from 3.11 `tomllib` from the standard library |

Imports only through `ck.formats`; the rest of the code does not import `ck._vendor` directly.
