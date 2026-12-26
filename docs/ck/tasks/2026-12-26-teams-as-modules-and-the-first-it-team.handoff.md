# Handoff: Teams as modules and the first IT team

Task: `docs/ck/tasks/2026-12-26-teams-as-modules-and-the-first-it-team.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `606b8bb88e86`; saved 2026-12-26T17:13:36+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-26-teams-as-modules-and-the-first-it-team.md`, read docs/ck/tasks/2026-12-26-teams-as-modules-and-the-first-it-team.handoff.md and docs/ck/tasks/2026-12-26-teams-as-modules-and-the-first-it-team.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 4c8dcf825d8d3d6b
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 4c8dcf825d8d3d6b
- changed files other than task files: none

## Note from the finished phase

Settled: one common task file written by module-paths, a core event task that never reaches the files of the tools, slots and fills between modules, roles as knowledge and not as agents. Watch out: modhooks.EVENTS feeds src/ck/adapters.py, so task must stay apart from the tool events or the stop gate is lost; a leading module must not take over an active task of another module also in resume and with --replace; the route is asked after the path is chosen, because loading the core shows protected paths; the scripts of finish run before the last comparison of the files, with the status the task will really get. Do not change adlc.config.json, adlc.lock.json, .github/workflows or anything in .ck-adlc: enabling the modules here is a separate decision of the human.
