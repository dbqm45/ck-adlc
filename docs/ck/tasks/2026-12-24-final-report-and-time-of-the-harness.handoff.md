# Handoff: Final report and time of the harness

Task: `docs/ck/tasks/2026-12-24-final-report-and-time-of-the-harness.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `3f72f9c6b826`; saved 2026-12-24T21:32:14+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-24-final-report-and-time-of-the-harness.md`, read docs/ck/tasks/2026-12-24-final-report-and-time-of-the-harness.handoff.md and docs/ck/tasks/2026-12-24-final-report-and-time-of-the-harness.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 1c81acc7d6efb760
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 1c81acc7d6efb760
- changed files other than task files: CHANGELOG.md, docs/plan-dzialania.md, src/ck/destructive.py, src/ck/guard.py, tests/test_security.py

## Note from the finished phase

Spec approved. For the implementation, from the review: a count ends with pass, escalate or error-pass (escalate is the last record of its turn), with a test; the report inside finish, verify and checked counts up to now, not up to the previous finish; a test that compares two reports leaves out the time; the report of finish says next to the number that the end of this turn is not in it. paths.py runs as __main__ and proof.py imports a second copy of it. Installed modules in .ck-adlc and adlc.lock.json are not updated by this task.
