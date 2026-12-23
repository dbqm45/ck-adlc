# module-paths

The `/ck:work` router and three task paths: quick change, bug and feature ([ADR-0010](../../docs/adr/0010-task-paths-module-paths.md),
[ADR-0012](../../docs/adr/0012-quick-change-limits.md), [ADR-0015](../../docs/adr/0015-feature-path.md), action plan, Stages 3 and 4). Requires `module-gates`: every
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
| files in `paths.riskPaths`, `gates.scope.protectedPaths` or dependency files | `feature`: spec and plan to be approved by the human |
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
   in risk paths or in dependencies the matter goes to the human once: the task requires a specification (feature path).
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

1. `paths.py start feature --title … --problem … --outcome … [--affected …] [--constraints …] [--questions "a; b"]`:
   a spec file with the intent and room for Requirements, Unchanged and Plan. Open questions (`- [ ]`) are settled by
   the human.
2. The agent completes Requirements (each with an acceptance criterion), Unchanged (each rule with a reference to a file in the repo
   in backticks, e.g. `` `docs/domain.md#discounts` ``) and Plan.
3. `paths.py spec-check`: completeness, no open questions, Unchanged references to existing files; when the repo
   has domain documents (`paths.domainDocs`, `ck init --facts` → `domain`), the spec must refer to them.
4. Review by the `ck-paths-spec-reviewer` agent (fresh context, read only): a contradiction with the domain or
   with Unchanged gives `conflict`. `paths.py spec-review --verdict ok|conflict --notes …` saves the result.
5. The end of the turn refers the matter to the human: `paths.py approve` in their terminal (a hook rejects it for the agent).
   The approval applies to the content hash; changing the spec afterwards invalidates it. `--despite-conflict` approves
   despite the conflict, with an entry in the file.
6. `paths.py handoff --note …` (or `/ck:handoff`): the handoff file `<task>.handoff.md` with the start command for
   a new session and the phase effort. Implementation in a new session.
7. Implementation according to the plan, `paths.py finish`, a commit with the spec, `/ck:review`.

Until approval the `pre-tool` hook rejects writes outside the spec file (tests included), and the end of the turn with such
changes is blocked. The commit with the implementation must contain the spec file.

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
| task file: DoD, Current/Expected/Unchanged with repro, or the feature spec with the review and the approval | `paths.dir` (default `docs/ck/tasks/`), to be committed |
| phase handoff file | next to the task file: `<task>.handoff.md` |
| state of the active task (path, base, status, repro) | `.git/ck-adlc/paths/task.json`, local |

`paths.py status` shows the active task, `paths.py clear` clears it (the task file stays; an unfinished task goes to telemetry as abandoned, same as with `start --replace`). A new `start`
refuses until the previous task is `verified`, `done` or referred to the human (`--replace` replaces it).

## Telemetry

The hook response carries the path and task labels (`labels`) and the kind of block (`kind`), and the script commands
(`route`, `start`, `repro`, `verify`, `spec-review`, `approve`, `handoff`, `finish`) append an event to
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
| `paths.riskPaths` | auth, security, migrations, `*.sql`, infra, terraform, deploy, k8s, helm, `.github`, `.env*`, secrets | always need a plan; a `grow` list: the project and the person can add, not remove |

## Limitations

- The refactor, spike and epic paths do not exist yet: the router sends them to feature or to the human.
- The `approve` block is a pattern on the shell command: it protects against a shortcut, not a deliberate workaround; the
  approval entry with the person's name and the hash is in the spec file.
- `spec-check` does not understand the content; a contradiction in meaning with the domain is pointed out by the reviewer.
- The limits are counted at the end of the turn, so the agent can exceed them within one turn; it then finishes
  with a report instead of developing the change.
- `repro` checks the reason for the failure by a message fragment (`--expect`), not by the meaning of the test. Whether the test checks
  the right behavior is judged by the reviewer.
- Without `ck` in `PATH` the agent's script uses the default settings (the hooks get the settings from `ck hook`).
