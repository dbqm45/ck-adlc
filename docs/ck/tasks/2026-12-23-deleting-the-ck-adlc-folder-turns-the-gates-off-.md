# Bug: Deleting the .ck-adlc folder turns the gates off silently

Path: bug
Status: verified
Start: 2026-12-23T06:47:55+00:00

## Current

ck guard lets rm -rf .ck-adlc and mv .ck-adlc x through; without the folder the end of the turn passes without any gate and without a message.

## Expected

The guard asks the human before the whole folder is deleted or moved; an end of turn in a project whose settings name modules, but without their installation, is blocked with a hint how to restore it.

## Unchanged

A repo without modules in its settings passes; a repeated end of turn passes, so the session does not loop; guard decisions for other paths.

## Repro

`python3 -m unittest test_security.GuardTest.test_removing_whole_harness_folder_asks test_modhooks.HookLifecycleTest.test_missing_installation_blocks_the_end_of_turn`; expected reason: `turn ended without gates`

## Before the fix

2026-12-23T06:48:30+00:00, exit code 1

```
$ python3 -m unittest test_security.GuardTest.test_removing_whole_harness_folder_asks test_modhooks.HookLifecycleTest.test_missing_installation_blocks_the_end_of_turn
 : (0, '', '')

======================================================================
FAIL: test_removing_whole_harness_folder_asks (test_security.GuardTest.test_removing_whole_harness_folder_asks) (cmd='mv /tmp/tmplvtrgq89/r/.ck-adlc old')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_security.py", line 219, in test_removing_whole_harness_folder_asks
    self.assertDecision(self.bash(cmd), "ask")
    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/user/ck-adlc/tests/test_security.py", line 199, in assertDecision
    self.assertEqual(got, decision, f"{result}")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'allow' != 'ask'
- allow
+ ask
 : (0, '', '')

======================================================================
FAIL: test_missing_installation_blocks_the_end_of_turn (test_modhooks.HookLifecycleTest.test_missing_installation_blocks_the_end_of_turn)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_modhooks.py", line 176, in test_missing_installation_blocks_the_end_of_turn
    self.assertIsNotNone(reply, "turn ended without gates")
    ~~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: unexpectedly None : turn ended without gates

----------------------------------------------------------------------
Ran 2 tests in 0.888s

FAILED (failures=12)
```

## After the fix

2026-12-23T06:48:41+00:00, exit code 0

```
$ python3 -m unittest test_security.GuardTest.test_removing_whole_harness_folder_asks test_modhooks.HookLifecycleTest.test_missing_installation_blocks_the_end_of_turn
..
----------------------------------------------------------------------
Ran 2 tests in 1.527s

OK
```

