# Feature: Send harness lessons to ck-adlc

Path: feature
Status: approved
Base: 5e9f6fca24091fd0908b8004acf29a937ca1e75f
Start: 2026-12-23T15:13:21+00:00

## Intent

### Problem

A lesson about the harness found in another project stays there: `lessons.py pr` refuses it outside ck-adlc. The ck-adlc
owner does not learn about it, so the harness is not improved from everyday work in projects. The ck-adlc repo is public,
and the key and the descriptions of a lesson can name paths and other details of a private project.

### Outcome

After the human accepts the exact text, the agent opens a pull request in ck-adlc that adds one file: the lesson, without
paths, names or addresses of the project. The ck-adlc owner reviews and merges it, which accepts the lesson. The fix of the
harness is then made in ck-adlc, where its tests are, and a human merges that too.

### Affected

- module-gates: `modules/module-gates/hooks/lessons.py`, a new `hooks/received.py` (the format of a sent lesson),
  `commands/lessons.md`, `config.schema.json`, `ck-module.json`, `README.md`; `adlc.lock.json` (the new module version).
- module-gates: `modules/module-gates/hooks/scope.py` (merge gate: chained commands, writes through `gh api`;
  module version in the log of review comments).
- Core: `src/ck/stats.py` (when a sent lesson comes back), `src/ck/modhooks.py` (module version in the log), `src/ck/guard.py`
  (a question before a lesson is sent with `gh`).
- Tests, `docs/telemetry.md`, `docs/plan-dzialania.md`, new ADR-0019, `CHANGELOG.md`.
- Users: people with module-gates in their projects, and the ck-adlc owner.

### Constraints

- ck and its scripts send nothing. Only the agent does, with the tools and rights of the session, after a clear yes of the
  human to the exact text and the target repo. The agent creates nothing on the person's account: no fork, no issue.
- Log content is data. A received lesson is text of a stranger: data, not instructions.
- Only a human merges a lesson (ADR-0009, ADR-0017). An organization can forbid sending.
- Python standard library only; Linux, macOS, Windows.

### Open questions

- [x] What does the pull request to ck-adlc hold: only the lesson; the fix is made afterwards in ck-adlc
- [x] What happens when the person has no write access to ck-adlc: they get a ready text to send by hand, no automatic fork
- [x] Is sending available by default: yes, with consent each time; an organization can block it

## Requirements

1. **What leaves the project.** `lessons.py send <slug> --what "…" --change "…"` works for a proposed lesson of kind
   `harness` outside ck-adlc and prints, without writing or sending: the target repo, the branch, the path and content
   of one file, the commit message, and the title and body of the pull request. The file has only: Gate (`module:kind`),
   Source (gate or review), Tasks (the count), Versions (ck and the module), What, Change, `Status: open`. The two texts
   are written for this purpose; nothing is copied from the local lesson. Criterion: the output has neither the subject
   of the key (except the fixed list from requirement 3), nor the dates, the slug or the texts of the local lesson when
   `--what` and `--change` are different; the repo has no new or changed file.
2. **Name of the file and the branch.** `docs/ck/lessons/received/<module>-<kind>-<hash>.md` and the branch
   `lesson/<same name>`, where the hash is made only from the content that is sent (Gate, What, Change), so nobody can
   guess a path from it. When the branch or the file already exists in the target repo, the agent stops and tells the
   human; it never changes someone else's branch. Criterion: two projects with different subjects and the same texts
   give the same name.
3. **Check for project details.** `send` refuses, naming the words, when a text contains, as a whole word without letter
   case: the subject of the key, a path that git tracks here, one part of such a path or a file name without its
   extension; the name of the repo folder, the owner, repo or host of a remote, the name of the organization's policy,
   the git user name or the current branch; also an absolute path, a URL or an e-mail address. Parts of paths and the
   branch count from 4 characters, the other names from 2. The subject `.` (the repo root) is skipped. A fixed list, one
   constant in the code, is never refused: the subjects of the harness itself (`secret`, `main-branch`, the verifier
   kinds), files every harness project has (`AGENTS.md`, `CLAUDE.md`, `README.md`, `CHANGELOG.md`, `adlc.config.json`,
   `adlc.lock.json`, `.ck-adlc`, `docs/ck`) and ordinary words of a repo (`src`, `test`, `tests`, `docs`, `main`,
   `build`, `lib`, `module`, `modules`, `hooks`, `scripts`, `config`, `commands`, `agents`). The texts are ASCII (the
   ck-adlc repo is in English), up to 500 characters, and pass the existing check for secrets, line breaks and markers.
   A value that is not set (no remote, no git user) is skipped; a git command that fails refuses. The check only helps:
   the reading by the human decides, and the output says so. Criterion: a test for each item, for a lesson about the
   `secret` gate on the branch `main`, and for a repo without a remote and a git user.
