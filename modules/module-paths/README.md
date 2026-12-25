# module-paths

The `/ck:work` router and three task paths: quick change, bug and feature ([ADR-0010](../../docs/adr/0010-task-paths-module-paths.md),
[ADR-0012](../../docs/adr/0012-quick-change-limits.md), [ADR-0015](../../docs/adr/0015-feature-path.md),
[ADR-0018](../../docs/adr/0018-approval-in-chat-and-resume.md),
[ADR-0021](../../docs/adr/0021-a-test-for-every-requirement.md),
[ADR-0022](../../docs/adr/0022-done-means-proven.md),
[ADR-0023](../../docs/adr/0023-old-tests-on-the-new-code.md),
[ADR-0024](../../docs/adr/0024-final-report-and-time.md), action plan, Stages 3 and 4). Requires `module-gates`: every
path ends with the same gates (verifiers, scope, tests, review, merge by the human).

```
ck module add github:dbqm45/ck-adlc/modules/module-gates@vX.Y.Z --yes
ck module add github:dbqm45/ck-adlc/modules/module-paths@vX.Y.Z --yes
```

The steps of the paths are enforced by hooks and the module script, not by text the model has to remember. The path skills
(`ck-path-quick`, `ck-path-bug`, `ck-path-feature`) have `invocation: path`: they do not go on the skill list, the command says to read them
from the module copy.

## The `/ck:work` router

The ticket type (bug, story, task) is only a starting value. The agent assesses three signals and passes them to the script,
which applies the rules deterministically:

```
python .ck-adlc/modules/module-paths/hooks/paths.py route --kind bug --unclear no --oracle yes --paths calc.py --lines 10
{"path": "bug", "reason": "bug with an oracle: repro test, fix, the same test green", "effort": "medium"}
```

| Condition (in this order) | Path |
| --- | --- |
| epic or spike | `human`: the split, or the question and the time limit, is agreed by the human |
| files in `paths.riskPaths`, `gates.scope.protectedPaths`, contract files (`paths.contractFiles`) or dependency files | `feature`: spec and plan to be approved by the human |
| the DoD cannot be written without questions | `ask`: one question with a recommendation |
| bug with an oracle (test, CI) | `bug` |
| bug without an oracle | `feature` |
| within the quick change limits | `quick` |
| larger | `feature` |

The agent does not choose a path milder than the `route` result. The human can change it (`/ck:quick`, `/ck:bug`,
`/ck:feature`). `effort` is the effort level of the phase from `paths.effort` (below).

## Quick change (`/ck:quick`)

1. `paths.py start quick --title … --dod "<DoD in one sentence>"`: a task file in `paths.dir` and the task state.
2. The change, a test when behavior changes, the verifiers.
3. At the end of the turn a hook counts the change against the state at the start (commits, tree, new files; without
   task files, `paths.quick.ignore` and build artifacts). Above `paths.quick.limits` (100 lines, 5 files),
   in risk paths, contract files or dependencies the matter goes to the human once: the task requires a specification (feature path).
4. `paths.py finish --cmd "<command>" --expect "<message fragment>"`: the command has to pass now. The status is `done` when it
   also fails on the old version for the given reason. Otherwise, and with `finish --unproven "<reason>"`, it is
   `done, not proven`, with the reason in the file and in the message for the human.

The router sends a bug in the test itself (a `bug` ticket, all files are tests) to a quick change: the bug path
requires a code fix and rejects the verification when only the test changed.

## Bug (`/ck:bug`)

1. `paths.py start bug --title … --current … --expected … --unchanged …`: all three are required.
2. A repro test in the project's tests. The `pre-tool` hook rejects code writes (other than tests and task files) until the repro
   is saved.
3. `paths.py repro --cmd "<test command>" --expect "<message fragment>"`: refuses when the code has already changed, the test
   passes, did not run (environment), does not load or fails for another reason. The result goes into the task file.
4. The fix, then `paths.py verify`: the code has changed, and the test as it is now passes on the final version and fails on
   the old one for the reason from `repro`. Status `verified`. A test that lost its assertion is refused. `--load`, for both
   commands, is for a bug in loading itself.
5. At the end of the turn: a code change without repro or without `verify` blocks. The commit with the fix must contain the task
   file and the test.

