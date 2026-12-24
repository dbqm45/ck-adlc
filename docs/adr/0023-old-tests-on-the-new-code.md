# ADR-0023: Old tests on the new code

Status: accepted, 24 Dec 2026. Basis: the specification
[2026-12-24-old-tests-on-new-code.md](../ck/tasks/2026-12-24-old-tests-on-new-code.md). Supplements points 1, 5 and 7 of
[ADR-0022](0022-done-means-proven.md) and uses the confirmation of [ADR-0018](0018-approval-in-chat-and-resume.md).

## Context

A task may change a test that existed before, and nothing said whether the change made it weaker. `module-gates` finds removed
tests and new skip markers, and the proof of ADR-0022 covers the tests of the new requirements. An old assertion changed from "equals 10"
to "is not empty" passes both.

## Decision

1. **The old tests run on the new code.** When a task changed or deleted an old test file, or added a file that can switch old tests off
   (`conftest.py`, `__init__.py`, the configuration of a test runner, a mock), `finish` and `verify` run the test command on a third version: the
   final version with the test files of the commit from the start of the task. Without such a change nothing runs.
2. **The task cannot choose what runs.** The command, `prepare`, the limit and the patterns of test files come from `adlc.config.json` of
   the starting version, else from the facts of its files. Settings of a person, a machine and an organization are not read, so
   everybody gets the same run.
3. **Four results, and only `hold` is quiet.** `flaky` (fails, then passes), `broken` (fails twice, and passes on the final and on the
   starting version) and `cannot tell` (everything else, also a changed submodule among the test files, which the copy does not have) give the status `to check`, on all three paths. The human confirms with
   `checked <hash>`, together with the requirements checked by hand. This supplements points 1 and 7 of ADR-0022.
4. **A bad result is kept.** `flaky` and `broken` stay for the same files and command, so a repeated `finish` cannot turn them into
   `hold`. The first failure is noted at once, so a command stopped in the middle does not lose it: when the next one passes, the
   result is `flaky`. This supplements point 5 of ADR-0022: only a bad result of the old tests is kept, a good one never.
5. **A feature can approve a change in advance**, in the section `Changed tests` of the spec, with a reason for each file. The approved
   files are taken as they are in the final version. A bug and a quick change have no approval before the work, so there the human is asked at the end.
6. **`hold` does not end the review.** An old test whose old content still passes did not have to change, or it got weaker. A program
   cannot tell which, so such files, the files that can switch tests off and the approved files are named for the human and the reviewer.

## Limits

- An old test says nothing about behavior that it never checked.
- Tests inside a code file cannot be separated from it, so their change is not found.
- Tests, helpers and test data that fit no pattern are code until `paths.proof.testFiles` names them.
- What the command starts (a script, `package.json`, a `Makefile`, the configuration of the test runner outside the test folders)
  comes from the final version. `module-gates` notices only some of these files.
- Variables of the shell other than `PYTEST_ADDOPTS` reach the run.
- A command that runs no test, or chooses the tests by the changes in git, can pass without checking anything. The command and the end of its
  output are therefore printed with every result.
- An added early `return` is not a removed line, so a test that it empties is not on the list of changed tests after `hold`.
- Any edit allows a new run after `flaky`, and `cannot tell` is always tried again.
- A test weakened in a commit before `start` belongs to the starting version.
- Like the proof of ADR-0022, this stops a mistake and a shortcut, not an agent that deliberately writes the local state.
