# ADR-0020: Hooks at the user level for sessions with several repos

Status: accepted, 23 Dec 2026. Basis: the specification
[2026-12-23-hooks-in-cloud-sessions.md](../ck/tasks/2026-12-23-hooks-in-cloud-sessions.md). Changes
[ADR-0011](0011-module-hooks.md) (where the rounds are kept) and [ADR-0009](0009-shared-finish-module-gates.md) (a clean repo
without an installation) only for these hooks; supplements [ADR-0007](0007-adapters-local-files.md).

## Context

A Claude Code cloud session with several repos starts above the clones and by design does not read the hooks of a repo. The
guard, the gates and the task paths were off there without a message. A probe on 23 Dec 2026 showed that hooks in
`~/.claude/settings.json` run in such a session at once.

## Decision

1. **An explicit command.** `ck hooks on` adds the hooks with `--user` to the settings of the person, `ck hooks off` removes
   them and restores the previous bytes. Nothing turns them on by itself, and the guard asks before both.
2. **Never both levels.** The user-level hooks are silent when the session started in a git repo (`CLAUDE_PROJECT_DIR`),
   when the start folder is not known, or when there is no repo with ck. "Started" is read literally: a `.git` that
   appears in the start folder later (`git init`, `git clone x .`) does not turn them off, when the record of the session
   (point 7) says that they already ran for this start folder. A later session starts in a repo, so they are silent there,
   and point 7 warns.
3. **An event concerns repos.** A file: every repo around it. A command: the current folder, the folders it goes to and the
   files it writes. What cannot be worked out means every known repo, so a mistake is a refusal, not a gap. The general
   checks run also when no repo is concerned, with the strictest settings.
4. **One answer at the end of a turn.** All known repos are checked. The rounds are counted once for the session, in
   `~/.ck-adlc/sessions/<session>/`, not in the git directory of a repo as in ADR-0011.
5. **ck answers before the tool gives up.** Claude Code lets everything through when a hook exceeds its time limit, so the
   budget for all repos is shorter than the limit, and what was not checked is a refusal or a block.
6. **Code from a clone does not run.** Hooks at the user level work without the trust dialog of the repo, so a repo with
   `.ck-adlc/` tracked in git counts as not installed. Its manifest is remembered in the git directory, so taking the
   folder out of git does not start the scripts; only `ck install`, which writes a new manifest, does. Without the modules
   a push and a merge are refused; at the end of a turn a repo with changes is blocked and a clean one is only mentioned
   (in ADR-0009 it is blocked).
7. **A warning when the hooks do not run.** The hooks save that they ran in the session, and they run before a shell command,
   so `ck info` in the shell can say what is off. It is a warning, not a refusal: without hooks nothing could enforce it.

## Consequences

- Writes are allowed in the whole start folder, not only in one repo ([security.md](../security.md)).
- A push, a merge or an unclear folder can start the hooks of all repos; a command on two repos can be refused because of the
  wrong one.
- At the end of a turn a repo outside the start folder is checked only when it is the current folder or a worktree of a known
  repo, and a repo deeper than three levels only when it is the current one. A script that changes another repo is seen at
  the end of the turn, not before.
- A session started in one repo to which others are added has only the hooks of that repo.
- `disableAllHooks` turns everything off, and only the warning shows it. After a `git init` in the start folder the next
  session has no hooks until the human removes that `.git`; only the warning shows this too.
- When `ck install` is run in the start folder during the session, both levels can work until the session ends.
- `.ck-adlc/` taken out of git by hand and committed before any hook saw the clone cannot be recognised.
- A worktree in private mode has no installation of its own, so it needs `ck install` before a push.
- Like the other gates, this stops a mistake and a shortcut, not an agent that deliberately evades it.
