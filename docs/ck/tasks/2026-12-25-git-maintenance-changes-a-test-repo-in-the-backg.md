# Quick change: Git maintenance changes a test repo in the background

Path: quick
Status: done, not proven
Format: 2
Base: c2efb2711c3f977ea9224a15bdd553f073404603
Start: 2026-12-25T21:34:23+00:00

## DoD

In tests/test_lesson_review.py git starts no maintenance of its own in the test repo, so the comparison of the whole .git directory is stable.

## Old tests

```json
{"files": ["tests/test_lesson_review.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"not proven": "only a test changed; checked by hand with GIT_TRACE that git commit starts maintenance by default and not with maintenance.auto=false", "result": {"tree": "785b7302aa01865ffba0f4bcac1e9755928d5fc2", "at": "2026-12-25T21:34:35+00:00"}}
```

## Report

```text
Report of the harness: Git maintenance changes a test repo in the background
Path: quick. Status: `done, not proven`. Proof from 2026-12-25T21:40:04+00:00.

What was checked:
- the quick change
  no command was run
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- the task is not proven, because only a test changed; checked by hand with GIT_TRACE that git commit starts maintenance by default and not with maintenance.auto=false

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
