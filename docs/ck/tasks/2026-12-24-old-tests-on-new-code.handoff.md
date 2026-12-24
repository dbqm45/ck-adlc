# Handoff: Old tests on new code

Task: `docs/ck/tasks/2026-12-24-old-tests-on-new-code.md` (path feature, status approved)
Finished phase: spec. Next: impl.
Change base: `e7a0af725882`; saved 2026-12-24T17:10:57+00:00

## How to start the next phase

New session (fresh context), phase effort: medium. Start command:

- set effort `medium` when starting the session, if the tool supports it

First message in the new session (on another machine: commit and push the spec and this file first):

```
run `python .ck-adlc/modules/module-paths/hooks/paths.py resume docs/ck/tasks/2026-12-24-old-tests-on-new-code.md`, read docs/ck/tasks/2026-12-24-old-tests-on-new-code.handoff.md and docs/ck/tasks/2026-12-24-old-tests-on-new-code.md, then do the next phase
```

## Approval on another machine

An approval does not move between machines. When `resume` in the new session says that the spec waits for approval, look at what it restored, then approve:

```
approve cc218833238487e8
```

This message is an approval of the spec: only the human sends it, after the first message, as a message of its own. The other way: `python .ck-adlc/modules/module-paths/hooks/paths.py approve` in the human's terminal.

## State

- approved spec: cc218833238487e8
- changed files other than task files: CHANGELOG.md, modules/module-paths/ck-module.json, modules/module-paths/hooks/proof.py, tests/test_proof.py, tests/test_security.py

## Note from the finished phase

Settled: everything about the run of the old tests comes from the starting version (command, prepare, testFiles, timeout, dir); the list of test files for it is separate from is_test of ADR-0022; a bad result is kept in a file of its own, keyed by mixed version and command; verified bugs send no status in the event, so older cores count them. Watch out: Versions.run stores results, the second run has to go past it; run_cmd names paths.proof.timeout in its text; read_records and with_records have to keep the new JSON line; the hash of a bug and a quick change may not cover Status or the records; the installed copy in .ck-adlc is module-paths 0.7.0 and is not edited, the source is modules/.
