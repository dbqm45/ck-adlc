---
name: ck-path-feature
description: "Steps of the ck-adlc feature path (intent, specification, review, approval by the human, handoff, implementation); read by /ck:feature and /ck:work."
invocation: path
---
# Feature

Specification before code and one gate, approved by the human. Hooks guard the order: a write outside the spec file
before approval is rejected, and `approve` in the agent session is blocked. Script:
`python .ck-adlc/modules/module-paths/hooks/paths.py` (if `python` does not exist: `python3`), below `paths.py`.

Check the phase: `paths.py status`. No task or status spec, reviewed or conflict: phase 1. Status approved:
phase 2 (in a new session). Status done: review only.

## Phase 1: specification (high effort)

1. Intent in five fields, each in one to three sentences: Problem, Outcome (what will be true after the change),
   Affected (modules, files, users), Constraints, Open questions. Read the code, change nothing.
2. `paths.py start feature --title "<title>" --problem "…" --outcome "…" --affected "…" --constraints "…" --questions "question 1; question 2"`.
3. If there are open questions: ask the human (each with your recommendation) and end the turn. Write the answers
   as `- [x] question: answer`.
4. Complete in the spec file:
   - **Requirements**: numbered, each with an acceptance criterion that a test will check;
   - **Unchanged**: behaviors that stay, each with a reference in backticks to a code file or a domain
     document (`src/prices.py:40`, `docs/domain.md#discounts`);
   - **Plan**: steps with files and tests, a small change per step.
5. `paths.py spec-check`. Fix until it passes.
6. Run the ck-paths-spec-reviewer agent with the path of the spec and the list of domain documents. Save its result:
   `paths.py spec-review --verdict ok|conflict --notes "<reviewer's comments>"`. Copy the verdict unchanged.
7. End the turn: show the human a short version of the spec and ask for approval in their terminal
   (`paths.py approve`). You do not approve it yourself.

## After approval

8. `paths.py handoff --note "<what was settled, what to watch out for>"` and end the turn. Implementation in a new
   session, from the handoff file (the start command with the phase effort is in the file).

## Phase 2: implementation (medium effort, new session)

9. Read the handoff file and the spec. Do not change the spec: a change invalidates the approval.
10. The steps of the plan in order: a test from the acceptance criterion, then the code. The project's verifiers after each step.
11. If the plan turns out to be wrong: stop and describe to the human what has to change in the spec.
12. `paths.py finish`, a commit with the spec, then `/ck:review`.
