# Handoff: Approve in chat and resume a feature

Task: `docs/ck/tasks/2026-12-23-approve-in-chat-and-resume-a-feature.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `f07ae06ad8cc`; saved 2026-12-23T13:22:01+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session: `read docs/ck/tasks/2026-12-23-approve-in-chat-and-resume-a-feature.handoff.md and docs/ck/tasks/2026-12-23-approve-in-chat-and-resume-a-feature.md, then do the next phase`.

## State

- approved spec: 298acb9d0d65dae2
- changed files other than task files: none

## Note from the finished phase

Start only after the lesson loop is in the branch: merge the branch first, then run ck update for the lock file. Plan step 1 comes first and has a stop condition (how scheduled messages and messages from other sessions are marked). Tests must not depend on CLAUDECODE of the machine that runs them. Keep the phrases 'approved by the human' and 'before approval' in refusals (scripts/behavior.py). ADR-0017 is taken by the lesson loop, this one is ADR-0018. Do not change __version__; English, lines up to 125 characters.
