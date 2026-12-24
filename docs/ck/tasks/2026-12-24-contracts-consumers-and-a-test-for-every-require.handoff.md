# Handoff: Contracts, consumers and a test for every requirement

Task: `docs/ck/tasks/2026-12-24-contracts-consumers-and-a-test-for-every-require.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `c06683b2359d`; saved 2026-12-24T07:48:11+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-24-contracts-consumers-and-a-test-for-every-require.md`, read docs/ck/tasks/2026-12-24-contracts-consumers-and-a-test-for-every-require.handoff.md and docs/ck/tasks/2026-12-24-contracts-consumers-and-a-test-for-every-require.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 59a1744dc1507f5a
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 59a1744dc1507f5a
- changed files other than task files: none

## Note from the finished phase

Settled in three reviews. Watch out for: the fingerprint of a record covers only the fields written by the command test, so that finish may add its results; one search of headings (whole lines, outside code blocks) for the hash, for reading and for writing sections, and spec-check refuses a missing review or approval heading; refusal messages say how to get a new record when the code already exists; requirement 9 is the exception to requirement 8; the contract note has a line of its own in the section Tests. This repo runs the installed copy in .ck-adlc: do not edit or update that copy, the work is in modules/module-paths.
