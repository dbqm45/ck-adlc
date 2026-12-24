# Feature: Old tests on new code

Path: feature
Status: done
Format: 2
Base: e7a0af7258824ffe1376226a8d1cfa4ce697f3aa
Start: 2026-12-24T14:05:59+00:00

## Intent

### Problem

A task may change a test that existed before, and nothing says whether the change made it weaker. module-gates finds removed tests and new skip markers, and the proof of ADR-0022 covers the tests of the new requirements. An old assertion changed from 'equals 10' to 'is not empty' passes both.

### Outcome

When a task changed or deleted an existing test file, or added a file that can switch old tests off, the harness runs the old tests on the new code. Green: the behavior they protect is still there. Everything else goes to the human, or was named in the approved spec.

### Affected

- `modules/module-paths/hooks/proof.py` (versions and results), `feature.py` and `paths.py` (`spec-check`, `finish`, `verify`, `checked`,
  `resume`, the hooks), `config.schema.json` (three settings), the path skills, the agent `ck-paths-spec-reviewer`, which judges `Changed tests`.
- `docs/telemetry.md`: the status in the events of a bug and of `checked`. `src/ck/stats.py` reads it already.
- `modules/module-gates/commands/review.md` and the agent `ck-gates-reviewer`: they judge the listed files.
- ADR 0023, the READMEs of both modules, `docs/security.md`, `CHANGELOG.md`, `scripts/behavior.py`,
  `docs/architecture/diagram-feature.html`, the versions of both modules.
- Users: everybody who finishes a task that changed an existing test.

### Consumers

- `ck info --stats` (`src/ck/stats.py`) counts finished and proven tasks from the events `finish`, `verify` and `checked`. Today it takes
  an event without a status as proven, so the new cases need the status in the event. It does not know
  `verified`, also in the released versions of the core that the module works with.
- `/ck:review` and `ck-gates-reviewer` read what `finish` and `verify` print.
- The stop hook of `module-gates` runs its own verifiers and does not read these results.

### Constraints

Standard library, Linux, macOS and Windows. The files, the index and the branch of the user stay as they are (ADR-0022). No
agent can give the confirmation of the human (ADR-0018). A task without a reason for the run (Terms) pays nothing.

### Terms

- **Starting version**: the commit the task started from, unchanged. This is not the old version of ADR-0022, which has the test files of
  the final version.
- **Test files here**: the patterns of `module-paths` and those of `module-gates` together, the setting `paths.proof.testFiles` of the starting
  version (patterns as in `paths.riskPaths`), and test data: files in `__snapshots__/`, `__mocks__/`, `testdata/`, `fixtures/`, `__fixtures__/`, and
  `*.snap`, `*.golden`. This list serves only
  the old tests; the proof of ADR-0022 keeps its own. A file named in the form `tests inside the code` counts when it fits a pattern.
- **Old tests**: all test files of the starting version. **Old content**: that of one file in the starting version.
- **Changed old test**: an old test whose content differs in the final version, or which is not there any more (also after a rename). A change
  of the file mode alone is not one.
- **Switch file**: a file that the task adds and that a test runner loads by itself: among the test files `conftest.py`,
  `__init__.py` and the test runner configurations from the list `VERIFIER_FILE` of `module-gates`; and anything in `__mocks__/`.
- **Reason for the run**: at least one changed old test or switch file.
- **Mixed version**: the final version without its test files, with the old tests in their place; the files approved under `Changed tests` are taken
  as the approval says.
- **Hold**: the test command passes on the mixed version.

### Open questions

none

## Requirements

1. **The old tests run on the new code.** With a reason for the run, `finish` (feature with `Format: 2`, quick change) and `verify` (bug) run the test command on the mixed
   version, in a copy. The new tests are not in it, so they cannot fail because of an old helper. Without a reason nothing runs, and the record says so.
   Acceptance: a weakened, a deleted and a renamed old test each start the run; a changed snapshot, each kind of switch file and a file that fits
   `paths.proof.testFiles` do too; a file named as `tests inside the code` that is a test file as well; a task that only adds other test files, or
   changes only a file mode, starts none; a new test that needs a changed helper does not spoil the run; a new mock that hides an error does not give `hold`; the files of the user are untouched; the
   versions of ADR-0022, the refusals of `break` and the check for a missing file stay the same.
   Test: `tests/test_proof.py`
