# Handoff: Tool for the measurement on repos of others

Task: `docs/ck/tasks/2026-12-27-tool-for-the-measurement-on-repos-of-others.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `cb08d5085eae`; saved 2026-12-27T11:24:17+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- claude: `claude --effort medium`
- codex: `codex -c model_reasoning_effort=medium`
- gemini: `gemini (the tool has no command-line effort setting; choose the phase's model)`
- copilot: `copilot (the tool has no command-line effort setting; choose the phase's model)`

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-27-tool-for-the-measurement-on-repos-of-others.md`, read docs/ck/tasks/2026-12-27-tool-for-the-measurement-on-repos-of-others.handoff.md and docs/ck/tasks/2026-12-27-tool-for-the-measurement-on-repos-of-others.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 55de069a8a76817c
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 55de069a8a76817c
- changed files other than task files: none

## Note from the finished phase

Facts tried before the spec: unshare -rnm works here without root rights outside; claude -p runs in it over a unix-socket relay; hono needs its build (vp pack) and a link instead of its published copy; NO_COLOR breaks 5 tests of hono; sqlglot needs duckdb, python-dateutil, pytz, pandas, pydantic, setuptools. Issues of hono are read from the pages of the pull requests.