A turn without code changes (analysis, a question to the human) passes.

## Feature (`/ck:feature`)

Specification before code and one spec+plan gate, approved by the human.

1. `paths.py start feature --title … --problem … --outcome … [--affected …] [--consumers …] [--constraints …] [--terms …] [--questions "a; b"]`:
   a spec file with the intent and room for Requirements, Unchanged and Plan. Consumers says who uses the thing that
   changes, Terms what the disputed words mean here (`none` is an answer). Open questions (`- [ ]`) are settled by
   the human.
2. The agent completes Requirements (numbered, each with an acceptance criterion and a line `Test:`, see below), Unchanged (each rule with a reference to a file in the repo
   in backticks, e.g. `` `docs/domain.md#discounts` ``) and Plan.
3. `paths.py spec-check`: completeness, no open questions, Unchanged references to existing files; when the repo
   has domain documents (`paths.domainDocs`, `ck init --facts` → `domain`), the spec must refer to them. When Affected or Plan
   names a contract file in backticks, the spec needs a section `## Contract` before the review section, with the lines
   `Compatibility:`, `Retries:`, `Order:` and `Errors:` (`does not apply` is an answer).
4. Review by the `ck-paths-spec-reviewer` agent (fresh context, read only): a contradiction with the domain or
   with Unchanged gives `conflict`. `paths.py spec-review --verdict ok|conflict --notes …` saves the result.
5. The end of the turn refers the matter to the human, who approves in one of two ways (next section). The approval applies
   to the content hash (whole headings from `## Intent` to `## Spec review`); changing the spec afterwards invalidates it. A `conflict` needs an approval despite the conflict,
   with an entry in the file; `ok` for the same content does not take a `conflict` back.
6. `paths.py handoff --note …` (or `/ck:handoff`): the handoff file `<task>.handoff.md` with the start command for
   a new session and the phase effort. Implementation in a new session.
7. Implementation according to the plan: for each requirement the test and the code, `paths.py test` and `paths.py break`.
   `paths.py finish`, for checks by hand the human's `checked <hash>`, a commit with the spec, `/ck:review`.

Until approval the `pre-tool` hook rejects writes outside the spec file (tests included), and the end of the turn with such
changes is blocked. The commit with the implementation must contain the spec file.

### A proof for every requirement

Every requirement has one line `Test:` with one of four forms:

| Form | Proof |
| --- | --- |
| `<test file>` | the test fails on the old version for the given reason, passes on the final one and notices the break |
| `<test file>, passes before the change` | behavior that has to stay: the test passes on both versions and notices the break |
| `<code file>, tests inside the code` | no run on the old version; the test passes and notices the break |
| `manual, <how the human checks it>` | no test; the human confirms the check |

The human sees every form but the first one before the approval, in `spec-review` and at the end of the turn.

The **final version** is the working tree without task files, ignored and new generated files. The **old version** is the
commit from the start of the task with the test files of the final version. Each run gets a fresh copy (a temporary
`git worktree`), so nothing changes in the files, the index or the branch of the human.

- `paths.py test --requirement N --cmd "<command>" --expect "<message fragment>"` runs the test on the old version after the approval
  and saves it, also when the code already exists. The other two forms go without `--expect`. When the run with all test files gives
  another failure, it is repeated with only the file of this requirement. `--with <file>` adds a file that the test needs there.
- `paths.py break --requirement N --patch <file or -> --expect "<message fragment>"` saves a diff of the code after which the
  test has to fail. It is refused when the test passes, the code does not load (`--load` for a requirement about loading), the
  diff does not apply, changes nothing, or touches a test, a dependency or a task file.
- `paths.py finish` makes all these runs again, the same command on the same version once, and refuses with the numbers of the
  requirements and the reason of each. It prints requirement, test, command and break side by side. When a contract file
  changed and the spec has no section Contract, it says so for the human and writes it down; it does not refuse.
- With `manual` requirements, or a result of the old tests other than `hold` (next section), the status is `to check`. The human sends `checked <hash>`, or runs `paths.py checked` in the
  terminal, with the same rules as the approval below; then it is `done`.
  `checked` refuses a task file without the result of the last proof, for example a restored older version.
- When files change after `finish` or `verify`, the end of the turn takes the status back and asks for a new proof. It also
  corrects a status written by hand. After the merge of the task file it checks nothing.
