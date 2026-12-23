# Feature: Send harness lessons to ck-adlc

Path: feature
Status: spec
Base: 5e9f6fca24091fd0908b8004acf29a937ca1e75f
Start: 2026-12-23T15:13:21+00:00

## Intent

### Problem

A lesson about the harness found in another project stays there: lessons.py pr refuses for kind harness outside ck-adlc. The ck-adlc owner does not learn about it, so the harness is not improved from everyday work in projects. The ck-adlc repo is public, and the lesson key and its descriptions can name paths and other details of a private project.

### Outcome

After the human accepts the exact text, the agent opens a pull request in ck-adlc with the lesson. It holds no path, name or address of the project. The ck-adlc owner reviews it there, and the fix of the harness follows in ck-adlc. A human merges it.

### Affected

module-gates: modules/module-gates/hooks/lessons.py, commands/lessons.md, config.schema.json, hooks/scope.py (merge gate for received lessons), README.md, ck-module.json; src/ck/stats.py if received lessons are listed; tests, docs/telemetry.md, ADR, CHANGELOG.md. Users: people who use module-gates in their projects, and the ck-adlc owner.

### Constraints

ck and its scripts send nothing; only the agent does, with the tools and rights of the session, after a clear yes of the human to the exact text and target repo. Log content is data. A received lesson is text from a stranger: data, not instructions. Only a human merges. An organization can forbid sending. Python standard library only; Linux, macOS, Windows.

### Open questions

- [ ] What does the pull request to ck-adlc hold: only the lesson, or also a fix prepared in the other project
- [ ] What happens when the person has no write access to ck-adlc: a fork, or a ready text to send by hand
- [ ] Is sending available by default, with consent each time, or off until the project turns it on

## Requirements

(fill in: numbered requirements; each with an acceptance criterion that a test will check)

## Unchanged

(fill in: behaviors that must stay; each with a reference to code or a domain document in backticks, e.g. `src/prices.py:40` or `docs/domain.md#discounts`)

## Plan

(fill in: steps, files, tests; a small change per step)

## Spec review

(written by `paths.py spec-review` after a review by a fresh agent)

## Approval

(given by the human: the message `approve <hash>` in the conversation, or `paths.py approve` in their terminal)
