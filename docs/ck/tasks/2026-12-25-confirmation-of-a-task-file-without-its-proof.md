# Bug: Confirmation of a task file without its proof

Path: bug
Status: verified
Format: 2
Base: b5a37ff70c36308ce36ede172dc32067246de049
Start: 2026-12-25T08:43:14+00:00

## Current

A task waits for the human (to check) and its task file comes back from before the proof, with the same text and without the sections of the proof. checked accepts the confirmation and adds the report to the file, and after a new proof the file keeps this older report beside the new one.

## Expected

checked refuses, says that the task file has no records of the proof and which command to run again, and changes neither the state nor the file.

## Unchanged

A confirmation of a task file with its records, also of a proof made by module-paths 0.8.0, and the other refusals of checked.

## Repro

`PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_no_confirmation_of_a_file_without_records`; expected reason: `Confirmed by the human`

## Before the fix

2026-12-25T08:43:32+00:00, exit code 1

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_no_confirmation_of_a_file_without_records
AssertionError: 0 != 1 : Report of the harness: Discount
Path: feature. Status: `done`. Proof from 2026-12-25T08:43:32+00:00.

What was checked:
- requirement 1: value() returns 1. Criterion: test_value.
  command: "/usr/local/bin/python3" -m unittest tests.test_value
  on the old version: fails with the expected message `AssertionError: 2 != 1` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `AssertionError: 7 != 1` (exit code 1)
- requirement 2: It looks right.
  no command: it is checked by hand
- old tests on the new code: not run, because the task changed no existing test file and added no file that can switch old tests off

Time of the harness on this task:
- runs of the project's commands (tests, builds, `prepare`): 0.5 s
- own work of `paths.py`: 0.5 s
- ends of a turn with their verifiers: 0.0 s, 0 times; the end of this turn is not in it

Open points:
- requirement 2 is checked by hand (look at the page): confirmed by Test, 2026-12-25T08:43:32+00:00

Not in this report: the verifiers and hooks at the end of the turn, and the review.

Confirmed by the human (0823c6173db1e9ce), the status is `done`. Add docs/ck/tasks/2026-12-25-discount.md to the commit.


----------------------------------------------------------------------
Ran 1 test in 1.144s

FAILED (failures=1)
```

## After the fix

2026-12-25T08:57:45+00:00, exit code 0

```
$ PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_no_confirmation_of_a_file_without_records
.
----------------------------------------------------------------------
Ran 1 test in 2.629s

OK
```

## Old tests

```json
{"files": ["tests/test_report.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest.test_no_confirmation_of_a_file_without_records", "expect": "Confirmed by the human", "code": 1, "at": "2026-12-25T08:43:32+00:00", "files": ["tests/test_report.py"], "result": {"final": 0, "old": 1, "files": "all", "tree": "b62c5ddae38a70f373cb3a809dedda27f1dd1094", "at": "2026-12-25T08:57:45+00:00"}}
```
