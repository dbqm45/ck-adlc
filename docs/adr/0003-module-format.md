# ADR-0003: The `ck-module.json` module format

Status: accepted, 17 Dec 2026. Supplemented by [ADR-0026](0026-modules-as-one-program.md): `provides.slots` and `provides.fills`.

## Context

The core must not know any module, but it has to install and check modules and translate their skills, commands and agents to the tools.

## Decision

A module is a directory with `ck-module.json`. The core reads only the common fields: `name` (`module-` prefix), `version`, `type`, `core`, `requires`, `provides.skills`, `provides.commands`, `provides.agents`, `provides.config`, `permissions`. The other `provides` fields belong to the modules. Agents are in a neutral Markdown format with frontmatter (plan, section 9a). Module scripts: Python stdlib or a prebuilt binary declared in the manifest; no install scripts.

## Consequences

- Names in the tools always have the `ck-` prefix (skills, agents) or live in the `/ck:` namespace (commands); a collision is a `ck module add` error.
- `type` is informational; `org` removed ([ADR-0006](0006-organization-layer.md): the organization layer is in the core).
- The test module `module-hello` checks the whole cycle in Phase 2.
- Where organization modules live (shared repo, versions per module): [ADR-0008](0008-shared-module-repo.md).
