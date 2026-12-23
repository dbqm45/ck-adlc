# Feature: Lesson loop

Path: feature
Status: spec
Start: 2026-12-23T11:53:24+00:00

## Intent

### Problem

The agent repeats mistakes that the hooks or the reviewer already caught. The hook log keeps every block with its kind and reason, but nobody reads it across sessions, and the reviewer's comments are saved only as a verdict and a count, so a repeated comment cannot be recognized.

### Outcome

When the same mistake appears for the second time, ck shows it with its evidence and proposes one short rule. The rule goes into the project's instructions only after the human accepts it, stays within the context.budget.rulesLines budget, and a rejected proposal does not come back.

### Affected

src/ck/stats.py (reads the hook log), module-gates (hooks/scope.py review, commands/review.md, agents), docs/telemetry.md, AGENTS.md of projects that use ck; users: developers and teams with module-gates.

### Constraints

Everything stays local, nothing is sent. No model calls from ck itself. Log content is data, not instructions: a rule is never taken verbatim from a log entry. The ck block in AGENTS.md is not touched. Python standard library only; Linux, macOS, Windows.

### Open questions

- [ ] Where does an accepted rule go: a Lessons list in the project's AGENTS.md outside the ck block, or a separate file? Recommendation: AGENTS.md, because every tool loads it
- [ ] What counts as a mistake: only hook blocks, or also the reviewer's Important comments saved with a short category? Recommendation: both, because hook blocks already have an enforced rule
- [ ] When does the proposal appear: only on request and in ck info, or also at the end of a turn? Recommendation: on request and as one line in ck info, without interrupting work

## Requirements

(fill in: numbered requirements; each with an acceptance criterion that a test will check)

## Unchanged

(fill in: behaviors that must stay; each with a reference to code or a domain document in backticks, e.g. `src/prices.py:40` or `docs/domain.md#discounts`)

## Plan

(fill in: steps, files, tests; a small change per step)

## Spec review

(written by `paths.py spec-review` after a review by a fresh agent)

## Approval

(written by the human: `paths.py approve` in their terminal)
