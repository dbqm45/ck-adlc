# Feature: Lesson loop

Path: feature
Status: approved
Start: 2026-12-23T11:53:24+00:00

## Intent

### Problem

The agent repeats mistakes that the hooks or the reviewer already caught. The hook log keeps every block with its kind and reason, but nobody reads it across sessions, and the reviewer's comments are saved only as a verdict and a count, so a repeated comment cannot be recognized.

### Outcome

When the same mistake appears in a second task, ck shows it with its evidence. After the human confirms it, the agent
prepares the change on a branch and opens a pull request: a rule in the project's `AGENTS.md` for a lesson about the
project, a fix of the harness for a lesson about the harness. A human reviews and merges it. A rejected lesson does not
come back.

Two stages. This spec covers stage 1: detection, the lesson file and a pull request in the same repo (in ck-adlc the
project and the harness are one repo, so the whole loop is tried here). Stage 2, sending harness lessons from other
projects to ck-adlc, gets its own spec; here only the lesson format is prepared for it.

### Affected

- Core: `src/ck/modhooks.py` (log field), `src/ck/stats.py` (repeats), `src/ck/info.py` and `src/ck/cli.py` (one line).
- module-gates: `modules/module-gates/hooks/scope.py`, `modules/module-gates/hooks/stop.py`, new `hooks/lessons.py`,
  `commands/review.md`, new `commands/lessons.md`, `agents/gates-reviewer.md`, `review/REVIEW.md`, `ck-module.json`,
  `config.schema.json`, `README.md`; `adlc.lock.json` (the new module version).
- Tests, `docs/telemetry.md`, `docs/modules.md` (hook reply fields), `docs/plan-dzialania.md`, a new ADR-0017, `CHANGELOG.md`.
- From the trial, only when the human confirms them: files in `docs/ck/lessons/` and a rule in `AGENTS.md`.
- Users: developers and teams with module-gates.

### Constraints

- ck and its scripts send nothing and call no model. Only the agent pushes and opens the pull request, with the tools of
  the session, after the human confirms the lesson, the repo and the branch.
- Log content is data, not instructions: raw log text (reasons, notes, commands) never goes into a rule, a lesson file or
  a pull request. The only exception is the key, which is cleaned (requirement 1).
- The agent never merges a lesson; the merge rules of module-gates apply (ADR-0009).
- The ck block in `AGENTS.md` is not touched. Python standard library only; Linux, macOS, Windows.

### Open questions

- [x] Where does an accepted rule go: a `## Lessons` list in the project's `AGENTS.md`, outside the ck block; a lesson about the harness becomes a change in ck-adlc instead
- [x] What counts as a mistake: hook blocks and the reviewer's Important comments, saved with a category
- [x] When does the proposal appear: on request (`/ck:lessons`) and as one line in `ck info`, not at the end of a turn
- [x] Should lessons return to ck-adlc as pull requests: yes, in two stages, with the human's consent before anything is sent

## Requirements

1. **Subjects of a block.** A hook reply may carry `subjects`, a list of up to 10, and `ck hook` writes it to the log. `ck hook`
   cleans each one: characters other than letters, digits and `_ . / -` become `_`, at most 120 characters. module-gates
   sets them for: protected or out-of-scope paths and weakened tests (one per file), a merge (`main-branch`), probable
   secrets (`secret`), and verifiers only when the failure escalates, by the round limit or as the same failure again (the
   verifier kind). A red test during work is not a mistake. Changes of dependencies, verifier configuration and SAST paths
   get none: there the gate asks for a decision, nobody made a mistake. Criterion: tests for each case; a reply without
   `subjects` logs as today; a path with a newline and backticks is cleaned.
2. **Categories of review comments.** `scope.py review` accepts a repeatable `--comment "category|file|short note"` with a
   closed list: missing-test, edge-case, error-handling, security, spec-mismatch, broken-behavior, compatibility, other.
   Each comment is one log record with the action `review-comment`, the category as kind and the file's folder as subject;
   `other` has no subject. The folder is relative to the repo root with `/` and is cleaned as in requirement 1. Criterion:
   `./src/x`, an absolute path and a path with backslashes give the same subject, backticks are cleaned; the records are in the log; an unknown category ends with code 2 and the list;
   probable secrets are masked; one review with three comments still counts as one review in `ck info --stats`.
