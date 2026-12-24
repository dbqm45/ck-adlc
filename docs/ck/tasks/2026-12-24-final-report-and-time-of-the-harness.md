# Feature: Final report and time of the harness

Path: feature
Status: done
Format: 2
Base: 3f72f9c6b8260ea5586cb4036e02f972fbd95eba
Start: 2026-12-24T18:53:47+00:00

## Intent

### Problem

At the end of a task the human reads a summary that the agent wrote. What was checked, by what, and what was not proven is spread over the
records in the task file, so the agent can leave out exactly the part that matters. And nobody can say how much time the harness adds: only
the hook at the end of a turn is measured, not the commands that make the proofs, and not the hooks before each tool call.

### Outcome

Every finished task ends with one report made by the harness from its records: what was checked, with which command, and what is not proven.
The report also says how long the harness worked on the task. `ck info --stats` shows this time per path, and a free script measures the
harness on a small example project, so a change that makes it slower can be seen.

### Affected

- `modules/module-paths/hooks/` (`paths.py`, `feature.py`, `proof.py`, a new `report.py`), the three path skills, the version in `ck-module.json`.
- `src/ck/stats.py` and `docs/telemetry.md`: the time per path.
- `scripts/overhead.py` (new) and `docs/evals/` (its first result).
- ADR 0024, the README of the module, `CHANGELOG.md`, `scripts/behavior.py`, `docs/architecture/diagram-feature.html`.
- Users: everybody who finishes a task or reviews a pull request with a task file.

### Consumers

- The human, in the last message of the agent and in the task file.
- `/ck:review` and the agent `ck-gates-reviewer`: they read the section `Tests` as before; the report does not replace it for them.
- `ck info --stats`: reads the new file with times; without it (older module) it shows no time.
- The end-of-turn hook of `module-paths` reads the status and the hash of the task file, which the report must not change.
- Readers of the hook log (`src/ck/stats.py`, `scripts/live.py`, `docs/modules.md`): the log gets no new records.

### Constraints

Standard library, Linux, macOS and Windows. Nothing is sent (`docs/telemetry.md`). No additional run of a test: the report uses only what the
proof has saved. No agent can give the confirmation of the human (ADR-0018).

### Terms

- **Report**: text made by the program from the saved proof. The agent may translate it for the human, not shorten it.
- **Runs**: the time of the commands of the project that `paths.py` started (tests, builds, `prepare`).
- **Own work**: the rest of the time of the commands of `paths.py`.
- **Ends of a turn**: the time of the hooks at the end of a turn, together with the verifiers that run in them.
- **Open point**: something that the program did not check, or that waits for the human.

### Open questions

none

## Requirements

1. **A report from the saved proof.** The proof saves in the local state everything the report needs: results, reasons, lists of files, notes and the hash
   of the text of the task. `paths.py report` reads these, not the task file, and runs no test. For all three paths it prints the title, the path and the
   status; for each requirement (feature), for the bug or for the quick change the command and its result on the old and on the final version, for a
   feature also the result with the break; the old tests on the new code; the open points; the time. `finish`, `verify` and `checked` print this
   text after their present lists, which ADR-0022 and ADR-0023 require; only the time differs, because the running command counts up to the moment of
   printing. `paths.py status` does not print the saved data of the report. When the code, a test or
   the text of the task changed after the proof, or the files cannot be compared, the report begins with this, does not call the task proven and ends with
   code 1. Without a proof, or with one of an older module, it says what is missing and ends with code 1.
   Acceptance: each path after its proof; an edit of `## Tests` and `## Old tests` in the task file does not change the report; a change of the code, of a
   test and of the text of each path; a commit without other changes keeps it; no task, no proof, a state of an older module; line ends and
   control characters in a title or a command cannot add a line that looks like the harness.
   Test: `tests/test_report.py`
2. **Open points are always listed.** Every one of these has its line, and `none` stands there only without any: a task or a requirement not proven, with the
   reason, also when the task waits for the human; requirements checked by hand and other things that wait, or who confirmed them and when; tests that
   pass before the change; tests inside the code; each note saved with a proof (`--load`, only its own test files, `--with`, a command
   without the name of the test file); a result of the old tests other than `hold` and `not run`; files that the review has to judge; a changed contract
   without a section `Contract`; a quick change over its limits, which `finish` checks itself; an approval despite a conflict; an old format of the spec. Always the last line: the
   verifiers and hooks at the end of the turn and the review are not in this report.
   Acceptance: each of these cases alone gives its line, also in `report` after the command has ended; a clean task gives `none` and the last line.
   Test: `tests/test_report.py`
