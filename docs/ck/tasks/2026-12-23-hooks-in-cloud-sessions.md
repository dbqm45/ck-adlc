# Feature: Hooks in cloud sessions

Path: feature
Status: spec
Base: 83d235cd0bfe5ba2b023832f540b42fd4e6b86ba
Start: 2026-12-23T15:51:50+00:00

## Intent

### Problem

The ck hooks (guard, gates, task paths) do not run in a Claude Code cloud session with several repos: it starts above the clones and does not read the hooks of a repo (documented in settings.md of Claude Code). In a fresh clone with one repo they are missing too, because .claude/settings.local.json is not in git and nobody runs ck install. Nothing says so clearly: the gates seem to be on, and the approval in the conversation is refused without the reason.

### Outcome

In a cloud session with one or several repos the ck hooks run for every repo that has ck, once per event, and do nothing elsewhere. When they do not run, ck says it in plain words where it matters: ck info, the start of a task and a refused approval.

### Affected

Core: src/ck/adapters.py, src/ck/guard.py, src/ck/modhooks.py, src/ck/info.py, src/ck/cli.py, src/ck/lifecycle.py; module-paths (start and approve messages); docs/adapters.md, docs/security.md, an ADR, CHANGELOG.md, tests. Users: people who work with ck in Claude Code on the web.

### Constraints

The hooks at the user level are added only by an explicit command of the human or of the setup script of the environment, and removed by one command. The same hook never runs twice for one event. No effect on repos without ck. Behavior of local sessions does not change. Python standard library only; Linux, macOS, Windows.

### Open questions

- [ ] Where are the hooks installed for a session with several repos: at the user level of the container by an explicit command, or committed in the repo
- [ ] What happens when the hooks do not run: a clear warning, or a refusal to start a task
- [ ] May the agent check once in this container with a harmless probe hook in ~/.claude/settings.json whether such hooks are loaded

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