2. **The task cannot choose what runs.** Everything about this run is read from the starting version. The command: `paths.proof.oldTests` in its
   `adlc.config.json`, else `gates.verify.commands.test` there, else the test command that `ck init --facts` finds in its files. From the same file come
   `paths.proof.prepare`, `paths.proof.testFiles`, `paths.proof.oldTestsTimeout` and `paths.dir`; without that file the defaults and the facts count. Settings of the machine, of the user and of the organization are not read, so
   everybody gets the same run. The agent gives nothing, and `PYTEST_ADDOPTS` does not reach the run. The result is "cannot tell" when there is no
   command, when it is empty, when `adlc.config.json` cannot be read, and when the core
   of ck is needed for the facts and cannot be loaded.
   Acceptance: the three sources in this order; a task that changes one of these settings, or adds a `package.json` with a test script that always
   passes, gets the run of the starting version; a personal setting and `PYTEST_ADDOPTS` change nothing; each of the four cases of "cannot tell"; a repo without `adlc.config.json`; a command
   from the settings works without the core.
   Test: `tests/test_proof.py`
3. **Four results, and only one of them is quiet.** `hold`: the run passes. `flaky`: it fails, and passes when it is made again. `broken`: it fails
   twice, while the command passes on the final version and on the starting version. `cannot tell`: everything else, with the reason: a timeout
   (without a second run), a copy that cannot be made, a failed `prepare`, a command that does not start, one that fails already on the starting version
   or on the final one. The additional runs are made only after a failure, at most four in all. `paths.proof.oldTestsTimeout` limits each run (900 s by
   default), apart from the limit for one test.
   Acceptance: each result with its reason; a feature with a new test that fails first and a broken old test gives `broken`; the second run is not
   taken from the stored results; a first run that passes is the only one; the timeout names its own setting; the message of "cannot tell" names
   `paths.proof.oldTests` and, like the timeout, says that a change of the setting works from the next task on.
   Test: `tests/test_proof.py`
4. **A bad result cannot be repeated away.** `flaky` and `broken` are kept for the mixed version and the command, in a local file of their own next to
   the state of the task, so `clear`, `start` and `resume` do not remove them. The next `finish` or `verify` with the same mixed version does not run the
   old tests again and gives the same result. The proofs of the task itself are repeated as before.
   Acceptance: a second `finish` after `flaky`, also in a new task on the same files, does not run the old tests and still asks the human; after a
   change of the code, or an approval under `Changed tests`, the run is made again; `cannot tell` is tried again.
   Test: `tests/test_paths.py`
5. **What ran is visible.** With every result `finish` and `verify` print the command and the last lines of its output, so a command that ran no test
   can be seen.
   Acceptance: the end of the output with `hold`, and with a failure the part with the error.
   Test: `tests/test_proof.py`
6. **A change of an old test can be approved in advance.** The spec of a feature may have a section `## Changed tests` before `## Spec review`, with one
   line for each file and a reason after the colon: `- <old test>: …` (taken from the final version), `- <old test>, deleted: …` (left out),
   `- <old test>, moved to <new file>: …` (the new file in place of the old one) and `- <new file>, new: …` (a new file that one of these needs). All other
   old tests keep their old content, and an approved file whose final state is another one than the line says counts as not approved. The hash covers the
   section, and the human sees it before the approval, next to the weaker forms of `Test:`.
   `spec-check` refuses a file that is not an old test, an old test as the new file of the last two forms, a line without a reason, a folder, a pattern, the section twice or
   after `## Spec review`. For a file that other tests load (`conftest.py`, a helper without tests, test data) the human also reads that it changes
   all of them.
   Acceptance: each of the four forms; an approved file deleted without the word `deleted` is `broken`; an approved test with a new helper passes; another
   weakened file next to an approved one is still found; each refusal; a changed section ends the approval; the sentence for a shared file; the text of the agent `ck-paths-spec-reviewer` asks for a judgment of each line.
   Test: `tests/test_paths.py`
