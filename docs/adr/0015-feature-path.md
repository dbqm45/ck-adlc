# ADR-0015: Feature path: one spec+plan gate, approval outside the agent session, a new session at the phase boundary

Status: accepted, 22 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (Stage 4, tasks 4.1–4.5), the report
(R4, R8, R10, R11). Supplemented by [ADR-0021](0021-a-test-for-every-requirement.md): consumers, terms and contracts in the
specification, a saved test for every requirement, and the hash between whole headings; and by
[ADR-0022](0022-done-means-proven.md): the proof at the end of the implementation and the statuses `to check` and
`done, not proven`.

## Context

The router (`/ck:work`) sends to a plan everything that is larger than a quick change, touches risk paths or
dependencies, and bugs without an oracle. Until Stage 4 the "plan" was only text in the agent's answer: nothing made sure
that the implementation waits for human consent, or that the plan agrees with the domain rules (lesson LOOP-011 from `tf`:
a specification that conflicted with a domain document passed all the gates, because each of them checked only that the code matches the
specification).

Spec-driven development in the tools (Kiro, spec-kit, BMAD) has several gates and several documents. The report (R4)
recommended one spec+plan gate: every further gate costs human time, and the evidence for a gain from many gates is weak.

## Decision

1. **One specification file per task** in `paths.dir` (`docs/ck/tasks/` by default, to be committed): Intent
   (Problem, Outcome, Affected, Constraints, Open questions), Requirements with acceptance criteria, Unchanged, Plan.
   This file is the "SPEC.md" of the action plan: the name contains the date and the title so that tasks do not overwrite each other.
2. **Unchanged with references.** Every Unchanged rule has a reference to a file in the repo (code or a domain document);
   when the repo has domain documents (`ck init --facts` → `domain`, the `paths.domainDocs` setting), the specification must
   refer to at least one of them. This is checked by a script (`spec-check`), without a model.
3. **Spec review by a fresh agent** (`ck-paths-spec-reviewer`, read-only) with the verdict `ok` or
   `conflict`. A conflict of meaning cannot be detected deterministically; the reviewer points it out and the human
   decides. `conflict` refers the matter to the human and blocks approval without `--despite-conflict`.
4. **Approved by the human, outside the agent session**: `paths.py approve` in their own terminal. The `pre-tool` hook rejects
   an `approve` call made by the agent. The approval covers the hash of the specification content; a change after the approval
   invalidates it. (Changed by [ADR-0018](0018-approval-in-chat-and-resume.md): in Claude Code the human can also
   approve with a message in the conversation.)
   Until the approval the hook rejects writes outside the specification file, and an end of turn with such changes is
   blocked.
5. **A new session at the phase boundary** (R8): `paths.py handoff` writes a handoff file next to the specification (phase,
   state, changed files, note, command that starts the next session). When the tool provides the session transcript
   (`transcript` in the hook input), the end of turn proposes once to close the phase after `paths.phase.warn` is exceeded
   (80k tokens by default; Claude: the last `usage`, Codex: `last_token_usage`, others: transcript size / 4).
6. **Effort per path and phase** (R10), set when the session starts, never during it: `paths.effort`
   (by default quick low, bug medium, feature.spec high, feature.impl medium, review medium; never max by default).
   The core translates the level to the tool's flag (`adapters.session_hint`): Claude Code `--effort`, Codex
   `-c model_reasoning_effort=…`. Gemini CLI and Copilot have no flag; the hint then mentions only the model.
7. **SAST** (R11) in `module-gates`: a change in `gates.sast.paths` (auth, input, logs) runs the `sast` verifier
   from `gates.verify.commands`; without a command the matter goes to the human once. The project chooses the tool.

## Consequences

- The `approve` block is a pattern on the shell command, so it can be bypassed (e.g. by writing the state in `.git/ck-adlc/`).
  It protects against a mistake and a shortcut, not against an agent that deliberately evades the rules; the approval entry with the person's name
  and the hash goes into the specification file, so a bypass is visible in the review.
- Spec-check does not understand the content: it checks completeness, references and the presence of domain documents. A conflict of
  meaning is caught by the reviewer (measurement P2 has the case "specification in conflict with the domain").
- The context warning for Gemini and Copilot is rough (it overestimates) until the tools provide a token count.
- The feature path is in `module-paths` 0.2.0, SAST in `module-gates` 0.2.0; core 0.8.0 adds only `transcript`
  in the hook input, domain documents in the facts and the effort hint. The modules also work with core 0.7.0, without
  these three things.
