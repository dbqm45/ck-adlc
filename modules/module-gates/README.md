# module-gates

The shared finish of every task: verifiers, scope control, test protection, a fresh reviewer and merge
by the human ([ADR-0009](../../docs/adr/0009-shared-finish-module-gates.md), action plan,
Stage 2). The gates are module hooks ([ADR-0011](../../docs/adr/0011-module-hooks.md)), not instructions for the model.

```bash
ck module add github:dbqm45/ck-adlc/modules/module-gates@v0.6.0
```

Make the module required, so that it cannot be removed with one command, and check it in CI, where nobody can turn it
off locally:

```bash
ck config set modules.required '["module-gates"]' --project
ck info --offline --require-modules module-gates      # a CI step
```

The settings and the lock are in git: removing the requirement is visible in review (`CODEOWNERS` for `adlc.config.json`).

## Verifiers at the end of the turn

When the model ends a turn, the `stop` hook runs the project's verifiers: by default `lint`, `typecheck` and `test`.
The commands come from `ck init --facts` (e.g. `npm test`, `python -m pytest`, `go test ./...`) or from the settings.

- **What is checked.** Changes in the working tree and commits not on the base. The base is the tracked branch, or without
  it the default branch (`origin/HEAD`, `main`, `master`). A commit on a new branch without an upstream is also
  checked. Without any base (e.g. a local `main` without a remote repo) every new HEAD is checked once.
- **When and what.** A new commit (not on the base, not yet checked) gets the full commands. The end of a turn without
  a new commit depends on `gates.verify.when`:
  - `turn` (default): runs the commands from `gates.verify.quick`, and the full command for a kind without an entry.
    In `quick` the team sets a faster variant for its tools, e.g. tests of the affected code. The module does not
    guess it, so it works the same in every environment.
  - `commit`: nothing; the verifiers run only on a new commit.
  A documentation-only change (`*.md`, `*.txt`, `docs/`, images) does not run the verifiers at the end of the turn,
  only on a commit. A state that passed the full set is not checked a second time.
- **Flaky test.** A red test runs a second time. Green the second time does not block: the matter
  goes to the human once, and an entry goes to `.git/ck-adlc/gates/flaky.jsonl`. Red twice continues
  like a regular red result.
- **A red result blocks the end of the turn.** The reason contains the command, the exit code, an excerpt of the result and the path to
  the full result, plus the way out: fix it; adjust test expectations only to behavior the task says to change;
  do not delete or disable tests; and if the failure does not come from the change, finish with a report.
  After `hooks.maxAttempts` blocks in a row (default 2) `ck hook` says to end the turn with a report for
  the human, and the next end of the turn passes.
- **Excerpt and full result.** The model gets an excerpt: repeated lines (ignoring numbers) collapsed into one
  with a counter `[×N]`, and from a long result the first 10 and last 40 lines. The full result is in
  `.git/ck-adlc/gates/runs/` (last 20, outside the git tree); the agent can read it instead of running
  the set again. Secrets in the excerpt and in the file are masked with the `ck` scanner (`<hidden secret: …>`).
- **The same failure after a fix.** When the result in the next round is identical (ignoring times, dates,
  addresses and paths), the matter goes to the human at once, without using up the remaining rounds: the agent has to
  describe what it tried and what its hypotheses are.
- **Pre-existing failure.** On a red result the same command runs on the base commit in a temporary
  `git worktree` (it gets links to `node_modules`, `.venv` and `venv`). The same result on the base, ignoring
  numbers, times and paths, is a pre-existing failure: it goes to the human once and does not block later turns.
  A different result, e.g. a new red test next to the old one, or no comparison blocks as usual. The base result is
  remembered for its commit (`.git/ck-adlc/gates/baseline.json`).
- **An environment problem** refers the matter to the human at once, because further rounds will change nothing:
  - missing command (code 127 or 9009, "command not found", "is not recognized");
  - missing script (`npm` "Missing script", no `package.json`, `make` "No rule to make target");
  - missing runner tool itself (`No module named pytest`, `Cannot find module 'jest'`). A missing
    module imported by the project's code is a regular red result.
  - timeout.
