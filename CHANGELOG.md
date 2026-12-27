# Changelog

All notable changes to ck-adlc. Format: Keep a Changelog; versions: SemVer.

## [Unreleased]
### Added
- **evals:** `scripts/field.py` is a tool that will measure, on real fixes of two public repos, whether an agent gives a better change with ck, and with a team, than without it. Runs work in a closed place without network, hidden tests decide, and a paid run needs the consent of the human for each stage (ADR-0027). It runs free on the mock model; nothing has been measured on a real model yet.

## [0.13.0] — 2026-12-27
Modules work together as one program, and the first team can work on a task: it loads the knowledge of a role before anybody writes in its files.
### After the update
- `ck update --self` in each repo, then `ck module update`: `module-paths` 0.10.0 is the version that asks the other modules.
- The teams are not added by themselves: the four commands are in [docs/teams.md](docs/teams.md). An older `ck` refuses `module-team` with "event 'task'".
- Codex: the hooks changed, so approve them again with `/hooks`; without it Codex does not run them.
- Nobody has measured yet whether a team gives a better result than one agent; it costs more. The report says so too.
### Added
- **team:** (`module-team` 0.1.0) teams of any field as a part of the task (ADR-0026): `/ck:team` chooses the roles, a hook asks for the knowledge of a role before the first write in its files, the agent `ck-team-executor` does one role after another when there are two or more, and the report says what was loaded and which files changed. Roles and teams come from other modules. The setting `team.suggest` turns off the hint in `/ck:work`. Description and limits: [docs/teams.md](docs/teams.md).
- **team:** (`module-team-it` 0.1.0) the first team, `it`: `frontend`, `backend`, `devops` and the reviewer of `module-gates`.
- **core:** installed modules work as one program: the hook event `task` lets a module speak at the start, in the handoff and in the report of the common task. Its words are marked as not proven, and a failed module is an open point.
- **core:** a module can offer places for files of other modules (`provides.slots`) and fill them (`provides.fills`). `ck module list` and `ck module check` show who adds what; a file that does not fit stops `add`, `install` and `update`.
- **core:** `ck module new <directory> [--for <module>]` writes a new module that passes the check and enables nothing.
- **paths:** (`module-paths` 0.10.0) the active task is in `.git/ck-adlc/task.json` for other modules; `route`, the handoff file and the report have what they say. An active task of another module is never taken over.
### Changed
- **core:** `ck module check` of a module with `requires` compares it with those of them that are installed in this repo, and names what it could not check. Before, it always refused such a module.
- **paths:** (`module-paths` 0.9.3) needs `ck` 0.12.0 or newer: an older one does not protect the session records on which the approval in the conversation relies.

