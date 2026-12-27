# ADR-0027: Measurement on repos of others in a closed place

Date: 2026-12-27. Status: accepted. Supplements [ADR-0014](0014-confirmation-set.md).

## Context

Nobody has measured whether an agent gives a better change with ck-adlc than without it. The project's own examples cannot say it: they were written for ck.
Real fixes from the history of public repos can, but the answer is public too, and the code and texts belong to others.

## Decision

1. **A rule picks the tasks.** `evals/field/repos.json` pins two repos, the period and the conditions; `field.py pick` takes the newest commits that meet them and
   saves the reason for each refused one. The hidden test has to fail before the fix and pass after it, three times.
2. **A run works in a box.** Linux namespaces through `unshare`, without root rights and without a new dependency: no network, empty homes and temporary folders, a system that is
   read only, no devices with the disk, and the end of all processes at the time limit. The box checks itself before the command starts. When it cannot be made, nothing runs. So the measurement needs Linux.
3. **One relay leads to the model.** It passes only messages of the chosen model with tools that Claude Code runs itself. A tool of the provider, an MCP server and a block with an address are
   refused, because the provider would fetch them for the agent. The relay adds the key; nothing in the box knows it.
4. **No published copy of the tested package** stays among its packages: a link to the repo itself takes its place.
5. **Programs count.** The tests and their settings come from the real fix again before the count, tests are compared by name, and a missing one has failed. No model judges.
   A red test gets two more tries before it counts, because tests of others have races: one of `hono` gives its server 10 ms to connect.
6. **The thresholds are written before the first run**, and a report with other ones says so. Missing runs, runs handed over to a human and refusals that nobody has rated give `not known` when they could change the answer.
7. **A paid run needs the consent of the human** for the stage, a budget, the sum of the texts that the human has read, and a full check of this commit without a skipped test.
   Each run has the same limit, so one that the rest of the budget does not cover is not started. A run without a known cost counts with its whole limit. What was paid for is saved before it is scored,
   three technical errors in a row stop the program, and the same command goes on also on another day, but not with another model, version of Claude Code, texts or settings.
8. **Texts of issues are not committed.** They belong to their authors; `tasks.json` has the link and the sum. `field.py fetch` copies them word for word on the computer of the human,
   because a model that reads the page gives only a summary.
9. **ck gets the commands that a team of the repo would give it.** `repos.json` names them: `hono` tests its own build, so its test command builds first, and its lint does not go through `pnpm`, which is not in the box.
   With the commands found by ck alone, lint was red before the change, and ck handed every right fix over to the human.
10. **In the free run each command of the mock agent has to work.** An end result as expected is not enough: a proof of ck that never ran looked fine this way.

## Rejected

- Docker or `bubblewrap`: one more dependency, and Docker needs rights that a cloud session does not have.
- Only switching off the network tools of the agent: `curl` in the shell stays, and so does the fix on the disk.
- A model that judges the changes: its agreement with a human is not measured (P0).
- A list of tasks chosen by hand: it would show what the author wants to see.

## Consequences

- On GitHub Actions the box may be switched off by the system; its tests are skipped there with the reason, so `field.py check --full` on the machine of the measurement is required before a paid run.
- The result is a hint: 12 tasks show only large differences, and the choice was fitted to ck (features of at most 100 lines).
