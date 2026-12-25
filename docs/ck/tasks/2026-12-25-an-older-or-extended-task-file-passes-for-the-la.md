# Bug: An older or extended task file passes for the last proof

Path: bug
Status: verified
Format: 2
Base: b802e90464eedc4d1e5474ccf999a5e24dfaf5f5
Start: 2026-12-25T13:19:57+00:00

## Current

After an older task file is restored from git, the end of the turn writes the text of the new check into it, so checked accepts a file with the records of an earlier proof. A heading DoD, Approval or After the fix added after the records hides them, so an outdated report stays in the file.

## Expected

checked refuses a file whose records are not those of the last proof. The report goes away with its proof, whatever sections follow the records.

## Unchanged

checked accepts the file of the last proof, also with a section of the human's own after the records and in a task proven by an older version of the module.

## Repro

`PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_a_file_that_is_not_of_the_last_proof`; expected reason: `a file of an earlier proof passes for the last one`

## Before the fix

2026-12-25T13:21:45+00:00, exit code 1

````
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_a_file_that_is_not_of_the_last_proof
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '\n```text\nReport of the harness: Discoun[825 chars]``\n' != ''
Diff is 891 characters long. Set self.maxDiff to None to see it. : a file of an earlier proof passes for the last one

======================================================================
FAIL: test_a_file_that_is_not_of_the_last_proof (test_report.SectionTest.test_a_file_that_is_not_of_the_last_proof) [After the fix]
The records of an earlier proof cannot be confirmed as the last one, and a heading after the records does not keep a
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_report.py", line 641, in test_a_file_that_is_not_of_the_last_proof
    self.assertEqual(self.section(), "", wrong)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '\n```text\nReport of the harness: Discoun[825 chars]``\n' != ''
Diff is 891 characters long. Set self.maxDiff to None to see it. : a file of an earlier proof passes for the last one

======================================================================
FAIL: test_a_file_that_is_not_of_the_last_proof (test_report.SectionTest.test_a_file_that_is_not_of_the_last_proof) [a second DoD of a quick change]
The records of an earlier proof cannot be confirmed as the last one, and a heading after the records does not keep a
----------------------------------------------------------------------
Traceback (most recent call last):
  File "/home/user/ck-adlc/tests/test_report.py", line 648, in test_a_file_that_is_not_of_the_last_proof
    self.assertEqual(self.section(), "", wrong)
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: '\n```text\nReport of the harness: Discoun[599 chars]``\n' != ''
Diff is 662 characters long. Set self.maxDiff to None to see it. : a file of an earlier proof passes for the last one

----------------------------------------------------------------------
Ran 1 test in 3.971s

FAILED (failures=5)
````

## After the fix

2026-12-25T13:31:41+00:00, exit code 0

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_a_file_that_is_not_of_the_last_proof
.
----------------------------------------------------------------------
Ran 1 test in 5.377s

OK
```

## Old tests

```json
{"files": ["tests/test_report.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_a_file_that_is_not_of_the_last_proof", "expect": "a file of an earlier proof passes for the last one", "code": 1, "at": "2026-12-25T13:21:45+00:00", "files": ["tests/test_report.py"], "result": {"final": 0, "old": 1, "files": "all", "tree": "03128f408a2d62cd55c7d53dda05d7139c71297c", "at": "2026-12-25T13:31:41+00:00"}}
```

## Report

```text
Report of the harness: An older or extended task file passes for the last proof
Path: bug. Status: `verified`. Proof from 2026-12-25T13:31:41+00:00.

What was checked:
- the bug
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_a_file_that_is_not_of_the_last_proof
  on the old version: fails with the expected message `a file of an earlier proof passes for the last one` (exit code 1)
  on the final version: passes
- old tests on the new code: hold, because the command passes on the new code with the old tests in place
  command: python scripts/verify.py test

Open points:
- for the review: Changed old tests whose old content still passes: the change was not needed, or the test got weaker:
  - tests/test_report.py (1 removed line)

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
