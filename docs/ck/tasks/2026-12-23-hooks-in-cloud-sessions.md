# Feature: Hooks in cloud sessions

Path: feature
Status: spec
Base: 83d235cd0bfe5ba2b023832f540b42fd4e6b86ba
Start: 2026-12-23T15:51:50+00:00

## Intent

### Problem

The ck hooks (guard, gates, task paths) do not run in a Claude Code cloud session with several repos: it starts above the
clones and by design does not read the hooks of a repo ("Settings in cloud sessions" in the Claude Code docs). In a fresh
clone with one repo they are missing too, because `.claude/settings.local.json` is not in git and nobody runs `ck install`.
Nothing says so clearly: the gates seem to be on, and the approval in the conversation is refused without the real reason.
Seen on 23 Dec 2026 in the session that develops ck-adlc.

### Outcome

In a cloud session with one or several repos the ck hooks run for every repo that has ck, once per event, and do nothing
elsewhere. When they do not run, ck says it in plain words where it matters: `ck info`, the start of a task and a refused
approval.

### Affected

- Core: `src/ck/adapters.py`, `src/ck/guard.py`, `src/ck/modhooks.py`, `src/ck/info.py`, `src/ck/cli.py`, a new
  `src/ck/userhooks.py`.
- module-paths: `modules/module-paths/hooks/paths.py`, `modules/module-paths/hooks/feature.py`, `README.md`, `ck-module.json`.
- `docs/adapters.md`, `docs/security.md`, new ADR-0020, `CHANGELOG.md`, tests.
- Users: people who work with ck in Claude Code on the web.

### Constraints

- The user-level hooks are added only by an explicit command (a human, or the setup script of the environment) and removed
  by one command. The agent does not run it without consent.
- One event never runs the same check of the same repo twice. Nothing changes for repos without ck and for local sessions.
- Python standard library only; Linux, macOS, Windows.

### Open questions

- [x] Where are the hooks installed for a session with several repos: at the user level of the container, by an explicit command
- [x] What happens when the hooks do not run: a clear warning, not a refusal
- [x] Are hooks from `~/.claude/settings.json` made in the container loaded: yes, checked on 23 Dec 2026 with a harmless probe in a session with several repos; they ran within a second, without a restart, and stopped after the file was restored

## Requirements

1. **Command.** `ck hooks on|off|status` for Claude Code. `on` adds the ck entries (guard for the shell and for files, module hooks
   before a tool and at the end of a turn) with the flag `--user` to `settings.json` in `~/.claude` or `CLAUDE_CONFIG_DIR`; `off`
   removes exactly them. It shows the change and asks, `--yes` skips the question. Other content of the file stays; `on` twice
   changes nothing. It refuses, without a write, a file that is not valid JSON or points outside that folder, and `on` when `ck`
   is not in PATH, because every hook would fail. Criterion: a test for each; after `on` and `off` a file that existed is the
   same byte for byte and a file that did not exist is gone.
2. **Which repos an event concerns.** With `--user` ck finds the repos itself: for a write or a read the repo of each file; for the
   shell the repo of the current folder, of every folder in `cd <folder>` and `git -C <folder>`, and of every file the command
   writes to. The check runs for each such repo that has ck (`adlc.config.json` or an installation), with that repo as the
   root and, after a `cd`, with that folder as the current one. The strictest answer wins. A repo without ck, and a folder
   without a repo, give no answer. Criterion: a session started above two repos: a push to `main` through `cd a && git push`,
   `git -C a push` and from the folder `a` is refused; a write to a protected path of `a` is refused with the settings of `a`, the
   same path in `b` without ck is not; the approval check of module-paths works for `cd a && python … approve` run as two
   commands and still refuses the chain.
3. **End of a turn.** With `--user` the event before a tool saves the repos with ck that the session touched, in the ck folder of
   the home directory, per session. At the end of the turn the gates run for each of them, in a fixed order, and the first
   block is returned with the name of the repo. Round limits stay separate per repo. The list of a session older than 7 days
   is removed. Criterion: two repos with a red verifier in the second; no touched repo ends without a word; a deleted repo is
   skipped; a damaged list counts as the repo of the current folder only.
4. **Once per event.** When the project's own ck hooks are loaded in the session (the folder in `CLAUDE_PROJECT_DIR` has them in
   `.claude/settings.json` or `settings.local.json`), the user-level hook leaves out the repo that they check. Criterion: with
   both levels on, one event gives one log record and one run of the verifiers, for the started repo and for another repo.