- The records are in the section `## Tests` after the approval, one line of JSON for each requirement, outside the hash.
  Their fingerprints are in the local state: a command or a break edited in the file does not run. `resume` prints the records from the
  committed file and takes their fingerprints; a record of a requirement whose text has changed does not count.
- When the form of a test in the approved spec is wrong: edit the spec, commit, `resume <spec file> --replace`, review, approval.

### Old tests on the new code

A test that existed before can be made weaker by the task itself. When a task (feature, bug or quick change) changed or deleted an
old test file, helper or test data, or added a file that a test runner loads by itself (`conftest.py`, `__init__.py` or the
configuration of a test runner among the tests, anything in `__mocks__/`), `finish` and `verify` also run the whole test command on
the new code with the old test files in place ([ADR-0023](../../docs/adr/0023-old-tests-on-the-new-code.md)).

| Result | Meaning | Status |
| --- | --- | --- |
| `hold` | the old tests pass | as the proof says |
| `flaky` | they fail, and pass when run again | `to check` |
| `broken` | they fail twice, and the command passes on the final and on the starting version | `to check` |
| `cannot tell` | everything else: no command, a timeout, no copy, a suite that is red anyway | `to check` |

- With `to check` the human sends `checked <hash>` or runs `paths.py checked`, as for a check by hand. After it the task has the
  status that the proof gave. `flaky` and `broken` are kept for the same files: a repeated `finish` does not run the old tests again. A failure
  before an interruption is kept too: when the next run passes, the result is `flaky`.
- **The command** comes from `adlc.config.json` in the commit the task started from: `paths.proof.oldTests`, else
  `gates.verify.commands.test`, else the test command that `ck init --facts` finds in the files of that commit. The settings `paths.proof.prepare`,
  `paths.proof.testFiles` and `paths.proof.oldTestsTimeout` for this run come from the same place, so a change of them works from the next
  task on. The policy of an organization does not give the command, and personal settings do not count.
- **Approval in advance** (feature): the section `## Changed tests` before `## Spec review` names each old test that the change may alter:
  `- <old test>: <reason>`, `- <old test>, deleted: <reason>`, `- <old test>, moved to <new file>: <reason>`, `- <new file>, new: <reason>`. The human
  sees the lines before the approval. A file whose final state is another one counts as not approved.
- With `hold` the changed old tests with removed lines, the files that can switch old tests off and the approved files are named for the review.
- The result is one line of JSON in the section `## Old tests` of the task file.
- **Cost:** at least one run of the whole suite for each task that touches an old test file, also when it only adds a case or changes a
  document in a folder like `spec/`; at most four runs. They can take longer than the shell of an agent waits: run `finish` or
  `verify` in the background then.
- **Tasks that go to the human although nothing is wrong:** a suite that is red at the start or does not run in a copy; tests changed by
  others and merged into the branch during the task; production code in a folder with the name of a test folder (`src/testing/`); a bug or
  a quick change that rightly changes an old expectation.

### Old format

A new spec has `Format: 2` in the header. A spec without this line was started with an older version: it keeps its hash, its
review and its approval; `finish` does not ask for tests, does not run the old tests and gives `done, not proven`. `spec-check`, `spec-review` and the end of the turn say what
is therefore not checked. `spec-check` and `approve` refuse an old spec that names the heading `## Spec review` in its
text, because its hash ends there.

### Approval by the human

- **In the conversation (Claude Code):** the human sends a message that is only `approve <hash>` (with a conflict:
  `approve <hash> despite conflict`), and the agent then runs `paths.py approve`. The `pre-tool` hook lets this one command
  through when the latest message of the human in the session record is exactly that, with the hash of the current spec,
  newer than the review and not used before. Only messages that Claude Code marks as typed by the human count: not tool
  results, other agents, notifications, scheduled messages or `claude -p`. When a newer message has no known author (also an
  interruption or a message waiting in the queue), the hook refuses; the human sends the approval again.
- **In the terminal:** `paths.py approve [--despite-conflict]`. The only way in Codex, Gemini CLI and Copilot, which do not
  mark who wrote a message, and with `paths.approve.inChat = "deny"`. The script refuses in the shell of an agent tool
  (`CLAUDECODE`) without the permission from the hook.

