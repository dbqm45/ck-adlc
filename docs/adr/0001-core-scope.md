# ADR-0001: Core scope

Status: accepted, 17 Dec 2026.

## Context

The harness is meant to be installed by everyone in the organization, while the way of working (phases, specifications, review, trackers) differs between people and teams. Earlier versions of the plan kept the stage engine, approvals, evidence and risk in the core.

## Decision

The core contains only: installation and lifecycle (`ck install`, `update`, `info`, `uninstall`), settings in three layers (`ck config`), the module manager (`ck module`), skill namespace and visibility, a neutral agent format, the Claude Code, Codex, Gemini and Copilot adapters, the safety minimum (`ck guard`, secret scan, block in `AGENTS.md`) and the commands `/ck`, `/ck:init`, `/ck:module`, `/ck:help`. Everything else is a `module-*` module. The test: "could someone in the organization not need this?".

## Consequences

- The core is useful without modules (`/ck`, `/ck:init`), but it does not run tasks.
- The minimum that cannot be bypassed is enforced by project locks (`locked`, `modules.required`), and later by the organization layer.
- Details: [plan](../plan.md), sections 3–11.