- **Tool environment.** The verifiers get the whole environment of the tool (`permissions.env: ["*"]`), so
  the tests see `JAVA_HOME`, `VIRTUAL_ENV` or `DATABASE_URL` just as the agent does. The audit at installation shows this
  as `env-all`.
- **Memory.** A green result and a matter referred to the human are remembered for the repo state and the list
  of verifiers (`.git/ck-adlc/gates/`), so ending a turn without changes does not run the tests a second time. A matter
  with the human comes back only when its cause changes.
- All verifiers and the comparison with the base have 530 s in total. All of them run, so that one round
  shows all errors.
- A repo without detected commands has no verifiers: the gate lets it through, and `ck info` warns about it.

The audit at `ck module add` reports `dynamic-exec` in `hooks/stop.py` (the module runs the project's commands in
a shell) and `env-all`. Both are intended.

## Verifier configuration

The agent does not change what its work is checked with. A modification of these in the change against the base refers the matter
to the human at once (once for a given set of files):
- configuration files: `pytest.ini`, `tox.ini`, `setup.cfg`, `conftest.py` in the root, `jest.config.*`,
  `vitest.config.*`, `.mocharc*`, `karma.conf.*`, `phpunit.xml`, `.eslintrc*`, `eslint.config.*`,
  `.golangci.yml`, `ruff.toml`, `mypy.ini`, `.flake8`, `pyrightconfig.json`, `biome.json`, `.rubocop.yml`,
  `Makefile`, `justfile`, `Taskfile.yml`;
- `package.json`: only `scripts`, `jest`, `eslintConfig`, `mocha` (not version and dependencies);
- `pyproject.toml`: only the sections `[tool.pytest]`, `[tool.ruff]`, `[tool.mypy]`, `[tool.pyright]`,
  `[tool.coverage]`, `[tool.flake8]`.

Custom commands in `gates.verify.commands` are in `adlc.config.json`, which the core guard protects from the agent.

## Scope control

The agent does not extend the task scope itself.

- Before a write (a write tool or a redirection, `tee`, `cp`… in the shell, as the guard sees them) the
  `pre-tool` hook rejects a file in `gates.scope.protectedPaths` or outside `gates.scope.allowedPaths`.
- At the end of the turn the `stop` hook checks the whole change: the working tree, untracked files and commits not on
  the tracked branch. A file out of scope refers the matter to the human at once: the agent has to revert the change or
  explain in the report why it is needed.
- The same matter does not come back in later turns. It comes back when the list of files out of scope changes
  (`.git/ck-adlc/gates/ack.json`).
- **Dependencies** (`gates.scope.dependencies: ask`, default): a change to a lockfile or a dependency file
  (npm, yarn, pnpm, bun, Poetry, uv, Pipenv, PDM, `requirements*.txt`, Go, Cargo, Bundler, Composer, Maven,
  Gradle, NuGet, SwiftPM, pub, Mix, Conan, vcpkg) and to the dependency sections in `package.json` and `pyproject.toml`
  goes to the human once. The agent does not revert it on its own, only describes in the report what it is for. `off` turns
  reporting off; the organization can enforce `ask`.
- **CI** (`.github/workflows/`, `.gitlab-ci.yml`, CircleCI, Jenkins, Azure Pipelines, Buildkite, Bitbucket,
  Travis, Drone) counts as verifier configuration: a change goes to the human once.
- **Secrets in the change.** At the end of the turn the `ck` scanner checks everything that may go into a commit
  (index, changes, new files). A probable secret blocks: the reason gives the file, line, kind and fingerprint, without
  the secret itself. A false positive is reported to the human, who adds an exception in `safety.secretAllow`.
- Comparison with the task plan: `module-paths` (feature spec, quick change limits).

## SAST in auth, input and log paths

A change to a file in `gates.sast.paths` (other than tests: auth, login, sessions, tokens, API, controllers, logs) runs
the `sast` verifier from `gates.verify.commands`, just like the tests: on a red result the end of the turn is blocked,
failures already present on the base do not block. The project chooses the tool:

```
ck config set gates.verify.commands '{"sast": "semgrep scan --config auto --error --quiet"}' --project
```