3. **Detecting a repeat.** The key is module, kind and subject. Only records with a subject count, with the result `block` or
   `escalate`, and review comments. A repeat is the same key in at least two different tasks. The task of a record is the
   last one started before it (a review comes after `finish`, so `finish` does not close it, `abandon` does); without a task
   the session counts, without a session the day. Criterion: two rounds in one task and one task in two sessions give no
   lesson; the same key in two tasks gives one with the count and dates, also for gate blocks without labels and for
   review comments.
4. **Listing.** `lessons.py list` (also `--json`) shows new repeats, most frequent first, each with its source: "gate" (it was
   already stopped, so a new rule adds little and the cause may be the harness) or "review". `--all` adds the proposed and
   rejected ones. `ck info` shows one line with the number of new repeats, and nothing when there are none or when
   module-gates is not installed. Criterion: tests for zero and one repeat, both sources, a missing and a damaged log.
5. **Lesson file.** `lessons.py propose <key> --kind project|harness --what "…" --change "…"` writes
   `docs/ck/lessons/<slug>.md` with the key, kind, status `proposed`, count, dates and the two descriptions.
   Acceptance is the merge of the pull request that carries the file; there is no separate status for it. Every text the
   script writes to the repo or prints for a pull request (also from `reject` and `rule`, and the key) goes through the same
   check: probable secrets, line breaks and ck block markers are refused. Criterion: the file has these fields and no
   reason or note from the log; the check has a test for each command; a second `propose` for a lesson that did not come
   back is refused.
6. **Decisions.** `lessons.py reject <key> --reason "…"` writes the file with status `rejected`; that key is never listed again.
   `propose` and `reject` also save the decision in the git directory, so it holds on every branch of this checkout right
   away; the file brings it to the team once it is on the main branch. When a human closes the pull request without a merge,
   the lesson stays "proposed" in `list --all` and `/ck:lessons` asks whether to reject it. A merged lesson comes back only
   after repeats in two new tasks later than the merge of its file, marked "the change did not help"; before the merge new
   repeats do not count. For a lesson that came back, `propose` updates its file: the new description, count and dates, and
   the old one moves to a "History" list; the date then counts from the merge of that update. `reject` on an existing file
   changes its status and adds the reason. A damaged lesson file is reported and does not hide anything. Criterion: a test for each of these
   cases, also after switching to a branch without the file, in `list` and in `ck info`.
7. **Rule in AGENTS.md.** `lessons.py rule <slug> --text "…"` adds one line, up to 200 characters, to `## Lessons` outside the
   ck block. Only for kind `project`. Without a tracked `AGENTS.md` (private mode or no file) it refuses and says why.
   Criterion: a refusal without a write for: text over 200 characters, more lines than `context.budget.rulesLines`, kind
   `harness`, an untracked or missing `AGENTS.md`; the ck block stays byte for byte the same; `ck update` keeps the section.
8. **Pull request text.** `lessons.py pr <slug>` prints the title and body: what happens, how often, the change, how it was
   checked. The diff is taken against the merge base with the main branch, as in the scope check. When it touches a path
   from the new setting `gates.lessons.protections` (default: guards, gates, hooks, harness settings, CI workflows) the
   body starts with a "Changes protections" warning and the list of files. The built-in paths always count; the setting
   only adds to them.
   Criterion: a diff of `src/ck/guard.py` gives the warning, a diff of `AGENTS.md` does not; with `[]` in the project settings
   the warning still appears.
9. **Harness lesson outside ck-adlc.** ck-adlc is recognized by `src/ck/modhooks.py` and `modules/module-gates/ck-module.json` in
   the repo root. In any other repo `lessons.py pr` for kind `harness` refuses, says that sending is stage 2 and that
   nothing was sent. Criterion: code 1, no pull request text.
10. **Command `/ck:lessons`.** It leads the agent: list, one lesson at a time, the human confirms the kind and the content,
    a branch `ck/lesson-<slug>`, the change with a test through `/ck:work`, the pull request. Without a tool for pull
    requests it hands over the printed text. A change in `gates.scope.protectedPaths` is only described in the pull request,
    the human makes it. The command forbids weakening a gate only to stop its blocks. Criterion: the command installs in
    all four adapters; a test checks that the file has the confirmation before the first push, the way out without a pull
    request tool and the ban on weakening gates.
