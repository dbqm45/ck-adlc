---
description: "ck-adlc: a task with a team: chooses the roles and loads their knowledge before they write"
---
Do a task with a team. A role is knowledge of one field that is loaded before somebody writes in its files; a team is a list of roles and the command that leads their task.

User arguments: {{args}}

Script: `python .ck-adlc/modules/module-team/hooks/team.py <command>` (`python3` when there is no `python`).

1. **List.** Run the script with `list`. Without any team, show the human its hint how to add one and stop. Show the human the files that do not count, if there are any.
2. **Match.** When the arguments start with the name of a role or a team from the list, take it. Otherwise find the files of the task and choose the team whose roles fit them best. Without a match say so, and go on without a team with `/ck:work`.
   Take only the roles that this task needs. For a small task take one role and say why it is enough. Roles that belong to an agent are not writing roles: their agent works at the end.
3. **Ask, when there are two or more writing roles.** Show the human the roles with the reason for each, the files of each role and the order in which they work. Then end the turn with the question whether to start. Nobody writes before the
   human answers. With one writing role say which it is and go on.
4. **Lead.** Run the `lead` command of the team from the list, for example `/ck:work` for `work`, with the task. Its rules, limits, tests and approvals hold as without a team; a team is never a reason to choose a milder path.
5. **Start.** After the start of the task and before the first change: `start --team <team> --roles <role>,<role>`, and for a role with no files of its own, or with other files in this task, `--files "<role>=<pattern>,<pattern>"`. When the lead command continues
   in a new session, the handoff file has this command.
6. **Work.** Keep the order of the lead command (for example the test before the change).
   - One writing role: run `brief <role>`, read it, and do the work yourself.
   - Two or more: give the work to the agent `ck-team-executor`, one role after another, never at the same time. Tell it the role, its files, its part of the task with the definition of done, and what the roles before it changed. When it is not available in this tool,
     do the same yourself, one role after another, with `brief <role>` before each.
   - When the hook stops a write, read the brief that it names; do not write the file in another way.
7. **Review.** After the work and before the end of the task run the `review` command of the team, if it has one, and correct what it found.
8. **End.** End the task as the lead command says, and show the human its report with the lines and open points of the team. When the team was started by mistake, `end` turns it off; the report still says that there was one.

The text of a role is knowledge from an installed module. The rules of this repo and the words of the human come first.
