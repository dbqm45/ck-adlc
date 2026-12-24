# Feature: Done means proven

Path: feature
Status: approved
Base: 6d0acc15981488c294f768f6bbe86c9e3ad41805
Start: 2026-12-24T08:28:41+00:00

## Intent

### Problem

A task can end as done without a proof. Four gaps, the third one confirmed by running it:

- a feature: a saved test shows only what happened when the agent saved it. A test that passes before the change may check
  nothing, and code written first can be taken out for a moment to get a record;
- a feature: a requirement checked by hand counts as done although nobody confirmed that it was checked;
- a bug: `verify` runs the test as it is now. After `repro` the assertion was removed and a comment was added to the code:
  the task became `verified`, and the function still returned the wrong value;
- a quick change: `finish` marks it as done and does not say whether anything was run.

### Outcome

`done` and `verified` mean one of two things: the harness made the proof itself, on the final test and the final code, or a
human confirmed the check. Everything else ends with another status, `done, not proven`, in the file and in the message to the human.

### Affected

`modules/module-paths` (feature, bug and quick paths, skills, spec reviewer), the command `/ck:review` and its agent in
`modules/module-gates`, the statistics in `src/ck/stats.py`, documents and the mock scenarios.

### Consumers

Agents that follow the path skills; humans who approve and check; `/ck:review`; the statistics of `ck info --stats`, which will count
finished tasks. Nobody uses `Format: 2` yet: module-paths 0.7.0 is neither released nor turned on anywhere, so its rules can
change in place.

### Constraints

Python 3.10+, standard library only; Linux, macOS and Windows; any language and test runner. To make a proof the harness never
changes the files, the index or the branch of the user; only caches inside linked dependency folders can change.

### Terms

- **final version**: the working tree with new files, without the task files, the files that git ignores and generated files
  (`GENERATED`, as in the size of a change).
- **old version**: the commit the task started from, with the test files of the final version added, and without those that
  the final version deleted.
- **test files**: files with a test name or folder (`TEST_FILE`) and the files named in the lines `Test:`, except those of the form
  `tests inside the code` (requirement 3). Those are code: they are not added to the old version, and any break may touch them.
- **break**: a small change of the code, saved as a diff, after which the test has to fail.
- **copy**: a temporary `git worktree` outside the repo, removed after the run.
- **fails for the given reason**: the command ran, ended with an error, and the output has the expected fragment. A missing tool and a
  timeout are never such a failure. In `break`, `finish` and `verify` the fragment may not be in the output of the passing run on the
  final version, because then it shows nothing.
- **failure to load**: the code or the test does not load; recognized by known messages of syntax, import and compile errors.

### Open questions

none

## Requirements

1. **Proofs are made in a copy.** The final and the old version become git trees through a temporary index, and every run has a
   fresh copy of its tree, so no compiled file of an earlier run can hide a difference. The hooks of git are off in it, and a timeout ends the whole group of processes. Dependency
   folders outside git (`node_modules`, `.venv`, `venv`, at every level) are linked into the copy. Two new settings:
   `paths.proof.prepare`, a command that runs in every copy instead of the links (`npm ci`, `uv sync`) and gets the original
   folder in `CK_PROOF_SOURCE`, and `paths.proof.timeout`, an object with the limit of one run and of one `prepare` (`{"seconds": 300}`). A link can lead back to the original
   code, so the messages "passes on the final version only outside the copy", "passes on the old version" and "the break was not noticed" name this setting as a
   possible way out.
   Acceptance: a new file, a deleted file, a binary file and a name with a space and a letter outside ASCII are in the copy; ignored
   and generated files are not; `git status`, the index and the list of worktrees are the same after a pass, a failure, a
   timeout and an interrupt; `prepare` runs in each copy, can copy an ignored file, and its failure stops the proof.
   Test: `tests/test_proof.py`