Without a `sast` command such a change goes to the human once (`gates.sast.missing` = `ask`; `off` turns it off). `sast`
in `gates.verify.kinds` runs the analysis on every change. Reason: in the Veracode study (2025) model code
contained a vulnerability in about 45% of security-related tasks.

## Test protection

Always on, with no setting that turns it off.

- Before a write: refusal to add a marker that disables a test to an existing test file. The built-in
  markers include `@pytest.mark.skip`, `xfail`, `@unittest.skip`, `it.skip`, `xit`, `.only`, `@Disabled`,
  `@Ignore`, `t.Skip`, `#[ignore]`. A new test file may have them.
- At the end of the turn: fewer test definitions in total across all files of the change (including deleted and
  new ones) or a new marker in the diff blocks the end of the turn. Moving a test to another file and deleting
  a helper file without tests are not a problem. After the round limit the matter goes to the human and does not come back until the set of problems
  changes.
- `gates.tests.markers` adds your own regular expressions (a `grow` list).
- Test files are recognized by path: `tests/`, `test_*.py`, `*_test.go`, `*.test.ts`, `*.spec.js`,
  `*Test.java`, `*_spec.rb` and similar.

## Fresh reviewer and REVIEW.md

- The `ck-gates-reviewer` agent works in a new context and has only read tools in all
  tools (Claude: `Read, Grep, Glob`; Codex: `sandbox_mode = "read-only"`; Gemini: read tools;
  Copilot: `read`, `search`). It assesses correctness against the DoD or SPEC.md. Style is at most 5 minor comments.
- The `/ck:review` command collects the diff against the base, runs the reviewer with only the task goal, the DoD, the diff and, for
  a feature, the proofs from `finish` (does each break hit its requirement), and for every path the changes of old tests that `finish`
  or `verify` named ([ADR-0023](../../docs/adr/0023-old-tests-on-the-new-code.md)),
  without the author's assessment, and finishes with a report with the verdict and the verifier output.
- Review rules: `REVIEW.md` in the repo root. Without it the reviewer reads the module template
  (`.ck-adlc/modules/module-gates/review/REVIEW.md`): passes, the definition of "Important", at most 5 minor comments,
  "Do not report", lenses in shadow mode. Copy the template to the repo and adapt it to your team.
- Every "Important" comment has one category from a closed list: `missing-test`, `edge-case`, `error-handling`, `security`,
  `spec-mismatch`, `broken-behavior`, `compatibility`, `other`.
- The review is not enforced by a hook yet. The task path will enforce it (`module-paths`, Stage 3).

Step 4 of `/ck:review` saves the reviewer's verdict in the local hook log
(`python .ck-adlc/modules/module-gates/hooks/scope.py review --verdict ok|important --important N`);
`ck info --stats` counts reviewer vetoes from it ([docs/telemetry.md](../../docs/telemetry.md)). `--comment "category|file|short
note"` (repeatable) saves the "Important" comments for the lessons below.

## Lessons from repeated mistakes

A mistake that appears in a second task becomes a proposal ([ADR-0017](../../docs/adr/0017-lesson-loop.md)): a block with a
subject (protected or out-of-scope path, weakened test, merge, secret, a verifier failure that reached the human) or a
reviewer's comment of the same category in the same folder. `ck info` shows the number of proposals; `/ck:lessons` goes
through them one at a time, and nothing is written before the human confirms.

