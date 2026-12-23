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

In a cloud session with several repos the ck hooks run for every repo under the start folder that has ck, once per event;
with one repo the setup script installs them in the repo. When they do not run, ck says it in plain words where it
matters: `ck info`, the start of a task and a refused approval.

### Affected

- Core: `src/ck/adapters.py`, `src/ck/guard.py`, `src/ck/modhooks.py`, `src/ck/info.py`, `src/ck/cli.py`, a new
  `src/ck/userhooks.py`.
- module-paths: `modules/module-paths/hooks/paths.py`, `modules/module-paths/hooks/feature.py`, `README.md`, `ck-module.json`.
- `docs/adapters.md`, `docs/security.md`, new ADR-0020, `CHANGELOG.md`, tests.
- Users: people who work with ck in Claude Code on the web.

### Constraints

- The user-level hooks are added only by an explicit command (a human, or the setup script of the environment) and removed
  by one command. The agent does not run it without consent.
- The hooks of a repo and the user-level hooks never both work in one session: the user-level ones are silent when the
  session started inside a git repo. Local sessions in a repo do not change.
- Python standard library only; Linux, macOS, Windows.

### Open questions

- [x] Where are the hooks installed for a session with several repos: at the user level of the container, by an explicit command
- [x] What happens when the hooks do not run: a clear warning, not a refusal
- [x] Are hooks from `~/.claude/settings.json` made in the container loaded: yes, checked on 23 Dec 2026 with a harmless probe in a session with several repos; they ran within a second, without a restart, and stopped after the file was restored

## Requirements

Terms: the **start folder** is `CLAUDE_PROJECT_DIR`. The **known repos** are the git repos directly in the start folder, and the
repo of the current folder, that have ck (`adlc.config.json` or an installation).

1. **Command.** `ck hooks on|off|status` for Claude Code. `on` adds to `settings.json` in `~/.claude` (or `CLAUDE_CONFIG_DIR`) the guard for
   the shell and for reads and writes, and the module hooks before a tool (shell, write, read) and at the end of a turn, all with
   the flag `--user` and the absolute path of `ck`. It shows the change and asks; `--yes` skips the question. `off` removes only
   entries with `--user`. `status` says whether they are there and whether that `ck` still exists. Criterion, a test for each:
   other content stays, also the person's own `ck guard` entry; `on` twice changes nothing; `off` right after `on` gives the
   same bytes, or no file when there was none; a file that is not valid JSON or is a link out of the folder is refused
   without a write; a path of `ck` with a space works.
2. **When they are silent.** With `--user` nothing is checked when the start folder is in a git repo or is not known, or when there is
   no known repo. Criterion: a test for each; a session started in a repo with both levels on gives one log record and one
   run of the verifiers for an event, also after `cd` to another repo.
3. **Guard.** Otherwise the checks that do not depend on a repo run once for every event, also outside a repo: dangerous and
   irreversible commands, files with secrets, settings in the home directory, session records, `ck` commands that change
   the harness. The checks that depend on a repo (its protected files, its settings, secrets in a commit) run for each repo
   that the event concerns, with its settings. The rule "outside the repository" refuses a write only outside the start
   folder, the temp directory and the tool directories. The strictest answer wins. Criterion: from the start folder a read
   of `a/.env`, a write to a session record and `ck hooks off` get the same answer as today in a repo; a write to
   `a/adlc.config.json` asks; an ordinary write to `a`, to `b` from the folder `a`, and to a repo without ck passes.
4. **Which repos an event concerns.** A file: the innermost repo and every known repo around it (a submodule, a nested clone). A shell
   command: the repo of the current folder, the folders of `cd`, `pushd`, `git -C`, `--git-dir`, `--work-tree` and `make -C`, also in a
   subshell and in `bash -c`, and the files it writes to. A folder that cannot be worked out (a variable, `$(…)`, `cd -`) means every
   known repo. Paths are made absolute once, from the current folder of the event, before any check. Criterion: a push to
   `main` of `a` is refused from the folder `a` and through each form above, and with `cd "$D"`; `cd a && echo x > adlc.config.json`
   asks; a write in a submodule of `a` is checked with `a`; the approval check of module-paths works after a separate `cd a`
   and still refuses a chain.
5. **End of a turn.** The gates run for every known repo, in the order of names; a clean repo on its base ends at once, as today. Blocks
   of several repos come back as one message with the names of the repos. The rounds are counted once for the session, in the
   ck folder of the home directory: a round runs all repos, after the limit there is one report for the human and the next
   end passes. A repeated end passes an error of a repo only when that error was already shown in this turn. Criterion: both
   repos red; only the second red; the first fixed and the second then with an error for the first time; an interrupted turn
   leaves no state for the next one; a repo without an installation blocks with the existing message.
6. **Time.** One end of a turn has a budget for all repos that is shorter than the time limit written by `on`, and each script gets at
   most what is left. A repo that was not reached or not finished is a block that names it, never silence. The same for the
   check before a tool: a refusal. Criterion: a test with a small budget and a slow verifier in the first repo.
