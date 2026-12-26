# Feature: Teams as modules and the first IT team

Path: feature
Status: done
Format: 2
Base: 606b8bb88e863a1ad33221f51bbebb552b12212f
Start: 2026-12-26T16:57:59+00:00

## Intent

### Problem

ck-adlc has no teams, and its modules do not work as one program. Their hooks run together, but a module does not learn that a task has started or ended, cannot say anything in the common report and cannot add anything to another
module. Every new team would need changes in the code of other modules, and an installation with several modules would have several tasks and several reports side by side.

### Outcome

Any module, installed in any order next to the others, joins the same task: `/ck:work` knows it, its hooks work with the hooks of the others, and its part is in the same final report. Removing it leaves the rest working. A module can also
offer places that other modules fill, and `ck` checks, shows and creates such modules. The first modules made this way are `module-team`, which runs a team of any field, and `module-team-it` with the roles frontend, backend, devops and reviewer.

### Affected

- Core: `src/ck/modules.py`, `src/ck/modhooks.py`, `src/ck/adapters.py`, `src/ck/lifecycle.py`, `src/ck/cli.py`, `src/ck/info.py`, `src/ck/assets/commands/module.md`.
- `modules/module-paths` (`hooks/paths.py`, `hooks/feature.py`, `hooks/report.py`, `commands/work.md`, `skills/ck-path-feature/SKILL.md`, `ck-module.json`), new version 0.10.0. New: `modules/module-team`, `modules/module-team-it`.
- New tests `tests/test_extensions.py`, `tests/test_together.py`, `tests/test_team.py`; `scripts/behavior.py`, `scripts/verify.py`.
- `docs/teams.md` (new), `docs/adr/0026-modules-as-one-program.md` (new), `docs/modules.md`, `docs/security.md`, `docs/adapters.md`, `docs/plan.md`, `docs/plan-dzialania.md`, `README.md`, `CHANGELOG.md`.
- Users: everybody with more than one module, and authors of modules.

### Consumers

- `modules.validate` and `modules.collisions`: `src/ck/lifecycle.py` (`ck install`, `ck update`, `ck module`), `src/ck/info.py`, `src/ck/cli.py`, and `catalog`, `load` and `fetch_source` in `src/ck/modules.py`. `ck module available` shows the same as before.
- Readers of `ck module list --json`, `ck module check --json` and `ck info --json` (rows of the modules): new fields only.
- `modhooks.EVENTS`: `src/ck/adapters.py` (`module_groups`, `hook_events`) writes the hooks of the tools from it, `src/ck/lifecycle.py` and `src/ck/info.py` the hints about `/hooks` in Codex and the list of hooks in `ck info`.
- `scripts/overhead.py` uses `add_gates` of `scripts/behavior.py`; its measurement keeps the two modules it has today.
- Readers of the JSON of `paths.py route`: the model in `/ck:work` and `scripts/behavior.py`. The field `modules` is new and is there only when a module answered.
- The section `## Report` of a task file and `paths.py report`: people and the reviewer. New lines only when a module answered.
- Modules of others that already use the names `slots` or `fills` in `provides`: until now the core ignored such fields. None is known; ADR-0026 supplements ADR-0003, ADR-0011 and ADR-0024.

### Constraints

Standard library, Python 3.10, Linux, macOS and Windows, the four tools. The core runs nothing from a module except its hooks, whose sums it checks. The core knows no name of a module, a team or a role. No paid model runs.
One agent writes at a time. No claim that a team gives better code: this is not measured. Enabling the modules in this repo is a separate decision of the human.

### Terms

- **Slot**: a named place that a module offers to other modules, for example `roles`. **Owner**: the module that has the slot. **Fill**: to add files to a slot of an owner. (Not "extends", which in the settings names the organization policy.)
- **Task**: the one active task of the task path, common for all modules. **Leading module**: the one whose script runs the task, today `module-paths`.
- **Role**: knowledge of one field in a Markdown file, not a separate agent. **Writing role**: a role with file patterns.
- **Team**: a list of roles and the command that leads the task; not the people of a project.
- **Brief**: the knowledge of a role, printed by the program. **Session**: the `session_id` that the tool gives to the hooks.

### Open questions

none

## Requirements

