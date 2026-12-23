# ADR-0013: The scope of ck-adlc ends at the merge

Status: accepted, 20 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (D5), the report (R18).

## Context

The Anthropic playbook also covers Deploy (production gate, rollback) and Maintain (incident → intent). ck-adlc
does not yet have a single path in use, nor any telemetry.

## Decision

1. ck-adlc finishes its work at a **merge approved by the human**. It does not deploy and does not handle incidents.
2. The input from maintenance (alert, incident, scan → intent → router) and the production gate come back for a decision after Stage 5,
   when there is data from the first paths.

## Consequences

- Less code and fewer integrations in the first year.
- The quality metric is reverts and fixes after review, not production incidents.
