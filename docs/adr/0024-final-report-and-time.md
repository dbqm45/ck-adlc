# ADR-0024: The report of a finished task and the time of the harness

Status: accepted, 24 Dec 2026. Basis: the specification
[2026-12-24-final-report-and-time-of-the-harness.md](../ck/tasks/2026-12-24-final-report-and-time-of-the-harness.md). Uses the proof of
[ADR-0022](0022-done-means-proven.md) and the old tests of [ADR-0023](0023-old-tests-on-the-new-code.md); neither changes.
Supplemented by [ADR-0026](0026-modules-as-one-program.md): the part "From other modules".

## Context

At the end of a task the human read a summary written by the agent. What was checked and what was not proven was spread over the
records in the task file, so the agent could leave out the part that matters. Nobody could say how much time the harness adds either:
only the hook at the end of a turn was measured, not the commands that make the proofs.

## Decision

1. **The harness writes the report.** `finish` and `verify` save in the local state what they ran and found. The report comes from this
   alone, not from the task file, and no test runs for it: the command and its results on both versions and with the break, the old tests,
   the open points, the time. `finish`, `verify` and `checked` print it after their lists, `paths.py report` prints it again.
2. **What is not proven always has a line.** Each open point is on the list, or the list says `none`. The last line says that the hooks at the end
   of the turn and the review are not in the report. The agent may translate the report, not shorten it, and writes its own remarks
   apart from it.
3. **A report holds only for its files.** When the code, a test or the text of the task changed after the proof, `report` says this first, does not call
   the task proven and ends with code 1. The saved report also names its proof, so one of an earlier proof is never printed for a later one. A bug or a
   quick change whose file was missing at the proof has no section, and its text is not compared.
4. **The report is in the task file** as the last section `## Report`, without the time, so a pull request shows it. It goes whenever the harness takes the
   status back. When the end-of-turn hook corrects the status of a file, e.g. of an older one that came back from git, it also writes the report again from
   the state. The hashes of the spec and of the confirmation do not include it.
5. **Every command on a task leaves its time** in `times.jsonl` next to the hook log: all of it, and the part in which the commands of the
   project ran (tests, builds, `prepare`). The hook log gets no new records. The time of a task goes from its last start to its last proof and the ends of a turn
   after it, up to the first that is not blocked. The records count in the order in which they were written, so a clock set back changes nothing.
   When the beginning is not in a log any more, a sentence stands in place of the number.
6. **`ck info --stats` shows the medians per path**, only of finished tasks whose start is in the records that were read.
7. **A free measurement on an example.** `scripts/overhead.py` performs the three paths without a model and measures each command and hook from
   the outside. The approval in the feature path is a made-up message of the example's human; the script gives it only to a project
   in the temporary folder of the same run. Its first result: [2026-12-24-overhead.md](../evals/2026-12-24-overhead.md).

## Limits

- The time of the model and of the human is not measured.
- The hooks before a tool call are measured only by the script, not on a real task.
- The start of Python and of `ck`, a killed process and a command with wrong arguments leave no time.
- The times of commands that ran in parallel are added up, so the sum can be longer than the time that passed.
- Each log keeps about its last 10 MB.
- The example is small: the runs of a real project take longer.
- Times of two computers cannot be compared.
- An older task file that comes back from git with the same status as the last proof is not corrected, so its section can be the one of an earlier
  proof. `paths.py report` still prints the right report.
- The agent can still write a wrong summary next to the report.
- The state is a local file. The report protects against mistakes, not against an agent that forges the state.
- A quick change that `finish` closed can still go to the human at the end of the turn because of its limits. The report names this
  before, and the section leaves the task file then.