1. **There is one common task, and every module can see it and speak in it.** Two parts:
   - The leading module keeps the file `ck-adlc/task.json` (under `git rev-parse --git-path`) with the module, the task file, the path, the status and `active` (true or false). It changes with every change of the task: start, replace, resume, reopen, escalation,
     `finish`, `checked` and clear. `done`, `done, not proven`, `verified`, `to check` and `escalated` are not active. Every module reads it and compares it with its own state, so no module can stay in an old task,
     and it takes the end of a task from this file, not from the phase `finish`, after which `finish` can still refuse. The file is written in one step (a new file, then a rename), also when a task from before the update has none. No file, a file
     that cannot be read, and a file whose leading module is not installed count as no task. A leading module does not start a task while the file has an active one of another module.
   - A new event `task` in `provides.hooks` (only `event`, `run`, `timeoutSec`). The leading module calls the core function `modhooks.task(root, phase, data)`, and the core runs the scripts of all installed modules with this event, with the same check of sums,
     environment, settings and time limit as for the other hooks. Phases: `route` (kind, files, chosen path), `handoff` and `finish` (the status the task will get, changed files). A script answers `{}` or `{"lines": [...], "open": [...]}`: at most 20 lines of 300 characters, cleaned
     of control characters and never at the start of a line, so that they cannot close the block of the report. An answer cannot change the path, the status or the proof. A script that fails, is too slow or was changed gives an open point
     with the name of the module; the task goes on. The scripts of `finish` run before the last comparison of the files, so a script that changes a file makes `finish` refuse as today.

   The event never reaches the files of the tools: it is not an event of a tool.
   Acceptance: the file after each change of a task; no file, a damaged one, one of a removed module and one of another active leading module; a task from before the update; two modules answer in one phase; each kind of failure; an answer that is too long, of a wrong type or with three backticks; the event is refused with `tools`; a module with `stop` and `task` keeps
   its `stop` hook in all four tools, and a module with only `task` changes no file of a tool and gives no hint about `/hooks`; nothing goes to the hook log when no module has the event.
   Test: `tests/test_together.py`
2. **`/ck:work`, the handoff and the report are common.** `module-paths` calls the phases for the quick change, the bug and the feature. The answers for `route` are in the field `modules` of the JSON, and `/ck:work` tells the model to follow them within
   the chosen path. They are asked for after the path is chosen, so they cannot change it. The answers for `handoff` go into the handoff file. The answers for `finish` (for a bug `verify`) are in the final report under
   `From other modules (said by them, not proven by the harness):`, open points with the other open points, and `paths.py report` prints them again. Without answers, or with an older core, the output is the same as today. When the core cannot be loaded and
   an installed module has the event, the output says that the modules were not asked.
   Acceptance: the report of each path with an answering module; a second `finish`; `to check` and then `checked`; the text and JSON of today without answers and with a core without `task`; `paths.py` run by a Python that does not see `ck`,
   with `ck` in `PATH` and without it.
   Test: `tests/test_together.py`
3. **Any set, any order, one program.** `module-team` requires no module, and `module-team-it` requires `module-team`, `module-paths` and `module-gates`. For the sets gates; gates and paths; gates, paths and team; all four; all four and a foreign test module with
   its own `stop`, `pre-tool` and `task` hooks:
   - each order that `requires` allows (at most four are tested for a set) gives the same files of the tools, the same copies of the modules, the same order of hooks and no problem in `ck info`. Only the order in `modules.enabled` and the times in the manifest differ;
   - a whole bug path works, with one task and one report;
   - a write that two modules refuse is refused, and after the first cause is fixed the second one is named; no two rules of these modules demand opposite things;
   - after removing a module the rest works, also in the middle of a task, also after removing `module-paths` while `module-team` stays, and nothing of the removed one is left in the tool files, the settings schema and `.ck-adlc/`, except the backup for `ck update --rollback`. A module that others need cannot
     be removed first.

   Acceptance: as above, also after `ck update`, after `ck install` in a fresh clone and in a new worktree.
   Test: `tests/test_together.py`
