# Modules

A module adds skills, commands and agents (later settings) to the harness. The core fetches it, checks it, pins it
and generates its files in all tools; it runs nothing from the module. Decisions:
[ADR-0003](adr/0003-module-format.md) (format), [ADR-0008](adr/0008-shared-module-repo.md) (shared repo),
[ADR-0026](adr/0026-modules-as-one-program.md) (modules work as one program). Teams: [teams.md](teams.md).
Organization modules: [dbqm45/ck-adlc-modules](https://github.com/dbqm45/ck-adlc-modules) (eventually `<org>/ck-adlc-modules`).

## Commands

| Command | What it does |
| --- | --- |
| `ck module list` | modules with version, scope, source and state (code `1` when something needs installing) |
| `ck module available` | modules from the catalog (`modules.catalog`): latest version, description, state in this repo, `modules.sources` permission and a ready `ck module add` (network) |
| `ck module add <source>` | fetches, checks, shows the audit and permissions, pins and generates files |
| `ck module remove <name>` | disables the module and removes its files (with a backup; `ck update --rollback` undoes it) |
| `ck module update [<name>]` | moves to the latest tag with the same prefix (`module-hello/v*`) or to the new content of the branch |
| `ck module check <directory>` | checks a module without installing it (CI of the module repo); in a repo with ck also next to the installed modules from its `requires` |
| `ck module new <directory> [--for <module>]` | writes a new module that passes the check, with one example command, or with one example for each slot of an installed module; enables nothing |

Flags: `--project` (default: `adlc.config.json` and `adlc.lock.json`), `--me` (only you in this repo:
`.ck-adlc/me.json` and `.ck-adlc/me.lock.json`), `--yes` (consent to permissions and audit warnings),
`--dry-run`, `--json`.

## Sources

| Source | Example | When |
| --- | --- | --- |
| directory in a git repo | `github:dbqm45/ck-adlc-modules/module-hello@module-hello/v0.1.0` | organization and team modules |
| separate module repo | `github:team/module-x/.@v1.0.0` | a module with its own repo |
| path in the project repo | `./tools/module-x` | the module lives together with the project |
| path outside the repo | `../module-x` with `--me` | working on a module locally |

- Repo address: `CK_GIT_BASE` (as with the organization policy), by default `https://github.com/`.
- `modules.sources` restricts the sources when the organization or the project sets it (a `narrow` list), e.g.
  `git:github.com/<org>/ck-adlc-modules/*`. A local path is `path:<absolute path>`.
- A project accepts only a source the team can see: a git repo or a path in the project repo.

## Pinning and the team

`ck module add` writes the source, version, commit and content sum to the lock:

```json
{"modules": {"module-hello": {"source": "github:…/module-hello@module-hello/v0.1.0", "version": "0.1.0",
                              "sha256": "05a7…", "commit": "0ac8…"}}}
```

- The content is in `~/.ck-adlc/cache/modules/<sum>.json` and in `.ck-adlc/modules/<name>/` (outside git).
- After `git pull` a team member sees "outdated (ck update)" in `ck info`; `ck install` or `ck update` fetches
  exactly the pinned commit and checks the sum. Different content under the same version is an error, not a silent change.
- `ck module update` changes the pin only after checking the new version (audit, permissions).
- A module from `modules.required` (project or organization) is a problem in `ck info` as long as it is missing, and it cannot
  be disabled.

## Checks when adding

1. **Manifest** `ck-module.json`: `name` (`module-…`), `version` (SemVer), `type`, `core` (range of core versions,
   e.g. `>=0.1 <1.0`), `requires`, `provides.skills` (patterns of directories with `SKILL.md`), `provides.commands`,
   `provides.agents` (file patterns, e.g. `agents/*.md`), `provides.hooks` (section "Module hooks"),
   `provides.slots` and `provides.fills` (section "Files for another module"),
   `permissions` (`network`, `env`, `timeoutSec`).
2. **Skills**: name with the `ck-` prefix, `name` equal to the directory name, `description` up to 1024 characters,
   `invocation` (`model` by default or `path`, section "Path skills"). A name without meaning (`ck-helper`,
   `ck-pr`) gets a note: Codex shows the model only the names.
   **Agents** (format: [plan, section 9a](plan.md); tool files: [adapters.md](adapters.md#module-agents)):
   `name` without the prefix and equal to the file name (in the tool `ck-<name>`), `description` up to 1024 characters, `tier`
   (`fast`, `std`, `deep`), `skills` (`ck-…`), `capabilities` (`read`, `edit`, `shell`, `web`, `mcp:<server>`;
   `read` is always there), `invocation` (`auto`, `explicit`), `reason` (why a separate agent: fresh context, read only, a different model; without
   it a note, from 0.8.0 an error), non-empty instructions. Other fields are ignored with a note.
3. **Commands**: `commands/<name>.md` with `description`; the name cannot be a core command (`ck`, `help`, `init`,
   `module`). In the tool: `/ck:<name>` (Codex `$ck:<name>`, Copilot `/ck-<name>`).
4. **Collisions**: the same skill or command in two modules, command `x` and skill `ck-x` (Codex and Copilot get
   the command as skill `ck-x`), the same agent in two modules, a missing module from `requires`, an agent's skill from outside
   the core, the module and its `requires`; a file for a slot that the owner does not have or that takes other files, and two
   modules with the same file name in one slot.
5. **Audit** (from `tf` `skill_audit.py`): `high` is a refusal (instructions that bypass the rules, code fetched from the network into
   a shell, access to keys, invisible characters, network in a script without `permissions.network`); `medium` (a binary
   file, code executed on the fly, long base64, hooks in the frontmatter, broad `allowed-tools`, an agent with shell
   and network) requires consent.
6. **Permissions**: the human approves `permissions.network` and `permissions.env` (`--yes` or a question).
   `permissions.env` holds the names of variables the module's hooks get besides a short list (PATH, HOME…).
   `["*"]` gives the tool's whole environment (e.g. the `module-gates` verifiers run the project's tests), and the audit
   shows it as `env-all`.

## Module catalog

`modules.catalog` points to a repo with modules, usually the organization's shared repo ([ADR-0008](adr/0008-shared-module-repo.md)):

```json
{ "modules": { "catalog": ["github:<org>/ck-adlc-modules"] } }
```

`ck module available` reads the `module-<name>/vX.Y.Z` tags (`git ls-remote`), fetches the manifest of the latest version
of each module and shows it with a ready `ck module add` command. The catalog only shows: `modules.sources` decides where
you may install from, and a module outside it is marked. `/ck:module` in the agent tool uses
this: a list, a description of the chosen module, and enabling it at the user's request.

An agent does not change modules without a human: `ck module add|remove|update`, `ck config set|unset`, `ck install`,
`ck update` and `ck uninstall` run by an agent always require the human's consent in the tool
([security.md](security.md)); a preview with `--dry-run` passes.

## How modules work together

Installed modules are one program, in whatever order they were added:

- **One task.** The module that leads a task writes it into `ck-adlc/task.json` in the git directory: `module`, `file`, `path`, `status`, `active`. Today this is `module-paths`. Other modules read the file and never write it, and nobody takes over the active
  task of another module.
- **One start, one handoff, one report.** In the phases `route`, `handoff` and `finish` the leader asks every module with the hook event `task`. The answers are in the field `modules` of the route, in the handoff file, and in the report under
  "From other modules (said by them, not proven by the harness)".
- **Hooks in one order.** They run in the order of the module names, and the first refusal wins. When two modules refuse the same write, you see the second reason after the first cause is gone.
- **Files for another module.** See below.
- **Removal.** `ck module remove` refuses as long as another module requires this one. Otherwise the rest goes on, also in the middle of a task.

An answer to the event `task` is `{}` or `{"lines": ["…"], "open": ["…"]}`: at most 20 lines of 300 characters in each. `lines` say what the module did, `open` what the human should know as not finished. The script gets `phase`, `file`, `path`, `status`,
in `route` and `finish` also `files`, and its `settings`. An answer changes neither the path nor the status nor the proof. A module that fails, takes too long or answers something else gets an open point with its name. The event has no `tools`,
never gets into the files of the tools, and a module with this event only needs no approval in Codex.

```json
{ "provides": { "hooks": [ {"event": "task", "run": "hooks/note.py", "timeoutSec": 20} ] } }
```

## Files for another module

A module can offer places for files of other modules (`slots`), and a module can fill them (`fills`):

```json
{ "name": "module-team", "provides": { "slots": {
  "roles": {"help": "knowledge of one field", "files": "*.md", "template": "templates/role.md"} } } }
```

```json
{ "name": "module-press", "requires": ["module-team"], "provides": { "fills": {
  "module-team": { "roles": ["roles/*.md"] } } } }
```

- All three fields of a slot are required: `help`, `files` (`*.<extension>`) and `template`, a file of the module where `{{name}}` stands for the name.
- `fills` names the owner of the slot, which has to be in `requires`, and patterns of own files. A pattern without a file is an error.
- The core checks that the slot exists, that the files fit, and that two modules do not bring the same file name. This also stops an update of the owner that drops a slot somebody fills.
- `ck module list` and `ck module check` show the slots and `adds to module-team: roles editor, writer; teams editorial`; with `--json` as `slots` and `fills`.
- What the files mean is known only to the owner. Its scripts read them from `.ck-adlc/modules/<module>/`, for the modules listed in `.ck-adlc/manifest.json`.

A new module for an installed one:

```bash
ck module new modules/module-press --for module-team     # one example for each slot
ck module check modules/module-press
ck module add ./modules/module-press
```

The directory has to be in the repo, empty, named `module-<name>`, and outside `.git`, `.ck-adlc` and the folders of the tools. `ck module check` knows only what is installed here: for a module from `requires` that is missing it says
"not checked here"; `ck module add` checks it.

## Module hooks

A module can enforce a step instead of reminding about it ([ADR-0011](adr/0011-module-hooks.md)):

```json
{ "provides": { "hooks": [
  {"event": "stop", "run": "hooks/stop.py", "timeoutSec": 120},
  {"event": "pre-tool", "tools": ["write", "shell"], "run": "hooks/scope.py", "timeoutSec": 10}
] } }
```

- `stop`: the end of the model's turn (Claude and Codex `Stop`, Gemini `AfterAgent`, Copilot `agentStop`). `pre-tool`: before
  a tool from `tools` is used (`shell`, `write`, `read`; Codex has no event for reading, it reads through the shell).
- `run`: the module's Python script. It gets JSON on stdin: `event`, `host`, `session_id`, `cwd`, `root`, for `stop`
  `last_message`, `attempt`, `max_attempts` and `commands` (project commands as in `ck init --facts`), for
  `pre-tool` `tool`, `tool_name`, `command`, `paths`. Always `transcript`: the path of the session record when the tool gives
  it (otherwise an empty string), and `settings`: the module's settings after merging the layers,
  keys without the namespace (`verify.kinds`, not `gates.verify.kinds`).
  It answers `{}` or `{"block": true, "reason": "…"}`; `"escalate": true` refers the matter to the human right away.
  Optionally `"kind"` (the kind of block, e.g. `verify`, `scope`, `bug-order`) and `"labels"` (e.g. `{"path": "bug"}`)
  go to the log and to `ck info --stats`. `"subjects"` (a list of up to 10, e.g. `["src/app.py"]`) says what the block was
  about; `ck hook` cleans each one (letters, digits and `_ . / -`, up to 120 characters) and writes it to the log. A block
  with a subject repeated in two tasks becomes a proposal of a lesson ([telemetry.md](telemetry.md#repeated-mistakes)), so
  give subjects only for mistakes, not for questions to the human.
- `task`: a phase of the common task, not an event of a tool (section "How modules work together").
- The tool calls one entry per event: `ck hook stop --host …`. `ck hook` runs the modules' scripts in the order of the module names,
  checks their sums from the installation manifest and translates the answer into the tool's format.
- Round limit: after `hooks.maxAttempts` blocks in a row (2 by default) the next block orders the model to end the turn with a report,
  and the following end of turn passes. Codex and Gemini have no limit of their own.
- The end of a turn is also blocked when the settings name modules but the checkout has no installation (a deleted
  `.ck-adlc`, a fresh clone) or lacks a module from `modules.required`; the reason says how to restore it (`ck install`).
- A script error, an exceeded time limit and a script changed after installation block. On another attempt to end the turn an error
  lets it through, so that a broken hook does not loop the session.
- Codex runs changed project hooks only after consent (`/hooks`); `ck module add` and `ck info` say so.
- Hook log (local telemetry, nothing is sent): `.git/ck-adlc/hooks/log.jsonl`, after 5 MB
  the previous one in `log.1.jsonl`. An entry for every end of turn with modules (result, round, script time, kind
  of block, labels), for every refusal before a tool and for module events (`"event": "module"`, e.g. task
  start, review, approval). A module appends an event itself to the file from `git rev-parse --git-path
  ck-adlc/hooks/log.jsonl`.
- `ck info --stats [--days N] [--json]`: metrics per task path from the log and from git history
  ([telemetry.md](telemetry.md)).

## Path skills

A skill with `invocation: path` in the frontmatter does not go on any tool's skill list. It stays in the module copy
`.ck-adlc/modules/<module>/skills/<skill>/SKILL.md`, and the path's command or agent orders the model to read it from that
location. Such a skill does not use up the list budget, works the same in all four tools and is protected against
changes by an agent (guard: `.ck-adlc/`). An agent cannot list a path skill in its `skills` field.

## Skill list budget

The model sees the skill list with descriptions at every decision, and the tools truncate it silently. In measurement P1
([evals](evals/2026-12-20-p0-p1-mock.md)) Claude Code with 180 skills showed 123 descriptions and hid the last
names in alphabetical order; Codex shows only the names. `ck` counts the list for tools with a budget
(`context.budget.skillChars`, 8000 characters by default for Claude and Codex, i.e. about 1% of a 200k-token window):

- `ck module add` and `ck module update` refuse when the change exceeds the budget, and list the skills that
  would lose their description;
- `ck install`, `ck update` and `ck info` warn;
- `ck info` also warns when the always-loaded instructions (`AGENTS.md`) exceed `context.budget.rulesLines`
  (200 lines by default).

Ways out: `invocation: path` for path skills, `skills.nameOnlyPrefixes`, fewer modules, or a higher budget
when the team uses a model with a larger window.

## Name-only skills

Tools load the descriptions of all skills into the model's context. When a module has many skills invoked only
from commands or from other skills, `skills.nameOnlyPrefixes` shortens their descriptions:

```json
{ "skills": { "nameOnlyPrefixes": ["sdd-"] } }
```

The skill `ck-sdd-plan` (the prefix matches with or without `ck-`) then gets a short, fixed description ("Invoke only by
name"), and the full description moves to the beginning of the skill's content. The model will not reach for such a skill on its own, but
will use it when the user, a command or another skill points to it. The change takes effect after `ck update`.

## Module settings

A module declares its settings with a schema in the same format as the core schema:

```json
// ck-module.json
{ "provides": { "config": { "schema": "config.schema.json" } } }
```

```json
// config.schema.json
{
  "ticketPrefix": { "type": "string", "default": "ABC", "help": "prefix of ticket numbers" },
  "review.mode": {
    "type": "string", "choices": ["off", "light", "full"], "default": "light", "tighten": true,
    "help": "change review; a person can only tighten it"
  },
  "labels": { "type": "list", "default": ["bug", "story"], "narrow": true, "help": "allowed ticket types" }
}
```

- A module's keys live in its namespace: the name without `module-`. `module-workflow` gives `workflow.ticketPrefix`,
  `workflow.review.mode`, `workflow.labels`. A module whose namespace is a core key (`module-safety`,
  `module-modules`…) and that has settings is rejected.
- Key fields: `type` (`list`, `string`, `bool`, `object`), `default`, `help` (required) and `choices`,
  `items`, `narrow`, `tighten`, `grow`, `projectOnly` with the same meaning as in the core
  ([org-settings.md](org-settings.md)). Only the core has `fixed`: the security minimum does not come from a module.
  Default values are in the schema; there is no separate `defaults` file.
- Module keys go through the same layers as core keys: organization (`defaults`, `enforced`),
  project (including `locked`), person. `ck config set workflow.ticketPrefix SHOP --project` checks them the same way.
  In `ck config` a default value has the source `module module-workflow`.
- `ck` reads the schemas from the module copies in the repo (`.ck-adlc/modules/<name>/`), without the network. After `ck module remove`
  the module's keys disappear, and entries left in the settings are a warning with a hint.
- A module reads its settings at run time: `ck config workflow --json` (a skill or command can tell
  the agent to do it). The `value` field of each key is the value after merging the layers.
- `ck module check <directory>` checks the schema: known fields, type of the default value, `choices` with `tighten`,
  key names (parts starting with a lowercase letter, separated by dots).
