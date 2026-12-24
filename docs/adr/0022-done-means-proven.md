# ADR-0022: Done means proven

Status: accepted, 24 Dec 2026. Basis: the specification
[2026-12-24-done-means-proven.md](../ck/tasks/2026-12-24-done-means-proven.md). Changes how the proof of
[ADR-0021](0021-a-test-for-every-requirement.md) is made and supplements [ADR-0012](0012-quick-change-limits.md),
[ADR-0015](0015-feature-path.md) and [ADR-0018](0018-approval-in-chat-and-resume.md). Supplemented by
[ADR-0023](0023-old-tests-on-the-new-code.md) (points 1, 5 and 7).

## Context

A task could end as done without a proof. A saved test showed only what happened when the agent saved it. A test that passed
before the change could check nothing. A check by hand counted although nobody confirmed it. `verify` ran the test as it
was at that moment: with the assertion removed and a comment added to the code, the bug became `verified`. A quick change was done
because the agent said so.

## Decision

1. **`done` and `verified` mean one of two things:** the harness made the proof itself, on the final files, or a human confirmed
   the check. Everything else ends as `done, not proven`, with the reason in the file and in the message for the human.
2. **The proof compares two versions, not two moments.** The final version is the working tree. The old version is the commit
   from the start of the task with the test files of the final version. The test has to pass on the first and fail for the given
   reason on the second. The order in which the test and the code were written no longer matters.
3. **Every run has its own copy**, a temporary `git worktree` made through a temporary index. The files, the index and the branch of the
   human stay as they are. Dependency folders outside git are linked into the copy, or `paths.proof.prepare`
   installs them there.
4. **A break shows that the test checks something.** For each requirement the agent saves a small change of the code after which
   the test has to fail. An empty test does not notice it. This also covers tests that pass before the change, and it is the whole
   proof for tests inside a code file, which cannot be added to the old version.
5. **`finish` and `verify` repeat everything.** No earlier run counts. The hash of the final version goes into the record.
6. **A change after the proof takes the status back.** The end of a turn compares the hashes and runs no tests.
7. **A check by hand is confirmed by the human** with the message `checked <hash>` or in the terminal, with the rules of the
   approval. Until then the status is `to check`.
8. **What a program cannot judge is shown side by side** to the human and the reviewer: requirement, test, command, break.
9. **A bug and a quick change have no break.** A failure to load is therefore not a proof there, unless the bug is in loading itself
   (`--load`, shown to the human). The same holds for a check that was not there yet: a known message of a missing script,
   target or test file never counts, also when it is the expected one. The files are the second check: when the command
   passes on the old version with only the new files outside the tests, and it names one of them or no test file changed, the check
   was missing and not the change of the code.

## Limits

- A program cannot judge whether a test checks the right thing, or whether a break hits the behavior of its requirement. This
  is for the reviewer and the human.
- One break shows that one test notices it, not that all the tests of the requirement do.
- A break that raises an error shows that the test reaches the code, not that it checks the result.
- The list of messages about code that does not load is not complete. An unknown one looks like a failure of the test; a
  test that prints such a message itself looks like a failure to load and is refused.
- For a bug and a quick change a program cannot always tell a new check from a change of the code: a check added to an existing
  file (a new option of a script, a new target of a `Makefile` whose message the command hides) looks like a real change.
  The same holds for a new check when the command hides its error and also names a test file.
- A test that deliberately recognizes the copy is not detected. Like the approval, the proof stops a mistake and a shortcut, not
  an agent that deliberately writes the local state.
- A link to a dependency folder, an environment variable or an absolute path in the command can lead back to the original code. The usual
  result is a refusal that names `paths.proof.prepare`.
- A shared database or another service keeps its state between the runs.
- Submodules are not filled in, and files that git ignores are not in the copy. New files in a folder of generated files (for
  example every folder named `coverage`) are left out too, so a later change there or inside a submodule is not seen.
- A break may not touch a dependency file (`package.json`, `pyproject.toml`), so a requirement about such a file needs the form
  `manual`.
- A run that is killed (`SIGKILL`, a power cut) leaves its copy in the temporary folder and on the list of `git worktree`. The files
  of the human are not affected; `git worktree remove --force <path>` cleans up.
- The comparison at the end of a turn reads all files that git does not ignore. Large new ones (hundreds of MB) make it slow
  and are stored in `.git` until git cleans up: they belong in `.gitignore`.
- A renamed task file, or any local branch `main` or `master` that has the finished file, ends the check of point 6. In a repo with
  another main branch and no `origin/HEAD` the check goes on after the merge, until `clear`.
- Settings of git that hide a change also from git itself (a filter in `.git/info/attributes`, `core.trustctime`) hide it
  from the proof.
- Who works directly on the main branch has the check of point 6 only until the commit.
- Until the next specification no program checks the status in a committed file, or in the file of a task that is no longer
  active.
- The proof takes three runs for each requirement, four with a second attempt; requirements with the same command share
  them, except those with a break of their own. `finish` can therefore take long.
- A specification in the old format and a bug started before this change are checked less: the first ends as `done, not
  proven`, the second has no second attempt with only its own test files.