4. **A module can add files to another module.** Two new fields of `provides`:
   - `slots` of an owner: `{"roles": {"help": "…", "files": "*.md", "template": "templates/role.md"}}`, all three required; `files` has the form `*.<extension>`;
   - `fills` of any module: `{"module-team": {"roles": ["roles/*.md"]}}`.

   `ck module check`, `add`, `update`, `ck install` and `ck update` refuse: a wrong shape or an unknown field; a pattern without a file; an owner that is not in `requires`; a slot it does not have; a file that does not fit `files`; the same
   file name at one slot from two modules; an update of an owner that drops a slot in use. The core checks only this; the content belongs to the owner.
   `ck module check` in a repo compares the module with the installed modules named in its `requires`, not with the others and not with an older copy of itself. A required module that is not installed there, and what depends on it (a slot, a
   skill of an agent), is a note "not checked here" and no longer an error. This changes today's result for every module with `requires`; `add` still refuses.
   Acceptance: each refusal names the module and the place; two modules that fill one owner; `check` outside a repo, without the owner and with it; an update refused in `ck update` leaves the files as they were.
   Test: `tests/test_extensions.py`
5. **The human sees what is connected and can start a new module.** `ck module list` and `ck module check` show the slots of a module and what it adds, for example `adds to module-team: roles backend, devops, frontend, reviewer`, in `--json` the
   fields `slots` and `fills`. `ck module new <directory> --for <owner>` writes a module that fills the slots of an installed one: the manifest and one example file for each slot from its template, named after the new
   module. Without `--for`: a module with one example command. It prints the next two commands (`check`, `add`) and enables nothing, so an agent may run it without a question. It refuses a directory that is not empty, that lies outside
   the repo, or that is in a place that the guard protects (`.git/`, `.ck-adlc/`, the folders of the tools), a name that is not `module-…`, and an owner that is not installed or has no slots.
   Acceptance: text and JSON; a module without the new fields is listed as before; both forms pass `ck module check` unchanged; two new modules for one owner are added together; each refusal and `--dry-run` write nothing.
   Test: `tests/test_extensions.py`
6. **`module-team` knows the teams of all installed modules.** Slots `roles` and `teams`. The script `hooks/team.py` reads only the modules listed in `.ck-adlc/manifest.json`, from their copies in `.ck-adlc/modules/`:
   - a role: `name`, `description`, optional `files` and optional `agent` (an installed agent that does the role), then the knowledge, at most 150 lines; at least one of knowledge and `agent`;
   - a team (JSON): `name`, `description`, `roles`, `lead` (a command, such as `work`) and optional `review` (a command).

   `team.py list` shows teams and roles with their module, and separately each wrong file and why: an unknown field, a role, an agent or a command that is not installed. One wrong file does not hide the others.
   Acceptance: teams from two modules; a team that uses a role of another module; each kind of wrong file; no team gives a hint how to add one.
   Test: `tests/test_team.py`
7. **The team is a part of the common task.** In the phase `route` `module-team` names the writing roles for the files, and the command to start them; the setting `team.suggest` turns this off. `team.py start --team it --roles backend,frontend
   [--files backend=src/api/** …]` joins the common task and refuses without an active one. `--roles` is required and takes only roles with knowledge; `--files` gives a role its patterns for this task, and a role that has none of its own needs it. The team
   belongs to this one task: with another task it is off, and when `module-team` is removed and added again during the same task it goes on. The handoff file gets the team and its start command, so a new session or another machine can go on. In
   the common report: the team, each role with `loaded` or `not loaded`, files changed since the start by role, files changed without the hook of requirement 8 seeing them, the roles that belong to an agent with "ck does not see
   whether it ran", and that nobody measured whether the team made the result better. Files that were already changed at the start and did not change again are not counted.
   Acceptance: `/ck:work` with and without a match; a feature whose implementation runs in another session and on another machine (`resume`); `resume --replace`; a reopened task; a second `finish`; a committed, an uncommitted, a new and a shell-written file; a worktree
   after `ck install`.
   Test: `tests/test_team.py`
8. **The knowledge of a role is loaded, not hoped for.** `team.py brief <role>` prints the knowledge and records it. While the task has a team, a hook before a write tool refuses a file of a chosen role until one of its roles has been briefed, and the reason
   gives the command. A brief counts for the session that writes first after it; another session needs a new one, and an empty `session_id` is a session too. A file of no chosen role passes, and when the task is not active, or has no team, everything passes.
   Limits, stated in `docs/teams.md`: a file written through the shell is only reported at the end; ck sees that the knowledge was printed, not that the model followed it; a summary of a long conversation can drop it; when a tool gives a
   subagent the session of its parent, ck does not see which of them read the brief; a write that this hook let through and another module refused counts as seen.
   Acceptance: refusal before and passage after the brief; two roles for one file; another session; a damaged state file refuses with the command that ends the team; paths as on Windows.
   Test: `tests/test_team.py`
