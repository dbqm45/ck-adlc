# Bug: Guard is slow on a long rm with options that contain rm

Path: bug
Status: verified
Format: 2
Base: e58ce46757aaf50ebd4fa6539f5e5cc8e5300968
Start: 2026-12-24T19:08:58+00:00

## Current

ck guard needs about 1.6 s for rm with 1900 options -rm, and the time grows with the square of the length; on a slow machine it is over the limit of the test.

## Expected

The time grows with the length, not with its square.

## Unchanged

The decisions of the guard on all commands in tests/test_security.py, and on programs whose name ends with rm.

## Repro

`PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_options_that_contain_rm_do_not_slow_the_check`; expected reason: `not less than 5`

## Before the fix

2026-12-24T19:20:01+00:00, exit code 1

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_options_that_contain_rm_do_not_slow_the_check
F
======================================================================
FAIL: test_options_that_contain_rm_do_not_slow_the_check (test_security.GuardTest.test_options_that_contain_rm_do_not_slow_the_check)
A search from the `rm` in each option made the time grow with the square of the length.
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/tmp/claude-0/s/401313789594/scratchpad/wt-rm/tests/test_security.py", line 637, in test_options_that_contain_rm_do_not_slow_the_check
    self.assertIn("sudo", self.in_time(lambda: guard.check_bash(f"rm {options}x; sudo ls", ctx))[1])
                          ~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/tmp/claude-0/s/401313789594/scratchpad/wt-rm/tests/test_security.py", line 559, in in_time
    self.assertLess(took, 5)
    ~~~~~~~~~~~~~~~^^^^^^^^^
AssertionError: 22.79714431 not less than 5

----------------------------------------------------------------------
Ran 1 test in 46.308s

FAILED (failures=1)
```

## After the fix

2026-12-24T19:30:44+00:00, exit code 0

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_options_that_contain_rm_do_not_slow_the_check
.
----------------------------------------------------------------------
Ran 1 test in 0.466s

OK
```

## Old tests

```json
{"files": ["tests/test_security.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_options_that_contain_rm_do_not_slow_the_check", "expect": "not less than 5", "code": 1, "at": "2026-12-24T19:20:01+00:00", "files": ["tests/test_security.py"], "result": {"final": 0, "old": 1, "files": "all", "tree": "50d3a40b9371b296038792d97506abe7bdb825c1", "at": "2026-12-24T19:30:44+00:00"}}
```
