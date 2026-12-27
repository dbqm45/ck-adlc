# Teams

A team is a list of roles for one kind of work, for example software or texts. A role is knowledge of one field: what to check, which mistakes are frequent, how to
prove the result, when to ask you. ck loads the knowledge of a role before anybody writes in its files, and says in the report of the task what the team did.

Decision: [ADR-0026](adr/0026-modules-as-one-program.md).

## Install the first team

The team `it` has the roles `frontend`, `backend` and `devops`, and a `reviewer` that is the agent `ck-gates-reviewer`. It needs three other modules, in this order:

```bash
ck module add github:dbqm45/ck-adlc/modules/module-gates@v0.13.0
ck module add github:dbqm45/ck-adlc/modules/module-paths@v0.13.0
ck module add github:dbqm45/ck-adlc/modules/module-team@v0.13.0
ck module add github:dbqm45/ck-adlc/modules/module-team-it@v0.13.0
```

`module-team` has no roles of its own. You can use it with your own team only, without `module-team-it`.

## Use a team

| You write | What happens |
| --- | --- |
| `/ck:team backend add a discount to the order` | a task with this role |
| `/ck:team it add a discount and show it in the basket` | the agent chooses the roles of this team that the task needs |
| `/ck:team add a discount` | the agent finds the files of the task and proposes a team and roles |
| `/ck:work add a discount` | the usual way; when a team has roles for the files, the agent sees their names and the command to use them (`team.suggest = false` turns this off) |

What to expect:

1. With one writing role the main agent does the work. With two or more you see the roles, the files of each and the order, and the agent waits for your answer before anybody writes.
2. The task is an ordinary task of `/ck:work` (or of the command that the team names as `lead`): the same paths, limits, approvals and proofs.
3. Before the first write in the files of a role, a hook asks for its knowledge. The agent runs `team.py brief <role>` and writes again.
4. With two or more writing roles the agent `ck-team-executor` does one role after another, never at the same time.
5. At the end the `review` command of the team runs, and the report has a part "From other modules" with the lines of the team.

The team belongs to one task. With the next task it is off. A handoff file has the command that starts the same team in a new session or on another machine.

The script behind it is `python .ck-adlc/modules/module-team/hooks/team.py`: `list` shows teams and roles and names each file that is wrong, `start`, `brief <role>`, and `end`, which turns the team off when it was started by mistake.

## Read the report

```text
From other modules (said by them, not proven by the harness):
- module-team: the team it (module-team-it), from 2026-12-26T10:00:00+01:00
- module-team: role frontend: loaded; files changed since the start: 2 (web/basket.tsx, web/basket.test.tsx)
- module-team: role backend: not loaded; files changed since the start: none
- module-team: role reviewer: belongs to the agent ck-gates-reviewer; ck does not see whether it ran
- module-team: nobody measured whether the team made the result better
```

`loaded` means that the knowledge was printed for the agent in this task. Files that were changed before the team started, and not again, are not counted.

## Make your own team

A team can be about anything that has files in the repo: texts, law, data, design.

```bash
ck module new modules/module-press --for module-team
```

This writes a module with one example role and one example team, and enables nothing. Then:

1. Fill in `roles/<role>.md`, one file for each role. The name in the header is the name of the file.

   ```markdown
   ---
   name: writer
   description: writes the first version of a text
   files: ["texts/**"]
   ---
   The rules of this repo come first; this text only adds to them.
   …
   ```

   - `files`: `**/` is any folders, also none; `*` stays in one folder; a pattern without `/` is a file name in any folder; the case of letters does not matter. A role without `files` gets them at each start with `--files`.
   - `agent`: an installed agent (`ck-…`) that does this role by itself, like the reviewer. Such a role needs no knowledge.
   - The knowledge has at most 150 lines. Short is better: the agent reads all of it.

2. Fill in `teams/<team>.json`: `name`, `description`, `roles`, `lead` (the command that leads the task, for example `work`) and, when you want one, `review` (a command that runs at the end). A team can use roles of other installed modules.
3. Run `ck module check modules/module-press`, then `ck module add ./modules/module-press`.
4. Run `team.py list`: each file that does not count is there with the reason. One wrong file does not hide the others.

A `lead` command of your own has to start a task of `module-paths` (as `/ck:work` does), because a team works only as a part of a task.

## Limits

- **A write through the shell is not stopped.** The hook sees the write tools. A file changed through the shell without the hook seeing it is an open point in the report.
- **ck sees that the knowledge was printed, not that the model followed it.** A summary of a long conversation can drop it from the memory of the model.
- **A brief counts for the session that writes first after it.** When a tool gives a subagent the session of its parent, ck does not see which of them read it.
- A write that this hook let through and another module refused counts as seen.
- The question before two or more roles write is an instruction for the model, not a hook. The same holds for the order of the roles, for the use of `ck-team-executor` and for the review.
- A role can write outside its files: ck does not stop it, the report lists files of no chosen role.
- After the task is finished, writes are not checked until it is active again.
- Nobody has measured yet whether a team gives a better result than the same agent without it. It costs more: each role reads its knowledge, and an agent of its own starts from an empty context.
- Roles work one after another. Several agents that write at the same time are not a part of this version.

When the state of the team is damaged, every write in the repo is refused until `team.py end`; the report then says that nobody knows what the team did.
