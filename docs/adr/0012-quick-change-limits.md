# ADR-0012: Quick change limits: start from BMAD, adjust from telemetry

Status: accepted, 20 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (D4), the report (R4).

## Context

A quick change has no plan and no spec gate, so it needs a hard boundary. The only documented limits are those of BMAD
(`bmad-build`: one-shot up to 100 lines and up to 5 simple files). We have no data of our own yet.

## Decision

1. A quick change ends by moving to the feature path when the diff exceeds **100 changed lines** or
   **5 files**, touches `protected_paths`, or changes a dependency manifest or lockfile.
2. The limits are module settings keys (`paths.quick.maxLines`, `paths.quick.maxFiles`) with the `tighten` rule in the organization's
   `enforced`.
   Note (Stage 3, 22 Dec 2026): module settings have no numeric type, so the limits are one object,
   `paths.quick.limits` (`{"lines": 100, "files": 5}`), without the `tighten` rule.
3. They are checked by a hook (the scope check from `module-gates`), not by the model.
4. The limits change only on the basis of telemetry from Stage 5: the share of path changes, reverts and fixes after review.

## Consequences

- Dependency bumps never go through the quick path (Ronacher).
- The starting values are borrowed and may turn out wrong for a monorepo or generated files; generated files are
  excluded by the "Do not report" list from REVIEW.md and the `paths.quick.ignore` setting.
- Note (24 Dec 2026, [ADR-0022](0022-done-means-proven.md)): the limits stay, but `finish` needs a command that passes now and
  fails on the old version. Without such a proof the status is `done, not proven`.