9. **`/ck:team` is a shortcut to the same task.** `/ck:team <role or team> <task>` and `/ck:team <task>`: list and match; one role for a small task, with the reason; for two or more writing roles it shows the human the roles, the files of each and the
   order, and ends the turn to ask before anybody writes; then the `lead` command with its own rules, tests and approvals, `team.py start` after the start of the task and before the first change, the work, the `review` command. With one
   writing role the main agent reads the brief itself. With two or more, the agent `ck-team-executor` does one role after another. Its reason: each role works in a context of its own, with the knowledge of this role only. The question to
   the human is an instruction for the model, not a hook, and `docs/teams.md` says so.
   Acceptance: both modules pass the check and the audit without a refusal; the command and the agent are generated for the four tools; the text of the command has the steps in this order.
   Test: `tests/test_team.py`
10. **The first team and proof that it is not special.** `module-team-it` has the team `it` with the roles `frontend`, `backend`, `devops` and `reviewer` (the agent `ck-gates-reviewer`), `lead` `work` and `review` `review`. Each knowledge says: the rules of the repo come first,
    what to check before the change, frequent mistakes, how to prove the result, when to ask the human. `devops` never deploys without the human. In the tests a module with the team `editorial` (roles `writer` and `editor`, its own command as `lead`, which starts a task of `module-paths` like every `lead` in this version) goes the
    same way next to it and without it.
    Acceptance: `team.py list` has no wrong file; typical files of a frontend, a backend and an infrastructure go to the right role, and a `.ts` file outside the usual folders goes to none; no string literal in `src/ck` and in the scripts of
    `module-team` equals the name of one of these roles or teams.
    Test: `tests/test_team.py`
11. **It works in the real tools.** `scripts/behavior.py` with the mock model: a write before the brief is stopped and one after it passes, in Claude Code, Codex and Gemini CLI, with all four modules installed.
    Acceptance: the scenario passes in the workflow `conformance` on the commit of this task.
    Test: `manual, the human sees the green workflow conformance on GitHub for the commit of this task`
12. **The documentation is right and clear.** `docs/teams.md` (how to use a team, how to make one, the limits), `docs/modules.md` (how modules work together, the common task, slots, `new`), ADR-0026, and the knowledge in the three roles.
    Acceptance: a human reads the page and the three roles.
    Test: `manual, the human reads docs/teams.md and the role files frontend, backend and devops in modules/module-team-it/roles`

Not in this task: the other six roles of the picture (AI, prompts, RAG, agent systems, mobile, prototyping), several agents that write at the same time, teams that act outside the repo, a measurement of quality.

## Unchanged

- Hooks run in the order of the module names, and the first refusal wins: `src/ck/lifecycle.py:1051`, `src/ck/modhooks.py:355`.
- A name collision or a missing module stops `ck module add`, `ck install` and `ck update`: `src/ck/modules.py:746`, `src/ck/lifecycle.py:1061`.
- A module without the new fields is added and listed as before; only `ck module check` changes, as requirement 4 says: `src/ck/cli.py:636`.
- `ck module add`, `remove` and `update` by an agent need the consent of the human: `src/ck/guard.py:964`.
- The paths keep their order, limits, approvals and proofs, also with a team: `docs/adr/0010-task-paths-module-paths.md`, `docs/adr/0022-done-means-proven.md`.
- The merge belongs to the human, and the review stays a fresh agent with read only: `modules/module-gates/agents/gates-reviewer.md`.

## Plan

1. `src/ck/modhooks.py`, `src/ck/modules.py`, `src/ck/adapters.py`, `src/ck/lifecycle.py`, `src/ck/info.py`: the event `task` apart from the events of the tools, with `tests/test_together.py` (requirement 1).
2. `modules/module-paths/hooks/paths.py`, `modules/module-paths/hooks/feature.py`, `modules/module-paths/hooks/report.py`, `modules/module-paths/commands/work.md`, `modules/module-paths/skills/ck-path-feature/SKILL.md`, `modules/module-paths/ck-module.json` (0.10.0): the common
   task file, written where the state is saved, and the phases (requirements 1 and 2).