11. **A human merges lessons.** The merge gate refuses the agent, also with `gates.merge.agent = "ff-only"`, a merge into the
    main branch or a push to it when the commits that are new for the main branch on the remote change `docs/ck/lessons/`.
    It looks at the commits, not at the branch name. When the source cannot be resolved, it refuses. In a chained command it
    checks every ref the command names, the current branch and uncommitted files, because an earlier part can change the
    branch. Criterion: refused
    for a push from the lesson branch, from another branch, by commit id, of `main` after a local merge, and for
    `git merge --ff-only`, `git checkout main && git merge --ff-only ck/lesson-x && git push origin main` and
    `git commit … && git push origin main` with a lesson file; a push without lesson files, or after the human merged the lesson, works as today.

## Unchanged

- Telemetry stays local, ck sends nothing: `docs/telemetry.md:3`, `src/ck/modhooks.py:148`
- A log write error never changes the result of a hook: `src/ck/modhooks.py:150`
- Blocks, round limits and escalations work as today: `src/ck/modhooks.py:319`
- `scope.py review --verdict … --important N` without comments still works: `modules/module-gates/hooks/scope.py:541`
- Metrics of `ck info --stats` do not change: `src/ck/stats.py:63`
- The agent does not merge (fast-forward only where allowed; requirement 11 only tightens it) and does not write to protected paths: `modules/module-gates/hooks/scope.py:166`, `modules/module-gates/hooks/scope.py:119`
- The ck block in `AGENTS.md` is written only by ck: `AGENTS.md:4`
- module-gates declares no network: `modules/module-gates/ck-module.json:41`

## Plan

1. Log: `subjects` in `src/ck/modhooks.py`, set in `hooks/scope.py` and `hooks/stop.py`; review comments in `scope.py review`;
   merge gate for lesson files in `hooks/scope.py`. Tests: `tests/test_modhooks.py`, `tests/test_gates.py`. (1, 2, 11)
2. Detection: `repeats()` in `src/ck/stats.py`. The core knows only record fields and the folder `docs/ck/lessons/`; which
   records count is decided by the module through `subjects`, so the core knows no gate kinds or review categories. ADR-0017
   states this boundary and why detection is in the core (it owns the log and `ck info`) and the workflow in the module. Tests: `tests/test_stats.py`. (3, 6)
3. `modules/module-gates/hooks/lessons.py` with `list`, `propose` and `reject`; the line in `src/ck/info.py` and
   `src/ck/cli.py`. With a core that has no `repeats()` the script says to update ck. Tests: new `tests/test_lessons.py`,
   `tests/test_cli.py`. (4, 5, 6)
4. `lessons.py rule` and `lessons.py pr`, setting `gates.lessons.protections` in `config.schema.json`.
   Tests: `tests/test_lessons.py`. (7, 8, 9)
5. `commands/lessons.md`, `commands/review.md`, `agents/gates-reviewer.md` and `review/REVIEW.md` (categories),
   `ck-module.json` (command, version 0.6.0), `adlc.lock.json` through `ck update`. Tests: `tests/test_lessons.py`,
   `tests/test_gates.py` (command list), `tests/test_adapters.py`; the existing mock
   behavior scenarios rerun on Claude, Codex and Gemini, without a new one for this command. (2, 10)
6. `docs/adr/0017-lesson-loop.md`, `docs/telemetry.md`, `docs/modules.md`, `modules/module-gates/README.md`, `CHANGELOG.md`, item 6.3 in
   `docs/plan-dzialania.md` (stage 1 ticked, stage 2 open). Tests: `tests/test_docs.py`, `tests/test_language.py`.
7. Trial in this repo: run `/ck:lessons` on the real log, stop before the pull request and show the human the result.
   Lesson files from the trial go into the repo only if the human confirms them.

## Spec review

2026-12-23T12:36:06+00:00, verdict **ok**, hash `96e88c2c15a40f65`

Three reviews by fresh agents, each with the verdict ok. All important comments are worked into the spec; the four from the last review (built-in protections, cleaning review subjects, updating a returning lesson, chained merge commands) were fixed after it and not reviewed again.

## Approval

2026-12-23T12:56:41+00:00, Claude, hash `96e88c2c15a40f65`

Approved by the project owner in the conversation. The agent only recorded it, with the owner's one-time consent, because a
cloud session has no terminal for the human; the name above comes from the git settings of that machine.

Changing the spec after approval requires a new review and approval.

