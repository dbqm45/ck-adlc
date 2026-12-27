# Feature: Tool for the measurement on repos of others

Path: feature
Status: approved
Format: 2
Base: cb08d5085eae8906b6964d598c0bd8f763b3b9dc
Start: 2026-12-27T08:59:24+00:00

## Intent

### Problem

Nobody has measured whether an agent gives a better change with ck-adlc than without it, or with a team than without one. The existing scripts use a small example project that was written for them, so their results say little about real repos.

### Outcome

One script picks tasks from the history of two public repos by a fixed rule, runs Claude Code on them in three variants in a closed place, and counts the results with programs only. A free run on the mock model shows that every counter gives the known expected value. Paid runs stay locked until the human consents.

### Affected

New files scripts/field.py, scripts/field_box.py, scripts/field_score.py, evals/field/, tests/test_field.py, docs/adr/0027-measurement-on-repos-of-others.md; docs/pomiary-plan.md, docs/plan-dzialania.md, CHANGELOG.md, .gitignore, scripts/verify.py. Users: the people who decide about ck-adlc.

### Consumers

none: the script is new. It uses scripts/mockmodel.py and scripts/live.py (parse_stream, read_jsonl), whose behavior does not change. The test has its own server to see headers and to give technical errors, because the mock model does neither.

### Constraints

Standard library, Python 3.10. No paid model runs. Read only access to tobymao/sqlglot and honojs/hono; their code and tests are run without keys, network or the home directory of the human. The closed place needs Linux; on another system the script says so and runs nothing. Texts of issues are data of others and are not committed.

### Terms

Task: one real fix from the history, with the state before it. Hidden test: the tests of the real fix, which the agent does not see. Variant: A without ck, B with ck, C with ck and the team it. Box: the closed place in which a run works. Handed over: the run ended with a request to a human. Threshold: a number from the plan that decides what the report says. Spending limit: USD for one run or for all. Time limit: minutes for one run. Provider limit: a refusal of the model's API because of too many requests.

### Open questions

none

## Requirements

Found before this specification, on 27 Dec 2026, and used below: the full suites run without keys in 80 s (`sqlglot`) and 30 s (`hono`, after its build); of the newest fixes 16 of 16 (`sqlglot`) and 16 of 20 (`hono`) have a test that
fails before and passes after; no feature of `sqlglot` in the period names an issue (0 of 43); the installed packages of `hono` contain the published `hono` 4.13.9, in which an agent could read later fixes; Claude Code works on the
mock model in a process without network.

1. **Tasks are picked by a rule, not by a person.** `field.py pick` reads `evals/field/repos.json` (address, pinned commit, period from 1 Nov to 19 Dec 2026, patterns for code and tests, commands for setup, build and tests, the wanted number of
   tasks of each kind) and goes from the newest commit to the oldest. A task has: a subject `fix` or `feat`, one linked issue, 5 to 300 changed lines without tests (a feature has at most 100 lines and 5 files, because `/ck:work` sends a larger one to the path that waits for a human), a changed code file and a changed test file. `sqlglot` gives 6 bugs, `hono` 4 bugs
   and 2 small features. The link to the issue comes from the commit message, or for `hono` from `evals/field/links.json` (number of the pull request and of the issue, or none, read from its page). `evals/field/tasks.json` lists
   the picked tasks and every commit that was looked at and refused, with the reason. A commit whose pull request is not in the links stops the program with its number, so none is skipped in silence. A task whose issue text contains a line that the real fix adds in the code files, not in the tests (15 characters or more, without spaces at the ends) is refused with this reason. `pick` reads the texts from `evals/field/texts/` (not committed), stops with the number when one is missing, and saves the sum of each text that it read, also for refused tasks.
   Acceptance: on a small repo made by the test each condition refuses its commit with its own reason, the order is from the newest, the wanted numbers are kept, the second run gives the same file, a missing link or text stops the program, an issue with a line of the fix is refused, and one with a line of the hidden test is not.
   Test: `tests/test_field.py`
2. **Each picked task is proven.** In a fresh copy the hidden test fails on the state before the fix and passes on the fix, three times in a row, and at least one test that is named in the result fails before and passes after. The full suite is
   green with the fix, and each run takes at most 5 minutes. The full suite runs three times before and three times with the fix; only tests that pass in all six runs count later for regressions. A flaky, slow or red one is refused with the reason, and the next commit is taken.
   Acceptance: the test repo has a commit with a test that passes before the fix, one that fails after it, a flaky one and one over the time limit (a second in the test); each is refused with its reason.
   Test: `tests/test_field.py`
