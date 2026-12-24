---
description: "ck-adlc: fresh review of the change before handing it to the human"
---
Prepare a fresh review of the current change ({{args}}).

1. Determine the base: `git merge-base HEAD @{upstream}`, or, if the branch has no tracked branch, the repo's main branch.
2. Collect the change: `git diff <base>` and the list of new files (`git ls-files --others --exclude-standard`).
3. Run the `ck-gates-reviewer` agent in a new context. Give it only the task goal, the DoD or the path to
   SPEC.md, the diff in the body of the prompt and the list of new files (for a large change: the list of changed files, which
   it will read itself). For a feature also the list that `paths.py finish` printed (requirement, test, command and break); it
   is in the section `Tests` of the spec file too. The reviewer judges whether each break hits its requirement; a break beside
   the point is an "Important" comment. When the task changed old tests, for a feature, a bug and a quick change, also what `finish` or `verify`
   printed about the old tests on the new code: the result, the changed old tests, the files that can switch old tests off and the
   files approved in advance. The reviewer judges each named file. Do not pass on your own assessment of the change. Run it in the foreground, not in the background, and wait
   for its report in the same turn: do not schedule a resume and do not end the turn before the report.
4. Save the reviewer's verdict (local telemetry, `ck info --stats`):
   `python .ck-adlc/modules/module-gates/hooks/scope.py review --verdict ok|important --important <number>`.
   Add `--comment "category|file|short note"` for every "Important" comment, with the reviewer's category (missing-test,
   edge-case, error-handling, security, spec-mismatch, broken-behavior, compatibility, other). A comment repeated in a
   second task becomes a proposal in `/ck:lessons`.
5. Fix the "Important" comments or explain why you are not fixing them. Leave the minor comments to the human.
6. Finish with a report for the human: the reviewer's verdict, what you fixed, what is left, and the verbatim output
   of the verifiers (commands from `ck config gates --json` or `ck init --facts`).

Do not merge the change and do not mark the task as done: the human does that.
