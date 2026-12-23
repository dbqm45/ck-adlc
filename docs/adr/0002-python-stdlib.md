# ADR-0002: Python 3.10+, standard library only

Status: accepted, 17 Dec 2026.

## Context

The `ck-adlc` kit was written in TypeScript, the `tf` factory in Python (standard library). Parts of the core are to come from `tf` through a controlled transfer. The harness must work on Linux, macOS and Windows.

## Decision

The core is in Python 3.10+, with no runtime dependencies. Distribution through `uv tool install` (the `install.sh` / `install.ps1` scripts install `uv`, and `uv` downloads Python). Rust only in selected spots, after a measurement, with prebuilt binaries for the three systems and a fallback version in Python. The TS kit remains a source of requirements and acceptance tests, not of code.

## Consequences

- Moving something from `tf` means copying code with its tests, not rewriting it.
- Formats that the core reads but the 3.10 standard library does not support (YAML frontmatter in `SKILL.md`, TOML of the Codex configuration) require a bundled parser; decided in a separate ADR in Phase 0/1.
- CI tests Python 3.10 and the latest version on three systems.