7. **Everything except `hold` goes to the human, on all three paths.** The proof is saved as before, but the status is `to check`. The message shows the
   changed old tests, the switch files, the command, the result, its reason and `checked <hash>`. One confirmation covers also the requirements checked by
   hand, and the message lists both. The hash covers the final version, the word of the result, the list of files and the text of the task: the spec as in the
   approval; for a bug the title, Current, Expected and Unchanged; for a quick change the title and the DoD. `checked` takes the
   result and the files from the local state and the text from the task file, so an edited record changes nothing and an edited text ends the confirmation. The confirmation follows ADR-0022: only the human, in the conversation or in the terminal, and a change of the files ends it. After
   it the task has the status that the proof gave: `done`, `verified` or `done, not proven`. A bug or a quick change that rightly changes an old
   expectation also asks the human: only a feature has an approval before the work.
   Acceptance: each path with `broken`; `finish --unproven`; a feature with a check by hand as well; the agent cannot confirm; an old message does not
   work; an edited record in the task file changes nothing, an edited DoD or spec ends the confirmation; a second `finish` or `verify` ends the permission given before; the end of a turn does not block
   a bug with `to check` for the missing verification, but still wants the task file and the test in the commit; a quick change with `to check`
   that is over the limits still gives the message of ADR-0012 once and keeps its status; after `checked` each path has its own status.
   Test: `tests/test_paths.py`
8. **Changes of old tests are named for the review.** With `hold`, `finish` and `verify` name three lists, each with the number of removed lines (for a binary
   file only the name): files whose old content still passes, so either the change was not needed or the test got weaker; switch files,
   and changed files of the same kinds, also with only added lines, because they can switch old tests off in the final version; and files approved in advance,
   with their reason, because the human approved the reason and not the content. It is a note, not a refusal: a program cannot tell a clean-up
   from a weakening. `/ck:review` and `ck-gates-reviewer` have to judge each named file, for a bug and a quick change too.
   Acceptance: a weakened assertion and a removed case are in the first list; a file with only added lines is not; a new `conftest.py` that skips every test and `collect_ignore` added
   to an old one are in the second; an approved file that was emptied is in the third; the texts of the command and the agent.
   Test: `tests/test_paths.py`
9. **The result can be read by a program and becomes out of date.** Each task file gets one JSON line about the old tests: files, command, result,
   reason. Every `finish` and `verify` writes it again. A change after the proof takes the status back as before.
   Acceptance: the line for each result and for a task without a reason for the run; `test`, `break` and `resume` neither report this line as damaged
   nor lose it; a task file without it stays readable; a spec in the old format finishes as today, without the run, and the message says that its changed
   old tests did not run; an old test weakened after `finish` takes the status back at the end of the turn.
   Test: `tests/test_paths.py`
10. **The statistics stay true.** An event that ends in `to check` has this status, and `checked` has `done` or `done, not proven`; a verified bug has no status in
   its event, as today, so the released versions of the core count it. A task with `to check` counts as finished only after `checked`, and one confirmed as
   `done, not proven` does not count as proven.
   Acceptance: the log written by the real commands for a bug and a quick change through `to check`, read by `ck info --stats` (a written event
   would not show that the commands send it); events of the earlier versions count as today.
   Test: `tests/test_stats.py`
11. **The documents say what this does not show.** ADR 0023 supplements points 1, 5 (only a bad result of the old tests is
   kept) and 7 of ADR-0022 and names the limits: an old test says nothing about
   behavior that it never checked; tests inside a code file cannot be separated from it; tests, helpers and test data that fit no pattern are code until
   `paths.proof.testFiles` names them; what the command starts (a script, `package.json`, a `Makefile`, the configuration of the test runner outside the
   test folders) comes from the final version, and `module-gates` notices only some of these files; variables of the shell other than `PYTEST_ADDOPTS` reach
   the run; a command that runs no test, or chooses the tests by the changes in git, can pass without checking anything; an added early `return` is not a
   removed line; any edit allows a new run after `flaky`, and `cannot tell` is always tried again; a test weakened in a commit before `start` belongs to the starting version. The README gives the cost: at least one run of the whole
   suite for each task that touches an old test file, also when it only adds a case or changes a document in a folder like `spec/`; that the runs can take longer than the
   shell of an agent waits; that the policy of an organization does not give the command; and which tasks go to the human although nothing is wrong: a suite
   that is red at the start or does not run in a copy, tests changed by others and merged into the branch during the task, and production code in a folder
   with the name of a test folder (`src/testing/`).
   Acceptance: a test finds each limit in the ADR, and the settings, the cost and these tasks in the README.
   Test: `tests/test_paths.py`

