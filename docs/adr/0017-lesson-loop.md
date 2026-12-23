# ADR-0017: Lesson loop

Status: accepted, 23 Dec 2026. Basis: [plan-dzialania.md](../plan-dzialania.md) (6.3, R17), the specification
[2026-12-23-lesson-loop.md](../ck/tasks/2026-12-23-lesson-loop.md). Builds on [ADR-0009](0009-shared-finish-module-gates.md)
(merge by the human) and [ADR-0011](0011-module-hooks.md) (hook log).

## Context

The agent repeats mistakes that the hooks or the reviewer already caught. The hook log keeps every block, but nobody reads
it across tasks, and a reviewer's comment was saved only as a verdict and a count.

## Decision

1. **A lesson ends as a pull request that only a human merges.** A repeat is the same key (module, kind, subject) in at
   least two tasks. The human confirms it, the agent prepares a rule in the project's `AGENTS.md` or a fix of the harness,
   and the merge of the lesson file (`docs/ck/lessons/<slug>.md`) is the acceptance. The merge gate refuses the agent a
   merge or a push that brings lesson files to the main branch, also with `gates.merge.agent = "ff-only"`. It looks at the
   commits, not at the name of the branch.
2. **Detection is in the core, the workflow in the module.** The core owns the hook log and `ck info`, so `ck.stats.repeats`
   counts the repeats and reads the decisions. It knows only the record fields and the folder `docs/ck/lessons/`, no kinds
   of gates and no categories of review comments. The module decides what counts as a mistake: it gives a block `subjects`,
   and a record without them does not count. `lessons.py` in module-gates writes the files and the pull request text.
3. **A red test during work is not a mistake.** Verifiers get a subject only when the failure reaches the human. Changes of
   dependencies, verifier configuration and SAST paths get none: there the gate asks for a decision.
4. **Log content is data.** Only the key leaves the log, cleaned to letters, digits and `_ . / -`. The descriptions are
   written by the agent and confirmed by the human, and every text passes one check (one line, no probable secret, no ck
   markers).
5. **A decision holds at once and for the team.** It is saved in the git directory (every branch of the checkout) and in the
   lesson file (the team, once it is on the main branch). A rejected lesson never comes back; a merged one comes back only
   after repeats in two tasks that began after the merge.
6. **Nothing is sent by ck.** The agent pushes and opens the pull request with the tools of the session, after the human's
   confirmation. Sending harness lessons from other projects to ck-adlc is stage 2 and gets its own specification.

## Consequences

- The module needs a core with `repeats()`; with an older one `lessons.py` says to update ck.
- A script started by the agent runs in the system Python, which does not see a `ck` installed as a tool. `ck info --json`
  therefore gives the location of the package (`package`).
- The log is local, so repeats are counted per checkout: the same mistake made on two machines is not seen.
- The time of a merge is the date of the commit on the main branch. After a fast-forward merge that is the time of the
  commit, not of the merge.
- The merge gate reads the command text, as before: a script or an alias that pushes is not recognized. The protection of
  the main branch on the server is still needed.
