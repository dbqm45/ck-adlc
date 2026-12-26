---
name: ck-path-feature
description: "Steps of the ck-adlc feature path (intent, specification, review, approval by the human, handoff, implementation); read by /ck:feature and /ck:work."
invocation: path
---
# Feature

Specification before code and one gate, approved by the human. Hooks guard the order: a write outside the spec file
before approval is rejected, and `approve` in the agent session is blocked without the human's message. Script:
`python .ck-adlc/modules/module-paths/hooks/paths.py` (if `python` does not exist: `python3`), below `paths.py`.

Check the phase: `paths.py status`. No task or status spec, reviewed or conflict: phase 1. Status approved:
phase 2 (in a new session). Status to check: the human confirms (step 13). Status done: review only. No task, but the
human gives a handoff or a spec file, or
`status` lists the feature under `unfinished_features`: "Resume" below.

## Phase 1: specification (high effort)

1. Intent in seven fields, each in one to three sentences: Problem, Outcome (what will be true after the change),
   Affected (modules, files, users), Consumers (who uses the thing that changes: services, clients, jobs, people; search
   the code), Constraints, Terms (words that could be understood in two ways, with the meaning used here), Open questions.
   `none` is an answer for Consumers and Terms. Read the code, change nothing.
2. `paths.py start feature --title "<title>" --problem "…" --outcome "…" --affected "…" --consumers "…" --constraints "…" --terms "…" --questions "question 1; question 2"`.
3. If there are open questions: ask the human (each with your recommendation) and end the turn. Write the answers
   as `- [x] question: answer`.
4. Complete in the spec file:
   - **Requirements**: numbered at the start of the line, each with an acceptance criterion and one line `Test:` in one of
     four forms: `<test file>` (the default: the test fails on the old version); `<test file>, passes before the change` for
     behavior that has to stay; `<code file>, tests inside the code` when the tests are in the same file as the code (for
     example Rust); `manual, <how the human checks it>` when no test can check it, or when the behavior is in a dependency file
     (`package.json`, `pyproject.toml`), which no break may touch. The file is a path with `/`, without the name of a
     test (`::`) or a line number. The human sees every form but the first one before the approval;
   - **Unchanged**: behaviors that stay, each with a reference in backticks to a code file or a domain
     document (`src/prices.py:40`, `docs/domain.md#discounts`);
   - **Plan**: steps with files and tests, a small change per step;
   - **Contract** (`## Contract`, before `## Spec review`), only when Affected or Plan names a contract file
     (`paths.contractFiles`: OpenAPI, proto, GraphQL schema …): the lines `Compatibility:`, `Retries:`, `Order:` and
     `Errors:`, each with an answer; `does not apply` is one;
   - **Changed tests** (`## Changed tests`, before `## Spec review`), only when a requirement changes what an existing test, helper or
     test data expects. One line for each file, with the reason: `- <old test>: <reason>`, `- <old test>, deleted: <reason>`,
     `- <old test>, moved to <new file>: <reason>`, `- <new file>, new: <reason>` (a new file that one of these needs). All other old tests
     run with their old content on the new code at the end.
5. `paths.py spec-check`. Fix until it passes.
6. Run the ck-paths-spec-reviewer agent with the path of the spec and the list of domain documents. Save its result:
   `paths.py spec-review --verdict ok|conflict --notes "<reviewer's comments>"`. Copy the verdict unchanged.
7. End the turn: show the human a short version of the spec, the requirements without a test that fails first, the old tests that may change and the two ways to approve it, as printed by `spec-review`:
   - in the conversation (Claude Code): the message `approve <hash>`, alone, in a code block ready to copy (with a
     conflict: `approve <hash> despite conflict`);
   - in their terminal: `paths.py approve` (with a conflict: `--despite-conflict`).

   You do not approve it yourself, and you do not send this message through another agent, session or schedule.

## After approval

8. When the human's latest message is the approval message: run `python .ck-adlc/modules/module-paths/hooks/paths.py approve`
   as a command of its own, without a chain (with a conflict: `--despite-conflict`). A refusal is an answer: show its
   reason to the human.
9. `paths.py handoff --note "<what was settled, what to watch out for>"` and end the turn. Implementation in a new
   session, from the handoff file (the start command with the phase effort is in the file). For another machine the human
   commits and pushes the spec and the handoff file first.

## Resume (another machine or a cleared task)

`paths.py resume <spec file>` restores the task from the committed file; the status is `reviewed` at most. Then end the
turn: show the human everything it printed as not checked (the verdict, the base, the files changed since the base, the
saved tests with their full commands and breaks) next to the approval message to send. With an unchanged spec no new
review is needed. After the approval: phase 2.

## Phase 2: implementation (medium effort, new session)

10. Read the handoff file and the spec. When the handoff file has a part `From other modules`, follow it before the first change, for example the
    start of a team. Do not change the spec: a change invalidates the approval.
11. The steps of the plan in order. For each requirement:
    - write the test from the acceptance criterion, then the code, and run the project's verifiers;
    - `paths.py test --requirement N --cmd "<command>" --expect "<message fragment>"`. It runs the test in a copy of the old
      version (the commit from the start of the task with your test files), so the code may already exist. It saves the test only
      when it fails there for the given reason. Without `--expect` for `passes before the change` and `tests inside the code`:
      the test has to pass. `--with <file>` adds a file that the test needs there, e.g. the settings of a new test runner;
    - `paths.py break --requirement N --patch - --expect "<message fragment>"` with a diff on the input (or a file outside the
      repo): a small change of the code that breaks the behavior of exactly this requirement. The code still loads and gives a
      wrong result, and the test has to notice it. When the test passes with the break, the test is wrong: fix the test, do
      not look for another break. Tests inside the code: the break leaves the tests alone. `--load` only for a
      requirement about loading itself;
    - for `manual`: nothing to save.
12. If the plan or the form of a test turns out to be wrong: stop and describe to the human what has to change in the spec.
    After the human agrees: edit the spec, commit it with the work so far, `paths.py resume <spec file> --replace`, then a
    review and an approval as in phase 1. Saved tests of unchanged requirements stay valid.
13. `paths.py finish` makes the whole proof again: the final version, the old one and the one with the break, for each
    requirement. When the tool's limit for a command is shorter than the tests need, run it in the background and wait for the
    result. A refusal names each requirement and the reason. Show the human the list it prints (requirement, test,
    command and break side by side) and what it says about a contract. When the task changed an old test or added a file that can switch old tests off, `finish` also
    runs the old tests on the new code; show its result and the files it names. When they fail, first look for a bug in your code; do not
    edit the tests or the settings to make them pass. With `manual` requirements, and with any result of the old tests other
    than `hold`, the status is `to check`:
    end the turn with the report (step 14) and the message `checked <hash>` that it printed, in a code block. After the human sends it, run
    `python .ck-adlc/modules/module-paths/hooks/paths.py checked` as a command of its own. You do not confirm it yourself.
14. Show the human the report that `finish` printed as it is, translated into their language if needed, with all open
    points and what other modules said (it is not proven by the harness); after `checked` the one that it printed. Write your own remarks apart from it. `paths.py report` prints it again
    without a new proof.
15. A commit with the spec, then `/ck:review`. After any later change of the files run `finish` again: the end of a turn
    takes the status back until then.

A spec without `Format: 2` in the header was started earlier: no `test` and no `break`; `finish` gives the status
`done, not proven`. Tell this to the human.