## Unchanged

- A task without a reason for the run (Terms) finishes as before, with the same number of runs: `docs/adr/0022-done-means-proven.md`.
- The proof of each requirement, of a bug and of a quick change, with its own list of test files: `modules/module-paths/hooks/proof.py`.
- Test protection of `module-gates` (removed tests, skip markers): `modules/module-gates/hooks/scope.py`.
- Specs without the section `Changed tests` keep their hash and approval: `docs/adr/0018-approval-in-chat-and-resume.md`.
- A permission for `approve` does not work for `checked`, nor the other way round: `docs/adr/0018-approval-in-chat-and-resume.md`.

## Plan

1. `proof.py`: the list of test files for the old tests, switch files, the mixed version, the settings and the command of the starting version (the core loaded as `load_core` in
   `module-gates` does), the
   four results with a second run past the stored results; tests in `tests/test_proof.py`.
2. `config.schema.json`: `proof.oldTests`, `proof.testFiles` and `proof.oldTestsTimeout`, all only from the project.
3. `feature.py`: the section `Changed tests` in `spec-check`, in the list for the human and in the mixed version.
4. `finish` and `verify`: the record and its reader, the kept bad result, the status `to check` with the status to return to, the three lists; the check
   that no file changed meanwhile comes after the run of the old tests.
5. `checked`, `waits_for` and the hooks for a bug and a quick change; the stop hook; removing an earlier permission.
6. The status in the events, `docs/telemetry.md`; tests in `tests/test_stats.py`.
7. Review texts, skills, the agent that reviews specs, ADR 0023, READMEs, `docs/security.md`, the diagram, changelog, versions of the modules;
   `tests/test_language.py`, `tests/test_docs.py` and the mock scenarios for claude, codex and gemini in `scripts/behavior.py` have to pass.

## Spec review

2026-12-24T14:29:11+00:00, verdict **ok**, hash `cc218833238487e8`

Fourth round of review (two rounds ended in a conflict, all their notes were taken in). ok: the new wording brings no contradiction between Terms, Requirements 1, 2, 4, 8, 11 and the Plan; nothing has to be fixed before the approval. The last round read the changed places and their context; the round before it read the whole spec.

## Approval

2026-12-24T17:10:50+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `cc218833238487e8`

Changing the spec after approval requires a new review and approval.

## Tests

