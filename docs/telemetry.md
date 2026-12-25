# Local telemetry (`ck info --stats`)

Stage 5, recommendation R14. Everything stays in the user's repo: nothing is sent.

## Where the data comes from

- **Hook log** `.git/ck-adlc/hooks/log.jsonl` (core, [modules.md](modules.md#module-hooks)): every
  end of turn with modules, refusals before a tool and module events. A module marks a record with the label
  `labels.path`; a record without a label belongs to the most recently started task. The core does not know the paths, it groups by
  labels.
- **Times of the commands** `.git/ck-adlc/hooks/times.jsonl` (`module-paths`, [ADR-0024](adr/0024-final-report-and-time.md)): one record for every
  command of `paths.py` on a task except `route`, also a refused or an interrupted one: `t` (time of day), `task`, `command`, `exit`, `ms` (all of it) and `runs`
  (milliseconds of the commands of the project in it). A `resume` of a task that is already active here has `restored: false` and is not a beginning.
  A record whose `t` or time is not a usable number does not count. After 5 MB the file moves to `times.1.jsonl`, as the hook log does.
- **Git history** (main pair): the task file (`labels.task`) on the main branch (`origin/HEAD`, `main`,
  `master`, first parent) and the commits after it.

## Metrics per path

| Metric | Source |
| --- | --- |
| turns, passed, blocks, escalations, hook errors | `stop` records |
| verifier rounds, blocks per finished turn | blocks of kind `verify` (module-gates); blocks / (passes + escalations) |
| blocks and escalations by kind | `kind` from the module's answer (`verify`, `verify-repeat`, `scope`, `tests`, `deps`, `sast`, `secrets`, `bug-order`, `bug-verify`, `bug-artifacts`, `quick-limit`, `feature-gate`, `feature-wait`, `feature-conflict`, `feature-artifacts`, `proof-outdated`, `proof-status`, `context`) |
| refusals before a tool | `pre-tool` records by kind (`scope`, `merge`, `tests`, `feature-gate`, `feature-approve`, `feature-checked`, `bug-order`) |
| hook time at the end of a turn | median `ms` of `stop` records |
| time of the harness on a finished task: runs, own work, ends of a turn (`runsMsMedian`, `ownMsMedian`, `turnEndsMsMedian`) | medians per task; see below |
| router assignments, started tasks, de-escalations | `route`, `start` (de-escalation: starting a lighter path than the router's assignment within an hour) |
| abandoned tasks | `abandon` (`paths.py clear` or `start --replace` on an unfinished task); an abandoned task does not count in the main pair |
| finished tasks, not proven | the last `finish` (`status`), `verify` or `checked` of a task; `reopen` (a change after the proof) takes it back, and `to check` (also of a bug and a quick change, ADR-0023) is not finished until `checked`, which has the status `done` or `done, not proven`. A verified bug has no status in its event. Not proven: status `done, not proven` |
| path escalations | a quick change exceeded the limits (`quick-limit`) |
| spec conflicts, waiting at the gate | `spec-review` with `conflict`; from the `ok` review to `approve` (feature) or from `repro` to `verify` (bug), median in minutes. An `approve` record says where the human gave it (`where`: `conversation` or `terminal`) |
| resumed features | `resume` in the log (a feature restored from its spec file); not counted as a started task in `ck info --stats` |
| saved tests and breaks of requirements | `test` and `break` in the log (`requirement`: its number); not counted in `ck info --stats` |
| reviews and reviewer vetoes | `/ck:review` records the verdict (`scope.py review --verdict ok|important`) |
| phase handoffs | `handoff` |
| **main pair:** time to merge | from the start of the task to the main branch commit that brought in the task file (median, hours) |
| **main pair:** revert or fix | a change followed within 14 days on the main branch by a revert or a `fix:` commit in the same files (without `docs/ck/`) |

The main pair says whether a path gives changes that reach main quickly and do not come back. The rest explains why.
A change from the last 14 days is still "in the window": the report gives their number.

## Time of the harness on a task

- **Runs:** the commands of the project that `paths.py` started (tests, builds, `prepare`). **Own work:** the rest of the time of its commands.
  **Ends of a turn:** the hooks at the end of a turn with the verifiers that run in them (`ms` of the `stop` records).
- **From** the last successful `start` of the task **to** its last successful `finish`, `verify` or `checked`, with the ends of a turn after it up to the
  first that is not blocked. The order of the records counts, not their time.
- An end of a turn without a task belongs to the task last started or resumed (a verifier blocks before `module-paths` names the task). This rule is only
  for these times; the other metrics count as before.
- Only finished tasks whose start is in the records that were read, so `--days` gives no partial times. A task that was only resumed here has none.
  Without `times.jsonl` (an older module) there are no times.
- The report of a task (`paths.py report`) shows the same three times for one task. What they do not contain:
  [ADR-0024](adr/0024-final-report-and-time.md#limits).
- `python scripts/overhead.py` measures the harness on a small example, without a model and free: first result in
  [evals/2026-12-24-overhead.md](evals/2026-12-24-overhead.md).

## Repeated mistakes

`ck info` shows one line when the same mistake appeared in at least two tasks and nobody has decided about it yet;
`/ck:lessons` goes through them ([ADR-0017](adr/0017-lesson-loop.md)). Metrics of `ck info --stats` do not change.
A lesson about the harness can be sent to ck-adlc, but not by ck: the script prints a text written for this purpose, without
log content, and the agent sends it after the human accepts it ([ADR-0019](adr/0019-harness-lessons-from-projects.md)).

- **What counts:** blocks and escalations with the field `subjects` (what the block was about, given by the module) and the
  reviewer's comments: `scope.py review --comment "category|file|short note"` adds one record each with the action
  `review-comment`, the category in `kind` and the folder of the file as the subject. Notes have secrets masked.
- **Key:** module, kind and subject. The subject has only letters, digits and `_ . / -` (other characters become `_`), up to
  120 characters.
- **Task of a record:** the last task started before it; `finish` does not close it (a review comes after it), `abandon`
  does. Without a task the session counts, without a session the day.
- **Version:** a record of a block and of a reviewer's comment has the version of the module (`version`). A lesson sent to
  ck-adlc comes back only after repeats in two tasks with a newer version than the one saved when it was sent; a record
  without a version does not count.
- **Decisions:** `.git/ck-adlc/lessons.json` in this checkout and the files in `docs/ck/lessons/`.

### Rules that wait for a review

`ck info` also counts the rules of merged lessons that wait for a review; `lessons.py review` shows them with their numbers and
`/ck:lessons` asks the human to keep or remove each one ([ADR-0025](adr/0025-review-of-lesson-rules.md)).

- **What is counted** for each rule: the tasks (as above) begun after the date of the lesson and after its merge, in how many
  of them the mistake appeared and the day of the last one. When the log starts later, its first day is shown too: the log
  keeps two files of up to 5 MB.
- **A rule waits** after 20 such tasks, except when its mistake is a new repeat.
- **Limits:** the numbers come only from this checkout; another person or machine has others. ck does not know whether a task
  could make the mistake at all, so no mistake is not a proof that the rule is not needed.
- Only the text of the rule, dates, counts and the reason written by the human go to the repo, in the lesson file.
- In `--json`: `lessons.review` of `ck info` is the number of these rules.

## Limitations

- Gate times are counted from events in this clone; a task started in another clone has no start.
- A `fix:` in the same files does not have to fix this change; it is an indicator, not evidence. A repo without Conventional
  Commits counts only reverts.
- A review is counted when the agent performs the step from `/ck:review` that records the verdict; a skipped step is not counted.

## Model measurements

Path changes are assessed on measurements with k≥3 runs: `scripts/evals.py paths --k 3` reports pass@1
(average success rate of a run) and pass^k (the chance that k runs in a row succeed). A paid measurement on a real
model: [pomiary-plan.md](pomiary-plan.md#ścieżka-b-płatny-pomiar-na-prawdziwych-modelach).
