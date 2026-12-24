# module-paths

The `/ck:work` router and three task paths: quick change, bug and feature ([ADR-0010](../../docs/adr/0010-task-paths-module-paths.md),
[ADR-0012](../../docs/adr/0012-quick-change-limits.md), [ADR-0015](../../docs/adr/0015-feature-path.md),
[ADR-0018](../../docs/adr/0018-approval-in-chat-and-resume.md),
[ADR-0021](../../docs/adr/0021-a-test-for-every-requirement.md), action plan, Stages 3 and 4). Requires `module-gates`: every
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
4. `paths.py finish` closes the task (status `done`).

The router sends a bug in the test itself (a `bug` ticket, all files are tests) to a quick change: the bug path
requires a code fix and rejects the verification when only the test changed.

## Bug (`/ck:bug`)

1. `paths.py start bug --title … --current … --expected … --unchanged …`: all three are required.
2. A repro test in the project's tests. The `pre-tool` hook rejects code writes (other than tests and task files) until the repro
   is saved.
3. `paths.py repro --cmd "<test command>" --expect "<message fragment>"`: refuses when the code has already changed, the test
   passes, did not run (environment) or fails for another reason. The result goes into the task file.
4. The fix, then `paths.py verify`: the same test passes and the code has changed (changing only the test is not
   enough). Status `verified`.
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
7. Implementation according to the plan: for each requirement the test, `paths.py test`, then the code. `paths.py finish`,
   a commit with the spec, `/ck:review`.

Until approval the `pre-tool` hook rejects writes outside the spec file (tests included), and the end of the turn with such
changes is blocked. The commit with the implementation must contain the spec file.

### A test for every requirement

Every requirement has one line `Test:` with one of three forms:

| Form | What has to happen |
| --- | --- |
| `<test file>` | the test fails before the code of the requirement and passes at the end |
| `<test file>, passes before the change` | behavior that has to stay: the test passes before and at the end |
| `manual, <how the human checks it>` | no test; the human checks it |

The human sees the second and the third form before the approval, in `spec-review` and at the end of the turn.

- `paths.py test --requirement N --cmd "<command>" --expect "<message fragment>"` runs the test after the approval and saves
  it when it fails for the given reason (for the second form: when it passes, without `--expect`). It may run when the code of
  other requirements has changed: the record lists the changed code files. It also says when the command does not contain
  the name of the test file. The next call for the same requirement replaces the record.
- `paths.py finish` runs the saved commands, the same command once, and refuses with the numbers of the requirements
  without a saved test or with a red one. When a contract file changed and the spec has no section Contract, it says so for
  the human and writes it down; it does not refuse.
- The records are in the section `## Tests` after the approval, one line of JSON for each requirement, outside the hash.
  Their fingerprints are in the local state: a command edited in the file does not run. `resume` prints the records from the
  committed file and takes their fingerprints; a record of a requirement whose text has changed does not count.
- When the code already exists: take it out for a moment, save the test, put the code back. When the form of a test in the
  approved spec is wrong: edit the spec, commit, `resume <spec file> --replace`, review, approval.

A new spec has `Format: 2` in the header. A spec without this line was started with an older version: it keeps its hash, its
review and its approval, and `finish` does not ask for tests. `spec-check`, `spec-review` and the end of the turn say what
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
changed since the base, the saved tests with their commands), because the file can be edited. Until the approval the gate compares with the commit at `resume`, so
work already committed stays. In a shallow clone: `git fetch --unshallow` first. `paths.py status` without a task lists the
unfinished feature specs. Quick changes and bugs cannot be resumed: they have no phase boundary, and the proof of a repro
test belongs to the machine where it ran.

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
| task file: DoD, Current/Expected/Unchanged with repro, or the feature spec with the review, the approval and the saved tests | `paths.dir` (default `docs/ck/tasks/`), to be committed |
| phase handoff file | next to the task file: `<task>.handoff.md` |
| state of the active task (path, base, status, repro, fingerprints of the saved tests) | `.git/ck-adlc/paths/task.json`, local |
| permission for one `approve` (two minutes) and ids of used messages | `.git/ck-adlc/paths/approval.json`, local |

`paths.py status` shows the active task, `paths.py clear` clears it (the task file stays; an unfinished task goes to telemetry as abandoned, same as with `start --replace`). A new `start`
refuses until the previous task is `verified`, `done` or referred to the human (`--replace` replaces it).

## Telemetry

The hook response carries the path and task labels (`labels`) and the kind of block (`kind`), and the script commands
(`route`, `start`, `repro`, `verify`, `spec-review`, `approve`, `test`, `resume`, `handoff`, `finish`) append an event to
the core's local hook log. From these `ck info --stats` counts metrics per path and the main pair (time to
merge of the task file, reverts and fixes): [docs/telemetry.md](../../docs/telemetry.md).

## Settings

| Key | Default | Meaning |
| --- | --- | --- |
| `paths.dir` | `docs/ck/tasks` | directory of the task files |
| `paths.quick.limits` | `{"lines": 100, "files": 5}` | limits of a quick change (ADR-0012) |
| `paths.quick.ignore` | `[]` | files skipped in the limits (e.g. generated) |
| `paths.domainDocs` | `[]` (default patterns: DOMAIN.md, CONTEXT.md, GLOSSARY.md, `docs/domena*.md`, `docs/domain*.md` …) | domain documents the spec must refer to; a `grow` list |
| `paths.effort` | `{}` (quick low, bug medium, feature.spec high, feature.impl medium, review medium) | effort per path and phase |
| `paths.phase.warn` | `{"tokens": 80000}` | context threshold after which the end of the turn suggests a new session; 0 turns it off |
| `paths.approve.inChat` | `allow` | `allow`: approval in the conversation or in the terminal; `deny`: only in the terminal. A person can only tighten it, the organization can enforce `deny` |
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
- `test` proves that the test could fail, not that nobody wrote the code first, and a `manual` requirement is only listed.
  The saved commands run in `finish`, not at the end of a turn.
- Without `ck` in `PATH` the agent's script uses the default settings (the hooks get the settings from `ck hook`).
