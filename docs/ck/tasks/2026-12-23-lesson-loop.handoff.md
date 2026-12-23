# Handoff: Lesson loop

Task: `docs/ck/tasks/2026-12-23-lesson-loop.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `399beaad6682`; saved 2026-12-23T12:56:50+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session: `read docs/ck/tasks/2026-12-23-lesson-loop.handoff.md and docs/ck/tasks/2026-12-23-lesson-loop.md, then do the next phase`.

## State

- approved spec: 96e88c2c15a40f65
- changed files other than task files: none

## Note from the finished phase

Settled with the owner: lessons end as pull requests that only a human merges; stage 1 stays in the same repo; nothing is sent by ck. Watch out: (1) the core must not know gate kinds or review categories, the module decides through subjects; (2) merge_problem must keep the existing ff-only tests green (test_gates, chained merge of origin/feature); (3) .github/workflows/** is protected; (4) hooks of this checkout are installed copies in .ck-adlc, sources are in modules/ and src/; after changing a module run ck update as in CLAUDE.md so adlc.lock.json follows; (5) everything in English, lines up to 125 characters; (6) do not change __version__; (7) plan step 7, the trial, is done together with the owner. Found on the way, not part of this task: approve needs a terminal the human does not have in a cloud session, and the task state lives only in the git directory of one machine.