7. **No installation.** Before a tool, `git push` for a known repo with settings but without its modules is refused with the
   message that is used at the end of the turn. Criterion: refused; after `ck install` it passes.
8. **Code from a clone.** With `--user` a repo whose `.ck-adlc/` has files tracked in git is treated as not installed: its scripts are
   not run, because a clone could bring them. Criterion: such a script is never started and the end of the turn says why.
9. **Do the hooks run here.** `ck guard bash|paths` and `ck hook`, when called with the input of Claude Code, save in the ck folder of the
   home directory that this kind ran in this session (the id from the input). In the shell of Claude Code (`CLAUDECODE` and
   `CLAUDE_CODE_SESSION_ID` set) the hook runs before the command, so a missing kind means that it does not run here. `ck info` (also
   `--json`, in a folder without a repo that has known repos below, and in a clone without an installation), `paths.py start` and
   `paths.py resume` then warn: which of guard and gates are off, what the human can run (`ck install` in a session with one repo,
   `ck hooks on` with several), and that the rules of `AGENTS.md` still apply. Without these variables, or when the record cannot
   be read, they say nothing new. Records unused for 7 days are removed. Criterion, a test for each: no hooks, only the
   guard, both, another session's record, a commit through `pre-commit` (it does not count), parallel writes, `CLAUDECODE` not
   set; a warning never changes the exit code.
10. **Refused approval.** When `approve` is refused for lack of a permission and the gates do not run here, the message says that this is
    the reason, that sending the message again now does not help, how to turn the hooks on, and that the approval must then
    be sent again as the latest message. Criterion: a test with and without a record.
11. **Consent and protection.** `ck guard` asks before `ck hooks on` and `off`; `status` passes. The settings file in `CLAUDE_CONFIG_DIR` is
    protected like the one in `~/.claude`. Criterion: a test for each.
12. **Setup script.** `docs/adapters.md` has a short script for the environment: install ck in a fixed version, `ck install --yes` in every
    cloned repo that has `adlc.config.json`, and `ck hooks on --yes` when there are several repos. It skips missing repos and
    does not stop the session on an error. Criterion: the script taken from the docs runs in a test on two temporary repos,
    one without ck, with a fake `uv`.

Known limits, for ADR-0020 and `docs/security.md`: a repo outside the start folder is checked only while it is the current
folder; a script that changes another repo is seen at the end of the turn, not before; a command on two repos can be refused
because of the wrong one; a session started in one repo to which others are added has only the hooks of that repo;
`disableAllHooks` turns everything off and only requirement 9 shows it.

## Unchanged

- The hooks in the repo and their format: `src/ck/adapters.py:458`
- With hooks in the repo an error of a hook is a refusal, and a repeated end of the turn passes: `src/ck/modhooks.py:398`
- Without `--user` there are no modules and no gates outside a repo: `src/ck/modhooks.py:394`
- An answer "ask" without a human is a refusal: `src/ck/guard.py:739`
- The files of the tools stay out of git: `docs/adr/0007-adapters-local-files.md:13`
- The permission for an approval comes only from the hook: `modules/module-paths/hooks/feature.py:323`
- The hooks of Codex and Gemini are not affected: `src/ck/adapters.py:459`

## Plan

1. `src/ck/userhooks.py` (command, known repos, repos of an event) and `ck hooks` in `src/ck/cli.py`; consent and the protected
   file in `src/ck/guard.py`. Tests: new `tests/test_userhooks.py`, `tests/test_security.py`. (1, 2, 4, 11)
2. `--user` in `src/ck/guard.py`. Tests: `tests/test_userhooks.py`, `tests/test_security.py`. (3, 4)
3. `--user` in `src/ck/modhooks.py`: before a tool and at the end of a turn. Tests: `tests/test_userhooks.py`,
   `tests/test_modhooks.py`. (4, 5, 6, 7, 8)
4. The record of the session in `src/ck/guard.py` and `src/ck/modhooks.py`, the warning in `src/ck/info.py`; what the hooks of
   the adapters look like stays in `src/ck/adapters.py`. Tests: `tests/test_userhooks.py`, `tests/test_cli.py`. (9)
5. Warnings in `paths.py` and `feature.py`; module-paths 0.6.0 that needs the core with the record, its `README.md`. Tests:
   `tests/test_paths.py`. (9, 10)
6. `docs/adapters.md` with the script, `docs/security.md`, ADR-0020, `CHANGELOG.md`; check in the docs of Copilot whether it reads
   the user settings of Claude Code, and write the answer down. Tests: `tests/test_userhooks.py`, `tests/test_docs.py`,
   `tests/test_language.py`. (12)
7. Trial in this container with the owner's consent: `ck hooks on`, a refused push to `main` in a dry form, an approval in the
   conversation, the end of a turn; then the owner decides whether it stays on. The setup script of the environment is
   changed only by the owner.

## Spec review

(written by `paths.py spec-review` after a review by a fresh agent)

## Approval

(given by the human: the message `approve <hash>` in the conversation, or `paths.py approve` in their terminal)