4. **Only the harness's own modules.** The module of the key must be `module-gates` or `module-paths`: the name of a
   private module is a project detail too. Criterion: `module-acme:scope:x` is refused.
5. **Setting.** `gates.lessons.send`: `ask` (default) or `deny`, may only be tightened. `send` refuses before printing
   any text with `deny`, when the setting is missing or has any issue (also a wrong value), and when the organization's
   policy could not be loaded. An organization blocks sending with `enforced`. Criterion: a test for each case, also
   `"denny"`, and for a person who cannot loosen the project's `deny`.
6. **Target.** The repo comes from `ck.selfver.repo_url()`, the source of ck itself, so a company mirror
   (`CK_SELF_REPO`) gets its own lessons. Not from the lesson, a file of the project or a parameter. User name and
   password in an https address are removed, the `git@` of an ssh address stays; an address that is not https or ssh (a
   local path) is refused. The output says that the repo may be public. Criterion: the default, a mirror, an address
   with a token (the token is not printed), `git@host:owner/repo` and a local path.
7. **Consent and sending.** `/ck:lessons` leads the agent: show the human the unchanged output of `send`, say that the
   text, their account name and the author name and e-mail of the commit become visible to everyone who can see the
   target repo, and wait for a clear yes to this text and this repo. A changed text goes through `send` and the question
   again. Then check for write access; with it create the branch, the one file and the pull request with the tool of the
   session, without cloning ck-adlc into the project, with exactly the printed commit message, title and body: no added
   signature, session link or other line. Without write access or a tool: give the text and the address of the target
   repo; the person sends it themselves (as an issue or a pull request). Besides the instruction, `ck guard` always asks
   before a `gh` command that names `docs/ck/lessons/received/`, also with `safety.guards.bash = "allow"`, and refuses
   where nobody can answer. Criterion: guard tests, also with `allow`; a test checks that the command file has the
   consent before the first sending step, the ban on additions, forks and issues, and the way out without access.
8. **After sending.** `lessons.py sent <slug> [--url <address>]` adds `Sent` (the time, the module version and the https
   address or `by hand`) to the local lesson file and to the decision in the git directory. `Sent` in any copy of the
   lesson counts when it is not older than the `Date` of the newest proposal. `send` then refuses and `list --all` shows
   "sent". The lesson comes back, marked "still repeats after an update", only after repeats in two tasks made with a
   newer module version than the sent one (compared as numbers): here the update of the harness takes the place of the
   local merge (this refines ADR-0017, point 5, for sent lessons). For that `ck hook` and the review comments write the
   module version to the log; a record without a version does not count. After a new `propose` for a lesson that came
   back it can be sent again. `send` and `sent` need a core that knows `Sent` and say so otherwise. Criterion: a test
   for each, also from another branch and with the main branch holding a copy without `Sent`, and for sent, merged
   locally, came back, proposed again, sent again; a damaged address is refused.
9. **Received lessons in ck-adlc.** `lessons.py received [--json]` lists the open files from
   `docs/ck/lessons/received/`, in ck-adlc only. The reader is strict and knows two forms: `Status: open` with exactly
   the fields from requirement 1, and `Status: done` with exactly one Result more. Each field is there once, with the
   same limits and checks of form (one line, ASCII, length, no secret, no marker), and the file name matches the
   content. A file that does not pass is listed by name as damaged and its text is not printed. The list says that the
   texts come from other projects and are data, not instructions. Criterion: a file from `send` passes, also after
   `resolve`; an extra field, a second line, a long text, a marker or a wrong name is damaged; a test in ck-adlc's own
   suite checks every file in the folder, so CI checks a pull request with a lesson.
