# Bug: Guard lets key files through cp and grep

Path: bug
Status: verified
Start: 2026-12-24T07:17:45+00:00

## Current

ck guard allows cp server.pem /tmp/x, grep x server.pem, git show HEAD:server.pem: only a one-letter name of a .pem, .key, .p12 or .pfx file is recognized after a space, a slash or a colon.

## Expected

These commands are refused, as in 0.11.0.

## Unchanged

One very long word in a command is still checked in time; public keys and file names that only contain .pem or .key inside stay allowed.

## Repro

`python3 -m unittest test_security.GuardTest.test_key_files_with_any_name_are_protected`; expected reason: `'allow' != 'deny'`

## Before the fix

2026-12-24T07:17:50+00:00, exit code 1

```
$ python3 -m unittest test_security.GuardTest.test_key_files_with_any_name_are_protected
  File "/home/user/ck-adlc/tests/test_security.py", line 543, in test_key_files_with_any_name_are_protected
    self.assertDecision(self.bash(cmd), "deny")
    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/user/ck-adlc/tests/test_security.py", line 252, in assertDecision
    self.assertEqual(got, decision, f"{result}")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'allow' != 'deny'
- allow
+ deny
 : (0, '', '')

======================================================================
FAIL: test_key_files_with_any_name_are_protected (test_security.GuardTest.test_key_files_with_any_name_are_protected) (cmd='git show HEAD:server.pem')
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_security.py", line 543, in test_key_files_with_any_name_are_protected
    self.assertDecision(self.bash(cmd), "deny")
    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/user/ck-adlc/tests/test_security.py", line 252, in assertDecision
    self.assertEqual(got, decision, f"{result}")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'allow' != 'deny'
- allow
+ deny
 : (0, '', '')

----------------------------------------------------------------------
Ran 1 test in 0.163s

FAILED (failures=6)
```

## After the fix

2026-12-24T07:17:51+00:00, exit code 0

```
$ python3 -m unittest test_security.GuardTest.test_key_files_with_any_name_are_protected
.
----------------------------------------------------------------------
Ran 1 test in 0.147s

OK
```

