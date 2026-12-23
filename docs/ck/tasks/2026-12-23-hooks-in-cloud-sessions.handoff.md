# Handoff: Hooks in cloud sessions

Task: `docs/ck/tasks/2026-12-23-hooks-in-cloud-sessions.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `83d235cd0bfe`; saved 2026-12-23T16:01:26+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-23-hooks-in-cloud-sessions.md`, read docs/ck/tasks/2026-12-23-hooks-in-cloud-sessions.handoff.md and docs/ck/tasks/2026-12-23-hooks-in-cloud-sessions.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 94787d2f468c1fbf
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 94787d2f468c1fbf
- changed files other than task files: none

## Note from the finished phase

Settled by the owner: hooks at the user level by an explicit command; a warning, not a refusal, when the hooks do not run; a probe on 23 Dec 2026 showed that hooks in ~/.claude/settings.json run at once in a cloud session with several repos. Watch out for: another task (sending lessons) changes src/ck/guard.py, src/ck/stats.py and modules/module-gates in the main checkout, so keep the edits in guard.py local. Never touch the real ~/.claude in tests.