| Command (`python .ck-adlc/modules/module-gates/hooks/lessons.py …`) | What it does |
| --- | --- |
| `list [--all] [--json]` | new repeats with their source (gate or review); `--all` adds the proposed and rejected ones |
| `propose <key> --kind project\|harness --what "…" --change "…"` | writes `docs/ck/lessons/<slug>.md` |
| `reject <key> --reason "…"` | the mistake is never listed again |
| `rule <slug> --text "…"` | one line in `## Lessons` in `AGENTS.md`, outside the ck block, within `context.budget.rulesLines`; it takes the place of the lesson's older rule |
| `review [--all] [--json]` | the rules that wait for a review, with what the log of this checkout says about them, and the lines without a lesson; `--all`: all rules of merged lessons |
| `keep <slug> --reason "…" [--text "…"]` | the rule stays; `--text` names its line after a change by hand, or the line of a lesson from before 0.8.0 |
| `retire <slug> --reason "…" [--text "…" \| --gone]` | takes the rule out of `AGENTS.md`; the lesson file stays. `--gone`: a human already removed the line |
| `pr --review [--checked "…"]` | one pull request text for all decisions about rules on this branch |
| `pr <slug> [--checked "…"]` | prints the title and body of the pull request, with a "Changes protections" warning when the change touches `gates.lessons.protections` |
| `send <slug> --what "…" --change "…"` | prints a lesson about the harness for ck-adlc; writes and sends nothing |
| `sent <slug> [--url <address>]` | saves in the lesson that it was sent (without `--url`: by hand) |
| `received [--json]`, `resolve <name> --result "…"` | only in ck-adlc: lists and closes the lessons from other projects |

- The script sends nothing and calls no model; the agent opens the pull request with the tools of the session.
- Merging the pull request accepts the lesson. When the mistake is repeated in two new tasks after the merge, the lesson
  comes back with the note that the change did not help.
- A project with its own `REVIEW.md` should add the categories from the module's template.

### Review of the rules

Every rule is read in every session, so a rule that does not help any more should go
([ADR-0025](../../docs/adr/0025-review-of-lesson-rules.md)). ck removes none on its own.

- **When:** after 20 tasks begun in this checkout after the merge of the lesson. `ck info` shows the number of rules to review.
  A rule whose mistake was repeated in two of these tasks is a new repeat instead.
- **What the numbers mean:** they come only from this checkout, and ck does not know whether these tasks could make the
  mistake. With the source `gate` a gate stops the mistake also without the rule; with `review-comment` no gate does, so a
  mistake that did not appear can mean that the rule works.
- **Decision:** the human says keep or remove for one rule at a time. All decisions go on one branch
  `ck/lesson-review-<date>` and in one pull request that only a human merges. They hold after the merge; until then other
  branches still show the rule as waiting.
- **Afterwards:** a kept rule is counted again from the merge. When the mistake is repeated in two tasks after the merge of a
  removal, the lesson comes back with the note "repeated after its rule was removed" and the reason of the removal.
- An older `ck` would lose the new fields of a lesson, so the commands that write one then ask for `ck update --self`.

### Sending a lesson about the harness to ck-adlc

A lesson about the harness found in another project can be sent to ck-adlc as a pull request with one file
([ADR-0019](../../docs/adr/0019-harness-lessons-from-projects.md)). The file has the gate, the source, the number of tasks,
the versions and two texts written for this purpose; nothing is copied from the local lesson.

- **Consent each time.** The agent shows the exact text and the target repo and waits for a clear yes. The repo may be
  public: the text, the account name and the author of the commit become visible. `ck guard` also asks before a `gh` command
  that names `docs/ck/lessons/received/`. Without write access the person gets the text and sends it themselves; the agent
  creates no fork and no issue.
- **Check for project details.** What surely tells about the project is refused: addresses, paths and names from the repo, the
  remotes, the organization's policy and the git settings. Where the program is not sure, because the name is also an ordinary
  word, it lists the word and asks the human. It does not know other names, for example of customers: read the text.
- **Target:** the repo ck comes from (`CK_SELF_REPO` for a company mirror).
- **Switch off:** `gates.lessons.send = "deny"`; an organization sets it in `enforced`.
- **Afterwards** the lesson comes back only when the mistake is repeated in two tasks with a newer version of the module.

## Merge is done by the human

The `pre-tool` hook rejects commands that close the task for the human:
- `git push` to the main branch (`main`, `master`, the default branch of `origin` and `gates.merge.branches`), including
  `HEAD:main`, `+x:refs/heads/main`, `--all`, `--branches`, `--mirror` and a plain `git push` from the main branch;
- `git merge` on the main branch;
- `gh pr merge` and `gh api … /merge` with the method `PUT` or `POST`.