When the ck hooks do not run in the session, nothing reads the message: `approve` then says that this is the reason and how
to turn the hooks on (`ck install`, or `ck hooks on` with several repos,
[ADR-0020](../../docs/adr/0020-hooks-in-cloud-sessions.md)). `start` and `resume` warn about it too. This needs `ck` in
`PATH` from the first core release with `ck hooks`; with an older one the warnings do not appear.

The file and the state say which way it was: the git name, or "by the human in the conversation" with the session id.

### Resume on another machine

`paths.py resume <spec file> [--base <commit>] [--replace]` restores a feature from its committed spec file: title, base
(`Base:` in the header, `--base` only for a file without it) and the review when it covers the current text. The approval
does not move: the human sends the message again. `resume` prints what it could not check (the verdict, the base, the files
changed since the base, the saved tests with their commands and breaks), because the file can be edited. Until the
approval the gate compares with the commit at `resume`, so
work already committed stays. In a shallow clone: `git fetch --unshallow` first. `paths.py status` without a task lists the
unfinished feature specs. Quick changes and bugs cannot be resumed: they have no phase boundary, and the proof of a repro
test belongs to the machine where it ran.

## The report of a finished task

`finish`, `verify` and `checked` end with a report that the harness makes from the saved proof
([ADR-0024](../../docs/adr/0024-final-report-and-time.md)): each check with its command and its results, the old tests, the time of
the harness and the open points. `paths.py report` prints it again without a run.

- **Open points** are everything that was not proven or that a program cannot judge: a task that is not proven, checks by hand (waiting, or
  confirmed by whom and when), tests that pass before the change or are inside the code, notes of the proof (`--load`, `--with`), files for
  the review, a changed contract without a section Contract, a quick change over its limits or without a full check of the protected paths, no readable task file at the proof, an approval despite a conflict, an old format of the spec.
  `none` stands there only without any.
- When the code, a test or the text of the task (with its title) changed after the proof, the report says so first and ends with
  code 1. After a quick change went to the human because of its limits, `report` names them instead.
- The task file has the same report without the time as its last section `## Report`. It goes when the status goes back,
  and an older file from git gets the report of the last proof at the end of the turn. `spec-check` refuses this
  heading before `## Spec review`.
