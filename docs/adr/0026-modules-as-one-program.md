# ADR-0026: Installed modules work as one program, and teams are modules

Status: accepted, 26 Dec 2026. Basis: the specification
[2026-12-26-teams-as-modules-and-the-first-it-team.md](../ck/tasks/2026-12-26-teams-as-modules-and-the-first-it-team.md). Supplements
[ADR-0003](0003-module-format.md) (two fields of `provides`), [ADR-0011](0011-module-hooks.md) (an event of the harness itself) and
[ADR-0024](0024-final-report-and-time.md) (a part of the report).

## Context

Modules shared files, hooks and settings, but not the task: only `module-paths` knew that there is one, and only it could speak in the handoff and in the report. A module could
not add anything to another one either. The first need was teams of any field, which should come from any number of modules and work together with everything that is installed.

## Decision

1. **There is one common task.** The module that leads it writes `ck-adlc/task.json` in the git directory (`git rev-parse --git-path`): `module`, `file`, `path`, `status`, `active`. Others only read it. In this version the leader is `module-paths`. An active task of
   another installed module is never taken over, also not with `resume` or `--replace`; the task of a module that was removed does not count.
2. **A module joins the task with the hook event `task`.** The core calls it in the phases `route`, `handoff` and `finish`, on the request of the leader. The event is not an event of a tool: it never gets into the files of the tools and needs no approval in Codex.
3. **An answer is lines and open points, nothing else.** At most 20 lines of 300 characters, without control characters. It cannot change the path, the status or the proof, and the report prints it under "said by them, not proven by the harness". A failure is an open point with the
   name of the module; it does not stop the task, because the proof does not depend on it.
4. **A module can have slots, and others fill them.** `provides.slots` names a place, the kind of its files and a template; `provides.fills` gives own files for it. The core checks that they fit when the modules are put together, and shows who adds what. What the files mean is known
   only to the owner of the slot.
5. **`ck module new` writes a module that passes the check.** It enables nothing, so an agent may run it without a question; `ck module add` stays a decision of the human.
6. **`module-team` has no team and no role in it.** They come from the slots. A test looks for their names in the code of the core and of the module.
7. **The knowledge of a role is loaded, not hoped for.** A hook refuses the first write in the files of a role until `team.py brief <role>` printed its knowledge for this session. ck records that it was printed. It cannot see whether the model followed it, and says so.

## Why a role is not a generated agent

A role could be a file of an agent for each tool. We rejected this:

- the descriptions of all agents are in the context of every session, also when no team works; ten teams would take the place of the project's own instructions;
- a small task needs no other context: the main agent reads the brief and works;
- an agent that is described is not an agent that was used. A hook at the write can check a brief, but not the choice of an agent;
- new files of agents would need a change in every tool for each new role; a text in a slot needs none.

One agent, `ck-team-executor`, does the part of any role when there are two or more. Its reason is a context with the knowledge of one role only.

## Consequences

- Hooks run in the order of the module names, and the first refusal wins. ADR-0011 says "the order of `modules.enabled`"; this was never so in the code, and this record corrects it. The order in which modules were added therefore changes nothing. A write refused by
  two modules shows one reason at a time.
- A module with the event `task` needs a core that knows it; an older one refuses the module. `module-paths` 0.10.0 with an older core works as before, without the other modules.
- `ck module check` compares a module only with the installed modules that it requires. What is not installed is named as "not checked here"; the full check is at `ck module add`.
- When `paths.py` runs in a Python without `ck`, it finds the core through `ck` in `PATH`. Without it the report says that the other modules were not asked.
- A write through the shell passes by the brief and is only reported. The other limits are in [teams.md](../teams.md#limits).
- Whether a team makes the result better is not measured. The report says it each time.
