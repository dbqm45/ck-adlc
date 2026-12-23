# ADR-0007: Tool files are local; tracked settings are merged only in shared mode

Status: accepted, 18 Dec 2026.

## Context

The adapters write files of four tools (commands, copies of skills, `ck guard` hooks, pointers to `AGENTS.md`).
Some of them may already be in the repo and belong to the team (`.claude/settings.json`, `.gemini/settings.json`, `CLAUDE.md`).
Private mode promises that nothing goes into git; shared mode promises that the team gets the same harness.

## Decision

1. **Files generated for the tools are in `.git/info/exclude` in both modes.** Each person recreates them
   with `ck install` for their own system and tools; the team repo holds only neutral sources and settings.
2. **Exception: `.github/hooks/ck.json`** in shared mode gets committed, because the Copilot cloud agent reads hooks
   only from the default branch.
3. **A tool file tracked in git is changed only in shared mode**, and only by our entries (the command
   starts with `ck guard`, Gemini context names). In private mode it stays unchanged, with a note in the plan.
4. **Uninstalling restores the original byte for byte** when the result after removing our entries equals the
   original; otherwise it removes only our entries. A file created by `ck` and empty after the removal disappears.
5. **The pointer to the instructions does not change a tracked file in private mode**: Claude gets `CLAUDE.local.md`.

## Consequences

- `git status` after a private installation is clean; after a shared one it shows only the files that `ck` lists for the commit.
- A team that wants the hooks in `.claude/settings.json` in the repo adds them itself or stays with
  `.claude/settings.local.json` from each member's installation.
- `ck info` checks folder trust in every tool, because without it hooks from project files do not work.
