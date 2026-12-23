# Handoff: Send harness lessons to ck-adlc

Task: `docs/ck/tasks/2026-12-23-send-harness-lessons-to-ck-adlc.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `5e9f6fca2409`; saved 2026-12-23T17:10:39+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-23-send-harness-lessons-to-ck-adlc.md`, read docs/ck/tasks/2026-12-23-send-harness-lessons-to-ck-adlc.handoff.md and docs/ck/tasks/2026-12-23-send-harness-lessons-to-ck-adlc.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 329795f37f7bbcf3
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 329795f37f7bbcf3
- changed files other than task files: CHANGELOG.md, docs/adr/0019-harness-lessons-from-projects.md, docs/plan-dzialania.md, docs/telemetry.md, modules/module-gates/README.md, modules/module-gates/ck-module.json, modules/module-gates/commands/lessons.md, modules/module-gates/config.schema.json, modules/module-gates/hooks/lessons.py, modules/module-gates/hooks/received.py, modules/module-gates/hooks/scope.py, src/ck/guard.py, src/ck/modhooks.py, src/ck/stats.py, tests/test_gates.py, tests/test_lessons.py, tests/test_modhooks.py, tests/test_paths.py, tests/test_security.py, tests/test_stats.py

## Note from the finished phase

Only requirement 3 (and the output order in 1, the question in 7) is still to be coded: the rule 'sure is refused, unsure is asked'. The rest of the spec is in commit 3409187 and reviewed. Replace COMMON and project_names in hooks/lessons.py, do not add lists beyond the spec. Update ADR-0019 (decision 2, first consequence) and the README sentence about the check.