3. `src/ck/modules.py`: `slots` and `fills`, with `tests/test_extensions.py`; `src/ck/info.py`, `src/ck/cli.py`: `list`, `check`, `new`; `src/ck/assets/commands/module.md` (requirements 4 and 5). The note "not checked here" is made in `ck module check`; `collisions` keeps its errors.
4. `modules/module-team/ck-module.json`, `modules/module-team/config.schema.json`, `modules/module-team/hooks/team.py`, `modules/module-team/templates/role.md`, `modules/module-team/templates/team.json`, with `tests/test_team.py` (requirements 6, 7 and 8). The state is in
   `ck-adlc/team/task.json` under `git rev-parse --git-path`. An older core refuses the module, because it does not know the event `task`; the range in `core` is raised at the release.
5. `modules/module-team/commands/team.md`, `modules/module-team/agents/team-executor.md` (requirement 9).
6. `modules/module-team-it/ck-module.json`, `modules/module-team-it/teams/it.json` and the four files in `modules/module-team-it/roles/` (requirement 10). The knowledge is written anew and short; the packs of tf serve only as a list of topics.
7. The sets of modules in `tests/test_together.py` (requirement 3).
8. `scripts/behavior.py` with its own function for four modules and a `reset` that also clears the team and the common task (requirement 11), `scripts/verify.py`: the slow test modules.
9. `docs/teams.md`, `docs/modules.md`, `docs/security.md` (`ck module new`), `docs/adapters.md` (scenarios), `docs/plan.md` (a role is knowledge), `docs/adr/0026-modules-as-one-program.md`, `README.md`, `CHANGELOG.md`, `docs/plan-dzialania.md` (requirement 12). ADR-0026 also says why a
   role is not a generated agent, and that hooks run by name, not in the order of `modules.enabled` as ADR-0011 says.

## Spec review

2026-12-26T17:07:08+00:00, verdict **ok**, hash `4c8dcf825d8d3d6b`

Four rounds; the first one ended with a conflict (ck module check of a module with requires), settled. For the implementation: a leading module must not take over an active task of another module also in resume and with --replace.

## Approval

2026-12-26T17:13:31+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `4c8dcf825d8d3d6b`

Changing the spec after approval requires a new review and approval.

## Old tests

```json
{"files": [], "command": null, "result": "not run", "reason": "the task changed no existing test file and added no file that can switch old tests off"}
```

## Tests