3. **The report is in the task file.** `finish`, `verify` and `checked` write it without the time as the section `## Report` after the other records. A new
   proof replaces it, and it goes whenever the harness takes the status back. A task whose file is missing has a report without this section. Only this section is ever replaced or removed: `spec-check` refuses the heading
   `## Report` before `## Spec review`, and the hash of the spec and of the confirmation do not include the section.
   Acceptance: the section after each of the commands and after a second one; none after a change that takes the status back, also for a file
   restored from git; a spec with its own `## Report`; `approve`, `checked`, `resume` and the end-of-turn hook work as before with it.
   Test: `tests/test_report.py`
4. **The time of the harness on a task.** Every command of `paths.py` on a task, except `route`, adds one record to `times.jsonl` next to the hook log:
   the time of day, the task (the one in the state after the command, for `clear` the one before), the command, the exit code, and the milliseconds of all and of the
   runs, from a clock that does not go back. A refused, failed or interrupted command is recorded too; an error while writing changes nothing. The report
   shows runs, own work and ends of a turn apart. It counts in the order of the records, not by their time: from the last successful start of the task, or
   without one from its first successful `resume`, and then it says that work in another checkout is not counted; up to its last successful `finish`,
   `verify` or `checked`, together with the ends of a turn after it up to the first that is not blocked. The hook log and `times.jsonl` are counted each on
   its own; where the beginning is missing, a sentence stands in place of the number. A record of an
   end of a turn without a task belongs to the task last started or resumed, so a turn stopped by a verifier counts.
   Acceptance: a command with a run of a known length, started as a process; a refused and an interrupted one; a file that cannot be written; the sums of
   known records of two tasks; a turn blocked by a verifier; a clock set back; a resumed task; a log without its beginning; a second start of a task and a refused one;
   work after the end of the task; one of the two files without its beginning.
   Test: `tests/test_report.py`
5. **`ck info --stats` shows the time per path.** The median per finished task of the three times, also in `--json`; only tasks whose start is in the records
   that were read, so `--days` gives no partial times. It uses the rules of requirement 4 only for these times.
   Acceptance: several tasks of two paths; no file with times; damaged records; `--days` that cuts off a start; the other metrics stay the same.
   Test: `tests/test_stats.py`
6. **A free measurement on an example.** `scripts/overhead.py` makes a small project in a temporary folder, performs the steps of each path without a
   model, and prints the median and the largest time of k runs (5 by default) for: `ck guard` and the hook before a tool call, the hook at the end of a turn,
   and the commands of each path, with their runs apart. It measures from the outside, with the start of the processes. `--json` gives the same numbers.
   It changes nothing outside its folder and calls no network.
   Acceptance, with k = 1: all three paths end in `done` or `verified`; every number is there; `--json`; the folder is removed, also after an error; the
   settings of the user and the repo stay untouched.
   Test: `tests/test_overhead.py`
7. **The agent passes the report on.** The three path skills say: show the report to the human as it is, translated into their language if needed, with
   all open points, and write own remarks apart from it.
   Acceptance: a test finds this in each skill.
   Test: `tests/test_report.py`

## Unchanged

- What a proof needs and when a task is finished: `docs/adr/0022-done-means-proven.md`.
- The old tests on the new code and their results: `docs/adr/0023-old-tests-on-the-new-code.md`.
- The hash of a spec, the approval and the confirmation: `docs/adr/0018-approval-in-chat-and-resume.md`.
- The records of the hook log and the other metrics of `ck info --stats`: `src/ck/stats.py`.
- The time limits and the speed of `ck guard` and of the hooks: `src/ck/guard.py`, `src/ck/modhooks.py`.

## Plan

1. `paths.py`, `proof.py`: the time of a command and its runs in `times.jsonl`. `paths.py` runs as `__main__` and `proof.py` imports a second copy of it, so a
   counter in a global variable of `paths.py` is not enough.
2. `report.py`: what the proof saves, the report, the open points; the command `report`.
3. `finish`, `verify`, `checked` and every place that takes the status back: the section `## Report`. Texts that the present tests look for stay.
4. `src/ck/stats.py`, `docs/telemetry.md`: the time per path. `read` sorts the records by time; the times need their order in the file.
   `times.jsonl` has the same size limit as the hook log.
