# Handoff: Done means proven

Task: `docs/ck/tasks/2026-12-24-done-means-proven.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `6d0acc159814`; saved 2026-12-24T08:41:23+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-24-done-means-proven.md`, read docs/ck/tasks/2026-12-24-done-means-proven.handoff.md and docs/ck/tasks/2026-12-24-done-means-proven.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 6d20d68f851dfd86
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 6d20d68f851dfd86
- changed files other than task files: modules/module-paths/agents/paths-spec-reviewer.md, modules/module-paths/hooks/feature.py, tests/test_paths.py

## Note from the finished phase

Approved by the human on 24 Dec 2026. The review notes in the spec are for the implementer. module-paths stays 0.7.0 (not released), module-gates gets a new patch or minor version. The installed copy in .ck-adlc is the old 0.6.0 and is not updated in this task. Left after the implementation: independent review, finish, commit, CI on Windows and macOS.