```json
{"requirement": 1, "text": "1f24b514afe8e0a7", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_together.CommonFile test_together.TaskEvent", "expect": "the core has no event `task`", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:33:19+00:00", "break": {"patch": "--- a/src/ck/modhooks.py\n+++ b/src/ck/modhooks.py\n@@ -435,7 +435,7 @@\n         why = failed[\"reason\"] if failed else f\"{module}: the answer does not count: {wrong or bad}\" if wrong or bad else \"\"\n         if why:\n             lines, points = [], _said({\"open\": [f\"no answer for the phase {phase}: \" + why.removeprefix(f\"{module}: \")]}, \"open\")[0]\n-        if lines or points:\n+        if not why and (lines or points):\n             out.append({\"module\": module, \"lines\": lines, \"open\": points})\n         trace.append({\"module\": module, \"ms\": int((time.monotonic() - t0) * 1000), \"result\": \"error\" if why else \"pass\"})\n     _log(root, {\"event\": TASK, \"phase\": phase, \"ms\": int((time.monotonic() - began) * 1000), \"modules\": trace})\n", "expect": "KeyError: 'module-crash'", "at": "2026-12-26T17:33:22+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 2, "text": "00442690af452d2d", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_together.PhasesTest", "expect": "module-paths does not ask the other modules", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:33:37+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/report.py\n+++ b/modules/module-paths/hooks/report.py\n@@ -148,7 +148,7 @@\n         f\"Path: {state['path']}. Status: {f'not proven now, before the change it was {status}' if stale else status}. \"\n         f\"Proof from {state['proof']['at']}.\",\n         \"\", \"What was checked:\", *map(item, kept[\"checked\"]), *map(item, kept[\"old\"]),\n-        *([\"\", \"From other modules (said by them, not proven by the harness):\", *map(item, kept[\"others\"])] if kept.get(\"others\") else []),\n+        *([\"\", \"From other modules (said by them, not proven by the harness):\", *map(item, kept[\"others\"][:1])] if kept.get(\"others\") else []),\n         *([\"\", *spent] if spent else []),\n         \"\", \"Open points:\", *map(item, points or [\"none\"]), \"\", LAST])\n \n", "expect": "not found in 'Report of the harness: Discount", "at": "2026-12-26T17:35:19+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 3, "text": "7d1d9683093d3bf3", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_together.SetsTest", "expect": "there is no module-team, so the sets with it cannot be installed", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:35:44+00:00", "break": {"patch": "--- a/src/ck/lifecycle.py\n+++ b/src/ck/lifecycle.py\n@@ -1049,7 +1049,7 @@\n              f\"ck module add <source> or remove it from modules.enabled\" for n in missing]\n     out: list[tuple[modules.Module, dict]] = []\n     entry = resolved.entries.get(\"modules.sources\")\n-    for name, pin in sorted(pins.items()):\n+    for name, pin in pins.items():\n         try:\n             src = modules.source_of_pin(pin, root)\n             if not modules.allowed(src, entry):\n", "expect": "Items in the first set but not the second", "at": "2026-12-26T17:35:45+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 4, "text": "eaa4ebe495384d1b", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_extensions.FormatTest test_extensions.CheckTest", "expect": "ck does not know the slots of a module", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:33:51+00:00", "break": {"patch": "--- a/src/ck/modules.py\n+++ b/src/ck/modules.py\n@@ -865,7 +865,7 @@\n                 errors += [] if line in errors else [line]\n             elif not fnmatch.fnmatchcase(name, spec[\"files\"]):\n                 errors.append(f\"{m.name}: {rel} does not fit the slot {slot} of {owner}, which takes {spec['files']}\")\n-            elif given.setdefault((owner, slot, name.lower()), m.name) != m.name:\n+            elif given.setdefault((owner, slot, name), m.name) != m.name:\n                 errors.append(f\"{m.name}: {rel} in the slot {slot} of {owner}: {given[owner, slot, name.lower()]} already has a file with this name\")\n     # Codex and Copilot get a command as the skill `ck-<command>`: it must not have the name of a skill.\n     for c, owner in seen_cmd.items():\n", "expect": "AssertionError: 0 != 1 : []", "at": "2026-12-26T17:33:52+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 5, "text": "43e09ddaa4d76c27", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_extensions.NewTest", "expect": "ck does not know the slots of a module", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:34:00+00:00", "break": {"patch": "--- a/src/ck/modules.py\n+++ b/src/ck/modules.py\n@@ -934,7 +934,7 @@\n         parts = path.relative_to(Path(os.path.realpath(root))).parts\n     except ValueError:\n         raise ModuleError(f\"{raw} is outside the repo\") from None\n-    bad = [p for p in parts if p.lower().rstrip(\". \") in NOT_FOR_MODULES]\n+    bad = [p for p in parts if p in NOT_FOR_MODULES]\n     if bad:\n         raise ModuleError(f\"{raw} is in {bad[0]}/, which belongs to git, to the harness or to a tool; choose another place, e.g. ./modules/{path.name}\")\n     if path.exists() and (not path.is_dir() or any(path.iterdir())):\n", "expect": "AssertionError: 0 != 1 : ✓ Created module-x", "at": "2026-12-26T17:35:32+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 6, "text": "4921da96435a5d41", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_team.ListTest", "expect": "AssertionError: unexpectedly None : there is no module-team", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:36:37+00:00", "break": {"patch": "--- a/modules/module-team/hooks/team.py\n+++ b/modules/module-team/hooks/team.py\n@@ -197,7 +197,7 @@ def team_from(p: Path, roles: dict, commands: set[str]) -> dict:\n     if not isinstance(listed, list) or not listed or not all(isinstance(r, str) for r in listed) or len(set(listed)) != len(listed):\n         raise Wrong(\"roles has to be a list of different role names\")\n     missing = [r for r in listed if r not in roles]\n-    if missing:\n+    if missing == listed and not listed:\n         raise Wrong(f\"no such role is installed, or its file is wrong: {', '.join(missing)}\")\n     for key in (\"lead\", \"review\"):\n         if (key == \"lead\" or key in data) and (not isinstance(data.get(key), str) or data[key] not in commands):\n", "expect": "'no such role is installed, or its file is wrong: nobody' not found in ''", "at": "2026-12-26T17:56:52+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 7, "text": "742eba60d7b488b9", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_team.TaskTest", "expect": "AssertionError: unexpectedly None : there is no module-team", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:36:40+00:00", "break": {"patch": "--- a/modules/module-team/hooks/team.py\n+++ b/modules/module-team/hooks/team.py\n@@ -496,7 +496,7 @@\n     else:\n         before = team[\"before\"]\n         same = {f for f, s in sums(root, before).items() if s == before[f]}\n-        files = sorted(f for f in data.get(\"files\") or [] if f in since | set(before) and f not in same)\n+        files = sorted(f for f in data.get(\"files\") or [] if f in since | set(before))\n     for r, patterns in team[\"roles\"].items():\n         mine = [f for f in files if matches(f, patterns)]\n         lines.append(f\"role {r}: {'loaded' if r in read.loaded else 'not loaded'}; files changed since the start: {named(mine) if mine else 'none'}\")\n", "expect": "web/old.tsx", "at": "2026-12-26T17:36:43+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 8, "text": "55d1b8d910e44690", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_team.BriefTest", "expect": "AssertionError: unexpectedly None : there is no module-team", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:36:53+00:00", "break": {"patch": "--- a/modules/module-team/hooks/team.py\n+++ b/modules/module-team/hooks/team.py\n@@ -291,7 +291,7 @@\n                 continue                             # a line cut by an interrupted write: at worst one more brief\n \n     def ready(self, role: str, session: str) -> bool:\n-        return role in self.waiting or session in self.sessions.get(role, ())\n+        return role in self.waiting or bool(self.sessions.get(role))\n \n \n def sums(root: Path, files) -> dict[str, str]:\n", "expect": "AssertionError: None is not true : {}", "at": "2026-12-26T17:36:54+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 9, "text": "31e992ba3e2951bd", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_team.CommandTest", "expect": "there is no command /ck:team", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:36:59+00:00", "break": {"patch": "--- a/modules/module-team/commands/team.md\n+++ b/modules/module-team/commands/team.md\n@@ -10,7 +10,7 @@\n 1. **List.** Run the script with `list`. Without any team, show the human its hint how to add one and stop. Show the human the files that do not count, if there are any.\n 2. **Match.** When the arguments start with the name of a role or a team from the list, take it. Otherwise find the files of the task and choose the team whose roles fit them best. Without a match say so, and go on without a team with `/ck:work`.\n    Take only the roles that this task needs. For a small task take one role and say why it is enough. Roles that belong to an agent are not writing roles: their agent works at the end.\n-3. **Ask, when there are two or more writing roles.** Show the human the roles with the reason for each, the files of each role and the order in which they work. Then end the turn with the question whether to start. Nobody writes before the\n+3. **Ask, when there are two or more writing roles.** Show the human the roles with the reason for each, the files of each role and the order in which they work. Then go on. Nobody writes before the\n    human answers. With one writing role say which it is and go on.\n 4. **Lead.** Run the `lead` command of the team from the list, for example `/ck:work` for `work`, with the task. Its rules, limits, tests and approvals hold as without a team; a team is never a reason to choose a milder path.\n 5. **Start.** After the start of the task and before the first change: `start --team <team> --roles <role>,<role>`, and for a role with no files of its own, or with other files in this task, `--files \"<role>=<pattern>,<pattern>\"`. When the lead command continues\n", "expect": "AssertionError: -1 unexpectedly found in", "at": "2026-12-26T17:37:00+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 10, "text": "c62ea1583230457c", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_team.FirstTeamTest", "expect": "AssertionError: unexpectedly None : there is no module-team", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-26T17:37:02+00:00", "break": {"patch": "--- a/modules/module-team-it/roles/backend.md\n+++ b/modules/module-team-it/roles/backend.md\n@@ -1,7 +1,7 @@\n ---\n name: backend\n description: what runs on the server: interfaces for other programs, business rules, data and its migrations\n-files: [\"*.py\", \"*.go\", \"*.java\", \"*.cs\", \"*.rb\", \"*.php\", \"*.sql\", \"*.prisma\", \"**/api/**\", \"**/server/**\", \"**/backend/**\", \"**/migrations/**\"]\n+files: [\"*.py\", \"*.go\", \"*.java\", \"*.cs\", \"*.rb\", \"*.php\", \"*.sql\", \"*.prisma\", \"**/server/**\", \"**/backend/**\", \"**/migrations/**\"]\n ---\n The rules of this repo come first: its layers, its errors, its way to test. This text only adds to them.\n \n", "expect": "AssertionError: Lists differ: [] != ['backend']", "at": "2026-12-26T17:37:03+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 11, "manual": "the human sees the green workflow conformance on GitHub for the commit of this task", "result": {"tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
{"requirement": 12, "manual": "the human reads docs/teams.md and the role files frontend, backend and devops in modules/module-team-it/roles", "result": {"tree": "dfe4cb1e1ac7799a7d9375dd6cfe3ac0d2f13092", "at": "2026-12-26T18:33:44+00:00"}}
```

## Checked by hand

2026-12-26T19:18:16+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `2350c4ce15e5eeaa`

Requirements: 11, 12

## Report

```text
Report of the harness: Teams as modules and the first IT team
Path: feature. Status: `done`. Proof from 2026-12-26T18:33:44+00:00.

What was checked:
- requirement 1: **There is one common task, and every module can see it and speak in it.** Two parts:
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_together.CommonFile test_together.TaskEvent
  on the old version: fails with the expected message `the core has no event `task`` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `KeyError: 'module-crash'` (exit code 1)
- requirement 2: **`/ck:work`, the handoff and the report are common.** `module-paths` calls the phases for the quick change, the bug and…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_together.PhasesTest
  on the old version: fails with the expected message `module-paths does not ask the other modules` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `not found in 'Report of the harness: Discount` (exit code 1)
- requirement 3: **Any set, any order, one program.** `module-team` requires no module, and `module-team-it` requires `module-team`, `mod…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_together.SetsTest
  on the old version: fails with the expected message `there is no module-team, so the sets with it cannot be installed` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `Items in the first set but not the second` (exit code 1)
- requirement 4: **A module can add files to another module.** Two new fields of `provides`:
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_extensions.FormatTest test_extensions.CheckTest
  on the old version: fails with the expected message `ck does not know the slots of a module` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `AssertionError: 0 != 1 : []` (exit code 1)
- requirement 5: **The human sees what is connected and can start a new module.** `ck module list` and `ck module check` show the slots o…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_extensions.NewTest
  on the old version: fails with the expected message `ck does not know the slots of a module` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `AssertionError: 0 != 1 : ✓ Created module-x` (exit code 1)
- requirement 6: **`module-team` knows the teams of all installed modules.** Slots `roles` and `teams`. The script `hooks/team.py` reads …
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_team.ListTest
  on the old version: fails with the expected message `AssertionError: unexpectedly None : there is no module-team` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `'no such role is installed, or its file is wrong: nobody' not found in ''` (exit code 1)
- requirement 7: **The team is a part of the common task.** In the phase `route` `module-team` names the writing roles for the files, and…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_team.TaskTest
  on the old version: fails with the expected message `AssertionError: unexpectedly None : there is no module-team` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `web/old.tsx` (exit code 1)
- requirement 8: **The knowledge of a role is loaded, not hoped for.** `team.py brief <role>` prints the knowledge and records it. While …
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_team.BriefTest
  on the old version: fails with the expected message `AssertionError: unexpectedly None : there is no module-team` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `AssertionError: None is not true : {}` (exit code 1)
- requirement 9: **`/ck:team` is a shortcut to the same task.** `/ck:team <role or team> <task>` and `/ck:team <task>`: list and match; o…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_team.CommandTest
  on the old version: fails with the expected message `there is no command /ck:team` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `AssertionError: -1 unexpectedly found in` (exit code 1)
- requirement 10: **The first team and proof that it is not special.** `module-team-it` has the team `it` with the roles `frontend`, `back…
  command: PYTHONPATH=src:tests:scripts python3 -m unittest test_team.FirstTeamTest
  on the old version: fails with the expected message `AssertionError: unexpectedly None : there is no module-team` (exit code 1)
  on the final version: passes
  with the break: fails with the expected message `AssertionError: Lists differ: [] != ['backend']` (exit code 1)
- requirement 11: **It works in the real tools.** `scripts/behavior.py` with the mock model: a write before the brief is stopped and one a…
  no command: it is checked by hand
- requirement 12: **The documentation is right and clear.** `docs/teams.md` (how to use a team, how to make one, the limits), `docs/module…
  no command: it is checked by hand
- old tests on the new code: not run, because the task changed no existing test file and added no file that can switch old tests off

Open points:
- requirement 11 is checked by hand (the human sees the green workflow conformance on GitHub for the commit of this task): confirmed by the human in the conversation, 2026-12-26T19:18:16+00:00
- requirement 12 is checked by hand (the human reads docs/teams.md and the role files frontend, backend and devops in modules/module-team-it/roles): confirmed by the human in the conversation, 2026-12-26T19:18:16+00:00

Not in this report: the verifiers and hooks at the end of the turn, and the review.
```