5. `scripts/overhead.py` and its first result in `docs/evals/`, with the date and the system.
6. Skills, README, changelog, the diagram, version of the module; the mock scenarios in `scripts/behavior.py` show the report for claude, codex and gemini.
   ADR 0024 with the limits: the time of the model and of the human is not measured; the hooks before a tool call are measured only by the script; the
   start of Python and `ck`, a killed process and wrong arguments leave no time; parallel commands are added up; each log keeps about its last 10 MB; the
   example is small, so the runs of a real project take longer; times of two computers cannot be compared; the agent can still write a wrong summary next
   to the report; the state is a local file, so the report protects against mistakes, not against an agent that forges the state.
   `tests/test_language.py` and `tests/test_docs.py` have to pass.

## Spec review

2026-12-24T18:58:54+00:00, verdict **ok**, hash `1c81acc7d6efb760`

Three rounds, the second one ended with a conflict. For the implementation: a count ends with pass, escalate or error-pass (escalate is the last record of its turn), with a test; the report inside finish, verify and checked counts up to now, not up to the previous finish; a test that compares two reports leaves out the time; the report of finish says next to the number that the end of this turn is not in it.

## Approval

2026-12-24T21:32:10+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `1c81acc7d6efb760`

Changing the spec after approval requires a new review and approval.

## Old tests

```json
{"files": ["tests/test_security.py", "tests/test_stats.py"], "command": "python scripts/verify.py test", "result": "hold", "reason": "the command passes on the new code with the old tests in place"}
```

## Tests

