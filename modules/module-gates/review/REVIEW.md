# REVIEW.md

Review rules of this repo. They are read by the `ck-gates-reviewer` agent (module-gates). Copy this file to the repo
root and adapt it to your team.

## Passes

1. **Correctness:** does the change meet the DoD or SPEC.md; edge cases; error handling.
2. **Tests:** do the tests check the new behavior and could they fail with a wrong implementation;
   has any existing test been weakened: judge each file that `finish` or `verify` named. In a feature with saved breaks: does each break hit the behavior of its requirement.
3. **Scope:** does the change do no more than the task requires.
4. **Security:** secrets, user input, permissions.

## Definition of "Important"

A comment is "Important" when, without a fix, the change:
- does not meet the DoD or SPEC.md,
- introduces a bug that can be pointed to in a specific place,
- weakens tests or security,
- has a break that is beside the point: the test notices it, but the behavior of the requirement stays unchecked.

Every "Important" comment gets one category, the closest one, so that repeated mistakes can be recognized
(`/ck:lessons`): `missing-test`, `edge-case`, `error-handling`, `security`, `spec-mismatch`, `broken-behavior`,
`compatibility`, `other`. The list is closed.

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
- [category] file:line — what is wrong and why

Minor:
- file:line — comment
```
