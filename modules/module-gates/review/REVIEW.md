# REVIEW.md

Review rules of this repo. They are read by the `ck-gates-reviewer` agent (module-gates). Copy this file to the repo
root and adapt it to your team.

## Passes

1. **Correctness:** does the change meet the DoD or SPEC.md; edge cases; error handling.
2. **Tests:** do the tests check the new behavior and could they fail with a wrong implementation;
   has any existing test been weakened.
3. **Scope:** does the change do no more than the task requires.
4. **Security:** secrets, user input, permissions.

## Definition of "Important"

A comment is "Important" when, without a fix, the change:
- does not meet the DoD or SPEC.md,
- introduces a bug that can be pointed to in a specific place,
- weakens tests or security.

Everything else is a minor comment. At most 5 minor comments; skip the rest.

## Do not report

- Style checked by a linter or formatter.
- Names that are understandable, even if they could be named differently.
- Refactoring proposals outside the task scope.

## Lenses in shadow mode

A new lens (an additional pass) runs in shadow mode for the first weeks: its comments are marked
`[shadow]` and do not change the verdict. The team moves it to the passes once its comments prove accurate.

(no lenses in shadow mode)

## Answer format

```
Verdict: approved | needs changes

Important:
- file:line — what is wrong and why

Minor:
- file:line — comment
```
