# Feature: Old tests on new code

Path: feature
Status: spec
Format: 2
Base: e7a0af7258824ffe1376226a8d1cfa4ce697f3aa
Start: 2026-12-24T14:05:59+00:00

## Intent

### Problem

A task may change a test that existed before, and nothing says whether the change made it weaker. module-gates finds removed tests and new skip markers, and the proof of ADR-0022 covers the tests of the new requirements. An old assertion changed from 'equals 10' to 'is not empty' passes both.

### Outcome

When a task changed or deleted an existing test file, the harness runs the old tests on the new code. Green: the behavior they protect is still there. Everything else goes to the human, or was named in the approved spec.

### Affected

- `modules/module-paths/hooks/proof.py` (versions and results), `feature.py` and `paths.py` (`spec-check`, `finish`, `verify`, `checked`,
  `resume`, the hooks), `config.schema.json` (two settings), the version in `ck-module.json`, the path skills.
- `src/ck/stats.py` and `docs/telemetry.md`: the status in the events of a bug and of `checked`.
- `modules/module-gates/commands/review.md` and the agent `ck-gates-reviewer`: they judge the listed files.
- ADR 0023, the READMEs of both modules, `docs/security.md`, `CHANGELOG.md`, `scripts/behavior.py`.
- Users: everybody who finishes a task that changed an existing test.

### Consumers

- `ck info --stats` (`src/ck/stats.py`) counts finished and proven tasks from the events `finish`, `verify` and `checked`. Today it takes
  an event without a status as proven, so the new cases need the status in the event.
- `/ck:review` and `ck-gates-reviewer` read what `finish` and `verify` print.
- The stop hook of `module-gates` runs its own verifiers and does not read these results.

### Constraints

Standard library, Linux, macOS and Windows. The files, the index and the branch of the user stay as they are (ADR-0022). No
agent can give the confirmation of the human (ADR-0018). A task that changed no existing test pays nothing.

### Terms

- **Starting version**: the commit the task started from, unchanged. This is not the old version of ADR-0022, which has the test files of
  the final version.
- **Test files here**: the patterns of `module-paths` and those of `module-gates` together, and test data: files in `__snapshots__/`,
  `testdata/`, `fixtures/`, `__fixtures__/`, and `*.snap`, `*.golden`. This list serves only the old tests; the proof of ADR-0022 keeps its own.
  A file named in the form `tests inside the code` counts when it fits a pattern.
- **Old tests**: all test files of the starting version.
- **Changed old test**: an old test whose content differs in the final version, or which is not there any more (also after a rename).
- **Mixed version**: the final version without its test files, with the old tests in their place.
- **Hold**: the test command passes on the mixed version.

### Open questions

none

## Requirements

1. **The old tests run on the new code.** When the task changed an old test or added a `conftest.py`, `finish` (feature, quick change) and
   `verify` (bug) run the test command on the mixed version, in a copy. The new tests are not in it, so they cannot fail because of an old helper.
   Without such a change nothing runs, and the record says so.
   Acceptance: a weakened, a deleted and a renamed old test each start the run; a changed snapshot and a new `conftest.py` do too; a file named as
   `tests inside the code` that is a test file as well; a task that only adds other test files starts none; a new test that needs a changed helper does
   not spoil the run; the files of the user are untouched; the old version, the refusals of `break` and the missing check of ADR-0022 stay the same.
   Test: `tests/test_proof.py`
2. **The task cannot choose the command.** It is read from the starting version: `paths.proof.oldTests` in its `adlc.config.json`, else
   `gates.verify.commands.test` there, else the test command that `ck init --facts` finds in its files. Settings of the machine and of the user are not
   read, so everybody gets the same command. The agent gives none. No command, or a file that cannot be read: "cannot tell".
   Acceptance: the three sources in this order; a task that changes the setting, or adds a `package.json` with a test script that always passes, still
   gets the command of the starting version; a personal setting changes nothing; a damaged file does not lead to the next source.
   Test: `tests/test_proof.py`
3. **Four results, and only one of them is quiet.** `hold`: the run passes. `flaky`: it fails, and passes when it is made again. `broken`: it fails
   twice, while the command passes on the final version and on the starting version. `cannot tell`: everything else, with the reason (a timeout, the
   command does not start in the copy, it fails already on the starting version or on the final one). The additional runs are made only after a
   failure. The setting `paths.proof.oldTestsTimeout` limits each run (900 s by default), apart from the limit for one test.
   Acceptance: each result with its reason; a feature with a new test that fails first and a broken old test gives `broken`; the second run is not
   taken from the stored results; a first run that passes is the only one; the timeout names its setting; the message of "cannot tell" names
   `paths.proof.oldTests` as the way to a command that works in a copy.
   Test: `tests/test_proof.py`
4. **What ran is visible.** With every result `finish` and `verify` print the command and the last lines of its output, so a command that ran no test
   can be seen.
   Acceptance: the end of the output with `hold`, and with a failure the part with the error.
   Test: `tests/test_proof.py`