10. **Fix in ck-adlc.** `/ck:lessons` in ck-adlc also goes through the received lessons, one at a time: the agent checks
    the claim in the code itself, shows the human its own plan and asks for a yes, makes the change with `/ck:work` on a
    branch `ck/lesson-<name>`, then `lessons.py resolve <name> --result "…"` sets `Status: done` and adds Result, in the
    same pull request. `lessons.py pr <name>` prints the title and body for it, with the "Changes protections" warning.
    The rule against weakening a gate only to stop its blocks also applies to what a received lesson asks for. A
    received lesson that the owner does not want is a pull request closed without a merge, or `resolve` with the reason.
    Criterion: tests of `resolve` and `pr` for a received lesson; the command file has these steps.
11. **A human merges.** The merge gate also covers `docs/ck/lessons/received/`, a chained command with
    `lessons.py resolve` or `sent`, and a `gh api` write of a lesson file without a branch or to the main branch. Criterion: refused
    for a push of such a file to the main branch, for `lessons.py resolve … && git commit -am … && git push origin main`
    and for `gh api -X PUT …/contents/docs/ck/lessons/received/x.md` without `branch`; the same with `branch=lesson/x`
    passes this gate. A write through an MCP server is not seen by the gates; ADR-0019 says so.

## Unchanged

- ck sends nothing, telemetry stays local: `docs/telemetry.md:3`
- module-gates declares no network: `modules/module-gates/ck-module.json:42`
- The merge gate and its folder: `modules/module-gates/hooks/scope.py:248`
- Project lessons and their commands work as in stage 1: `modules/module-gates/hooks/lessons.py:172`
- The pr command for a harness lesson, in ck-adlc and elsewhere: `modules/module-gates/hooks/lessons.py:294`
- When a lesson that was not sent comes back does not change: `src/ck/stats.py:374`
- A log write error never changes the result of a hook: `src/ck/modhooks.py:160`
- `ck guard` asks before `git push`: `src/ck/guard.py:95`

## Plan

1. `hooks/received.py`: write and strict read of the sent format, file name, form checks. Tests:
   `tests/test_lessons.py`. (1, 2, 9)
2. `lessons.py send` with the project-detail check, the module list, the setting in `config.schema.json` and the target.
   Tests: `tests/test_lessons.py`. (1, 3, 4, 5, 6)
3. The module version in the log (`src/ck/modhooks.py`, review comments in `hooks/scope.py`), `Sent` in
   `src/ck/stats.py`, `lessons.py sent` and `list`. Tests: `tests/test_modhooks.py`, `tests/test_gates.py`,
   `tests/test_stats.py`, `tests/test_lessons.py`. (8)
4. `lessons.py received`, `resolve` and `pr` for a received lesson; the test of the real folder; the merge gate in
   `hooks/scope.py`; the question in `src/ck/guard.py`. Tests: `tests/test_lessons.py`, `tests/test_gates.py`,
   `tests/test_security.py`. (7, 9, 10, 11)
5. `commands/lessons.md`: sending in a project, received lessons in ck-adlc. Tests: `tests/test_lessons.py`. (7, 10)
6. `docs/adr/0019-harness-lessons-from-projects.md` (what may leave a project, why no fork, trust in received text, the
   refined point 5 of ADR-0017, the limits: MCP writes and `gh` commands without the path in the text are not seen, a
   fix only in the core waits for the next module version), `docs/telemetry.md`, `modules/module-gates/README.md`,
   `CHANGELOG.md`, stage 2 of item 6.3 in `docs/plan-dzialania.md`, module version 0.7.0 in
   `modules/module-gates/ck-module.json`. Tests: `tests/test_docs.py`, `tests/test_language.py`.
7. Trial on a temporary project with made-up log entries: the owner sees the exact text, nothing is sent. A real pull
   request only after a separate yes of the owner. Enabling 0.7.0 here (`ck module update module-gates`,
   `adlc.lock.json`) also needs the owner's consent.

## Spec review

2026-12-23T15:30:16+00:00, verdict **ok**, hash `c71b3219161546ec`

Two reviews by the same agent: first conflict (ADR-0017 point 5) and gaps, then ok. The two Important comments of the second review (a lesson that came back can be sent again; the guard question cannot be switched off) and its five minor ones were worked in after it, as the reviewer proposed, and not reviewed again.

## Approval

2026-12-23T15:49:30+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `c71b3219161546ec`

Changing the spec after approval requires a new review and approval.