- The time: the runs of the project's commands, the own work of `paths.py`, and the ends of a turn
  ([docs/telemetry.md](../../docs/telemetry.md#time-of-the-harness-on-a-task)).

## Phase boundary and effort

- `paths.py handoff` works for every path: it closes the phase with a handoff file.
- When the tool provides the session transcript, the end of the turn suggests once to close the phase after exceeding
  `paths.phase.warn` (80k tokens). Claude Code and Codex report the number of tokens; for the others it is an estimate
  from the transcript size (overestimates).
- Effort is set when starting the session, never during it. The handoff file gives the start command:
  `claude --effort medium`, `codex -c model_reasoning_effort=medium`; Gemini CLI and Copilot have no such flag.

## State and artifacts

| What | Where |
| --- | --- |
| task file: DoD, Current/Expected/Unchanged with repro, or the feature spec with the review, the approval, the records of the proof and the report | `paths.dir` (default `docs/ck/tasks/`), to be committed |
| phase handoff file | next to the task file: `<task>.handoff.md` |
| state of the active task (path, base, status, repro, fingerprints of the saved tests, what the report needs) | `.git/ck-adlc/paths/task.json`, local |
| results `flaky` and `broken` of the old tests on the new code, and the first failure of an interrupted run; `clear` does not remove them | `.git/ck-adlc/paths/old-tests.json`, local |
| time of every command on a task | `.git/ck-adlc/hooks/times.jsonl`, local |
| permission for one `approve` or `checked` (two minutes) and ids of used messages | `.git/ck-adlc/paths/approval.json`, local |

`paths.py status` shows the active task, `paths.py clear` clears it (the task file stays; an unfinished task goes to telemetry as abandoned, same as with `start --replace`). A new `start`
refuses until the previous task is `verified`, `done`, `done, not proven` or referred to the human (`--replace` replaces it).

## Telemetry

The hook response carries the path and task labels (`labels`) and the kind of block (`kind`), and the script commands
(`route`, `start`, `repro`, `verify`, `spec-review`, `approve`, `test`, `break`, `checked`, `resume`, `handoff`, `finish`) append an event to
the core's local hook log. From these `ck info --stats` counts metrics per path and the main pair (time to
merge of the task file, reverts and fixes), and from `times.jsonl` the time of the harness: [docs/telemetry.md](../../docs/telemetry.md).

## Settings

| Key | Default | Meaning |
| --- | --- | --- |
| `paths.dir` | `docs/ck/tasks` | directory of the task files |
| `paths.quick.limits` | `{"lines": 100, "files": 5}` | limits of a quick change (ADR-0012) |
| `paths.quick.ignore` | `[]` | files skipped in the limits (e.g. generated) |
| `paths.domainDocs` | `[]` (default patterns: DOMAIN.md, CONTEXT.md, GLOSSARY.md, `docs/domena*.md`, `docs/domain*.md` …) | domain documents the spec must refer to; a `grow` list |
| `paths.effort` | `{}` (quick low, bug medium, feature.spec high, feature.impl medium, review medium) | effort per path and phase |
| `paths.phase.warn` | `{"tokens": 80000}` | context threshold after which the end of the turn suggests a new session; 0 turns it off |
| `paths.approve.inChat` | `allow` | `allow`: approval in the conversation or in the terminal; `deny`: only in the terminal. The same for `checked`. A person can only tighten it, the organization can enforce `deny` |
| `paths.proof.prepare` | `""` | command that runs in every copy made for a proof instead of linking `node_modules`, `.venv` and `venv`, e.g. `npm ci`; the original folder is in `CK_PROOF_SOURCE` |
| `paths.proof.timeout` | `{"seconds": 300}` | limit of one run in a proof and of one `prepare` |
| `paths.proof.oldTests` | `""` (`gates.verify.commands.test`, then the facts) | command that runs all tests, for the run of the old tests on the new code. This and the next two: only in the project, read from the commit the task started from |
| `paths.proof.testFiles` | `[]` | patterns of more test files, helpers and test data for that run (as in `paths.riskPaths`), next to the built-in ones |
| `paths.proof.oldTestsTimeout` | `{"seconds": 900}` | limit of one such run and of one `prepare` for it |
| `paths.riskPaths` | auth, security, migrations, `*.sql`, infra, terraform, deploy, k8s, helm, `.github`, `.env*`, secrets | always need a plan; a `grow` list: the project and the person can add, not remove |
| `paths.contractFiles` | OpenAPI, Swagger and AsyncAPI (`.json`, `.yaml`, `.yml`), `*.proto`, `schema*.graphql`, `*.graphqls`, `*.avsc`, `*.wsdl` | names of contract files, compared with the file name alone and without regard to case; treated like `paths.riskPaths`; a `grow` list. Other `*.graphql` files are queries of clients |

## Limitations

- The refactor, spike and epic paths do not exist yet: the router sends them to feature or to the human.
- The approval gate protects against a mistake and a shortcut, not a deliberate workaround (a hidden write to the state or
  to the session record); the approval entry with its author and the hash is in the spec file.
- After `resume` the review and the base come from a file the agent can edit: look at what `resume` printed.
- `spec-check` does not understand the content; a contradiction in meaning with the domain is pointed out by the reviewer.
- The limits are counted at the end of the turn, so the agent can exceed them within one turn; it then finishes
  with a report instead of developing the change.
- `repro` checks the reason for the failure by a message fragment (`--expect`), not by the meaning of the test. Whether the test checks
  the right behavior is judged by the reviewer.
- Whether a break hits the behavior of its requirement is judged by the reviewer. All limits of a proof:
  [ADR-0022](../../docs/adr/0022-done-means-proven.md#limits).
- The check of a bug or of a quick change has to be a test file (`tests/`, `test_x.py`, `x.test.ts`) that exists before the fix. A
  command that fails only because its script is missing is refused.
- A proof takes three runs per requirement, so `finish` can take long. The end of a turn only compares hashes.
- What the old tests on the new code do not show: [ADR-0023](../../docs/adr/0023-old-tests-on-the-new-code.md#limits).
- Without `ck` in `PATH` the agent's script uses the default settings (the hooks get the settings from `ck hook`).
