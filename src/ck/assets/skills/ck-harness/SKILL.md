---
name: ck-harness
description: Use when the question is about the ck-adlc harness itself in this repo — what is installed, in which mode, how to check its state, update the harness or change settings (ck info, ck update, ck config).
---

# Harness ck-adlc

ck-adlc is a harness core: the same skills, instructions and settings in Claude Code, Codex, Gemini and Copilot.

## State

Run `ck info` (or `ck info --json`) and summarize the result: version, mode (private or shared), system, adapters,
files edited by hand, settings violations. Exit code `1` means there is something to fix; the output says what.

## Settings

- `ck config` shows every key with its final value and the layer it comes from (core, project, person).
- `ck config set <key> <value>` saves for the person; `--project` in `adlc.config.json`, `--me` only for this repo.
- `locked` (project) and `fixed` (core) keys are refused with an explanation; do not work around this by editing files.

## What you do not do

- `ck install`, `ck update` and `ck uninstall` are run by the human in the terminal. Suggest the command, do not run it
  yourself: it changes agent tool files, and some tools keep these directories read-only in a sandbox.
- You do not edit files in `.ck-adlc/`, the `ck-adlc` block in `AGENTS.md` or `ck-*` skills: `ck update` overwrites them.
