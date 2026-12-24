---
name: ck-path-bug
description: "Steps of the ck-adlc bug path (Current/Expected/Unchanged, repro test before the fix, verification); read by /ck:bug and /ck:work."
invocation: path
---
# Bug

First evidence that the bug exists, then the fix, then evidence that it is gone. Hooks guard the order: a code write
before the repro is saved is rejected, and the end of the turn without verification is blocked.

1. Establish and write down three things, each in one or two sentences:
   - **Current**: what happens (input, result, message);
   - **Expected**: what should happen;
   - **Unchanged**: what the fix must not change.
2. `python .ck-adlc/modules/module-paths/hooks/paths.py start bug --title "<title>" --current "…" --expected "…" --unchanged "…"`
   (if `python` does not exist: `python3`).
3. Write a repro test in a test file of the project (`tests/`, `test_x.py`, `x.test.ts`): it triggers exactly the behavior from Current and checks Expected. Do not
   change production code yet. A test inside a code file (for example in Rust) cannot be added to the old version: such a bug
   goes through the feature path, with the form `tests inside the code`.
4. `python .ck-adlc/modules/module-paths/hooks/paths.py repro --cmd "<command that runs only this test>" --expect "<message fragment that shows the right reason>"`.
   The command checks that the code is unchanged and the test fails for the given reason, and saves the result in the task file.
   If the test passes or fails for another reason, fix the test, not `--expect`. A test that does not load proves nothing;
   `--load` is only for a bug in loading itself.
5. Fix the code. The smallest change that meets Expected and does not touch Unchanged.
6. `python .ck-adlc/modules/module-paths/hooks/paths.py verify`: the test as it is now must pass on the fixed code and
   fail on the old version for the reason from step 4. Put a new test, for example of a name that the fix adds, in a separate file.
   The result goes into the task file, the status changes to `verified`. After a later change run it again.
   When you changed an old test, or added a file that can switch old tests off, `verify` also runs the old tests on the new code. With any
   result other than `hold` the status is `to check`. First look for a bug in the fix; do not edit the tests or the settings to make them
   pass. When the change is right, end the turn with the report (step 7) and the message `checked <hash>` that it printed, in a code block. After the human sends
   it, run `python .ck-adlc/modules/module-paths/hooks/paths.py checked` as a command of its own. You do not confirm it yourself.
7. Show the human the report that `verify` printed as it is, translated into their language if needed, with all open points; after `checked` the one that it printed.
   Write your own remarks apart from it: the cause, the fix and the verifier results.
   The commit with the fix contains the task file and the repro test (a hook checks this at the end of the turn).

If the bug cannot be reproduced with a test, do not fix blindly: finish with a report of what you checked and propose
a plan to the human.