```json
{"requirement": 1, "text": "d0cbb06b54a2309c", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_proof.OldTestsOnThePath.test_the_old_test_runs", "expect": "'Old tests on the new code: broken' not found", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:46+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/proof.py\n+++ b/modules/module-paths/hooks/proof.py\n@@ -470,7 +470,7 @@\n                 old.pop(a[\"file\"])\n             if a[\"form\"] != \"deleted\":\n                 old[a[\"new\"] or a[\"file\"]] = self.files[a[\"new\"] or a[\"file\"]]\n-        return write_tree(self.root, [ln for f, ln in self.files.items() if not self.is_test(f)] + list(old.values()))\n+        return self.final\n \n     def command(self) -> str:\n         \"\"\"The test command of the starting version: from its settings, else what `ck init --facts` finds in its files.\"\"\"\n", "expect": "'Old tests on the new code: broken' not found", "at": "2026-12-24T17:43:13+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 2, "text": "52843f739b465025", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_proof.OldTestsOnThePath.test_the_settings_of_the_task_do_not_count", "expect": "discover -s tests -t .' not found", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:47+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/proof.py\n+++ b/modules/module-paths/hooks/proof.py\n@@ -394,7 +394,7 @@\n         self.data, self.unreadable = {}, False\n         if entries(git(root, \"ls-tree\", \"-z\", base, \"--\", CONFIG)):\n             try:\n-                text = git(root, \"show\", f\"{base}:{CONFIG}\")\n+                text = (root / CONFIG).read_text(encoding=\"utf-8\")\n                 text.encode(\"utf-8\")\n                 self.data = json.loads(text.removeprefix(\"\\ufeff\"))\n             except (ValueError, RecursionError):\n", "expect": "discover -s tests -t .' not found", "at": "2026-12-24T17:43:15+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 3, "text": "30086953088f3588", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_proof.OldTestsOnThePath.test_a_failure_that_is_not_new", "expect": "'Old tests on the new code: cannot tell", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:48+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/proof.py\n+++ b/modules/module-paths/hooks/proof.py\n@@ -515,7 +515,7 @@\n             return FLAKY, f\"the command failed (exit code {code}) and passed when it was made again on the same files\", shown\n         for other, where in ((self.final, \"the final version\"), (self.base + \"^{tree}\", \"the starting version\")):\n             again, text = self.one(other, cmd, where)\n-            if again != 0:\n+            if again > 1:\n                 raise CannotTell(f\"the command fails also on {where} (exit code {again}), so the failure does not have to come \"\n                                  \"from the change of the tests\", error_part(text))\n         return BROKEN, (f\"the command fails twice with the old tests (exit code {code}), and it passes on the final version and on \"\n", "expect": "because the command fails also on the final version' not found", "at": "2026-12-24T17:43:17+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 4, "text": "3eb98739eed6cd8d", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_paths.KeptResultTest.test_flaky_stays", "expect": "'Old tests on the new code: flaky' not found", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:49+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/proof.py\n+++ b/modules/module-paths/hooks/proof.py\n@@ -547,7 +547,7 @@ class OldTests(Versions):\n                 kept[key] = {\"result\": word, \"reason\": why, \"output\": out, \"at\": P.now()}\n                 save_kept(self.root, kept)\n \n-            if not old or old[\"result\"] == FAILED:\n+            if True:\n                 print(f\"Running the old tests on the new code: {feature.shown(cmd)}\", flush=True)\n                 try:\n                     word, why, out = self.judge(tree, cmd, old, keep)\n", "expect": "'do not run again' not found in", "at": "2026-12-24T18:11:00+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 5, "text": "6c18a1bd3f987942", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_proof.OldTestsOutput.test_finish_and_verify_print_it", "expect": "'Old tests on the new code: hold' not found", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:34+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/feature.py\n+++ b/modules/module-paths/hooks/feature.py\n@@ -1563,7 +1563,7 @@ def old_report(old: dict) -> str:\n     out = f\"Old tests on the new code: {old['result']}, because {old['reason']}.\"\n     if old[\"command\"]:\n         out += f\"\\n  command: {shown(old['command'])}\"\n-    if old[\"output\"]:\n+    if not old[\"output\"]:\n         out += \"\\n  output: \" + shown(\"\\n\" + old[\"output\"].expandtabs(4).strip(\"\\n\"))\n     if old[\"result\"] == R.CANNOT_TELL:\n         out += f\"\\n  The command and the limit are the settings `paths.proof.oldTests` and `{R.OldTests.LIMIT}`; {R.NEXT_TASK}.\"\n", "expect": "'Ran 1 test' not found", "at": "2026-12-24T18:00:50+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 6, "text": "55f8b0b6712495c1", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_paths.ChangedTestsTest", "expect": "'`calc.py` is not a test file of the version from the start' not found", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T18:00:52+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/proof.py\n+++ b/modules/module-paths/hooks/proof.py\n@@ -466,7 +466,7 @@ class OldTests(Versions):\n     def mixed(self) -> str:\n         \"\"\"The final version without its test files, with the old tests in their place; the approved files as approved.\"\"\"\n         old = dict(self.old_tests)\n-        for a in self.approved:\n+        for a in ():\n             if a[\"form\"] in (\"deleted\", \"moved\"):\n                 old.pop(a[\"file\"])\n             if a[\"form\"] != \"deleted\":\n", "expect": "('to check', 'broken') != ('done', 'hold')", "at": "2026-12-24T18:00:57+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 7, "text": "0aaf7144dc2d3840", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_paths.ToCheckTest.test_each_path", "expect": "'done' != 'to check'", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:50+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/feature.py\n+++ b/modules/module-paths/hooks/feature.py\n@@ -1586,7 +1586,7 @@ def with_old_tests(text: str, old: dict) -> str:\n \n \n def in_doubt(old: dict) -> bool:\n-    return old[\"result\"] not in (R.HOLD, R.NOT_RUN)\n+    return old[\"result\"] not in (R.HOLD, R.NOT_RUN, R.BROKEN)\n \n \n def close(root: Path, state: dict, text: str | None, settings: dict, status: str, tree: str, old: dict, manual=()) -> tuple[str, str]:\n", "expect": "'done' != 'to check'", "at": "2026-12-24T18:09:36+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 8, "text": "3a18e39def5611b7", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_paths.NamedForReviewTest.test_what_is_printed", "expect": "Regex didn't match", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:52+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/feature.py\n+++ b/modules/module-paths/hooks/feature.py\n@@ -1531,7 +1531,7 @@\n         return old\n     removed = v.removed()\n     names = {f for a in v.approved for f in (a[\"file\"], a[\"new\"])}\n-    lists = {\"tests\": [f for f in v.changed if f not in names and (old[\"result\"] != R.HOLD or removed.get(f, 0) != 0 or f not in v.files)],\n+    lists = {\"tests\": [f for f in v.changed if f not in names and (old[\"result\"] != R.HOLD or f not in v.files)],\n              \"switches\": sorted({*v.switches, *filter(v.is_switch, v.changed)})}\n     out = {k: [f + counted(removed.get(f, 0)) for f in fs] for k, fs in lists.items()}\n     out[\"approved\"] = [changed_line(a) + (counted(v.gone(a, removed)) if a[\"form\"] != \"new\" else \"\") for a in v.approved]\n", "expect": "Regex didn't match: 'the test got weaker", "at": "2026-12-24T17:43:33+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 9, "text": "7af93b82f11447a3", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_paths.OldTestsRecordTest.test_the_other_commands_keep_it", "expect": "Old tests\\n' not found", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:54+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/feature.py\n+++ b/modules/module-paths/hooks/feature.py\n@@ -1577,6 +1577,7 @@\n     rec = {k: old[k] for k in (\"files\", \"command\", \"result\", \"reason\")}\n     line = json.dumps(rec, ensure_ascii=False)\n     body = f\"```json\\n{line if line.isprintable() else json.dumps(rec)}\\n```\"\n+    return text\n     two = [h for h in headings(text) if h[0] == 2]\n     at = max((i for i, h in enumerate(two) if h[1] == \"Tests\"), default=None)\n     if at is None:\n", "expect": "Old tests\\n' not found", "at": "2026-12-24T17:43:38+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 10, "text": "b17b8091043e1db3", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_stats.StatsTest.test_a_task_that_waits_for_the_human_is_not_finished", "expect": "Tuples differ: (1, 0) != (0, 0)", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:39+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/feature.py\n+++ b/modules/module-paths/hooks/feature.py\n@@ -1670,7 +1670,7 @@\n     text = put(text, CHECKED, f\"{at}, {who}, hash `{check['hash']}`\\n\\n\" + \"\\n\".join(what))\n     P.write_text(root / state[\"file\"], P.set_status(text, status))\n     P.event(root, \"checked\", labels={\"path\": state[\"path\"], \"task\": state[\"file\"]}, where=\"conversation\" if chat else \"terminal\",\n-            status=P.UNPROVEN if status == P.UNPROVEN else \"done\")\n+            status=\"done\")\n     print(f\"Confirmed by the human ({check['hash']}), the status is `{status}`. Add {state['file']} to the commit.\")\n     return 0\n \n", "expect": "Tuples differ: (2, 0) != (2, 1)", "at": "2026-12-24T17:43:43+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
{"requirement": 11, "text": "efcbec90054e76f3", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_paths.OldTestsDocsTest", "expect": "'`paths.proof.oldTests`' not found", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T17:42:42+00:00", "break": {"patch": "--- a/docs/adr/0023-old-tests-on-the-new-code.md\n+++ b/docs/adr/0023-old-tests-on-the-new-code.md\n@@ -30,7 +30,6 @@\n \n ## Limits\n \n-- An old test says nothing about behavior that it never checked.\n - Tests inside a code file cannot be separated from it, so their change is not found.\n - Tests, helpers and test data that fit no pattern are code until `paths.proof.testFiles` names them.\n - What the command starts (a script, `package.json`, a `Makefile`, the configuration of the test runner outside the test folders)\n", "expect": "'behavior that it never checked' not found", "at": "2026-12-24T17:43:54+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "c4bb25e708b7d48360bdfeb751b8dc3f73e2366d", "at": "2026-12-24T18:12:35+00:00"}}
```