5. **A change of an old test can be approved in advance.** The spec of a feature may have a section `## Changed tests` before `## Spec review`, with one
   line for each file: `- <test file>: <why its old version no longer applies>`. The hash covers it, and the human sees it before the approval, next
   to the weaker forms of `Test:`. In the mixed version these files are taken from the final version, all the others stay old.
   `spec-check` refuses a file that is not an old test, a line without a reason, a folder, a pattern, the section twice or after `## Spec review`. For a
   file that other tests load (`conftest.py`, a helper without tests, test data) the human also reads that it changes all of them.
   Acceptance: an approved file does not make the result `broken`; another weakened file next to it still does; each refusal; a changed section
   ends the approval; the additional sentence for a shared file.
   Test: `tests/test_paths.py`
6. **Everything except `hold` goes to the human, on all three paths.** The proof is saved as before, but the status is `to check`. The message shows the
   changed old tests, the command, the result, its reason and `checked <hash>`. One confirmation covers also the requirements checked by hand, and the
   message lists both. The hash covers the final version, the result and the text of the task: the spec as in the approval; for a bug the title, Current,
   Expected and Unchanged; for a quick change the title and the DoD. The confirmation follows ADR-0022: only the human, in the conversation or in the
   terminal, and a change of the files ends it. After it the task has the status that the proof gave: `done`, `verified` or `done, not proven`.
   A bug or a quick change that rightly changes an old expectation also asks the human: only a feature has an approval before the work.
   Acceptance: each path with `broken`; `finish --unproven`; a feature with a check by hand as well; the agent cannot confirm; an old message does not
   work; a second `finish` or `verify` ends the permission given before; the end of a turn does not block a bug with `to check` for the missing
   verification, but still wants the task file and the test in the commit; after `checked` each path has its own status.
   Test: `tests/test_paths.py`
7. **A change that was not needed is shown.** When the old tests hold and the change removed lines from an old test, `finish` and `verify` name the file and
   the number of these lines: the old version still passes, so either the change was not needed or the test got weaker. It is a note, not a
   refusal, because a program cannot tell a clean-up from a weakening. Files from `## Changed tests` are not in it: the human knows them already.
   `/ck:review` and `ck-gates-reviewer` have to judge each named file, for a bug and a quick change too.
   Acceptance: a weakened assertion and a removed case are named; a file with only added lines and an approved one are not; the texts of the command
   and the agent.
   Test: `tests/test_paths.py`
8. **The result can be read by a program and becomes out of date.** Each task file gets one JSON line about the old tests: files, command, result,
   reason. Every `finish` and `verify` writes it again. A change after the proof takes the status back as before.
   Acceptance: the line for each result and for a task without a changed old test; `test`, `break` and `resume` neither report this line as damaged
   nor lose it; a task file without it stays readable; a spec in the old format finishes as today, without the run; an old test weakened after
   `finish` takes the status back at the end of the turn.
   Test: `tests/test_paths.py`
9. **The statistics stay true.** The events of `verify` and `checked` have the status. A task with `to check` counts as finished only after `checked`, and one
   confirmed as `done, not proven` does not count as proven.
   Acceptance: a bug and a quick change through `to check`; each status after `checked`; events of the earlier versions count as today.
   Test: `tests/test_stats.py`
10. **The documents say what this does not show.** ADR 0023 names the limits: an old test says nothing about behavior that it never checked; tests inside a
   code file cannot be separated from it; what the command starts (a script, `package.json`, a `Makefile`, the configuration of the test runner) comes
   from the final version, and `module-gates` notices only some of these files; a command that runs no test, or chooses the tests by the changes in
   git, can pass without checking anything; test data in other places count as code; an added early `return` is not a removed line; a test weakened in a
   commit before `start` belongs to the starting version. The README of the module gives the cost: at least one run of the whole suite for each task that
   touches an old test file, also when it only adds a case.
   Acceptance: a test finds each limit in the ADR, and the settings and the cost in the README.
   Test: `tests/test_paths.py`

## Unchanged

- A task that changed no old test finishes as before, with the same number of runs: `docs/adr/0022-done-means-proven.md`.
- The proof of each requirement, of a bug and of a quick change, with its own list of test files: `modules/module-paths/hooks/proof.py`.
- Test protection of `module-gates` (removed tests, skip markers): `modules/module-gates/hooks/scope.py`.
- Specs without the section `Changed tests` keep their hash and approval: `docs/adr/0018-approval-in-chat-and-resume.md`.
- A permission for `approve` does not work for `checked`, nor the other way round: `docs/adr/0018-approval-in-chat-and-resume.md`.

## Plan

1. `proof.py`: the list of test files for the old tests, the mixed version, the command of the starting version, the four results with a second run
   past the stored results; tests in `tests/test_proof.py`.
2. `config.schema.json`: `proof.oldTests` (only from the project) and `proof.oldTestsTimeout`.
3. `feature.py`: the section `Changed tests` in `spec-check`, in the list for the human and in the mixed version.
4. `finish` and `verify`: the record and its reader, the status `to check` with the status to return to, the note about removed lines.
5. `checked`, `waits_for` and the hooks for a bug and a quick change; the stop hook; removing an earlier permission.
6. `src/ck/stats.py`, `docs/telemetry.md`: the status in the events; tests in `tests/test_stats.py`.
7. Review texts, skills, ADR 0023, READMEs, `docs/security.md`, changelog, version of the module; `tests/test_language.py`, `tests/test_docs.py` and the
   mock scenarios for claude, codex and gemini in `scripts/behavior.py` have to pass.

## Spec review

(written by `paths.py spec-review` after a review by a fresh agent)

## Approval

(given by the human: the message `approve <hash>` in the conversation, or `paths.py approve` in their terminal)