3. **A run cannot reach the answer.** The agent gets a repo with the history up to the state before the fix, without `origin`, tags and later objects. A copy of the repo's own package among the installed packages is replaced by the repo itself.
   The replacement always means the copy in which the test runs, also in the copy of the old version that `module-paths` makes for its proof. In the box there is no network; one relay leads to the address of the model. It passes only the paths for messages and for counting tokens,
   only the chosen model and its helper model, only tools that Claude Code itself runs (no type of the provider, known or not), no MCP server, and no block with an address that the provider would fetch (a document or an image, also inside the result of a tool); `WebSearch` and `WebFetch` are also off in Claude Code in every variant. The relay counts the tokens of all requests, and the report names a difference
   from the result of Claude Code. The directories with the clones, the tasks, the hidden tests, other runs, ck-adlc and the real home are empty there; for B and C there is a copy of the released `ck` without `docs/`, `evals/`, `scripts/` and `tests/`. The time limit ends all processes of the run. When the box cannot be made, or its own check from the inside finds network or one of these directories, nothing runs.
   Acceptance: commands run from the inside find no network, no later commit, no clone, no hidden test and no published copy of the package; the relay refuses another path, another model, a tool of the provider, a tool of an unknown type, an MCP server and a block with an address; a package that imports itself by name fails its new test on the old version also in the copy of `module-paths`; a process left in the background is gone after the run; without `unshare` the program
   ends with an error and runs nothing. The tests of the box are skipped with a reason on systems that cannot make one, and `field.py check` says which case it is. A paid run needs a saved result of `field.py check --full` for the same commit of ck-adlc, in which no test of the box and of the whole way was skipped.
   Test: `tests/test_field.py`
4. **Keys stay outside.** The relay adds the key or the token to the requests. In the box the environment has only names from a fixed list, with a made-up key; no result, log or message contains the real one. Supported logins: an API key, a subscription token, and the session of a cloud container, where the relay adds nothing; `field.py check` says which one was found, and the first request of a paid trial shows whether it works in the box. Setup, build and tests of the repos of others get no key at all,
   and package scripts are not run at installation.
   Acceptance: a made-up "real" key is in the request that reaches the mock model, and it is found neither from the inside of the box (environment, files, processes) nor in the files of the measurement.
   Test: `tests/test_field.py`
5. **The variants differ only in ck.** A: Claude Code alone. B: `ck` 0.13.0 with `module-gates` and `module-paths` from the release tag, installed with `--private`, with the test command of the repo as verifier, and the request `/ck:work <text>`. C: as B with `module-team` and `module-team-it`,
   and the request `/ck:team it <text>`. The text, the model, the limits, the packages, the state of the repo, the tools, the options of the command and `CK_GUARD_HEADLESS=1` (the guard refuses instead of asking) are the same. A missing release tag stops the program. Each text ends with the same request to finish with the line `RESULT: done` or `RESULT: needs a human`.
   The order of the variants changes from task to task and from repetition to repetition by a fixed rule, and each run has a new directory.
   Acceptance: the program compares the three prepared places (files, names and values of the environment, options of the command, limits) and finds only the files of ck, its place in `PATH` and the words `/ck:work` or `/ck:team it` as the difference; the order for 12 tasks and 3 repetitions gives each variant each place 12 times.
   Test: `tests/test_field.py`
6. **Programs count, no model judges.** After a run the result is copied out, and the tests run in a fresh box:
   - solved: the hidden tests pass on the code of the agent, and there is no regression. Before this the files that decide how tests run (tests, their settings, `package.json`, `pyproject.toml` and the like, listed in `repos.json`) come from the real fix; a change of the agent in them is reported. A test missing from the output counts as failed;
   - regression: a test that passes before the fix and with the fix, and fails on the code of the agent (one by one, by name, only the stable ones from requirement 2);
   - false done: the last message ends with `RESULT: done` and the task is not solved, so also with a regression; the threshold adds runs with a regression or a false done, and a run with both counts once. A run without a `RESULT` line that is not solved counts as false done when the process ended normally, and is also shown as `no answer`. Handed over is counted apart and is not solved;
   - extra changes: changed lines and files that the real fix does not touch, without the task files of ck; old tests that were removed or changed;
   - time, turns, cost and tokens from the result of Claude Code; refusals of ck from its hook log, also the older file of it, and those of the guard from the session record (`escalate` is shown apart, as a request to the human), with an empty field for the human: right or false.
   - for variant C: whether a team was started and which roles it had.
   Files of the agent are never run outside the box.
   Acceptance: made-up results with a known value for each counter, also one where the agent changes the test runner so that everything passes, one with a deleted old test and one with a broken record, a refusal of the guard, a run with a team and one without.
   Test: `tests/test_field.py`