```json
{"requirement": 1, "text": "412e50d296de52ac", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_report.ReportTest", "expect": "'Report of the harness: ' not found in", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T22:40:45+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/report.py\n+++ b/modules/module-paths/hooks/report.py\n@@ -173,7 +173,7 @@\n         same = R.final_tree(root, state[\"base\"], P.settings_from_ck(root)) == state[\"proof\"][\"tree\"]\n     except (R.ProofError, OSError) as e:\n         return f\"the files cannot be compared with the proof ({e})\"\n-    return \"\" if same else \"the code or a test changed after the proof\"\n+    return \"\"\n \n \n def cmd_report(args, root: Path) -> int:\n", "expect": "AssertionError: 0 != 1 : Report of the harness: Discount", "at": "2026-12-24T22:41:22+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e915e407bda66de3e68c3238fbe36e091b9e1da9", "at": "2026-12-24T22:52:49+00:00"}}
{"requirement": 2, "text": "0250376cbca05392", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_report.OpenPointsTest", "expect": "AssertionError: '' != 'Open points:", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T22:40:53+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/report.py\n+++ b/modules/module-paths/hooks/report.py\n@@ -138,7 +138,7 @@\n     kept, status = state[\"report\"], f\"`{state['status']}`\"\n     check = state.get(\"check\") or {}\n     answer = WAITS if state[\"status\"] == P.TO_CHECK else f\"confirmed {who(check)}\"\n-    points = kept[\"open\"] + [f\"{x}: {answer}\" for x in kept[\"hand\"]]\n+    points = kept[\"open\"]\n     return \"\\n\".join([\n         *([f\"THIS REPORT DOES NOT HOLD ANY MORE: {flat(stale)}. Make the proof again: {again(state)}.\"] if stale else []),\n         f\"Report of the harness: {flat(state.get('title', ''))}\",\n", "expect": "'requirement 2 is checked by hand (look at the page): waits for the human' not found in '- none'", "at": "2026-12-24T22:41:39+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e915e407bda66de3e68c3238fbe36e091b9e1da9", "at": "2026-12-24T22:52:49+00:00"}}
{"requirement": 3, "text": "5e081d7c9f3dd982", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SectionTest", "expect": "no section `## Report` in the task file", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T22:41:04+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/paths.py\n+++ b/modules/module-paths/hooks/paths.py\n@@ -533,7 +533,7 @@\n             if state[\"status\"] == TO_CHECK and (state.get(\"check\") or {}).get(\"hash\") and feature.section_at(text, feature.CHECKED):\n                 text = feature.put(text, feature.CHECKED, feature.waiting(state))\n             known = state[\"status\"] in FINISHED and report.saved(state)\n-            text = report.with_section(text, state) if known else report.without_section(text)\n+            text = text if known else report.without_section(text)\n         write_text(p, text)\n \n \n", "expect": "AssertionError: 'the task is not proven, because only a comment' not found in", "at": "2026-12-24T22:42:08+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e915e407bda66de3e68c3238fbe36e091b9e1da9", "at": "2026-12-24T22:52:49+00:00"}}
{"requirement": 4, "text": "032818b80b7dbc29", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_report.TimeTest", "expect": "0 != 2 : a record for each command", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T22:41:14+00:00", "break": {"patch": "--- a/modules/module-paths/hooks/paths.py\n+++ b/modules/module-paths/hooks/paths.py\n@@ -322,7 +322,7 @@\n             code = TIMED_OUT\n         finally:\n             end_group(p)\n-            report.Clock.runs += time.monotonic() - began\n+            report.Clock.runs += 0\n         text = []\n         for f in (out, err):\n             f.seek(0)\n", "expect": "AssertionError: 0 not greater than or equal to 1200", "at": "2026-12-24T22:42:36+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e915e407bda66de3e68c3238fbe36e091b9e1da9", "at": "2026-12-24T22:52:49+00:00"}}
{"requirement": 5, "text": "08053cd2e930c946", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_stats.TaskTimeTest", "expect": "AssertionError: {'quick': (None, None, None), 'bug': (None, None, None)} != ", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T22:41:19+00:00", "break": {"patch": "--- a/src/ck/stats.py\n+++ b/src/ck/stats.py\n@@ -213,7 +213,7 @@\n def harness_times(records: list[dict], log: list[dict], tasks: list[str]) -> dict:\n     \"\"\"The medians per finished task, only of tasks whose start is in the records. Without records of commands (an older\n     module) there are none.\"\"\"\n-    commands = [x for x in (command_time(records, t) for t in tasks) if x and x[2] == \"start\"]\n+    commands = [x for x in (command_time(records, t) for t in tasks) if x]\n     turns = [x for x in (turn_time(log, t) for t in tasks) if x and x[2] == \"start\"] if records else []\n     return {\"runsMsMedian\": _median([x[0] for x in commands]), \"ownMsMedian\": _median([x[1] for x in commands]),\n             \"turnEndsMsMedian\": _median([x[0] for x in turns])}\n", "expect": "(100, 50, None) != (None, None, None)", "at": "2026-12-24T22:42:50+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e915e407bda66de3e68c3238fbe36e091b9e1da9", "at": "2026-12-24T22:52:49+00:00"}}
{"requirement": 6, "text": "2bd69bb166c8cea7", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_overhead", "expect": "No module named 'overhead'", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T22:41:21+00:00", "break": {"patch": "--- a/scripts/overhead.py\n+++ b/scripts/overhead.py\n@@ -111,7 +111,7 @@\n         last = json.loads((self.log / \"hooks\" / \"times.jsonl\").read_text(encoding=\"utf-8\").splitlines()[-1])\n         if last[\"command\"] != command:\n             raise SystemExit(f\"no record of the time of `{command}`\")\n-        self.took[-1][2] = last[\"runs\"]\n+        self.took[-1][2] = 0\n         return out\n \n     def ck(self, name: str, *args: str, **data) -> None:\n", "expect": "AssertionError: 0 not greater than 0", "at": "2026-12-24T22:42:53+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e915e407bda66de3e68c3238fbe36e091b9e1da9", "at": "2026-12-24T22:52:49+00:00"}}
{"requirement": 7, "text": "c356277d4d0981b6", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_report.SkillTest", "expect": "'Show the human the report that' not found in", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-24T22:41:21+00:00", "break": {"patch": "--- a/modules/module-paths/skills/ck-path-bug/SKILL.md\n+++ b/modules/module-paths/skills/ck-path-bug/SKILL.md\n@@ -29,7 +29,7 @@\n    result other than `hold` the status is `to check`. First look for a bug in the fix; do not edit the tests or the settings to make them\n    pass. When the change is right, end the turn with the report (step 7) and the message `checked <hash>` that it printed, in a code block. After the human sends\n    it, run `python .ck-adlc/modules/module-paths/hooks/paths.py checked` as a command of its own. You do not confirm it yourself.\n-7. Show the human the report that `verify` printed as it is, translated into their language if needed, with all open points; after `checked` the one that it printed.\n+7. Show the human the report that `verify` printed, in a few words; after `checked` the one that it printed.\n    Write your own remarks apart from it: the cause, the fix and the verifier results.\n    The commit with the fix contains the task file and the repro test (a hook checks this at the end of the turn).\n \n", "expect": "with all open points' not found in", "at": "2026-12-24T22:43:08+00:00", "code": 1}, "result": {"final": 0, "old": 1, "files": "all", "break": 1, "tree": "e915e407bda66de3e68c3238fbe36e091b9e1da9", "at": "2026-12-24T22:52:49+00:00"}}
```
