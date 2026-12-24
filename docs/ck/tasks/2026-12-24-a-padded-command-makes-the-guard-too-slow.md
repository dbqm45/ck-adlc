# Bug: A padded command makes the guard too slow

Path: bug
Status: verified
Start: 2026-12-24T07:21:32+00:00

## Current

A command with a few thousand repeated words such as cat, grep, git or curl takes the guard longer than the 10 s that the tools allow; in a session without --user the tool then lets the command through unchecked.

## Expected

Such a command is checked in seconds, and when the time runs out the guard refuses, with and without --user.

## Unchanged

The answers of the guard for all other commands.

## Repro

`PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_guard_refuses_before_the_limit_of_the_tool`; expected reason: `Called 0 times`

## Before the fix

2026-12-24T07:26:12+00:00, exit code 1

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_guard_refuses_before_the_limit_of_the_tool
F
======================================================================
FAIL: test_guard_refuses_before_the_limit_of_the_tool (test_security.GuardTest.test_guard_refuses_before_the_limit_of_the_tool) (user=False)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_security.py", line 599, in test_guard_refuses_before_the_limit_of_the_tool
    limit.assert_called_once_with(seconds)
    ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~^^^^^^^^^
  File "/usr/local/lib/python3.13/unittest/mock.py", line 990, in assert_called_once_with
    raise AssertionError(msg)
AssertionError: Expected 'answer_in_time' to be called once. Called 0 times.

----------------------------------------------------------------------
Ran 1 test in 0.113s

FAILED (failures=1)
```

## After the fix

2026-12-24T07:39:08+00:00, exit code 0

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_guard_refuses_before_the_limit_of_the_tool
.
----------------------------------------------------------------------
Ran 1 test in 0.109s

OK
```

