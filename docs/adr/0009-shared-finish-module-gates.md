# ADR-0009: The shared finish of all paths as the `module-gates` module, mandatory through policy

Status: accepted, 20 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (D1), the report "Conclusions and recommendations for ck-adlc" (R1, R2).

## Context

Every task path ends the same way: verifiers, scope check, a fresh reviewer and a merge by
a human. This is the best documented part of the project (Spotify, Stripe, the Anthropic playbook; in tf the mechanism scored 15/15
versus 7/15 for the instruction alone). The shared finish must be impossible to turn off by work mode, path or person.

The core does not run tasks (ADR-0001, the core test: "could someone not need this?"). A repo without tests,
or a person who only talks to the model in `/ck`, does not need gates.

## Decision

1. The shared finish is the **`module-gates`** module, not part of the core.
2. What makes it impossible to turn off is the **organization policy**: `enforced.modules.required: ["module-gates"]` (the `grow` rule,
   ADR-0004 and ADR-0006). Neither the project nor the person can remove the module, and gate keys in `enforced` can only be tightened.
3. The work mode and the path change the **intensity** (reviewer model, number of lenses, set of verifiers), but
   do not turn off the gates: verifiers, scope check, review and the merge by a human.
4. Gates are a mechanism (hooks from ADR-0011 and module scripts), not an instruction in a skill.
5. Every block gives a reason and a way out: what to fix, or whom to escalate to and how.
6. The module contains (Stage 2 of the plan):
   - a `stop` hook with the verifiers from `ck init --facts`;
   - a round limit and escalation;
   - a scope check and `protected_paths`;
   - test protection in the bug and refactor paths;
   - a fresh read-only reviewer and a REVIEW.md template;
   - a ban on closing the task and merging by the agent.

## Consequences

- The core stays small, but it has to get a hook extension point (ADR-0011). Without it the module cannot enforce anything.
- A private installation without an org policy has no mandatory gates. `ck info` then shows that the shared finish
  is off, and `ck install` proposes enabling the module.
- 23 Dec 2026: the gates stay a module (the owner asked whether they belong in the core). A place in the core would not
  protect them better, since whoever can remove a module can also uninstall the core. What protects them: `modules.required`,
  `ck hook`, which blocks the end of a turn without the installation, and a CI check (`ck info --require-modules`).
- The strength of the gates depends on the tool: in Codex, project hooks require human consent (`/hooks`), Claude has its own
  limit of blocks (docs/adapters.md, "End-of-turn hooks").
