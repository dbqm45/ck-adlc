# Quick change: A race in the check that a program ended

Path: quick
Status: done, not proven
Format: 2
Base: 43d8ec82cc7a514aebdd2a016d53e691d6dcda33
Start: 2026-12-25T18:03:31+00:00

## DoD

A program that disappears between the two checks of ended() in tests/test_userhooks.py counts as ended.

## Old tests

```json
{"files": ["tests/test_userhooks.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"not proven": "only a test changed, and the old version of the proof gets the new test; the race was simulated by hand: the old ended() fails with FileNotFoundError, the new one returns", "result": {"tree": "0a980bf1a23060036648317ac1d28f29f84a0bb5", "at": "2026-12-25T18:10:44+00:00"}}
```

## Report

```text
Report of the harness: A race in the check that a program ended
Path: quick. Status: `done, not proven`. Proof from 2026-12-25T18:18:26+00:00.

What was checked:
- the quick change
  no command was run
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- the task is not proven, because only a test changed, and the old version of the proof gets the new test; the race was simulated by hand: the old ended() fails with FileNotFoundError, the new one returns
- for the review: Changed old tests whose old content still passes: the change was not needed, or the test got weaker:
  - tests/test_userhooks.py (3 removed lines)

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
