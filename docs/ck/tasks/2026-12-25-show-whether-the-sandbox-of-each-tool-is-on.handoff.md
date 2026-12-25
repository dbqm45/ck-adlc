# Handoff: Show whether the sandbox of each tool is on

Task: `docs/ck/tasks/2026-12-25-show-whether-the-sandbox-of-each-tool-is-on.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `c6cd1f37dade`; saved 2026-12-25T14:48:15+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-25-show-whether-the-sandbox-of-each-tool-is-on.md`, read docs/ck/tasks/2026-12-25-show-whether-the-sandbox-of-each-tool-is-on.handoff.md and docs/ck/tasks/2026-12-25-show-whether-the-sandbox-of-each-tool-is-on.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve 1f0fba6cabe76a42
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: 1f0fba6cabe76a42
- changed files other than task files: none

## Note from the finished phase

Agreed with the human: ck only shows the state of the sandbox and hints how to turn it on; it changes no settings of a tool. Add a test for failIfUnavailable in a project file of a repo that is not trusted. Never write outside a temporary folder in tests: not the real ~/.claude, ~/.codex, ~/.gemini, ~/.copilot, ~/.ck-adlc.