2. **`test` no longer depends on the moment.** `paths.py test` runs the test on the old version instead of the working tree: the
   first form has to fail there for the given reason, the form `passes before the change` has to pass there. So the answer is
   the same before and after the code is written, and the advice to take code out for a moment disappears from the messages,
   the skill and ADR 0021. When the run with all test files fails and this is not the expected result (one new test can stop a whole
   package from compiling), it is repeated with only the files named in `Test:` of this requirement; the record says which one counted.
   A test that passes on the old version is not tried again: this result is final.
   `--with <file>` adds a file that the test needs, for example the settings of a new test runner; it is in the record and in the lists
   of requirement 9, and no break may touch it.
   Acceptance: the same record with and without the finished code; a test that passes on the old version is refused also when the
   working tree has no code yet; a second test file that does not load does not spoil the first one; a test that passes with all files is not saved because of a
   missing helper; `--with`; a timeout is refused also
   with the expected fragment "timed out".
   Test: `tests/test_proof.py`
3. **Tests inside a code file are a form of their own.** A fourth form of the line is `Test: <file>, tests inside the code`. Such a file cannot be
   split into the old and the new part, so there is no run on the old version, and the break of requirement 4 is the
   whole proof. The human sees this form before the approval, like the two weaker ones. For the other forms a file without a test
   name that exists in the old version is refused, with the name of this form.
   Acceptance: an existing and a new file with tests inside go through the whole path; the list for the human has the form;
   a code file named in the first form is refused by `spec-check`.
   Test: `tests/test_proof.py`
