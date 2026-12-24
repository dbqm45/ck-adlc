---
name: ck-path-quick
description: "Steps of the ck-adlc quick change path (DoD in one sentence, limits, verifiers); read by /ck:quick and /ck:work."
invocation: path
---
# Quick change

For clear and small changes: no plan, no architectural decisions. A dependency change never belongs here.

1. Write the DoD in one sentence: what will be true after the change and how to check it.
2. `python .ck-adlc/modules/module-paths/hooks/paths.py start quick --title "<short title>" --dod "<DoD>"` (if `python` does not exist: `python3`).
   The command saves the task file in `docs/ck/tasks/` and the task state.
3. Make the change. Add or update a test when behavior changes.
4. Run the project's verifiers. The end of the turn will run them anyway (`module-gates`).
5. `python .ck-adlc/modules/module-paths/hooks/paths.py finish --cmd "<command>" --expect "<message fragment>"`: the
   command, usually a test, passes now and fails with this message on the version from the start (a copy with your test files).
   Then the status is `done`. When nothing can show the change (a comment, a text): `finish --unproven "<reason>"`. Every
   other result also ends as `done, not proven`.
   When you changed an old test, or added a file that can switch old tests off, `finish` also runs the old tests on the new code. With any
   result other than `hold` the status is `to check`. First look for a bug in your change; do not edit the tests or the settings to make
   them pass. When the change is right, end the turn with the report (step 6) and the message `checked <hash>` that it printed, in a code block. After the human sends
   it, run `python .ck-adlc/modules/module-paths/hooks/paths.py checked` as a command of its own. You do not confirm it yourself.
6. Show the human the report that `finish` printed as it is, translated into their language if needed, with all open points; after `checked` the one that it printed.
   Write your own remarks apart from it: what you changed, the DoD and the verifier results; with `done, not proven` say so and
   give the reason. Add the task file to the commit if you commit.

A bug in the test itself (the test checks wrongly, the code is correct) is a quick change, not a bug: DoD "the test
passes and still checks the same thing". Close a task you are not finishing with `clear` (telemetry counts it as abandoned).

A hook checks the limits (`paths.quick.limits`, default 100 lines and 5 files), risk paths and dependencies at the
end of the turn. Once exceeded, do not develop the change further: report to the human that the task needs a plan.