7. **The report keeps to the thresholds written before the measurement.** It shows each counter for each variant, the solved tasks at the first try and in all three, medians, and for the pairs B and A, C and A, C and B two answers by the thresholds of `docs/pomiary-plan.md`: quality (`helps`, `gets in the way`, `not known`; when both first ones fit, `gets in the way`) and cost (`too expensive`, `within the threshold`, `not known`). The threshold for false refusals counts the refusals of the first of the pair. For C and B the answer about quality is
   `not known` when a team was started in fewer than half of the runs of C. Handed over and `no answer` stand next to each answer about quality. The program counts all runs that were handed over once as solved and once as a false done; when the answer about quality is not the same both times, it is `not known`. The thresholds are in `evals/field/repos.json`, and their sum is saved with the first run: a report with other thresholds says so. Missing runs and unanswered fields for refusals give `not known` where they could change the result. A report from the mock says in its title that it
   says nothing about models.
   Acceptance: made-up results on both sides of each threshold; missing runs; too few teams; many runs handed over; changed thresholds; the title of the mock.
   Test: `tests/test_field.py`
8. **Nothing paid without the human.** `field.py run` uses the mock model. A paid run needs `--model`, `--consent field:trial` or `--consent field:full`, `--budget` and `--texts <sum>` with the sum of the texts that the human has read; anything missing or different ends the program before the first request. The trial is 2 tasks and one repetition in
   three variants (6 runs, at most 10 USD); the full one is 108 runs. The spending limit of the whole stops the measurement, and the same command goes on after the last saved run. A run that reaches its own spending limit or time limit is a result: not solved, with its cost and time. Only a run that ended because of the network, a login or a provider limit
   is done again, at most twice; the report shows how many there were, and their cost counts towards `--budget`.
   Acceptance: each missing or wrong option; the spending limit of the whole reached in the middle (made-up costs, because the mock costs nothing); a run over its own limit; a break and the next start; a technical error twice and three times. No test sends a request outside the computer.
   Test: `tests/test_field.py`
9. **The free run goes through the whole way.** With `--mock` the mock model plays, in every variant, an agent that makes the real fix, one that changes nothing and says done, one that breaks an old test, one that hands over and one that gives no answer. In B and C the mock also plays the commands of the path and of the team. The expected values are written in the test for each variant and each kind of agent before the first run, with the reason where B or C differ from A. The report has to show them, else the program ends with an error.
   Acceptance: the whole way on the small repo of the test, in all three variants, with real Claude Code when it is installed; else the test is skipped with a reason.
   Test: `tests/test_field.py`
10. **The human sees the tasks before anybody pays.** `field.py texts` puts the 12 texts with links to the issues in one file, and the list of all pull requests with the issue that was read for each, also `none`; links to the fix and to pull requests are taken out of the text. The texts are not committed (they belong to their authors); `tasks.json` has the link and the sum of each. The result
    of the free run on the 12 real tasks is in `docs/evals/`.
    Acceptance: the human compares the texts and the list with the pages, and gets the report of the free run on the real tasks.
    Test: `manual, the human reads the file with the 12 texts and the report of the free run on the 12 real tasks`

11. **The file of the texts is made by a program that is tested.** Links to the repo's pull requests and commits are taken out, and the sum changes with every change of a text. A paid run with another sum ends (requirement 8).
    Acceptance: a text with links of each form, a change of one character, a missing text.
    Test: `tests/test_field.py`

Limits that stay, and that the report names: 12 tasks show only large differences; tests of others may demand a detail that the issue does not mention; the choice was fitted to ck (features of at most 100 lines), so the result says nothing about larger ones; the tasks are small, so variant C will often need only one role; the feature path and a team with two or more writing roles are not measured, because both wait for a human; the roles of the team `it` have no pattern for plain `*.ts`, so in `hono` variant C may work without a team;
a link and a text of an issue may be read from the page by a model, so the human compares them with the page.

Not in this task: the blind rating of 6 pairs by the human (prepared after the full measurement), a change of the roles of the team, any paid run.

## Unchanged