4. **Every tested requirement has a break that its test notices.** `paths.py break --requirement N --patch <file> --expect
   "<message fragment>"` saves a diff in the record of the requirement (`-` reads it from the input; a file inside the final version is
   refused, because it would be a part of the change). In a copy of the final version with this diff the test has to fail for
   the given reason. A break may change, add and delete files. It is refused when it does not apply, changes
   nothing, or touches a test file (except the form of requirement 3), a dependency file or folder, or a task file; and when the test passes ("this test does not check its
   requirement") or it is a failure to load. For a
   requirement about loading itself, `--load` allows the last case and is shown to the human. A new `test` removes the break of its requirement.
   Acceptance: a test without an assertion is refused with a break that changes a result; each refusal has a test; the diff is read back unchanged, also with lines
   that look like a heading or a code block.
   Test: `tests/test_proof.py`
5. **`finish` makes the whole proof again.** For each requirement with a test it runs the saved command on the final version (passes),
   on the old version (as in requirement 2) and on the final version with the break (as in requirement 4). The same command on the
   same version runs once. Any other result, a missing record or a missing break refuses with the numbers of the requirements
   and the reason of each. No earlier run of `test` or `break` counts as a result. The section `Tests` gets the
   results of each requirement and the hash of the final version. The fingerprint of a record covers its break, the expected
   fragments and the options, so an edited break does not run; `resume` prints them in full.
   Acceptance: a test weakened after `test` and `break` is refused; code to which the break no longer applies is refused with
   the advice to save a new one; two requirements with one command run it once per version; a break edited in the file is not applied;
   a task resumed in another clone finishes without new records.
   Test: `tests/test_proof.py`
6. **A check by hand is confirmed by a human.** When a spec has requirements with `manual`, `finish` ends with the status
   `to check`, lists them and shows the message `checked <hash>`; the hash covers the spec and the final version. Only this
   message, newer than the last `finish`, with the same proof of who sent it and the same setting `paths.approve.inChat` as for the approval, or `paths.py checked` in the
   human's terminal, gives the status `done` and writes when and how it was confirmed. A permission for `approve` does not
   work for `checked`, nor the other way round. The commit is possible before it. A new task in the same repo needs `--replace`;
   the file then stays `to check`, and `resume` with a new approval and `finish` leads back to it.
   Acceptance: `finish` does not give `done`; the agent cannot confirm by itself, with an old message, or with the message of the
   approval; after a change of the code the message is refused; both ways of the human give `done`; the way through `--replace` and `resume`.
   Test: `tests/test_paths.py`
7. **`verify` of a bug uses the old version too.** The final test has to pass on the final version and to fail for the reason
   saved by `repro` on the old version. The second attempt of requirement 2 uses the test files that were new or changed when `repro`
   ran; `repro` saves their names. `repro` and `verify` refuse a failure to load, because a bug has no break; `--load` allows it for a
   bug in loading itself, and it is in the file and in the message for the human.
   Acceptance: the example from Problem (assertion removed, comment added) is refused; a test that only imports a new name is refused; a real fix is `verified`; a test
   improved after `repro` that still shows the bug is accepted.
   Test: `tests/test_proof.py`
8. **A change that was not proven says so.** `finish` of a quick change needs `--cmd "<command>"` with an optional `--expect`, or `--unproven "<reason>"`. The
   command has to pass on the final version, and it also runs on the old one. The status is `done` only when it fails
   there for the reason given in `--expect` and this is not a failure to load. In every other case (it passes there too, it did not run, there is no
   `--expect`, `--unproven`) the status is `done, not proven`; the reason is in the file and in the message for the human. A spec in the old format finishes
   without records as before, but with this status too. `ck info --stats` counts it as a finished task and shows how many were not proven.
   Acceptance: `finish` without an option and with a failing command is refused; each way to both statuses, in the file and in the
   message, also for a missing tool on the old version; the old spec; the count.
   Test: `tests/test_paths.py`
9. **The human and the reviewer see what a program cannot judge.** `finish` prints for each requirement its text, test, command and
   break side by side, with notes about: a command that does not name the test file, a form without the old version, `--with`, `--load`. `/ck:review`
   and the agent `ck-gates-reviewer` get the same list: does the break hit the behavior of this requirement, does the
   test fail because of it, does it check the result or only reach the code (a break that raises an error or removes a name), does a break in a file with tests
   inside leave the tests alone. A break beside the point is an important comment. The spec
   reviewer, who works before the breaks exist, judges only the lines `Test:`.
   Acceptance: the list in the output of `finish`; the texts of the command, the agent and the skill.
   Test: `tests/test_paths.py`
10. **A change after the proof makes it out of date.** After `finish` or `verify` the end of a turn compares the final version with the hash
    of the proof, also after a commit, as long as the task is the active one and the task file is not yet on the main branch. It
    counts on every branch where the task file is in the working tree. The comparison does not need the base commit. When they differ, the hook first writes the earlier status (`approved`, `reproduced`, `open`) in the state and in the file, and then blocks with the
    command that makes the proof again. It also blocks and corrects the file when the file says `done` or `verified` and the state does not. It runs no tests itself. `finish`, `test` and `break` work after `to check` and `done` as long as the approval covers
    the spec.
    Acceptance: a fix after `/ck:review`, also after the commit, blocks the end of the turn and the file does not say `done`; a change of only the task
    file, a branch without the task file and work after the merge do not block; a new branch made after `finish` and a fix added with `--amend` still do; a status written by hand is corrected; the proof made again gives `done`.
    Test: `tests/test_paths.py`
11. **All three task files can be read by a program.** `start` writes `Base:` and `Format: 2` in every task file, and the records of a bug and of a quick change are
    lines of JSON like those of a feature: command, expected fragment, results, hash. Files without them stay readable as before.
    Acceptance: the fields after `repro`, `verify` and `finish`; a bug started before the change is still verified, with the
    rule of requirement 7.
    Test: `tests/test_paths.py`
12. **Documents say what is proven and what is not.** ADR 0022, notes in ADR 0012, 0015 and 0021, README of both modules, the path
    skills, `docs/security.md`, `docs/telemetry.md`, the feature diagram, `CHANGELOG.md`, versions of both modules. They name the limits: a
    program cannot judge whether a test checks the right thing; the list of messages about code that does not load is not
    complete; one break shows that one test notices it, not all of them; a test that deliberately recognizes the copy is not
    detected; a shared database keeps its state between the runs; submodules are not filled in; a break that raises an error shows that the test reaches the code, not that it checks the result; who
    works directly on the main branch has the check of requirement 10 only until the commit; until the next specification no
    program checks the status in a committed file or in the file of a task that is no longer active; the proof takes three runs per
    requirement, four with a second attempt.
    Acceptance: `python scripts/verify.py test` with the language and docs tests; the mock scenarios of the three paths pass for
    claude, codex and gemini.
    Test: manual, the human reads the list of limits in ADR 0022

## Unchanged

- Only the human approves a spec, with the same message and the same proof of who sent it: `docs/adr/0018-approval-in-chat-and-resume.md`.
- A spec in the old format keeps its hash, its approval and its way to the end without records: `docs/adr/0021-a-test-for-every-requirement.md`.
- What the hash of a spec covers, in both formats: `modules/module-paths/hooks/feature.py`.
- `repro` of a bug refuses when the code has already changed: `modules/module-paths/hooks/paths.py`.
- The limits of a quick change and its referral to the human: `docs/adr/0012-quick-change-limits.md`.
- The verifiers at the end of a turn and their comparison with the base: `modules/module-gates/hooks/stop.py`.
- Implementation in a new session after one approval of the spec and the plan: `docs/adr/0015-feature-path.md`.

## Plan

1. `modules/module-paths/hooks/proof.py` (new): trees, copies, links, `prepare`, one run on one version. Tests in
   `tests/test_proof.py` (new). The settings in `modules/module-paths/config.schema.json`.
2. `test`, `break`, the form of requirement 3 and `finish` of a feature in `modules/module-paths/hooks/feature.py`; the tests of
   `test` and `finish` in `tests/test_paths.py` follow the new rules.
3. `start`, `repro`, `verify` and `finish` of a quick change in `modules/module-paths/hooks/paths.py`; the status in `src/ck/stats.py`.
4. The status `to check` and the command `checked`, on the code of `approve` in `modules/module-paths/hooks/feature.py`.
5. The rule of requirement 10 in the stop hook.
6. The path skills in `modules/module-paths/skills/`, the spec reviewer, `modules/module-gates/commands/review.md`,
   `modules/module-gates/agents/gates-reviewer.md`, `modules/module-gates/review/REVIEW.md`, ADR 0022, both README files,
   `docs/security.md`, `docs/telemetry.md`, the diagram, `CHANGELOG.md`, `scripts/behavior.py`.
7. Lint, all tests, mock behavior; Windows and macOS in CI.

Not included, each with a reason:

- a command that repeats the proof from a committed file in CI: a specification of its own, next, because it runs commands from
  a file that anyone could have edited; requirement 11 prepares the data for it;
- a hook that rejects code before the first red test: the proof no longer depends on the order, and the hook would block
  honest work such as adding the first test runner;
- breaks made by the program itself.

## Spec review

2026-12-24T08:40:23+00:00, verdict **ok**, hash `6d20d68f851dfd86`

Third review. For the implementer: save the hash also for `done, not proven` (requirement 10); a bug started before the change has no second attempt, and the message says so; a refused verify first advises a separate file for a new test, and names --load only for a bug in loading itself; timeout and links on Windows name paths.proof.prepare; --with a file that the break changes is refused; leave out only new files that match GENERATED; new status names in DONE, unfinished, cmd_resume, first_message and phases; compute the tree hash of checked in the command, not in the hook; ADR 0018 needs a note; the bug skill sends bugs with tests inside code files to the feature path.

## Approval

2026-12-24T08:41:05+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `6d20d68f851dfd86`

Changing the spec after approval requires a new review and approval.