5. **The guard's root.** Without `--user`, when `CLAUDE_PROJECT_DIR` is not in a git repo, `ck guard` takes the repo of the current
   folder, not none. Criterion: a file of the repo is not "outside the repo" and the settings of the repo apply.
6. **Do the hooks run here.** Every run of `ck guard` or `ck hook` for a repo saves its time in the git directory of that repo. In the
   shell of Claude Code (`CLAUDECODE` set) the hook runs just before the command, so without a run in the last 10 minutes the
   hooks do not run in this session. `ck info` (also `--json`), `paths.py start` and `paths.py resume` then warn: guard and gates are
   off here, what the human can run (`ck hooks on`, or `ck install` when the repo has no hooks), and that the rules of
   `AGENTS.md` still apply. Outside that shell, or when the time cannot be read, they say nothing new. Criterion: a test for
   each; a warning never changes the exit code.
7. **Refused approval.** When `approve` is refused for lack of a permission and the hooks do not run here, the message says that this
   is the reason, that sending the message again does not help, and how to turn the hooks on. Criterion: a test with and
   without a fresh time.
8. **Trust.** `ck info` no longer says that the hooks do not work without trust in Claude Code: settings hooks run there also in
   a folder that was never trusted (`claude -p`, cloud). The warning stays for the other tools. For Claude it is shown only
   when the hooks did not run here, and names only what trust is for. Criterion: a test for both.
9. **Guard and consent.** `ck guard` asks before `ck hooks on` and `ck hooks off`, like for the other changes of the harness.
   Criterion: a test; `ck hooks status` passes.
10. **Setup script.** `docs/adapters.md` has a short script for the environment: install ck in a fixed version, `ck install --yes` in
    every cloned repo that has `adlc.config.json`, `ck hooks on --yes`. It skips missing repos and does not stop the session on
    an error. The docs say what happens in a container restored from a cache, where the script does not run again: a repo
    with ck settings but without an installation gets the existing message at the end of the turn. Criterion: the script from
    the docs runs in a test on two temporary repos, one of them without ck, with a fake `uv`.

## Unchanged

- The hooks in the repo and their format: `src/ck/adapters.py:458`
- An error of a hook is a refusal, and a repeated end of the turn passes: `src/ck/modhooks.py:398`
- Outside a repo there are no modules and no gates: `src/ck/modhooks.py:394`
- An answer "ask" without a human is a refusal: `src/ck/guard.py:739`
- The files of the tools stay out of git: `docs/adr/0007-adapters-local-files.md:15`
- The permission for an approval comes only from the hook: `modules/module-paths/hooks/feature.py:323`
- Codex, Gemini and Copilot are not affected: `src/ck/adapters.py:459`

## Plan

1. `src/ck/userhooks.py` and `ck hooks` in `src/ck/cli.py`; the question in `src/ck/guard.py`. Tests: new `tests/test_userhooks.py`,
   `tests/test_security.py`. (1, 9)
2. The repos of an event and the flag `--user` in `src/ck/guard.py` and `src/ck/modhooks.py`; the guard's root. Tests:
   `tests/test_userhooks.py`, `tests/test_modhooks.py`, `tests/test_security.py`. (2, 4, 5)
3. The end of a turn for the touched repos in `src/ck/modhooks.py`. Tests: `tests/test_userhooks.py`. (3, 4)
4. The time of the last run, warnings in `src/ck/info.py` and the trust text in `src/ck/adapters.py`. Tests:
   `tests/test_adapters.py`, `tests/test_cli.py`. (6, 8)
5. Warnings in `paths.py` and `feature.py`, module-paths 0.6.0. Tests: `tests/test_paths.py`. (6, 7)
6. `docs/adapters.md` with the script, `docs/security.md`, ADR-0020, `CHANGELOG.md`. Tests: `tests/test_userhooks.py`,
   `tests/test_docs.py`, `tests/test_language.py`. (10)
7. Trial in this container with the owner's consent: `ck hooks on`, a refused push to `main` in a dry form, an approval in the
   conversation, the end of a turn; then the owner decides whether it stays on. The setup script of the environment is
   changed only by the owner.

## Spec review

(written by `paths.py spec-review` after a review by a fresh agent)

## Approval

(given by the human: the message `approve <hash>` in the conversation, or `paths.py approve` in their terminal)
