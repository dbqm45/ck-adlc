# Bug: A far date in a lesson stops the review of rules on Windows

Path: bug
Status: verified
Format: 2
Base: 674d9cae0e8ccf94797aa181046b7d1e103e3ab9
Start: 2026-12-25T17:55:25+00:00

## Current

On Windows datetime.fromtimestamp fails for a time after the year 3000. A lesson with the hand-edited date 9999-12-31 ends lessons.py review --all, keep and retire with 'Invalid argument', without a word about the date.

## Expected

The day of any time that a lesson or a log record can have is computed on every system, and keep and retire name the impossible date.

## Unchanged

The day of all other times is the same, in UTC.

## Repro

`PYTHONPATH=src:tests:scripts python3 -m unittest test_stats.DayTest`; expected reason: `wrong day`

## Before the fix

2026-12-25T17:55:26+00:00, exit code 1

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_stats.DayTest
F
======================================================================
FAIL: test_a_far_day_as_on_windows (test_stats.DayTest.test_a_far_day_as_on_windows)
fromtimestamp of Windows ends in the year 3000; a lesson edited by hand can have a later date.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_stats.py", line 42, in test_a_far_day_as_on_windows
    self.assertEqual(found, day, "wrong day")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '[Errno 22] Invalid argument' != '5138-11-16'
- [Errno 22] Invalid argument
+ 5138-11-16
 : wrong day

----------------------------------------------------------------------
Ran 1 test in 0.001s

FAILED (failures=1)
```

## After the fix

2026-12-25T18:02:58+00:00, exit code 0

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_stats.DayTest
.
----------------------------------------------------------------------
Ran 1 test in 0.000s

OK
```

## Old tests

```json
{"files": ["tests/test_stats.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_stats.DayTest", "expect": "wrong day", "code": 1, "at": "2026-12-25T17:55:26+00:00", "files": ["tests/test_stats.py"], "result": {"final": 0, "old": 1, "files": "all", "tree": "b3b98bb617cfe35ba8a0c507ba90441b95786593", "at": "2026-12-25T18:02:58+00:00"}}
```

## Report

```text
Report of the harness: A far date in a lesson stops the review of rules on Windows
Path: bug. Status: `verified`. Proof from 2026-12-25T18:02:58+00:00.

What was checked:
- the bug
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_stats.DayTest
  on the old version: fails with the expected message `wrong day` (exit code 1)
  on the final version: passes
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- none

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