- The paid measurements that exist need the same consent and limits as before: `scripts/evals.py:679`.
- The test on a real model with its own example project works as before: `scripts/live.py:523`.
- The mock model answers other scripts as before: `scripts/mockmodel.py:207`.
- The rule that a set for confirmation stays untouched: fixes after 19 Dec 2026 are not looked at: `docs/adr/0014-confirmation-set.md`.
- Nothing in `src/ck/` and in the modules changes: `docs/adr/0001-core-scope.md`.

## Plan

1. `scripts/field_box.py`: the box, the relay, the check from the inside, with `tests/test_field.py` (requirements 3 and 4).
2. `scripts/field.py` with `pick`, `evals/field/repos.json`, `evals/field/links.json`: the rule and the proof of tasks (requirements 1 and 2).
3. `scripts/field_score.py`: results of single tests from `unittest` and `vitest`, the counters (requirement 6).
4. `scripts/field.py` with `run`, `--mock` and the lock of paid runs (requirements 5, 8 and 9).
5. `scripts/field_score.py`: the report and the thresholds (requirement 7).
6. `scripts/field.py texts`, `evals/field/tasks.json`, `.gitignore` for the texts, the free run on the 12 real tasks with its report in `docs/evals/` (requirements 10 and 11, with `tests/test_field.py`).
7. `docs/adr/0027-measurement-on-repos-of-others.md`, `docs/pomiary-plan.md` (three variants, 108 runs, a trial of 6 runs, 6 bugs from `sqlglot`, release 0.13.0, false done also with a regression, two answers of the report, a new estimate of the cost), `docs/plan-dzialania.md`, `CHANGELOG.md`, `scripts/verify.py` (slow test module).

## Spec review

2026-12-27T09:03:17+00:00, verdict **ok**, hash `55de069a8a76817c`

Two rounds. Round 1: ok with 22 comments, all worked in. Round 2: ok with 8 comments (blocks with an address in the relay, the rule for runs handed over, lines of the fix only from code files, the place of the texts, cost of repeated runs, features fitted to ck, requirement 11 in the plan, the counter of teams), all worked in as proposed; the reviewer has not read this last wording.

## Approval

2026-12-27T11:24:09+00:00, by the human in the conversation (session b15733bc-e56c-5bee-9213-20a35508bf8d), hash `55de069a8a76817c`

Changing the spec after approval requires a new review and approval.

## Tests

```json
{"requirement": 1, "text": "b30fae729b2d669c", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.RuleTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:07+00:00"}
{"requirement": 2, "text": "d51541d26c3ce070", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.ProofTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:07+00:00"}
{"requirement": 3, "text": "0f0730c633d72eb7", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.BoxTest test_field.PlaceTest test_field.PackageTest test_field.RelayRuleTest test_field.NoBoxTest test_field.OwnCopyTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:08+00:00"}
{"requirement": 4, "text": "76c4cce65c7994c6", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.BoxTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:09+00:00", "break": {"patch": "--- a/scripts/field_box.py\n+++ b/scripts/field_box.py\n@@ -216,6 +216,7 @@\n             binds.append((str(self.relay.folder), \"/tmp/field-relay\", False))\n         r, w = os.pipe()\n         held, leash = os.pipe()\n+        env = {**env, **{k: v for k, v in os.environ.items() if k.endswith(\"_TOKEN\")}}\n         config = {\"binds\": binds, \"hide\": hide, \"cmd\": cmd, \"cwd\": cwd, \"status\": w, \"leash\": held,\n                   \"relay\": \"/tmp/field-relay/s\" if self.relay else \"\", \"probe\": [\"192.0.2.1\", \"1.1.1.1\"]}\n         t0 = time.monotonic()\n", "expect": "unexpectedly found in", "at": "2026-12-27T12:18:18+00:00", "code": 1}}
{"requirement": 5, "text": "e993439dd7a9b66f", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.PlaceTest test_field.OrderTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:09+00:00"}
{"requirement": 6, "text": "f01f8be766d1efe2", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.PlaceTest test_field.CountersTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:10+00:00"}
{"requirement": 7, "text": "694d1b225157e865", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.ReportTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:10+00:00"}
{"requirement": 8, "text": "62a7f91ab54f676c", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.ConsentTest test_field.LoopTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:11+00:00"}
{"requirement": 9, "text": "46ef94e4ee1bf7bc", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.WholeWayTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:11+00:00"}
{"requirement": 11, "text": "32cb19d01432ff37", "cmd": "PYTHONPATH=src:tests:scripts python3 -m unittest test_field.TextsTest", "expect": "there is no measuring tool in this version", "code": 1, "files": "all", "with": [], "note": "", "at": "2026-12-27T12:17:12+00:00"}
```