Project exception: `gates.merge.agent = "ff-only"` lets the agent merge by fast-forward
(`git merge --ff-only`) and push the main branch without force. Still rejected are `gh pr merge`, a regular
`git merge`, `+refspec`, `--force*`, `--all`, `--branches`, `--mirror` and deleting branches. Default `deny`; the organization can
enforce `deny` (`tighten`).

Lesson files (`docs/ck/lessons/`) are merged only by a human, also with `ff-only`: the hook refuses a merge into the main
branch or a push to it when the commits that are new for the main branch on the remote change them, or when it cannot tell
what the source is. In a chained command it checks every ref the command names, the current branch and uncommitted files.
A `git fetch` or `git pull` of another branch in the same command is refused: fetch in a separate command first. A `gh api`
write of a lesson file is refused when the command does not name a branch `lesson/…` or `ck/lesson-…`. After the
human's merge run `git fetch`, so that the hook knows the current state of the remote.

The core guard asks about every `git push`. The module blocks a push to the main branch even when the guard allows
the push or the human approves by reflex.

## Settings

| Key | Default | Meaning |
| --- | --- | --- |
| `gates.verify.kinds` | `["lint", "typecheck", "test"]` | Which verifiers to run. `build` has to be added. A `grow` list: a value from the organization's `enforced` can only be extended. |
| `gates.verify.commands` | `{}` | Custom commands `{kind: command}`. A kind without an entry takes the command from `ck init --facts`. |
| `gates.verify.when` | `turn` | `turn`: verifiers at the end of every turn with a change; `commit`: only on a new commit. `tighten`: the organization can enforce `turn`. |
| `gates.verify.quick` | `{}` | Faster commands for the end of a turn without a new commit `{kind: command}`. The full commands run on a commit. |
| `gates.scope.protectedPaths` | `[]` | Paths (glob, e.g. `.github/workflows/**`) the agent does not change. A `grow` list. |
| `gates.scope.dependencies` | `ask` | `ask`: a dependency change goes to the human once; `off`: not reported. `tighten`: the organization can enforce `ask`. |
| `gates.scope.allowedPaths` | `["**"]` | Paths where the agent may change files. A `narrow` list: it can only be narrowed. |
| `gates.sast.paths` | auth, login, session, security, crypto, password, token, api, routes, controllers, handlers, logging, logger | Paths whose change runs SAST. A `grow` list. |
| `gates.sast.missing` | `ask` | `ask`: a change in these paths without a `sast` command goes to the human once; `off`: not reported. `tighten`. |
| `gates.tests.markers` | `[]` | Additional markers of a disabled test (regular expressions). A `grow` list. |
| `gates.merge.agent` | `"deny"` | `ff-only`: the agent merges only by fast-forward and pushes without force; `deny`: not at all. `tighten`. |
| `gates.merge.branches` | `["main", "master"]` | Branches the agent does not push to and does not merge on (besides the default branch of `origin`). A `grow` list. |
| `gates.lessons.protections` | guards, gates, hooks, harness settings, CI | Paths whose change by a lesson gets a warning in the pull request. The built-in ones always count; the setting only adds. |
| `gates.lessons.send` | `"ask"` | `ask`: a lesson about the harness may be sent to ck-adlc after the human accepts the exact text; `deny`: not at all. `tighten`: the organization can enforce `deny`. |

To keep a project from removing the module or a verifier, the organization sets in `enforced`
`modules.required: ["module-gates"]` and `gates.verify.kinds` (example: `docs/examples/adlc.org.json`).
`ck module remove module-gates` then ends with a refusal, and the list of verifiers always contains the values from
`enforced`.

## Limitations

- Without `gates.verify.quick` the end of the turn runs the project's full commands. A set longer than 530 s goes to
  the human; then set a faster command in `gates.verify.quick` or `gates.verify.when: commit`.
- A red test is run twice, so a round with a real failure takes longer.
- The comparison with the base sees only the result of the commands. When the base worktree lacks something that is only in the working
  tree (e.g. `.env`, generated files), the base result will differ, and the gate will block as with a regular
  red result.
- A flaky test gives different results, so it will not be treated as a pre-existing failure.
- Test protection counts test definitions and markers in the diff. It does not detect weakened assertions inside
  a test; that is the job of the fresh reviewer.
