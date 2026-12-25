# Bug: PowerShell commands pass the guard

Path: bug
Status: verified
Format: 2
Base: cf74466429bf92938705449d656c4d275a8f5033
Start: 2026-12-25T09:54:39+00:00

## Current

The guard does not see the PowerShell tool of Claude Code and grep_search of Gemini, and lets through PowerShell commands that delete a drive or .git, read .env or write the harness settings.

## Expected

The same rules as for bash: refusal of deleting a drive, home or .git, of reading a secret and of a write outside the repo; a question about the harness settings.

## Unchanged

Decisions about bash commands and about ordinary PowerShell commands (npm test, Get-Content src, Remove-Item build).

## Repro

`PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_powershell_is_guarded`; expected reason: `a PowerShell command passes the guard`

## Before the fix

2026-12-25T09:54:40+00:00, exit code 1

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_powershell_is_guarded
F
======================================================================
FAIL: test_powershell_is_guarded (test_security.GuardTest.test_powershell_is_guarded)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_security.py", line 428, in test_powershell_is_guarded
    self.assertIn("PowerShell", [w for g in adapters._claude_groups() for w in g["matcher"].split("|")], why)
    ~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 'PowerShell' not found in ['Bash', 'Read', 'Write', 'Edit', 'MultiEdit', 'NotebookEdit', 'Grep', 'Glob'] : a PowerShell command passes the guard

----------------------------------------------------------------------
Ran 1 test in 0.135s

FAILED (failures=1)
```

## After the fix

2026-12-25T10:55:06+00:00, exit code 0

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_powershell_is_guarded
.
----------------------------------------------------------------------
Ran 1 test in 0.847s

OK
```

## Old tests

```json
{"files": ["tests/test_security.py", "tests/test_userhooks.py"], "command": "python scripts/verify.py test", "result": "broken", "reason": "the command fails twice with the old tests (exit code 1), and it passes on the final version and on the starting version"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_powershell_is_guarded", "expect": "a PowerShell command passes the guard", "code": 1, "at": "2026-12-25T09:54:40+00:00", "files": ["tests/test_security.py"], "result": {"final": 0, "old": 1, "files": "all", "tree": "870ca21d487b324e5329245d269eda83b405cfb7", "at": "2026-12-25T10:55:06+00:00"}}
```

## Checked by hand

2026-12-25T13:19:13+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `6cda1175fca1f435`

The old tests on the new code: broken

## Report

```text
Report of the harness: PowerShell commands pass the guard
Path: bug. Status: `verified`. Proof from 2026-12-25T10:55:06+00:00.

What was checked:
- the bug
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_security.GuardTest.test_powershell_is_guarded
  on the old version: fails with the expected message `a PowerShell command passes the guard` (exit code 1)
  on the final version: passes
- old tests on the new code: broken, because the command fails twice with the old tests (exit code 1), and it passes on the final version and on the starting version
  command: python scripts/verify.py test

Open points:
- for the review: Changed old tests:
  - tests/test_security.py (0 removed lines)
  - tests/test_userhooks.py (1 removed line)
- old tests on the new code: broken, because the command fails twice with the old tests (exit code 1), and it passes on the final version and on the starting version: confirmed by the human in the conversation, 2026-12-25T13:19:13+00:00

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
