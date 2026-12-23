# ADR-0016: English as the language of the project

Status: accepted, 23 Dec 2026. Decided by the project owner.

## Context

Until 0.10.0 the harness was in Polish: messages, commands, skills, task file headings, docs and many file names. Code,
identifiers and settings were in English, so every file mixed two languages. The harness is meant for any project and
team, and the tools it works with (Claude Code, Codex, Gemini CLI, Copilot) are documented in English.

## Decision

1. **Everything in the repo is in English**: code, messages, skills, commands, agents, file and folder names, docs,
   commits. There is one version of each text; no translation layer in `ck`.
2. **The agent answers in the language the human writes in.** English is the language of the files, not of the
   conversation. The rule is in the `AGENTS.md` block; `language` defaults to `auto` (was `pl`). Another value is only
   stored: nothing applies it yet.
3. **Polish stays only where it is data**: patterns that detect Polish text (injection, secret names, domain documents),
   test data, quoted model answers in old measurements, and what an older `ck` wrote (block markers, changelog headings).
   The four plans in `docs/` stay in Polish as progress checklists (decision of 23 Dec 2026).
4. **A test guards the rule**: `tests/test_language.py` with a list of exceptions and a reason for each.

## Consequences

- A breaking change: the default `paths.dir`, headings of task and spec files, `language` and the keys of the
  measurements. Migration is described in `CHANGELOG.md`. There is no automatic move of old task files: they are
  a record and stay readable where they are.
- Block markers written by `ck` up to 0.10.0 are still recognised, so `ck update` and `ck uninstall` work on old
  installations.
- Measurement results from before the change used Polish prompts and fixtures; do not compare them directly with new ones.
