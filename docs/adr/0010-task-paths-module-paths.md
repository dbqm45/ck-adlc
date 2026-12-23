# ADR-0010: Router and task paths as the `module-paths` module; distribution modules in the ck-adlc repo

Status: accepted, 20 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (D2), the report (R4, R5, section 7).

## Context

The paths (quick change, bug, feature, refactor/migration, spike, epic) differ in strength of evidence: strong for bug, medium for quick
and feature, weak for the rest. Tying them to the core would tie the core's release cycle to the least measured
parts. At the same time the paths should work right after installation, not after searching for a module by hand.

## Decision

1. The `/ck:work` router and the paths are the **`module-paths`** module. It requires `module-gates` (`requires`).
2. Paths are started by a command or the router, **never by the model's own choice**. Path skills have
   `invocation: path` (they do not go on the list of descriptions, Stage 1.5).
3. A team overrides and extends the steps through module settings (`provides.config`, schema from 0.4.0).
4. The refactor, spike and epic paths have experimental status, visible in `/ck:work` and in the documentation.
5. **Distribution modules** (`module-gates`, `module-paths`) live in the ck-adlc repo in the `modules/` directory.
   - They are tested in the same CI as the core and released with the core's tag.
   - The existing source scheme points to them: `github:dbqm45/ck-adlc/modules/module-paths@vX.Y.Z`.
   - The core does not know their names in code. They are enabled by the org policy (`modules.enabled`, `modules.required`) or
     by `ck install`, which proposes them as recommended.

## Consequences

- A new version of the paths requires a ck-adlc release; that is the price of sharing CI with the core. If the rhythms drift apart, the modules
  will move to `ck-adlc-modules` (ADR-0008) without a format change.
- Organization modules stay in the shared module repo (ADR-0008); distribution modules are an exception because of
  their tight dependency on the core (`provides.hooks`).
