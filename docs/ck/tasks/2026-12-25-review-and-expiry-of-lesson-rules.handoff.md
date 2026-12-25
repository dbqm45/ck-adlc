# Handoff: Review and expiry of lesson rules

Task: `docs/ck/tasks/2026-12-25-review-and-expiry-of-lesson-rules.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `514df83707bf`; saved 2026-12-25T17:04:22+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-25-review-and-expiry-of-lesson-rules.md`, read docs/ck/tasks/2026-12-25-review-and-expiry-of-lesson-rules.handoff.md and docs/ck/tasks/2026-12-25-review-and-expiry-of-lesson-rules.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 52a1a2bc9b79df7c
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 52a1a2bc9b79df7c
- changed files other than task files: none

## Note from the finished phase

Settled in three rounds of review. Remarks of the reviewer for the implementation: (1) for a lesson that was sent, the existing text 'still repeats after an update' wins, and removed: true is set only for lessons that were not sent, and only when true (tests/test_stats.py compares a whole entry). (2) keep and retire take Sent from stats.lessons(), not only from the file: it can be only in the git directory; test this case. (3) A fixed form of the history line, because after a new propose only its text shows that it was a decision about a rule. (4) The file says review-comment as the source, list --json keeps review; map it in one place. (5) In LessonBase the Date is the real time while tasks and merges are in 1970; set Date in the new tests. Import only base classes without tests. (6) Only add to the message about the budget; tests/test_lessons.py needs its exact words. (7) No new top-level key in list --json and in the result of repeats. (8) The refusal of a second keep or retire before the merge says how to undo the first one. (9) Say in the ADR that keep starts the count of repeats again. (10) Consider LONG in scripts/verify.py for the new test module.