## [0.12.0] — 2026-12-25
A finished task has a proof that the harness made itself, repeated mistakes become reviewed rules, and the guard reads commands the way the shell does.
### After the update
- `ck update --self` in each repo, then `ck module update`: the modules have versions of their own, and the lessons need the new `ck`.
- Codex: the hooks changed, so approve them again with `/hooks`; without it Codex does not run them.
- Claude Code sessions that start above several repos do not run the guard and the gates by themselves: `ck hooks on` turns them on (new in this version).
- A feature or a bug in progress can be finished: a spec in the old format ends as `done, not proven`.
### Added
- **gates:** (`module-gates` 0.6.0) lesson loop, stage 1 (ADR-0017): `/ck:lessons` turns a mistake repeated in two tasks into a pull request with a rule in `AGENTS.md` or a fix of the harness, after the human's confirmation. `lessons.py list|propose|reject|rule|pr` writes the lesson files in `docs/ck/lessons/`; the setting `gates.lessons.protections` adds paths whose change gets a warning in the pull request.
- **gates:** `/ck:review` saves the reviewer's "Important" comments with a category (`scope.py review --comment "category|file|short note"`).
- **core:** a module's hook reply may carry `subjects` (what a block was about), saved in the hook log. `ck info` shows the number of repeated mistakes without a decision, and `ck info --json` the location of the `ck` package.
- **paths:** (`module-paths` 0.5.0) in Claude Code the human can approve a feature spec with the message `approve <hash>` in the conversation, also in a cloud session without a terminal (ADR-0018). The setting `paths.approve.inChat = "deny"` keeps the approval in the terminal; Codex, Gemini CLI and Copilot always do.
- **paths:** `paths.py resume <spec file>` continues a feature on another machine from its committed spec file, which now has `Base:` in the header. The human approves again after seeing what could not be checked. `status` without a task lists the unfinished features, and the handoff file has the messages for the new session.
- **gates:** (`module-gates` 0.7.0) lesson loop, stage 2 (ADR-0019): a lesson about the harness found in another project can be sent to ck-adlc as a pull request with one file. `lessons.py send` prints the exact text, refuses details of the project and lists the words that the human is asked about; the agent sends it only after the human's yes, and `lessons.py sent` remembers it. In ck-adlc `lessons.py received|resolve` lists and closes such lessons. The setting `gates.lessons.send = "deny"` switches sending off, also for a whole organization.
- **core:** the hook log has the version of the module that blocked, and so do the reviewer's comments. A lesson sent to ck-adlc comes back only after repeats with a newer version.
- **core:** `ck hooks on|off|status`: hooks at the user level for Claude Code sessions with several repos, which do not read the hooks of a repo (ADR-0020). The guard and the module hooks run for every repo an event concerns, the end of a turn checks all of them and gives one answer. They are silent in a session that starts in a repo.
- **core:** `ck info` warns when the guard or the gates do not run in this Claude Code session, and says how to turn them on (`hooksOff` in `--json`). The record of the sessions is in `~/.ck-adlc/sessions/`.
- **paths:** (`module-paths` 0.6.0) `start`, `resume` and a refused `approve` say when the ck hooks do not run in the session.
- **docs:** what is a hard block and what only a request in each tool, and `gitleaks` in CI beside our secret scan ([docs/security.md](docs/security.md)); installation of a pinned version ([docs/installation.md](docs/installation.md)).
- **docs:** a setup script for environments of Claude Code on the web (`docs/adapters.md`).
- **paths:** (`module-paths` 0.7.0) a feature is finished only when every requirement has its proof (ADR-0021). Each requirement names its test in a line `Test:`; `paths.py test --requirement N` saves it when it fails for the given reason without the code, and `finish` runs the saved tests. Tests that pass before the change and checks by hand are listed for the human before the approval. The records are in the spec file and survive `resume`; an edited one does not run.
- **paths:** a feature spec names its consumers and disputed terms (`--consumers`, `--terms`), and a spec that names a contract file needs a section `Contract` (compatibility, retries, order, errors).
- **paths:** the setting `paths.contractFiles`: a change of a contract file (OpenAPI, AsyncAPI, proto, GraphQL schema, Avro, WSDL) needs a plan, like `paths.riskPaths`.
- **paths:** `done` and `verified` need a proof that the harness made itself on the final files, or a check confirmed by the human (ADR-0022). `finish` and `verify` run the test on the final version and on the old one, in temporary copies. `paths.py break` saves for each requirement a change of the code that its test has to notice. Checks by hand give the status `to check` until the human sends `checked <hash>`. Everything else ends as `done, not proven`.
- **paths:** a fourth form of the line `Test:`, `<code file>, tests inside the code`; the settings `paths.proof.prepare` and `paths.proof.timeout`.
- **paths:** a change of the files after the proof, or a status written by hand, is found at the end of the turn, and the status goes back.
- **gates:** (`module-gates` 0.7.1) `/ck:review` and the reviewer judge whether each saved break hits its requirement.
- **paths:** (`module-paths` 0.7.1) on Windows a proof stopped after its time limit left a record of its copy in `git worktree list`; now the folder is removed as soon as the system releases it, and the record always.
- **paths:** (`module-paths` 0.8.0) a test weakened by the task itself is found when its old content fails on the new code, and otherwise named for the review when lines were removed (ADR-0023). When a task changed or deleted an old test file, or added a file that can switch old tests off, `finish` and `verify` run the old tests on the new code, with the command and the settings of the commit the task started from. Everything except `hold` gives the status `to check`, now also for a bug and a quick change, until the human sends `checked <hash>`. A feature can have such a change approved in advance in the section `Changed tests` of its spec. The settings are `paths.proof.oldTests`, `paths.proof.testFiles` and `paths.proof.oldTestsTimeout`.
- **gates:** (`module-gates` 0.7.2) `/ck:review` and the reviewer judge each changed old test that `finish` or `verify` named.
- **paths:** (`module-paths` 0.9.0) a finished task ends with a report that the harness makes from the saved proof (ADR-0024): what was checked, with which command, the open points and the time of the harness. `finish`, `verify` and `checked` print it and write it into the task file as the section `## Report`; `paths.py report` prints it again and says when it does not hold any more. The path skills tell the agent to pass it on as it is. `spec-check` refuses the heading `## Report` before `## Spec review`.
- **paths:** every command of `paths.py` on a task saves its time in `.git/ck-adlc/hooks/times.jsonl`; nothing is sent.
- **core:** `ck info --stats` shows the time of the harness on a finished task per path: runs, own work and ends of a turn. Damaged numbers in the log are left out, also in the older median of the hook time at the end of a turn.
- **evals:** `scripts/overhead.py` measures the hooks and the commands of the three paths on a small example, without a model.
- **guard:** long commands are checked about a fifth faster; the answers stay the same.
- **core:** `ck info --stats` shows finished tasks and how many of them were not proven.
- **core:** `ck info` shows for each installed tool whether its own sandbox is on in the settings, off or unknown, and which file or variable says so (`sandbox` in `--json`). It warns when the sandbox of Claude Code is on, but cannot start here (Windows outside WSL, no `bwrap` or `socat`). `ck install` says how to turn it on; ck changes no setting of a tool for it ([docs/security.md](docs/security.md#4-the-sandbox-of-the-tools)).
- **gates:** (`module-gates` 0.8.0) review of lesson rules (ADR-0025): after 20 tasks a rule from a merged lesson waits for a review. `lessons.py review` shows what the log of this checkout says about it; the human decides `keep` or `retire`, and `lessons.py pr --review` prints one pull request for all decisions, which only a human merges. When the mistake is repeated after the removal, the lesson comes back and says so. `/ck:lessons` asks about one rule at a time.
- **core:** `ck info` shows how many rules wait for a review (`lessons.review` in `--json`). A lesson file knows the source of the mistake, its rule and the decision about it (`Source`, `Rule`, `Review`).
### Changed
- **gates:** (`module-gates` 0.8.0) `lessons.py rule` replaces the older rule of the same lesson instead of adding a second line, also when the budget of lines is full, and refuses on a branch without the newest version of the lesson. `reject` refuses a merged lesson with a rule: `retire` removes it. The merge gate knows the new commands in a chain. The commands that write a lesson need this version of the core (`ck update --self`).
- **paths:** `finish` of a quick change needs `--cmd` or `--unproven`; `repro` and `verify` refuse a test that does not load (`--load` for a bug in loading itself) and a command that failed only because its script was missing. A spec in the old format finishes as `done, not proven`.
- **paths:** new task files have `Format: 2` and `Base:` in the header, and their proofs are lines of JSON. Specs started earlier keep their hash and approval and finish as before; the messages before the approval say what is not checked in them.
- **core:** `ck guard` always asks before a `gh` command that names `docs/ck/lessons/received/`, also with `safety.guards.bash = "allow"`.
- **gates:** the merge gate refuses a `gh api` write of a lesson file that does not name a branch `lesson/…` or `ck/lesson-…`, and finds `gh` also in `$(…)`, after `timeout`, `env` or `xargs` and in `bash -c`.
- **paths:** `spec-review --verdict ok` no longer replaces a `conflict` for the same content, and `approve` refuses in the shell of an agent tool (`CLAUDECODE`) without the human's message.
- **core:** `ck guard` asks before `ck hooks on` and `off`, and before a change of the settings in `CLAUDE_CONFIG_DIR`.
- **core:** `ck guard` asks before a `ck` command that changes the harness also behind `VAR=x`, `env`, `timeout`, `xargs`, `if` or in `sh -c`, but not when it is only text (a commit message); before `git rm` and `git mv` of harness files, `chmod -x` of a protected file, a copy of a whole tool folder, a link to one and the removal of `ck-adlc` with `uv` or `pip`; before code for an interpreter (`python3 -c`, `python3 - <<EOF`) that starts such a `ck` command; and before `sudo` and writes to harness files also after `then`, `{` or on a new line.
- **core:** a `<<` without a closing line (`$((1<<n))`) no longer hides the rest of a command from `ck guard`.
- **core:** `ck guard` and the merge gate read a shell command in one pass: a comment with an apostrophe (`# don't`), an escaped quote, `$'…'` or a `<<` in quotes no longer hides the commands after it, and commands in `"$(…)"`, `${x:-$(…)}`, a heredoc without quotes in its mark, a heredoc for a shell, `trap`, `coproc`, `su -c` or after a redirection (`2>/dev/null git push`) are checked. A write after a `cd` that may not run (`if …; then cd x; fi`) is checked in both folders. One very long word no longer takes the guard many seconds.
- **core:** `ck guard` asks before a write to the session records of the tools (`~/.claude/projects/**/*.jsonl`, `~/.codex/sessions/**`); the agent's memory there stays writable.
- **gates:** the merge gate refuses the agent a merge into the main branch or a push to it that brings lesson files, also with `gates.merge.agent = "ff-only"`; `git push --branches` is refused like `--all`.
- **core:** `ck guard` checks in a separate process and refuses within 8 s (16 s with `--user`) when a check does not end. Before, a command padded with repeated words, or a short one that names a big SQL file, could outlast the 10 s limit of the tools, which then let it through unchecked. Every check takes about 0.1 s longer.
### Fixed
- **guard:** the `PowerShell` tool of Claude Code passed without any check; it now has the guard and the module hooks, after `ck update` in the repo (and `ck hooks on` again, where the hooks are at the user level). In PowerShell and `cmd` the guard also refuses deleting a drive, the home folder or `.git`, an encoded command and more ways to read `.env`, and sees the file that `Set-Content`, `Add-Content`, `Out-File` and `Rename-Item` change. It asks about running as the administrator, `Set-ExecutionPolicy`, a new Windows task or service. In Gemini CLI a search in a file with secrets (`grep_search`) is refused.
- **guard:** in Codex a question of `ck guard` is now a refusal. Codex does not support the answer `ask` of a hook and ran the command, so `git push`, `rm -rf` or a change of the harness went through without a word.
- **paths:** (`module-paths` 0.9.1) `checked` refuses a task file without the result of the last proof, for example an older version restored while the task waits for the human. Before, it accepted the confirmation, and an older report could stay in the file for good.
- **paths:** (`module-paths` 0.9.2) `checked` recognizes the records of an earlier proof also when the end of the turn has already written the text of the new check into the restored file. A section that the human adds after the records, whatever its heading, no longer keeps an outdated report in the file.
- **core:** `ck guard` checks an `rm` with thousands of repeated options (`-rm`, `--rm`) in a fraction of a second; before, the time grew with the square of their number.

## [0.11.0] — 2026-12-23
English everywhere (ADR-0016), required gates and a question before every command that cannot be undone.
### Breaking
- **core, modules:** the texts of the harness are in English: `ck` messages, commands, skills, agents and the `AGENTS.md` block. The agent still answers in the language the human writes in: the block has a rule for it and `language` defaults to `auto` (was `pl`, which nothing applied). Run `ck update` to replace the installed texts.
- **paths:** (`module-paths` 0.4.0) the default task folder is `docs/ck/tasks` (was `docs/ck/zadania`) and the headings of task and spec files are in English. Finish features in progress before the update: a spec with Polish headings does not pass `spec-check` and its approval is no longer valid. To keep the old folder: `ck config set paths.dir docs/ck/zadania`.
- **evals:** files and keys renamed: `evals/p0/set`, `human-ratings.json`, `ratings` (was `oceny`), judge answers with `rating` and `reason`, `scripts/p0_set.py`.
### Added
- **core:** `ck info --require-modules NAME[,NAME]` for CI: fails when the project does not require the module, the lock has no pin or the source content differs from the pin. `ck install` says when the gates are off, `ck info` when `module-gates` is installed but not required.
### Fixed
- **gates:** (`module-gates` 0.5.0) patterns that start with a dot (`.github/workflows/**` in `gates.scope.protectedPaths` and other path settings) now match; the leading dot was dropped, so such paths were not protected.
- **core:** `ck guard` asks before commands whose effect cannot be undone. The rule for destructive SQL never saw SQL in quotes, so `psql -c 'DROP DATABASE prod'` ran without a question. Now covered: SQL given in quotes, a heredoc, a pipe or a file (also `DELETE` and `UPDATE` without `WHERE`), database tools (`dropdb`, `redis-cli FLUSHALL`), migrations that reset data (Prisma, Django, Rails, Laravel, Flyway and others), cloud data (`aws`, `gcloud`, `az`), container volumes, disks, discarded git work, `xargs rm`, and a bulk delete of a folder with uncommitted work. `rm -rf ./*` and `find . -delete` are refused.
- **core:** `ck guard` asks the human before the whole `.ck-adlc` folder or a tool settings folder (`.claude`, `.codex`, `.gemini`, `.github`) is deleted or moved away; before, only paths inside them were covered.
- **core:** the end of a turn is blocked when the project settings name modules but the checkout has no installation (a deleted `.ck-adlc`, a fresh clone) or lacks a required module; before, the turn ended without gates and without a message.
- **paths:** references in Unchanged to files in folders that start with a dot (`.github/…`) are found.
- **release:** `scripts/release.py` ignores ck task files when it checks for a clean tree; other uncommitted changes still stop the release.
### Changed
- **docs:** files and folders in the repo have English names; links to the old names (e.g. in `docs/adr/`) need an update.
- **core:** the block marker in `.git/info/exclude` and the `pre-commit` hook is in English; blocks written by an older `ck` are recognised, replaced on update and removed on uninstall.
- **tests:** `tests/test_language.py` rejects Polish text outside a list of exceptions.
- **verify:** `scripts/verify.py test` and `quick` run test classes in parallel (one process per core, at most 8) and check that as many tests ran as were found.

## [0.10.0] — 2026-12-23
Paths and telemetry after the first dogfooding, ff-only exception for the agent's merge.
### Added
- **gates:** (`module-gates` 0.4.0) exception `gates.merge.agent = "ff-only"`: the agent may merge into the main branch with a fast-forward and push it without force; `gh pr merge`, a regular merge and rewriting history are still blocked. Default: `deny`.
### Fixed
- **paths:** (`module-paths` 0.3.1) the router sends a bug in the test itself (`bug` ticket, only test files) to the quick change instead of the bug path, which requires a code fix; the quick change has `finish`; `clear` and `start --replace` record an unfinished task as abandoned; the Polish "ł" in a task file name becomes "l" instead of disappearing.
- **core:** `ck info --stats` counts abandoned tasks separately and leaves them out of the main pair.
- **tests:** tests on Windows: a path with a drive letter in the write test and decoding `ck` output as UTF-8.

## [0.9.0] — 2026-12-22
Local telemetry, the main pair and paid measurements with consent (Stage 5).
### Added
- **core:** local telemetry `ck info --stats [--days N] [--json]`: metrics per task path from the hook log (turns, verifier rounds, blocks and escalations by kind, refusals before a tool, hook time, de-escalations, conflicts and waiting at the gate, reviewer vetoes, handoffs) and the main pair from git history: time to merge and the share of reverts or `fix:` corrections within 14 days. The log records every end of turn (result, time, kind of block, module labels) and rotates at 5 MB.
- **paths, gates:** (`module-paths` and `module-gates` 0.3.0) kinds of blocks (`kind`), a task path label and module events in the log (route, start, repro, verify, spec-review, approve, handoff, finish); `/ck:review` records the reviewer's verdict.
- **evals:** P0 pilot on Claude Sonnet (6 diffs × 3, about 1 USD): consistent ratings (spread 0.17), agreement with a human awaits real ratings.
- **evals:** a set of 40 changes for the full P0 (`scripts/p0_set.py`) with a rating form for a human and `--diffs` in `scripts/evals.py p0`.
- **evals:** pass@1 and pass^k in the `scripts/evals.py paths` report; a paid measurement on Claude Code (`--model`) only with consent for the given stage (`--consent`) and a cost limit (`--budget`, `--run-budget`).

## [0.8.0] — 2026-12-22
Feature path, phase boundary, effort and SAST (Stage 4).
### Added
- **paths:** feature path `/ck:feature` (`module-paths` 0.2.0): intent (Problem, Outcome, Affected, Constraints, Open questions), one spec file with requirements, Unchanged rules that refer to code or domain documents, and a plan, `spec-check`, review by the `ck-paths-spec-reviewer` agent and one gate approved by the human in their terminal (`approve`; the hook refuses it to the agent). Until approval, writes outside the spec are refused; changing the spec after approval invalidates the approval. The router sends to feature instead of "plan".
- **paths:** closing a phase with `/ck:handoff` (a handoff file with the command that starts a new session), a suggestion to start a new session once per task after about 80k tokens of context (`paths.phase.warn`) and effort per path and phase (`paths.effort`).
- **gates:** SAST (`module-gates` 0.2.0): a change in auth, input and log paths (`gates.sast.paths`) runs the `sast` verifier from `gates.verify.commands`; without a command the matter goes to the human once (`gates.sast.missing`).
- **core:** `transcript` (path of the session transcript) in the input of module hooks, domain documents in `ck init --facts` (`domain`) and a session start command with effort (Claude Code `--effort`, Codex `model_reasoning_effort`).
- **evals:** P2 (review: no review, self-review, fresh reviewer), P3 (question before assumption, test before code) and P5 (new session with a handoff file) on a mock model (`scripts/evals.py paths`), also in CI.

## [0.7.0] — 2026-12-22
Task paths: router, quick change and bug (Stage 3).
### Added
- **paths:** module `module-paths` (`github:dbqm45/ck-adlc/modules/module-paths`, requires `module-gates`): router `/ck:work` with rules (ambiguity, oracle, reach; risk paths and dependencies always go to plan), quick change `/ck:quick` (DoD in one sentence, thresholds of 100 lines and 5 files → human) and bug `/ck:bug` (Current/Expected/Unchanged, a repro test failing for the stated reason before the code changes, `verify` with the same test, task file and test in the commit). The `pre-tool` and `stop` hooks enforce the order.
- **modules:** `reason` field in the agent format (why a separate agent is needed); a missing one gives a note, from 0.8.0 an error.
- **docs:** architecture diagram (`docs/architecture/diagram-ck-adlc.html`).

## [0.6.2] — 2026-12-22
Gate fixes on macOS and Windows.
### Fixed
- **gates:** the scope block and test protection recognize repo files given through a link (`/var` and `/private/var` on macOS), an 8.3 short name or different letter case (Windows); previously such a write passed as a file outside the repo.
- **gates:** an error already present on the base is also recognized when the test output gives the repo path with links resolved (macOS).
- **tests:** the pytest configuration test also passes without pytest installed.

## [0.6.1] — 2026-12-22
Gates use context and rounds more sparingly, and secrets, CI and dependencies go to the human.
### Added
- **gates:** full verifier output in `.git/ck-adlc/gates/runs/` (the last 20); the model gets an excerpt with repetitions collapsed to `[×N]`, the beginning and the end, and the path to the full output.
- **gates:** the same error after a round of fixes goes straight to the human, without using up further rounds.
- **gates:** secret scan of the uncommitted change at the end of turn; secrets in verifier output are masked (`secrets.mask` in the core).
- **gates:** CI changes (`.github/workflows/`, GitLab, CircleCI, Jenkins and others) are reported like verifier configuration; dependency changes (lockfile, manifests, dependency sections of `package.json` and `pyproject.toml`) go to the human once (`gates.scope.dependencies`: `ask`/`off`).

## [0.6.0] — 2026-12-22
A shared end of task: the `module-gates` module does not let the agent end the turn when tests or lint fail, guards the scope and the tests, and leaves the merge to the human.
### Added
- **gates:** `module-gates` (`github:dbqm45/ck-adlc/modules/module-gates`): verifiers (`gates.verify.kinds`, commands from `ck init --facts` or `gates.verify.commands`) at the end of turn; a red result blocks with the command and the end of the output, after `hooks.maxAttempts` rounds an escalation. A pre-existing error (also red on the base, checked in `git worktree`) and an environment problem (missing tool, script or module, timeout) go to the human once instead of blocking.
- **gates:** `gates.verify.when` (`turn`/`commit`) and `gates.verify.quick` (faster commands for a turn without a new commit); a new commit always gets the full commands, a documentation-only change does not run the verifiers, a state that passed the full set is not checked a second time. A red test is run a second time: green on the second run does not block and goes to `flaky.jsonl`.
- **gates:** scope control (`gates.scope.protectedPaths`, `allowedPaths`), test protection (removed tests counted over the whole change, disabling markers, `gates.tests.markers`) and changes to verifier configuration reported to the human.
- **gates:** block on merge and push to `main`/`master`/branches from `gates.merge.branches`, including `gh pr merge` and `gh api …/merge`.
- **gates:** `/ck:review` and the `ck-gates-reviewer` agent (fresh context, read-only, in the foreground) with a `REVIEW.md` template; an example organization policy that requires `module-gates`.
- **hooks:** module hooks receive their settings (`settings`) and the project commands (`commands`); `permissions.env: ["*"]` gives them the whole environment (the audit shows this as `env-all`). `ck info` warns when `module-gates` or the verifier commands are missing.
- **evals:** `scripts/live.py`: a test on a real model (Claude Code with and without ck), reports in `docs/evals/live-2026-12-21*`. On Sonnet, in tasks with an error that the quick tests do not show: with ck 6/6, without ck 0/6.
### Fixed
- **gates:** the red gate message says explicitly that test expectations are to be adjusted to the behavior the task asks to change (previously a weaker model took this as forbidden and escalated).

## [0.5.0] — 2026-12-21
Modules can enforce steps with hooks, and `ck` makes sure the skill list fits in what the model sees.
### Added
- **hooks:** a module declares scripts in `provides.hooks` (`stop`, `pre-tool`), and `ck hook` runs them in Claude Code, Codex, Gemini and Copilot. The end-of-turn block works for `hooks.maxAttempts` rounds (default 2), then it escalates to the human. A script error or a script changed after installation blocks.
- **budget:** skill list budget `context.budget` (default 8000 characters for Claude and Codex). `ck module add` and `update` refuse when a change exceeds it; `ck info` also warns about an `AGENTS.md` that is too long.
- **skills:** `invocation: path` — a skill only in the module's copy, loaded by a path step, outside the tools' list. Notes about skill names that carry no meaning.
- **evals:** P0 and P1 measurements on a mock model, a probe for end-of-turn hooks (`scripts/hookprobe.py`).
### Docs
- ADR-0009–0014 and an action plan based on the research recommendations.

## [0.4.0] — 2026-12-20
Modules have their own settings.
### Added
- **module:** a module declares settings with a schema (`provides.config`, same format as the core schema); the keys live in its namespace (`module-workflow` → `workflow.*`)
- **config:** module keys go through the same layers and rules as core keys (organization `defaults`/`enforced`, project `locked`, `narrow`, `tighten`, `projectOnly`); `ck config` shows them with the source `module <name>`, and the module reads them with `ck config <namespace> --json`
- **config:** a module key with a typo, or of a module that is not in the repo, gets a hint instead of "unknown key"
- **module:** `ck module check` checks the settings schema

## [0.3.2] — 2026-12-20
The last findings from the pre-pilot review (section C, `docs/pre-pilot-review.md`).
### Fixed
- **guard:** commands for another shell (`bash -c "…"`, `eval`, `pwsh -Command`, `cmd /c`) are checked for writes like ordinary ones; deleting and writing in code inside a command (`shutil.rmtree`, `os.remove`, `fs.rmSync`, `Path.home()…`) count as a write
- **guard:** reading a secrets file through `. .env`, an editor (`vim .env`) and git history (`git show HEAD:.env`, `git log -p -- .env`) is blocked
- **update:** `--rollback` does not overwrite files changed after the update, it only lists them (`--rollback --force` restores everything)
- **info:** in private mode a team `AGENTS.md` brought in by `git pull` is recognized; `ck update` moves the block to `.ck-adlc/AGENTS.md`
- **uninstall:** `.git/info/exclude` is restored byte for byte, also without a trailing newline
- **config:** a key written with dots in its name gets a hint with the nested form; a typo in `locked` is reported
- **module:** a corrupted copy of a module in the cache is written again; a required module without a pin points to `ck module available`; `CK_GIT_BASE=file://` is a local source
- **cli:** `ck init` and `ck config` with `--json` return an object with an `error` field on error
- **info:** Claude Code trust is read from `CLAUDE_CONFIG_DIR` when it is set

## [0.3.1] — 2026-12-20
Fixes from the substitute pilot (`docs/substitute-pilot.md`): edge cases from `tf` and the participant's journey on ten public repos, on three systems.
### Fixed
- **lifecycle:** after a lost manifest (interrupted installation, deleted corrupted manifest) `ck install` recognizes its files by content, so `ck uninstall` leaves nothing behind; an empty manifest is rejected with instructions
- **install:** shared mode saves the adapters in `adlc.config.json`, and `ck install` reads the `adapters` setting: a clone of the repo gets the same tools and is not asked to commit files that are already in git
- **config:** a merge conflict in a JSON file (e.g. `adlc.lock.json`) is named explicitly, with a command to restore the file
- **update:** a corrupted latest backup stops `--rollback` without changes (previously it silently went back to an older one); a stray file in the backup directory does not interrupt the update
- **update:** a read-only file of its own does not stop `ck update --force`, and deletion removes the read-only attribute (Windows)

## [0.3.0] — 2026-12-20
Fixes from the pre-pilot review (`docs/pre-pilot-review.md`, sections A and B).
### Fixed
- **lifecycle:** ck does not write outside the repo through a symbolic link; `--force` keeps the original in `.ck-adlc/originals/`, and `ck uninstall` restores it; files present before installation or changed by a human stay
- **lifecycle:** works in multiple worktrees (shared lock, separate markers in exclude, the hook stays when another worktree uses it); a global `core.hooksPath` gives a warning; a readable error without git; line endings alone (CRLF) are not a change
- **module:** a module with disallowed file names (`..`, absolute paths) is rejected
- **config:** when the organization policy cannot be loaded, guard blocks risky commands; changing `extends` outside the pin in `adlc.lock.json` gives the `org-pending` problem; neither a single value nor `null` overrides `enforced` settings
- **guard:** closed bypasses (quotes, `bash -c`, `--no-verify` variants, `HUSKY=0`, `cd`, PowerShell, `curl -o`, `tar -C`, `find -delete`); secrets files recognized by name regardless of letter case; Grep and Glob are also supervised; fewer false alarms (e.g. `cp .env.example .env`)
- **secrets:** new patterns (GitLab, Slack webhook, Azure, password in a URL, `.env` files); the scope of the scan before `git commit` depends on the command (index, tracked files, everything with `git add`)
- **init:** files with a BOM and a readable error for encodings other than UTF-8; better stack detection (nx/turbo, `packageManager`, poetry, `go.work`, `settings.gradle`, `.slnx`)
- **update:** a failed check for the latest release is remembered for a day

## [0.2.0] — 2026-12-19
### Added
- **update:** `ck info` shows the latest release (once a day; `--offline` without network) and warns when there is a newer one
### Fixed
- **update:** `ck update --self` installs the latest tag; `uv tool upgrade` did not move an installation pinned to a tag. Go from 0.1.0 to 0.2.0 with the install script (once), after that `ck update --self` is enough

## [0.1.0] — 2026-12-18
### Added
- **install:** the bootstrap scripts install the latest release instead of the main branch
- **org:** the major version tag of the policy (`@v1`) is movable; `ck info --verify-org` reports a newer version as a warning
- **module:** `/ck:module`, module catalog (`modules.catalog`, `ck module available`); `ck` commands that change the harness require human consent also when run by the agent
- **init:** `ck init --facts` and `/ck:init` with a project section in `AGENTS.md`
- **skills:** `skills.nameOnlyPrefixes` shortens the descriptions of selected skills
- **module:** module agents in Claude Code, Codex, Gemini and Copilot
- **module:** ck module add|remove|update|list|check
- Claude Code, Codex, Gemini and Copilot adapters
- core security (secret scan in pre-commit, ck guard)
- protection of the organization policy from another repo
- organization policy from another repo (extends github:…@version)
- organization layer in settings (extends, step 1)
- ck install, update, info, uninstall and config (Phase 1)
- core skeleton in Python (ck --version, ck info), CI on three systems
### Fixed
- **guard:** `rm`, `touch`, `mkdir`, `chmod` and similar outside the repo are treated as a write; secret scan before `git commit` (Gemini CLI disables git hooks); merely reading `core.hooksPath` passes
- guard recognizes Windows paths with a backslash
- fixes from the Phase 1 review and hardening of the lifecycle
