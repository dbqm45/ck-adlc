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
phase 2 (in a new session). Status done: review only. No task, but the human gives a handoff or a spec file, or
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
     three forms: `<test file>` (the default: the test fails before the code); `<test file>, passes before the change` for
     behavior that has to stay; `manual, <how the human checks it>` when no test can check it. The human sees the second and
     the third form before the approval;
   - **Unchanged**: behaviors that stay, each with a reference in backticks to a code file or a domain
     document (`src/prices.py:40`, `docs/domain.md#discounts`);
   - **Plan**: steps with files and tests, a small change per step;
   - **Contract** (`## Contract`, before `## Spec review`), only when Affected or Plan names a contract file
     (`paths.contractFiles`: OpenAPI, proto, GraphQL schema …): the lines `Compatibility:`, `Retries:`, `Order:` and
     `Errors:`, each with an answer; `does not apply` is one.
5. `paths.py spec-check`. Fix until it passes.
6. Run the ck-paths-spec-reviewer agent with the path of the spec and the list of domain documents. Save its result:
   `paths.py spec-review --verdict ok|conflict --notes "<reviewer's comments>"`. Copy the verdict unchanged.
7. End the turn: show the human a short version of the spec, the requirements without a test that fails first and the two ways to approve it, as printed by `spec-review`:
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
saved tests with their full commands) next to the approval message to send. With an unchanged spec no new review is needed. After the approval: phase 2.

## Phase 2: implementation (medium effort, new session)

10. Read the handoff file and the spec. Do not change the spec: a change invalidates the approval.
11. The steps of the plan in order. For each requirement:
    - write the test from the acceptance criterion;
    - before the code: `paths.py test --requirement N --cmd "<command>" --expect "<message fragment>"`. It saves the test only
      when it fails for the given reason. For `passes before the change`: the same without `--expect`, and the test has to
      pass. For `manual`: nothing to save;
    - then the code, and the project's verifiers.
12. If the plan or the form of a test turns out to be wrong: stop and describe to the human what has to change in the spec.
    After the human agrees: edit the spec, commit it with the work so far, `paths.py resume <spec file> --replace`, then a
    review and an approval as in phase 1. Saved tests of unchanged requirements stay valid.
13. `paths.py finish` runs all the saved tests (each up to 5 minutes) and refuses when one is missing or red. When the tool's
    limit for a command is shorter than the tests need, run it in the background and wait for the result. Show the human
    what it says about a contract, and the requirements that the human has to check.
14. A commit with the spec, then `/ck:review`.

A spec without `Format: 2` in the header was started earlier: no `test`, `finish` works as before.
